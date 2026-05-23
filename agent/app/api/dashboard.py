"""
Dashboard analytics API — all data from local SQLite.
UPDATED (Tier 1-3):
  - /stats now includes avg_ats_score, response_rate
  - /outcomes — Tier 2: funnel chart data (submitted→replied→interview→offer)
  - /salary   — Tier 1: salary range analytics from JSearch data
  - /gaps still returns top skill gaps with trend
  - /recent now includes ats_score, cover_letter flag, salary, outcome
"""
import json
import logging
from fastapi import APIRouter
from app.db.database import get_db

router = APIRouter()
log = logging.getLogger("jobsmaticai.dashboard")


@router.get("/stats")
async def get_stats():
    """Overall stats — now includes ATS score and response rate."""
    async with await get_db() as db:
        async with db.execute("SELECT COUNT(*) as total FROM applications") as cur:
            total = (await cur.fetchone())["total"]

        async with db.execute(
            "SELECT status, COUNT(*) as count FROM applications GROUP BY status"
        ) as cur:
            by_status = {r["status"]: r["count"] for r in await cur.fetchall()}

        async with db.execute(
            "SELECT AVG(match_score) as avg_match, AVG(ats_score) as avg_ats FROM applications WHERE match_score IS NOT NULL"
        ) as cur:
            avgs = await cur.fetchone()

        async with db.execute("SELECT COUNT(*) as total FROM profiles WHERE is_active=1") as cur:
            active_profiles = (await cur.fetchone())["total"]

        async with db.execute(
            "SELECT COUNT(*) as count FROM applications WHERE outcome IN ('interview','offer')"
        ) as cur:
            positive_outcomes = (await cur.fetchone())["count"]

        # Response rate: positive outcomes / total submitted
        submitted = by_status.get("submitted", 0)
        response_rate = round((positive_outcomes / submitted * 100), 1) if submitted else 0

    return {
        "total_applications":  total,
        "submitted":           by_status.get("submitted", 0),
        "pending":             by_status.get("pending", 0),
        "ready":               by_status.get("ready", 0),
        "failed":              by_status.get("failed", 0),
        "avg_match_score":     round(avgs["avg_match"] or 0, 1),
        "avg_ats_score":       round(avgs["avg_ats"] or 0, 1),
        "active_profiles":     active_profiles,
        "positive_outcomes":   positive_outcomes,
        "response_rate":       response_rate,
    }


@router.get("/by-day")
async def get_by_day():
    async with await get_db() as db:
        async with db.execute("""
            SELECT date(created_at) as day,
                   COUNT(*) as applications,
                   ROUND(AVG(match_score), 1) as avg_score,
                   ROUND(AVG(ats_score), 1) as avg_ats
            FROM applications
            WHERE created_at >= date('now', '-14 days')
            GROUP BY date(created_at)
            ORDER BY day ASC
        """) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.get("/by-platform")
async def get_by_platform():
    async with await get_db() as db:
        async with db.execute("""
            SELECT jl.platform, COUNT(*) as count,
                   ROUND(AVG(a.match_score), 1) as avg_match
            FROM applications a
            JOIN job_listings jl ON a.job_listing_id = jl.id
            GROUP BY jl.platform
            ORDER BY count DESC
        """) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.get("/gaps")
async def get_top_gaps():
    gap_counts: dict[str, dict] = {}
    async with await get_db() as db:
        async with db.execute(
            "SELECT req_gaps FROM applications WHERE req_gaps IS NOT NULL"
        ) as cur:
            rows = await cur.fetchall()
    for row in rows:
        try:
            gaps = json.loads(row["req_gaps"])
            for g in gaps:
                skill = g.get("skill", "")
                if skill:
                    if skill not in gap_counts:
                        gap_counts[skill] = {"skill": skill, "count": 0, "type": g.get("type", "required")}
                    gap_counts[skill]["count"] += 1
        except Exception:
            continue
    return sorted(gap_counts.values(), key=lambda x: x["count"], reverse=True)[:15]


@router.get("/recent")
async def get_recent(limit: int = 20):
    """Recent applications — now includes ATS score, cover letter flag, salary, outcome."""
    async with await get_db() as db:
        async with db.execute("""
            SELECT a.id, a.match_score, a.ats_score, a.status, a.outcome,
                   a.blend_type, a.applied_at, a.created_at,
                   (a.cover_letter IS NOT NULL AND a.cover_letter != '') as has_cover_letter,
                   jl.title, jl.company, jl.platform, jl.url, jl.location,
                   jl.salary_min, jl.salary_max, jl.salary_currency, jl.remote_type
            FROM applications a
            JOIN job_listings jl ON a.job_listing_id = jl.id
            ORDER BY a.created_at DESC
            LIMIT ?
        """, (limit,)) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.get("/application/{app_id}")
async def get_application(app_id: str):
    """Full record including cover letter, ATS keywords, interview prep, outcomes."""
    async with await get_db() as db:
        async with db.execute("""
            SELECT a.*, jl.title, jl.company, jl.platform, jl.url,
                   jl.description, jl.salary_min, jl.salary_max,
                   jl.salary_currency, jl.remote_type, jl.job_summary
            FROM applications a
            JOIN job_listings jl ON a.job_listing_id = jl.id
            WHERE a.id = ?
        """, (app_id,)) as cur:
            row = await cur.fetchone()
    if not row:
        from fastapi import HTTPException
        raise HTTPException(404, "Application not found")
    data = dict(row)
    for field in ["req_gaps", "bullet_changes", "interview_qs", "kb_datapoints",
                  "profiles_used", "ats_keywords"]:
        try:
            data[field] = json.loads(data[field]) if data.get(field) else [] if field != "ats_keywords" else {}
        except Exception:
            data[field] = {} if field == "ats_keywords" else []
    return data


# ── Tier 2: Outcome funnel analytics ──────────────────────────────────────────
@router.get("/outcomes")
async def get_outcomes():
    """
    Tier 2: Response rate funnel — submitted → replied → interview → offer.
    Powers the funnel chart in the dashboard.
    """
    async with await get_db() as db:
        async with db.execute("""
            SELECT
                COUNT(*) as submitted,
                SUM(CASE WHEN outcome IS NOT NULL AND outcome != 'ghosted' THEN 1 ELSE 0 END) as any_response,
                SUM(CASE WHEN outcome = 'replied' THEN 1 ELSE 0 END) as replied,
                SUM(CASE WHEN outcome = 'interview' THEN 1 ELSE 0 END) as interview,
                SUM(CASE WHEN outcome = 'offer' THEN 1 ELSE 0 END) as offer,
                SUM(CASE WHEN outcome = 'rejected' THEN 1 ELSE 0 END) as rejected,
                SUM(CASE WHEN outcome = 'ghosted' THEN 1 ELSE 0 END) as ghosted,
                SUM(CASE WHEN outcome IS NULL THEN 1 ELSE 0 END) as pending_outcome
            FROM applications WHERE status = 'submitted'
        """) as cur:
            row = await cur.fetchone()
    return dict(row) if row else {}


# ── Tier 1: Salary analytics ───────────────────────────────────────────────────
@router.get("/salary")
async def get_salary_analytics():
    """
    Tier 1: Salary range distribution from JSearch data.
    Zero extra cost — data already in local SQLite from scraper.
    """
    async with await get_db() as db:
        async with db.execute("""
            SELECT jl.title, jl.company, jl.salary_min, jl.salary_max,
                   jl.salary_currency, a.match_score
            FROM applications a
            JOIN job_listings jl ON a.job_listing_id = jl.id
            WHERE jl.salary_min IS NOT NULL OR jl.salary_max IS NOT NULL
            ORDER BY jl.salary_max DESC NULLS LAST
            LIMIT 50
        """) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]
