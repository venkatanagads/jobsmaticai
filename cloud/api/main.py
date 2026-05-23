"""
JobsmaticAI Cloud API — api.jobsmaticai.com
===========================================
This server runs on Render. Users never download this code.
ALL secrets live here ONLY:
  - ANTHROPIC_API_KEY / OPENAI_API_KEY  (paid AI providers)
  - RESEND_API_KEY                      (email sending)
  - SMTP credentials                    (email sending)
  - AWS_ACCESS_KEY / AWS_SECRET_KEY     (S3 file storage)
  - SUPABASE_SVC_KEY                    (admin DB access)
  - JSEARCH_API_KEY                     (job search API)
  - AI system prompts                   (proprietary algorithms)

The agent on user laptops calls this server for:
  1. /jobs/search          — job listings (JSearch proxied here)
  2. /ai/process           — AI tailoring (when AI_PROVIDER=cloud)
  3. /email/send           — email notifications
  4. /onboarding/*         — install progress tracking
  5. /admin/*              — owner admin panel

DESIGN RULE: If a secret is needed, it lives here.
The agent config.py defines *which* provider to use.
The actual keys and calls live here.
"""
import os
import json
import logging
import httpx
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional
from supabase import create_client, Client
from key_pool import select_key, record_call, get_usage_stats, JSEARCH_HOST

log = logging.getLogger("jobsmaticai.api")

# ── All secrets loaded from Render environment variables ──────────────────────
SUPABASE_URL       = os.getenv("SUPABASE_URL", "")
SUPABASE_ANON_KEY  = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SVC_KEY   = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
# JSearch keys now managed by key_pool.py (supports 1-9 keys via JSEARCH_API_KEY_1..N)
# Legacy single JSEARCH_API_KEY still works as a fallback
ADMIN_SECRET       = os.getenv("ADMIN_SECRET", "")
ANTHROPIC_KEY      = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_KEY         = os.getenv("OPENAI_API_KEY", "")
RESEND_KEY         = os.getenv("RESEND_API_KEY", "")
SMTP_HOST          = os.getenv("SMTP_HOST", "")
SMTP_PORT          = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER          = os.getenv("SMTP_USER", "")
SMTP_PASS          = os.getenv("SMTP_PASS", "")
AWS_ACCESS_KEY     = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_KEY     = os.getenv("AWS_SECRET_ACCESS_KEY", "")
CLOUD_AI_MODEL     = os.getenv("CLOUD_AI_MODEL", "claude-sonnet-4-20250514")
FROM_EMAIL         = os.getenv("FROM_EMAIL", "noreply@jobsmaticai.com")

# ── Proprietary AI system prompts — never sent to user machines ───────────────
# These live here so users cannot inspect or copy them from their installed agent.
_TAILOR_SYSTEM = """You are an expert resume writer and ATS optimization specialist.
Analyze the candidate's resume against the job description carefully.
Rewrite bullets to match keywords, responsibilities, and tone of the job description.
NEVER fabricate experience, titles, or skills the candidate does not have.
Return ONLY a JSON object:
{
  "match_score": <integer 0-100 reflecting genuine fit>,
  "tailored_bullets": ["rewritten bullet 1", "rewritten bullet 2"],
  "gaps": [{"skill": "skill name", "type": "required|preferred"}],
  "changes_log": [{"original": "original text", "tailored": "new text", "reason": "why changed"}]
}
No markdown. No explanation. JSON only."""

_BLEND_SYSTEM = """You are an expert resume writer. The candidate has profiles across multiple roles.
Blend the most relevant experience from each profile to create one targeted resume for this job.
Draw experience strategically — use what is genuinely most relevant, not everything.
NEVER fabricate experience.
Return ONLY JSON:
{
  "profiles_used": [{"role_name": "...", "relevance_score": <0-100>, "sections_used": ["..."]}],
  "blend_type": "single|blended",
  "overall_match_score": <integer 0-100>,
  "tailored_bullets": ["bullet 1", "bullet 2"],
  "gaps": [{"skill": "...", "type": "required|preferred"}],
  "changes_log": [{"original": "...", "tailored": "...", "source_profile": "..."}]
}
JSON only."""

_PREP_SYSTEM = """You are a senior technical recruiter with direct experience at Meta, Google,
NVIDIA, Microsoft, Amazon, and Apple. Your interview prep is company-specific and role-specific —
not generic. Reference the company's actual interview style, engineering culture, and known focus areas.
Return ONLY JSON:
{
  "interview_questions": [
    {"question": "...", "type": "behavioral|technical|system_design|cultural", "why_asked": "..."}
  ],
  "kb_datapoints": [{"fact": "...", "relevance": "..."}],
  "company_interview_style": "brief description of this company's known interview approach"
}
JSON only."""

_COVER_LETTER_SYSTEM = """You are an expert job application writer.
Write a concise, personalised cover letter. Reference the specific company and role.
Do not use generic phrases like 'I am writing to express my interest'.
Match the tone of the company (startup = conversational, enterprise = professional).
NEVER fabricate experience. Draw only from the resume provided.
Return ONLY JSON:
{
  "cover_letter": "full cover letter text, 3 short paragraphs",
  "tone": "formal|conversational",
  "word_count": <integer>
}
JSON only."""

_SUMMARY_SYSTEM = """You are a job description analyst helping candidates quickly evaluate roles.
Summarise the key points a candidate needs in 10 seconds.
Return ONLY JSON:
{
  "summary_bullets": [
    "top requirement — most important thing they need",
    "culture/team signal — what the team/environment is like",
    "key benefit — most attractive thing about the role"
  ],
  "seniority": "junior|mid|senior|lead|staff|principal",
  "remote_type": "remote|hybrid|onsite|unknown"
}
JSON only."""

# ── FastAPI setup ─────────────────────────────────────────────────────────────
app = FastAPI(title="JobsmaticAI Cloud API", docs_url=None, redoc_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://app.jobsmaticai.com",
        "https://jobsmaticai.com",
        "http://localhost:3000",
        "http://localhost:7432",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_supabase_admin() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_SVC_KEY)

def verify_admin(x_admin_secret: str = Header(...)):
    if not ADMIN_SECRET or x_admin_secret != ADMIN_SECRET:
        raise HTTPException(403, "Forbidden")
    return True


# ══════════════════════════════════════════════════════════════════════════════
# SECTION 1 — HEALTH
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "jobsmaticai-api",
        "ai_available": bool(ANTHROPIC_KEY or OPENAI_KEY),
        "email_available": bool(RESEND_KEY or SMTP_HOST),
    }


# ══════════════════════════════════════════════════════════════════════════════
# SECTION 2 — JOB SEARCH PROXY WITH KEY POOL ROTATION
# Supports 1-9 JSearch API keys: JSEARCH_API_KEY_1 … JSEARCH_API_KEY_9
# Least-used-first selection. Auto-failover if a key gets rate-limited (429).
# Usage tracked per key. Admin can see all key stats at /admin/jsearch-usage.
# Adding a 4th key = add JSEARCH_API_KEY_4 in Render — zero code changes.
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/jobs/search")
async def search_jobs(
    role:  str = Query(...),
    tags:  str = Query(""),
    pages: int = Query(1, ge=1, le=3),
):
    """
    Proxy JSearch with automatic key pool rotation.
    Picks the key with the most remaining monthly calls.
    If that key gets a 429, marks it exhausted and retries with the next key.
    Falls back to mock data only if ALL keys are exhausted.
    """
    selected = select_key()
    if not selected:
        # All keys exhausted — return mock data to keep agent running
        log.warning("All JSearch keys exhausted — returning mock data")
        return {"jobs": _mock_jobs(role), "source": "mock_exhausted",
                "warning": "All API keys exhausted for this month"}

    key_idx, api_key = selected
    params = {
        "query":       f"{role} {tags}".strip(),
        "page":        "1",
        "num_pages":   str(pages),
        "date_posted": "week",
    }
    headers = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": JSEARCH_HOST}

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"https://{JSEARCH_HOST}/search",
                                 headers=headers, params=params)

            # Rate limited on this key — mark exhausted and try next
            if r.status_code == 429:
                record_call(key_idx, success=False, was_rate_limited=True)
                log.warning(f"Key {key_idx+1} returned 429 — trying next key")

                # Retry with next available key
                fallback = select_key()
                if not fallback:
                    return {"jobs": _mock_jobs(role), "source": "mock_exhausted",
                            "warning": "All API keys exhausted for this month"}

                fb_idx, fb_key = fallback
                fb_headers = {"X-RapidAPI-Key": fb_key, "X-RapidAPI-Host": JSEARCH_HOST}
                r = await client.get(f"https://{JSEARCH_HOST}/search",
                                     headers=fb_headers, params=params)
                r.raise_for_status()
                record_call(fb_idx, success=True)
                return {"jobs": r.json().get("data", []), "source": "jsearch",
                        "key_index": fb_idx + 1}

            r.raise_for_status()
            record_call(key_idx, success=True)
            return {"jobs": r.json().get("data", []), "source": "jsearch",
                    "key_index": key_idx + 1}

    except httpx.HTTPError as e:
        record_call(key_idx, success=False)
        raise HTTPException(502, f"Job API unavailable: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# SECTION 3 — CLOUD AI PROXY
# Called by the agent ONLY when AI_PROVIDER=anthropic or openai.
# When AI_PROVIDER=ollama (default), the agent handles AI locally —
# this endpoint is never called and keys are never needed.
# Proprietary system prompts live here — users cannot see them.
# ══════════════════════════════════════════════════════════════════════════════

class AIRequest(BaseModel):
    task:         str   # "tailor" | "blend" | "prep" | "cover_letter" | "summary" | "chat"
    prompt:       str
    provider:     str   = "anthropic"
    max_tokens:   int   = 2000

@app.post("/ai/process")
async def ai_process(body: AIRequest):
    """
    Cloud AI endpoint. Routes to Anthropic or OpenAI.
    System prompt selected by task name — the full prompt text
    never leaves this server.
    The agent sends only: task name + user content (resume+JD text).
    """
    system_map = {
        "tailor":       _TAILOR_SYSTEM,
        "blend":        _BLEND_SYSTEM,
        "prep":         _PREP_SYSTEM,
        "cover_letter": _COVER_LETTER_SYSTEM,
        "summary":      _SUMMARY_SYSTEM,
        "chat":         "You are a helpful career coach. Be concise and data-driven.",
    }
    system = system_map.get(body.task)
    if not system:
        raise HTTPException(400, f"Unknown task: {body.task}. Valid: {list(system_map)}")

    if body.provider == "anthropic" and ANTHROPIC_KEY:
        return await _call_anthropic(body.prompt, system, body.max_tokens)
    elif body.provider == "openai" and OPENAI_KEY:
        return await _call_openai(body.prompt, system, body.max_tokens)
    else:
        raise HTTPException(503, "No cloud AI provider configured on this server")


async def _call_anthropic(prompt: str, system: str, max_tokens: int) -> dict:
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_KEY)
        response = await client.messages.create(
            model=CLOUD_AI_MODEL, max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return {"response": response.content[0].text, "provider": "anthropic"}
    except Exception as e:
        raise HTTPException(503, f"Anthropic error: {e}")


async def _call_openai(prompt: str, system: str, max_tokens: int) -> dict:
    try:
        import openai
        client = openai.AsyncOpenAI(api_key=OPENAI_KEY)
        response = await client.chat.completions.create(
            model=CLOUD_AI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
            temperature=0.3, max_tokens=max_tokens,
        )
        return {"response": response.choices[0].message.content, "provider": "openai"}
    except Exception as e:
        raise HTTPException(503, f"OpenAI error: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# SECTION 4 — EMAIL PROXY
# Resend key and SMTP credentials live here only — never in agent code.
# The agent calls this when EMAIL_PROVIDER=resend|smtp.
# When EMAIL_PROVIDER=log (default), agent never calls this.
# ══════════════════════════════════════════════════════════════════════════════

class EmailRequest(BaseModel):
    to:       str
    subject:  str
    body:     str
    provider: str = "resend"   # resend | smtp

@app.post("/email/send")
async def send_email(body: EmailRequest):
    """
    Proxy email sending. Keys live here only.
    Agent sends: recipient, subject, body text.
    This server handles provider credentials.
    """
    if body.provider == "resend" and RESEND_KEY:
        await _send_resend(body.to, body.subject, body.body)
    elif body.provider == "smtp" and SMTP_HOST:
        await _send_smtp(body.to, body.subject, body.body)
    else:
        log.warning(f"Email not sent — no provider configured for '{body.provider}'")
        return {"sent": False, "reason": "no provider configured"}
    return {"sent": True, "provider": body.provider}


async def _send_resend(to: str, subject: str, body: str):
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {RESEND_KEY}"},
            json={"from": FROM_EMAIL, "to": to, "subject": subject, "text": body},
        )
        r.raise_for_status()


async def _send_smtp(to: str, subject: str, body: str):
    import aiosmtplib, email.message
    msg = email.message.EmailMessage()
    msg["From"]    = FROM_EMAIL
    msg["To"]      = to
    msg["Subject"] = subject
    msg.set_content(body)
    await aiosmtplib.send(
        msg, hostname=SMTP_HOST, port=SMTP_PORT,
        username=SMTP_USER, password=SMTP_PASS, start_tls=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# SECTION 5 — ONBOARDING TRACKING
# ══════════════════════════════════════════════════════════════════════════════

class OnboardingUpdate(BaseModel):
    user_id:         str
    step:            str
    os_platform:     Optional[str]  = None
    ollama_model:    Optional[str]  = None
    agent_version:   Optional[str]  = None
    install_error:   Optional[str]  = None
    agent_installed: Optional[bool] = None

class OnboardingEvent(BaseModel):
    user_id: str
    event:   str
    detail:  dict = {}

@app.post("/onboarding/progress")
async def update_onboarding(body: OnboardingUpdate):
    supabase = get_supabase_admin()
    data = {
        "onboarding_step": body.step,
        "last_active_at":  datetime.now(timezone.utc).isoformat(),
    }
    if body.os_platform    is not None: data["os_platform"]    = body.os_platform
    if body.ollama_model   is not None: data["ollama_model"]   = body.ollama_model
    if body.agent_version  is not None: data["agent_version"]  = body.agent_version
    if body.install_error  is not None: data["install_error"]  = body.install_error
    if body.agent_installed is not None: data["agent_installed"] = body.agent_installed
    supabase.table("user_registry").update(data).eq("user_id", body.user_id).execute()
    return {"ok": True}

@app.post("/onboarding/event")
async def log_event(body: OnboardingEvent):
    supabase = get_supabase_admin()
    supabase.table("onboarding_events").insert({
        "user_id": body.user_id,
        "event":   body.event,
        "detail":  body.detail,
    }).execute()
    return {"ok": True}


# ══════════════════════════════════════════════════════════════════════════════
# SECTION 6 — ADMIN PANEL
# ══════════════════════════════════════════════════════════════════════════════
@app.get("/admin/users")
async def admin_list_users(admin=Depends(verify_admin)):
    supabase = get_supabase_admin()
    return supabase.table("user_registry").select("*").order("signup_at", desc=True).execute().data

@app.get("/admin/users/{user_id}/events")
async def admin_user_events(user_id: str, admin=Depends(verify_admin)):
    supabase = get_supabase_admin()
    return supabase.table("onboarding_events").select("*").eq("user_id", user_id).order("created_at").execute().data

@app.get("/admin/stats")
async def admin_stats(admin=Depends(verify_admin)):
    supabase = get_supabase_admin()
    users = supabase.table("user_registry").select(
        "onboarding_step, agent_installed, os_platform"
    ).execute().data
    total     = len(users)
    installed = sum(1 for u in users if u.get("agent_installed"))
    active    = sum(1 for u in users if u.get("onboarding_step") == "active")
    by_os, by_step = {}, {}
    for u in users:
        p = u.get("os_platform") or "unknown"
        s = u.get("onboarding_step") or "registered"
        by_os[p]   = by_os.get(p, 0) + 1
        by_step[s] = by_step.get(s, 0) + 1
    return {
        "total_signups": total, "agent_installed": installed, "active_users": active,
        "install_rate":  f"{round(installed/total*100,1)}%" if total else "0%",
        "by_platform": by_os, "by_onboarding_step": by_step,
    }

@app.patch("/admin/users/{user_id}/note")
async def admin_note(user_id: str, note: str, admin=Depends(verify_admin)):
    supabase = get_supabase_admin()
    supabase.table("user_registry").update({"notes": note}).eq("user_id", user_id).execute()
    return {"ok": True}


# ── Admin: JSearch key pool usage ─────────────────────────────────────────────
@app.get("/admin/jsearch-usage")
async def admin_jsearch_usage(admin=Depends(verify_admin)):
    """
    Real-time JSearch API key pool usage stats.
    Shows calls used/remaining per key this month.
    Displays warning when overall usage exceeds 80%.
    """
    stats = get_usage_stats()
    return stats

@app.post("/admin/jsearch-reset")
async def admin_jsearch_reset(key_index: int = 0, admin=Depends(verify_admin)):
    """
    Manually reset usage counter for a specific key (key_index=1,2,3)
    or all keys (key_index=0). Use after purchasing a new monthly plan.
    """
    from key_pool import _init_counter, JSEARCH_KEYS, _usage
    if key_index == 0:
        for i in range(len(JSEARCH_KEYS)):
            _init_counter(i)
        return {"ok": True, "reset": "all keys"}
    elif 1 <= key_index <= len(JSEARCH_KEYS):
        _init_counter(key_index - 1)
        return {"ok": True, "reset": f"key {key_index}"}
    else:
        raise HTTPException(400, f"key_index must be 0 (all) or 1-{len(JSEARCH_KEYS)}")


# ── Helpers ────────────────────────────────────────────────────────────────────
def _mock_jobs(role: str) -> list[dict]:
    return [{"job_id": "mock-001", "job_title": f"Senior {role}",
             "employer_name": "Acme Corp", "job_city": "Remote",
             "job_publisher": "mock", "job_apply_link": "https://example.com/001",
             "job_description": f"We need an experienced {role}..."}]
