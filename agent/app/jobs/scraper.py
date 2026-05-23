"""
Job scraper — multi-account parallel fetching.

UPDATED: Render URL pool support.
  - Roles are distributed across configured Render API accounts
  - Each account fetches its roles in parallel via asyncio.gather()
  - Results are merged and deduplicated by external_id
  - Adding a new Render account = one new line in .env, zero code changes

Config (.env):
  RENDER_API_URL_1 = https://api.jobsmaticai.com    (always set)
  RENDER_API_URL_2 = https://api2.jobsmaticai.com   (account 2)
  RENDER_API_URL_3 = https://api3.jobsmaticai.com   (account 3)
  RENDER_API_URL_4 = https://api4.jobsmaticai.com   (account 4)
  RENDER_API_URL_5 = https://api5.jobsmaticai.com   (account 5)

Existing behaviour (single account, RENDER_API_URL_1 only) is unchanged.
"""
import httpx
import uuid
import asyncio
import logging
import json
from datetime import datetime, timezone
from app.config import settings
from app.db.database import get_db
from app.cache.job_cache import get_cached_jobs, cache_jobs
from app.jobs.url_pool import (
    load_render_urls, select_least_used,
    record_call, get_pool_status, MONTHLY_LIMIT
)

log = logging.getLogger("jobsmaticai.scraper")

# Load Render URL pool once on import
_RENDER_URLS: list[str] = load_render_urls()


async def fetch_jobs(profiles: list[dict]) -> list[dict]:
    """
    Fetch job listings for all active profiles.
    With multiple Render accounts: roles are distributed across accounts
    in parallel — each account fetches its assigned roles simultaneously.
    Results are merged, deduplicated, filtered, and saved to SQLite.
    """
    all_roles = list({p["role_name"] for p in profiles})
    location  = "remote" if settings.REMOTE_ONLY else "any"

    # Check cache for all roles first — only call API for cache misses
    cached_jobs: list[dict] = []
    roles_to_fetch: list[str] = []

    for role in all_roles:
        cached = await get_cached_jobs(role, location)
        if cached is not None:
            log.info(f"Cache hit for '{role}' ({len(cached)} jobs)")
            cached_jobs.extend(cached)
        else:
            roles_to_fetch.append(role)

    # Distribute cache-miss roles across Render accounts
    fresh_jobs: list[dict] = []
    if roles_to_fetch:
        fresh_jobs = await _fetch_roles_parallel(roles_to_fetch, profiles, location)

    all_jobs = cached_jobs + fresh_jobs

    # Deduplicate by external_id across all sources
    seen, unique = set(), []
    for j in all_jobs:
        if j["external_id"] not in seen:
            seen.add(j["external_id"])
            unique.append(j)

    # Apply filters (remote, visa)
    filtered = _apply_filters(unique)
    return await _save_new_listings(filtered)


async def _fetch_roles_parallel(
    roles: list[str],
    profiles: list[dict],
    location: str,
) -> list[dict]:
    """
    Fetch roles using LEAST-USED-FIRST account selection.

    For each role, selects the Render account that has made the fewest
    calls this month — identical strategy to the JSearch key pool.
    All role fetches run concurrently via asyncio.gather().

    Single account: same behaviour as before, no overhead.
    Multiple accounts: each role independently selects the least-used
      account at the moment it is dispatched.
    """
    if not _RENDER_URLS:
        return []

    if len(_RENDER_URLS) == 1:
        # Single account — sequential fetch, original path
        url = _RENDER_URLS[0]
        results = []
        for role in roles:
            fetched = await _fetch_for_role(role, profiles, url_idx=0, proxy_url=f"{url}/jobs/search")
            await cache_jobs(role, location, fetched)
            results.extend(fetched)
        return results

    # Multiple accounts — dispatch each role to least-used account, all parallel
    async def _fetch_one_role(role: str) -> list[dict]:
        """Select least-used account for this role, fetch, cache, return."""
        selected = select_least_used(_RENDER_URLS)

        if selected is None:
            # All accounts exhausted — return empty for this role
            log.warning(f"All Render accounts exhausted — skipping role '{role}'")
            return []

        url_idx, url = selected
        log.debug(
            f"Role '{role}' → account {url_idx + 1} "
            f"({url}) — least-used-first selection"
        )
        fetched = await _fetch_for_role(role, profiles, url_idx=url_idx,
                                        proxy_url=f"{url}/jobs/search")
        await cache_jobs(role, location, fetched)
        return fetched

    log.info(
        f"Parallel fetch: {len(roles)} roles across "
        f"{len(_RENDER_URLS)} Render account(s) — least-used-first routing"
    )

    # All roles dispatched simultaneously — each picks its own least-used account
    results_per_role = await asyncio.gather(
        *[_fetch_one_role(role) for role in roles],
        return_exceptions=True,
    )

    all_fresh = []
    for i, result in enumerate(results_per_role):
        if isinstance(result, Exception):
            log.error(f"Role '{roles[i]}' fetch failed: {result}")
        else:
            all_fresh.extend(result)

    return all_fresh


async def _fetch_for_role(
    role: str,
    profiles: list[dict],
    url_idx: int = 0,
    proxy_url: str = None,
) -> list[dict]:
    """
    Fetch jobs for one role from one Render API endpoint.
    Records the call against the account's usage counter.
    """
    if proxy_url is None:
        proxy_url = f"{_RENDER_URLS[0] if _RENDER_URLS else 'https://api.jobsmaticai.com'}/jobs/search"

    tags   = list({t for p in profiles for t in (p.get("role_tags") or [])})
    params = {"role": role, "tags": ",".join(tags[:5]), "pages": 2}

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(proxy_url, params=params)

            if r.status_code == 429:
                # This account's JSearch key is exhausted
                record_call(url_idx, success=False, was_exhausted=True)
                log.warning(f"Account {url_idx + 1} returned 429 for role '{role}'")
                return []

            r.raise_for_status()
            record_call(url_idx, success=True)
            return [_normalize(item) for item in r.json().get("jobs", [])]

    except Exception as e:
        log.warning(
            f"Job fetch failed for '{role}' from account {url_idx + 1} "
            f"({proxy_url}): {e} — using mock data"
        )
        return _mock_jobs(role)


def _apply_filters(jobs: list[dict]) -> list[dict]:
    """Apply remote_only and visa_sponsorship filters."""
    result = jobs
    if settings.REMOTE_ONLY:
        result = [j for j in result
                  if "remote" in (j.get("remote_type") or "").lower()
                  or "remote" in (j.get("location") or "").lower()]
    if settings.VISA_SPONSORSHIP:
        result = [j for j in result if j.get("visa_sponsorship")]
    log.debug(f"Filter: {len(jobs)} → {len(result)} jobs")
    return result


def _normalize(item: dict) -> dict:
    """Normalise JSearch response — includes salary, remote type, visa flag."""
    remote_type = "unknown"
    if item.get("job_is_remote"):
        remote_type = "remote"
    elif "hybrid" in str(item.get("job_description_text", "")).lower():
        remote_type = "hybrid"
    elif item.get("job_city"):
        remote_type = "onsite"

    return {
        "external_id":     item.get("job_id") or item.get("id", str(uuid.uuid4())),
        "title":           item.get("job_title") or item.get("title", "Unknown"),
        "company":         item.get("employer_name") or item.get("company", "Unknown"),
        "location":        item.get("job_city") or item.get("location", "Remote"),
        "platform":        item.get("job_publisher") or item.get("platform", "jsearch"),
        "url":             item.get("job_apply_link") or item.get("url", ""),
        "description":     (item.get("job_description") or item.get("description", ""))[:3000],
        "posted_at":       item.get("job_posted_at_datetime_utc") or datetime.now(timezone.utc).isoformat(),
        "salary_min":      item.get("job_min_salary"),
        "salary_max":      item.get("job_max_salary"),
        "salary_currency": item.get("job_salary_currency", "USD"),
        "remote_type":     remote_type,
        "visa_sponsorship": bool(item.get("job_required_experience", {}).get("visa_sponsorship")),
    }


async def _save_new_listings(jobs: list[dict]) -> list[dict]:
    """Save new job listings to SQLite. Skips duplicates. Returns new-only."""
    new_jobs = []
    async with await get_db() as db:
        for job in jobs:
            async with db.execute(
                "SELECT id FROM job_listings WHERE external_id=?", (job["external_id"],)
            ) as cur:
                existing = await cur.fetchone()

            if existing:
                job["id"] = existing["id"]
                continue

            job_id   = str(uuid.uuid4())
            job["id"] = job_id

            job_summary = None
            if settings.JOB_SUMMARY_ENABLED:
                try:
                    from app.ai.pipeline import generate_job_summary
                    summary_result = await generate_job_summary(job)
                    job_summary = json.dumps(summary_result.get("summary_bullets", []))
                except Exception:
                    pass

            await db.execute(
                """INSERT INTO job_listings(id, external_id, title, company, location,
                    platform, url, description, posted_at,
                    salary_min, salary_max, salary_currency, remote_type, job_summary)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id, job["external_id"], job["title"], job["company"],
                 job["location"], job["platform"], job["url"],
                 job["description"], job["posted_at"],
                 job.get("salary_min"), job.get("salary_max"),
                 job.get("salary_currency"), job.get("remote_type"), job_summary),
            )
            new_jobs.append(job)
        await db.commit()

    log.info(f"Saved {len(new_jobs)} new job listings to SQLite")
    return new_jobs


def get_scraper_status() -> dict:
    """Return current URL pool config for status/admin endpoints."""
    return get_pool_status(_RENDER_URLS)


def _mock_jobs(role: str) -> list[dict]:
    return [{
        "external_id":     f"mock-{role.lower().replace(' ', '-')}-001",
        "title":           f"Senior {role}",
        "company":         "Acme Corp",
        "location":        "Remote",
        "platform":        "mock",
        "url":             "https://example.com/jobs/001",
        "description":     f"Experienced {role} needed...",
        "posted_at":       datetime.now(timezone.utc).isoformat(),
        "salary_min":      90000,
        "salary_max":      130000,
        "salary_currency": "USD",
        "remote_type":     "remote",
        "visa_sponsorship": False,
    }]
