"""
Pipeline Coordinator (runner.py)
==================================
Coordinates all subagents. Does not contain any business logic itself.
Each subagent owns one responsibility — this file only orchestrates.

Single-LLM path (DUAL_LLM_ENABLED=false):
  ScraperAgent → [TailorAgent + PrepAgent concurrent] → ApplyAgent → TrackAgent
  (per job)

Dual-LLM path (DUAL_LLM_ENABLED=true, AI_PROVIDER=ollama):
  ScraperAgent → dual_pipeline splits jobs across 2 LLMs
             → each job: [TailorAgent(model) + PrepAgent concurrent]
             → ApplyAgent → TrackAgent
  (per job, but tailor+prep run in parallel across both LLMs)

Scheduler modes:
  local  → APScheduler in-process (default, $0)
  celery → Celery + Redis worker (auto-enabled in cloud DEPLOYMENT_MODE)
"""
import asyncio
import logging
from datetime import datetime, timezone
from app.config import settings
from app.db.database import get_db, get_state, set_state

log = logging.getLogger("jobsmaticai.runner")

_scheduler   = None
LAST_RUN_KEY = "last_run_at"
CATCHUP_THRESHOLD = settings.CATCHUP_THRESHOLD_HOURS * 3600

# ── Subagent instances (created once at module load) ──────────────────────────
from app.agents import (
    ScraperAgent, TailorAgent, PrepAgent, ApplyAgent, TrackAgent
)

_scraper = ScraperAgent()
_tailor  = TailorAgent()
_prep    = PrepAgent()
_apply   = ApplyAgent()
_track   = TrackAgent()


# ── Main pipeline ─────────────────────────────────────────────────────────────
async def run_pipeline(catch_up: bool = False):
    """
    Full 8-stage pipeline coordinated by subagents.
    No business logic here — only orchestration.
    """
    from app.ratelimit.limiter import check_daily_apply_limit

    mode = "catch-up" if catch_up else "scheduled"
    log.info(
        f"Pipeline starting ({mode}) — "
        f"dual_llm={settings.DUAL_LLM_ENABLED} "
        f"ai={settings.AI_PROVIDER} "
        f"apply_mode={settings.APPLY_MODE}"
    )

    # ── Load settings + profiles ───────────────────────────────────────────
    async with await get_db() as db:
        async with db.execute("SELECT * FROM user_settings WHERE id=1") as cur:
            s = await cur.fetchone()
        min_score  = float(s["min_match_score"]) if s else settings.MIN_MATCH_SCORE
        user_email = s["user_email"] if s else ""

        async with db.execute("SELECT * FROM profiles WHERE is_active=1") as cur:
            profiles = [dict(r) for r in await cur.fetchall()]

    if not profiles:
        log.warning("No active profiles — upload at least one resume to get started")
        await set_state(LAST_RUN_KEY, datetime.now(timezone.utc).isoformat())
        return

    # ── Stage 1: ScraperAgent — discover jobs ─────────────────────────────
    jobs = await _scraper.run(profiles)
    log.info(f"ScraperAgent: {len(jobs)} new listings")

    if not jobs:
        log.info("No new jobs found — pipeline complete")
        await set_state(LAST_RUN_KEY, datetime.now(timezone.utc).isoformat())
        return

    # ── Filter out already-applied jobs ───────────────────────────────────
    new_jobs = []
    async with await get_db() as db:
        for job in jobs:
            async with db.execute(
                "SELECT id FROM applications WHERE job_listing_id=?", (job["id"],)
            ) as cur:
                if not await cur.fetchone():
                    new_jobs.append(job)

    log.info(f"After duplicate guard: {len(new_jobs)} jobs to process")

    # ── Stage 2–7: Process each job ───────────────────────────────────────
    applied = skipped_score = skipped_cap = errors = 0
    top_companies, top_roles = [], []

    # Dual-LLM path: pre-compute all tailored results in parallel
    _dual_precomputed: dict | None = None
    if settings.DUAL_LLM_ENABLED and settings.AI_PROVIDER == "ollama":
        from app.ai.dual_pipeline import run_dual_pipeline
        log.info(
            f"Dual-LLM: splitting {len(new_jobs)} jobs across "
            f"{settings.OLLAMA_MODEL} + {settings.OLLAMA_MODEL_SECONDARY}"
        )
        dual_results = await run_dual_pipeline(new_jobs, profiles, min_score)
        _dual_precomputed = {job["id"]: result for job, result in dual_results}

    for job in new_jobs:
        # Daily cap check
        if not await check_daily_apply_limit():
            skipped_cap += 1
            log.info(f"Daily cap reached ({settings.MAX_APPLICATIONS_PER_DAY})")
            break

        try:
            # ── Stage 3: TailorAgent ──────────────────────────────────────
            if _dual_precomputed is not None:
                tailored = _dual_precomputed.get(job["id"])
            else:
                tailored = await _tailor.run(job, profiles, min_score)

            if tailored is None:
                skipped_score += 1
                continue

            tailored_text = tailored.get("tailored_resume", "")

            # ── Stage 4+5: PrepAgent (concurrent with any post-tailor work) ─
            prep = await _prep.run(job, tailored_text)

            # ── Stage 6: ApplyAgent ────────────────────────────────────────
            apply_result = await _apply.run(job, tailored_text)

            # ── Stage 7: TrackAgent ────────────────────────────────────────
            app_id = await _track.run(job, tailored, prep, apply_result)

            if app_id:
                applied += 1
                top_companies.append(job.get("company", ""))
                top_roles.append(job.get("title", ""))

        except Exception as e:
            log.error(f"Unhandled error for {job.get('title')} @ {job.get('company')}: {e}")
            errors += 1
            continue

    # ── Stage 8: Persist state + notify ───────────────────────────────────
    await set_state(LAST_RUN_KEY, datetime.now(timezone.utc).isoformat())

    summary = (
        f"Pipeline complete — applied:{applied} "
        f"skipped_score:{skipped_score} skipped_cap:{skipped_cap} errors:{errors}"
    )
    log.info(summary)

    if settings.NOTIFY_DESKTOP and applied > 0:
        _desktop_notify(
            f"JobsmaticAI: {applied} applications submitted — "
            f"avg ATS scores from dashboard"
        )

    if settings.NOTIFY_EMAIL and settings.email_enabled() and user_email:
        from app.notifications.email import send_daily_digest
        await send_daily_digest(user_email, {
            "applied": applied, "skipped": skipped_score + skipped_cap,
            "errors":  errors,
            "top_companies": list(dict.fromkeys(top_companies))[:5],
            "top_roles":     list(dict.fromkeys(top_roles))[:5],
        })


def _desktop_notify(message: str):
    try:
        import sys, subprocess
        if sys.platform == "darwin":
            subprocess.run(
                ["osascript", "-e", f'display notification "{message}" with title "JobsmaticAI"'],
                capture_output=True
            )
        elif sys.platform.startswith("linux"):
            subprocess.run(["notify-send", "JobsmaticAI", message], capture_output=True)
    except Exception:
        pass


# ── Startup catch-up ──────────────────────────────────────────────────────────
async def check_missed_runs():
    last_str = await get_state(LAST_RUN_KEY)
    if last_str is None:
        log.info("First ever run — starting pipeline now")
        await run_pipeline(catch_up=False)
        return
    try:
        last = datetime.fromisoformat(last_str)
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
    except ValueError:
        await run_pipeline(catch_up=True)
        return

    gap = (datetime.now(timezone.utc) - last).total_seconds()
    if gap > CATCHUP_THRESHOLD:
        log.info(f"Missed run ({gap/3600:.1f}h gap) — catch-up firing now")
        await run_pipeline(catch_up=True)
    else:
        log.info(f"Last run {gap/3600:.1f}h ago — no catch-up needed")


# ── Scheduler lifecycle ────────────────────────────────────────────────────────
async def start_scheduler():
    global _scheduler
    if settings.SCHEDULER_MODE == "celery":
        log.info("Celery mode — APScheduler not started (Celery Beat handles timing)")
        await check_missed_runs()
        return

    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron      import CronTrigger

    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.add_job(
        run_pipeline,
        CronTrigger(hour=settings.DAILY_RUN_HOUR, minute=0),
        id="daily_pipeline", replace_existing=True,
        kwargs={"catch_up": False},
    )
    _scheduler.start()
    log.info(f"APScheduler started — daily run at {settings.DAILY_RUN_HOUR}:00 UTC")
    await check_missed_runs()


async def shutdown_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        log.info("Scheduler stopped")
