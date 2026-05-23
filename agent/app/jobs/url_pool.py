"""
Render API URL Pool
====================
Manages a pool of Render cloud API endpoints — one per Render account.
Each Render account runs a separate cloud/api instance with its own
JSearch API key, giving you an independent 200-call monthly budget.

Subdomain convention:
  Account 1 → api.jobsmaticai.com    (primary)
  Account 2 → api2.jobsmaticai.com
  Account 3 → api3.jobsmaticai.com
  Account 4 → api4.jobsmaticai.com
  Account 5 → api5.jobsmaticai.com

Routing strategy — LEAST-USED-FIRST (mirrors JSearch key_pool.py):
  Each API call goes to the Render account that has made the fewest
  calls this month. This naturally balances load across all accounts
  and ensures the account with the most remaining JSearch budget
  always handles the next search.

Configuration (agent/.env):
  RENDER_API_URL_1 = https://api.jobsmaticai.com    (always set)
  RENDER_API_URL_2 = https://api2.jobsmaticai.com   (uncomment when ready)
  RENDER_API_URL_3 = https://api3.jobsmaticai.com   (uncomment when ready)
  RENDER_API_URL_4 = https://api4.jobsmaticai.com   (placeholder)
  RENDER_API_URL_5 = https://api5.jobsmaticai.com   (placeholder)

Capacity:
  1 account  =  200 JSearch calls/month
  2 accounts =  400 JSearch calls/month
  3 accounts =  600 JSearch calls/month
  4 accounts =  800 JSearch calls/month
  5 accounts = 1000 JSearch calls/month

Adding a new account:
  1. Create a new Render account + deploy cloud/api to it
  2. Add CNAME: api2 → your-render-url.onrender.com
  3. Set RENDER_API_URL_2=https://api2.jobsmaticai.com in ~/.jobsmaticai/.env
  4. Restart agent — zero code changes required
"""
import os
import logging
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger("jobsmaticai.urlpool")

MAX_ACCOUNTS   = 5    # raise this if you ever need more than 5 accounts
MONTHLY_LIMIT  = 200  # JSearch free tier per account — change if on paid plan


# ── Load URLs from environment ─────────────────────────────────────────────────
def load_render_urls() -> list[str]:
    """
    Auto-detect configured Render API URLs.
    Falls back to API_URL env var if no numbered RENDER_API_URL_N are set.
    """
    urls = []
    for i in range(1, MAX_ACCOUNTS + 1):
        url = os.getenv(f"RENDER_API_URL_{i}", "").strip().rstrip("/")
        if url:
            urls.append(url)

    if not urls:
        # Fall back to the single API_URL (backwards compatible)
        primary = os.getenv("API_URL", "https://api.jobsmaticai.com").strip().rstrip("/")
        if primary:
            urls.append(primary)

    log.info(
        f"Render URL pool: {len(urls)} account(s) — "
        f"monthly budget: {len(urls) * MONTHLY_LIMIT} JSearch calls"
    )
    return urls


# ── Per-account usage counters ─────────────────────────────────────────────────
# Mirrors the same pattern as cloud/api/key_pool.py
# Structure: {url_index: {"calls": int, "month": str, "exhausted": bool}}
_usage: dict[int, dict] = {}


def _current_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _get_counter(idx: int) -> dict:
    """Get or initialise counter for an account index. Auto-resets on new month."""
    if idx not in _usage or _usage[idx]["month"] != _current_month():
        _usage[idx] = {"calls": 0, "month": _current_month(), "exhausted": False}
    return _usage[idx]


def record_call(url_idx: int, success: bool, was_exhausted: bool = False):
    """
    Record a completed search call for usage tracking.
    Call this from scraper.py after every /jobs/search request.
    """
    counter = _get_counter(url_idx)
    if success or was_exhausted:
        counter["calls"] += 1
    if was_exhausted:
        counter["exhausted"] = True
        log.warning(
            f"Account {url_idx + 1} returned 429/exhausted. "
            f"Used {counter['calls']}/{MONTHLY_LIMIT} calls. "
            f"Marking exhausted — next call will route elsewhere."
        )


# ── Least-used-first selection ─────────────────────────────────────────────────
def select_least_used(urls: list[str]) -> Optional[tuple[int, str]]:
    """
    Select the Render account with the MOST remaining calls this month.
    Identical logic to key_pool.py select_key() — least-used-first.

    Returns (url_index, url) or None if all accounts are exhausted.
    """
    best_idx       = None
    best_remaining = -1

    for idx, url in enumerate(urls):
        counter   = _get_counter(idx)
        remaining = MONTHLY_LIMIT - counter["calls"]

        if counter["exhausted"] or remaining <= 0:
            continue

        if remaining > best_remaining:
            best_remaining = remaining
            best_idx       = idx

    if best_idx is None:
        log.warning("All Render accounts exhausted for this month")
        return None

    log.debug(
        f"Selected account {best_idx + 1} ({urls[best_idx]}) — "
        f"{best_remaining} calls remaining"
    )
    return best_idx, urls[best_idx]


# ── Status for admin/dashboard ─────────────────────────────────────────────────
def get_pool_status(urls: list[str]) -> dict:
    """
    Return current pool status — shown in /settings/status endpoint.
    """
    total_used = 0
    accounts   = []

    for idx, url in enumerate(urls):
        counter   = _get_counter(idx)
        used      = counter["calls"]
        remaining = max(0, MONTHLY_LIMIT - used)
        total_used += used
        accounts.append({
            "index":      idx + 1,
            "url":        url,
            "calls_used": used,
            "remaining":  remaining,
            "exhausted":  counter["exhausted"],
            "pct_used":   round(used / MONTHLY_LIMIT * 100, 1),
        })

    total_budget = len(urls) * MONTHLY_LIMIT
    return {
        "total_accounts":       len(urls),
        "max_accounts":         MAX_ACCOUNTS,
        "monthly_budget":       f"{total_budget} JSearch calls/month",
        "total_calls_used":     total_used,
        "total_calls_remaining": max(0, total_budget - total_used),
        "overall_pct_used":     round(total_used / total_budget * 100, 1) if total_budget else 0,
        "warning":              (total_used / total_budget * 100) >= 80 if total_budget else False,
        "current_month":        _current_month(),
        "accounts":             accounts,
    }
