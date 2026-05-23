"""
Settings, Jobs, Apply, Outcomes, CSV Export API endpoints.
UPDATED (Tier 1-3):
  - PATCH /apply/{id}/outcome  — Tier 2: manual outcome tracking
  - POST /jobs/run-now         — unchanged
  - GET /apply/export.csv      — Tier 3: CSV export of all applications
  - PATCH /settings/           — now includes stealth_mode, apply_mode, remote_only, visa_sponsorship
"""
import csv
import json
import asyncio
import io
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional
from app.db.database import get_db, get_state

# ── Settings ──────────────────────────────────────────────────────────────────
router_settings = APIRouter()

class SettingsUpdate(BaseModel):
    daily_limit:      int   = 50
    auto_apply:       bool  = False
    apply_mode:       str   = "copilot"    # Tier 1: copilot|autopilot
    notify_desktop:   bool  = True
    notify_email:     bool  = False
    stealth_mode:     bool  = True         # Tier 1: human simulation toggle
    user_email:       str   = ""
    min_match_score:  float = 60.0
    daily_run_hour:   int   = 7
    ollama_model:     str   = "llama3.1"
    remote_only:      bool  = False        # Tier 2: visa/filter
    visa_sponsorship: bool  = False        # Tier 2: visa/filter

@router_settings.get("/")
async def get_settings():
    async with await get_db() as db:
        async with db.execute("SELECT * FROM user_settings WHERE id=1") as cur:
            row = await cur.fetchone()
    return dict(row) if row else {}

@router_settings.put("/")
async def update_settings(body: SettingsUpdate):
    async with await get_db() as db:
        await db.execute("""
            UPDATE user_settings SET
                daily_limit=?, auto_apply=?, apply_mode=?,
                notify_desktop=?, notify_email=?, stealth_mode=?,
                user_email=?, min_match_score=?, daily_run_hour=?,
                ollama_model=?, remote_only=?, visa_sponsorship=?,
                updated_at=datetime('now')
            WHERE id=1
        """, (
            body.daily_limit, int(body.auto_apply), body.apply_mode,
            int(body.notify_desktop), int(body.notify_email), int(body.stealth_mode),
            body.user_email, body.min_match_score, body.daily_run_hour,
            body.ollama_model, int(body.remote_only), int(body.visa_sponsorship),
        ))
        await db.commit()
    return {"message": "Settings saved"}

@router_settings.get("/status")
async def get_agent_status():
    from app.ai.pipeline import check_ai_available
    from app.jobs.scraper import get_scraper_status
    from app.config import settings
    last_run = await get_state("last_run_at")
    ai       = await check_ai_available()
    scraper  = get_scraper_status()
    return {
        "agent":            "running",
        "version":          settings.AGENT_VERSION,
        "last_run_at":      last_run,
        "ai":               ai,
        "deployment_mode":  settings.DEPLOYMENT_MODE,
        "stealth_mode":     settings.HUMAN_SIM_ENABLED,
        "apply_mode":       settings.APPLY_MODE,
        "render_accounts":  scraper,   # how many Render URLs active + monthly budget
        "dual_llm":         settings.DUAL_LLM_ENABLED,
    }


# ── Jobs ──────────────────────────────────────────────────────────────────────
router_jobs = APIRouter()

@router_jobs.get("/")
async def list_jobs(limit: int = 50):
    async with await get_db() as db:
        async with db.execute(
            """SELECT id, title, company, location, platform, url,
                      salary_min, salary_max, salary_currency, remote_type,
                      job_summary, posted_at, scraped_at
               FROM job_listings ORDER BY scraped_at DESC LIMIT ?""",
            (limit,)
        ) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]

@router_jobs.post("/run-now")
async def trigger_run():
    from app.scheduler.runner import run_pipeline
    asyncio.create_task(run_pipeline(catch_up=False))
    return {"message": "Pipeline started — check dashboard for results"}


# ── Apply ─────────────────────────────────────────────────────────────────────
router_apply = APIRouter()

@router_apply.get("/")
async def list_applications(limit: int = 50, status: Optional[str] = None):
    """List applications. Filter by status: pending|ready|submitted|failed"""
    query = """
        SELECT a.id, a.match_score, a.ats_score, a.status, a.outcome,
               a.blend_type, a.created_at, a.applied_at, a.outcome_date,
               jl.title, jl.company, jl.platform, jl.salary_min, jl.salary_max,
               jl.salary_currency, jl.remote_type
        FROM applications a
        JOIN job_listings jl ON a.job_listing_id = jl.id
    """
    params: list = []
    if status:
        query += " WHERE a.status = ?"
        params.append(status)
    query += " ORDER BY a.created_at DESC LIMIT ?"
    params.append(limit)

    async with await get_db() as db:
        async with db.execute(query, params) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]

@router_apply.post("/{app_id}/submit")
async def submit_application(app_id: str):
    """Mark application as submitted (Copilot mode approval)."""
    async with await get_db() as db:
        await db.execute(
            "UPDATE applications SET status='submitted', applied_at=datetime('now') WHERE id=?",
            (app_id,)
        )
        await db.commit()
    return {"message": "Application marked as submitted"}

@router_apply.patch("/{app_id}/outcome")
async def update_outcome(app_id: str, outcome: str):
    """
    Tier 2: Manual outcome tracking.
    outcome values: replied | interview | offer | rejected | ghosted
    """
    allowed = {"replied", "interview", "offer", "rejected", "ghosted"}
    if outcome not in allowed:
        raise HTTPException(400, f"outcome must be one of: {allowed}")
    async with await get_db() as db:
        await db.execute(
            "UPDATE applications SET outcome=?, outcome_date=datetime('now') WHERE id=?",
            (outcome, app_id)
        )
        await db.commit()
    return {"message": f"Outcome set to '{outcome}'"}

@router_apply.get("/export.csv")
async def export_applications_csv():
    """
    Tier 3: Export all applications as CSV.
    Uses Python's built-in csv module — no new packages.
    """
    async with await get_db() as db:
        async with db.execute("""
            SELECT a.id, jl.title, jl.company, jl.platform, jl.location,
                   a.match_score, a.ats_score, a.blend_type, a.status, a.outcome,
                   a.applied_at, a.outcome_date, a.created_at,
                   jl.salary_min, jl.salary_max, jl.salary_currency
            FROM applications a
            JOIN job_listings jl ON a.job_listing_id = jl.id
            ORDER BY a.created_at DESC
        """) as cur:
            rows = await cur.fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Job Title", "Company", "Platform", "Location",
        "Match Score", "ATS Score", "Blend Type", "Status", "Outcome",
        "Applied At", "Outcome Date", "Created At",
        "Salary Min", "Salary Max", "Salary Currency"
    ])
    for row in rows:
        writer.writerow(list(dict(row).values()))

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jobsmaticai_applications.csv"}
    )
