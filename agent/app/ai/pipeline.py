"""
AI pipeline — provider-agnostic.
Switch AI_PROVIDER in config:
  "ollama"     → local Llama/Mistral on user's laptop  ($0, default)
  "anthropic"  → routes to api.jobsmaticai.com/ai/process  (cloud proxy)
  "openai"     → routes to api.jobsmaticai.com/ai/process  (cloud proxy)

IMPORTANT: When using cloud AI, the agent sends ONLY the task name + content
(resume text + job description). The system prompts (proprietary algorithms)
live on the cloud API server and are never downloaded to user machines.
No API keys are stored in this file or on the user's laptop.
"""
import re
import json
import logging
import httpx
from app.config import settings

log = logging.getLogger("jobsmaticai.ai")


# ── Provider dispatch ──────────────────────────────────────────────────────────
async def _call_ai(prompt: str, task: str) -> str:
    """
    Route to the correct AI provider.
    - ollama: calls localhost:11434 directly (free, local, private)
    - anthropic/openai: calls api.jobsmaticai.com/ai/process (cloud proxy)
      The proxy holds the API key and system prompt. The agent sends
      only the task name and user content — no secrets, no prompts.
    """
    if settings.AI_PROVIDER == "ollama":
        return await _ollama_call(prompt, task)
    else:
        return await _cloud_proxy_call(prompt, task)


async def _ollama_call(prompt: str, task: str) -> str:
    """
    Local Ollama — free, private, zero API keys needed.
    System prompts are embedded here for the local path only.
    For local AI, users could theoretically read these prompts —
    but since Ollama is free and runs locally, there are no secrets here,
    only quality prompts that make the local AI perform better.
    """
    system = _LOCAL_SYSTEM_PROMPTS.get(task, "You are a helpful assistant. Return JSON only.")
    payload = {
        "model":   settings.OLLAMA_MODEL,
        "prompt":  prompt,
        "system":  system,
        "stream":  False,
        "format":  "json",
        "options": {"temperature": 0.3, "num_predict": 2048},
    }
    try:
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            r = await client.post(f"{settings.OLLAMA_HOST}/api/generate", json=payload)
            r.raise_for_status()
            return r.json()["response"]
    except Exception as e:
        log.warning(f"Ollama {settings.OLLAMA_MODEL} failed: {e} — trying {settings.OLLAMA_FALLBACK}")
        payload["model"] = settings.OLLAMA_FALLBACK
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            r = await client.post(f"{settings.OLLAMA_HOST}/api/generate", json=payload)
            r.raise_for_status()
            return r.json()["response"]


async def _cloud_proxy_call(prompt: str, task: str) -> str:
    """
    Cloud AI via api.jobsmaticai.com/ai/process.
    The agent sends: task name + content only.
    The cloud server holds: API keys + proprietary system prompts.
    Nothing sensitive ever touches the user's machine in this path.
    """
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{settings.API_URL}/ai/process",
                json={
                    "task":     task,
                    "prompt":   prompt,
                    "provider": settings.AI_PROVIDER,
                },
            )
            r.raise_for_status()
            return r.json()["response"]
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"Cloud AI proxy error {e.response.status_code}: {e.response.text}")
    except Exception as e:
        raise RuntimeError(f"Cloud AI proxy unreachable: {e}")


# ── Local Ollama system prompts ────────────────────────────────────────────────
# These are used ONLY in local/ollama mode.
# When AI_PROVIDER=anthropic|openai, the cloud proxy uses its own (hidden) prompts.
# Note: In local mode, technically readable by users — but there are no API keys
# here and the prompts themselves are not business-critical secrets.
_LOCAL_SYSTEM_PROMPTS = {
    "tailor": """You are an expert resume writer. Analyze the resume against the job description.
Return ONLY a JSON object:
{
  "match_score": <integer 0-100>,
  "tailored_bullets": ["bullet 1", "bullet 2"],
  "gaps": [{"skill": "...", "type": "required|preferred"}],
  "changes_log": [{"original": "...", "tailored": "...", "reason": "..."}]
}
JSON only. No markdown.""",

    "blend": """You are an expert resume writer. Blend the most relevant parts from multiple profiles.
Return ONLY JSON:
{
  "profiles_used": [{"role_name": "...", "relevance_score": <0-100>, "sections_used": ["..."]}],
  "blend_type": "single|blended",
  "overall_match_score": <integer 0-100>,
  "tailored_bullets": ["bullet 1", "bullet 2"],
  "gaps": [{"skill": "...", "type": "required|preferred"}],
  "changes_log": [{"original": "...", "tailored": "...", "source_profile": "..."}]
}
JSON only.""",

    "prep": """You are a senior technical recruiter. Generate company-specific interview prep.
Return ONLY JSON:
{
  "interview_questions": [{"question": "...", "type": "behavioral|technical|system_design", "why_asked": "..."}],
  "kb_datapoints": [{"fact": "...", "relevance": "..."}],
  "company_interview_style": "..."
}
JSON only.""",

    "cover_letter": """You are an expert job application writer.
Write a concise, personalised cover letter for this role. 3 short paragraphs.
Return ONLY JSON:
{
  "cover_letter": "full cover letter text",
  "tone": "formal|conversational",
  "word_count": <integer>
}
JSON only.""",

    "summary": """You are a job description analyst. Summarise in 3 bullets.
Return ONLY JSON:
{
  "summary_bullets": ["top requirement", "culture/team signal", "key benefit"],
  "seniority": "junior|mid|senior|lead|staff|principal",
  "remote_type": "remote|hybrid|onsite|unknown"
}
JSON only.""",

    "chat": """You are a career coach. Be concise, data-driven, and specific to this user's history.
Answer in 2-3 short paragraphs. No JSON needed for chat.""",
}


# ── JSON parser ────────────────────────────────────────────────────────────────
def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end   = raw.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(raw[start:end])
        raise


# ── AI availability check ──────────────────────────────────────────────────────
async def check_ai_available() -> dict:
    if settings.AI_PROVIDER == "ollama":
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(f"{settings.OLLAMA_HOST}/api/tags")
                models = [m["name"] for m in r.json().get("models", [])]
                return {"available": True, "provider": "ollama", "models": models}
        except Exception:
            return {"available": False, "provider": "ollama", "models": []}
    else:
        # Cloud AI — check that the proxy is up (doesn't require keys on agent side)
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(f"{settings.API_URL}/health")
                data = r.json()
                return {
                    "available": data.get("ai_available", False),
                    "provider":  settings.AI_PROVIDER,
                    "models":    [settings.CLOUD_AI_MODEL],
                }
        except Exception:
            return {"available": False, "provider": settings.AI_PROVIDER, "models": []}


# ── ATS score — pure Python (no AI, no keys, runs locally always) ──────────────
def compute_ats_score(job_description: str, tailored_resume: str) -> dict:
    """
    Keyword-overlap ATS compatibility score.
    Pure Python — no AI call, no external service, $0.
    Always runs locally regardless of AI_PROVIDER setting.
    """
    def _extract(text: str) -> set[str]:
        words = re.findall(r'\b[a-z][a-z0-9+#\-\.]{2,}\b', text.lower())
        stops = {
            'the','and','for','are','was','were','with','this','that','have','from',
            'they','will','your','more','been','also','into','their','than','about',
            'which','when','what','where','how','who','our','you','all','can','has',
            'not','but','its','may','any','each','use','used','using','work','team',
            'role','job','position','company','experience','years','ability','strong',
        }
        return {w for w in words if w not in stops}

    jd_kw      = _extract(job_description)
    cv_kw      = _extract(tailored_resume)
    matched    = jd_kw & cv_kw
    missing    = jd_kw - cv_kw
    score      = min(round((len(matched) / len(jd_kw) * 100) if jd_kw else 0), 99)
    return {
        "ats_score":        score,
        "matched_keywords": sorted(matched)[:20],
        "missing_keywords": sorted(missing)[:15],
        "total_jd_keywords": len(jd_kw),
        "total_matched":     len(matched),
    }


# ── Main pipeline functions ────────────────────────────────────────────────────
async def tailor_resume(profile_text: str, job: dict) -> dict:
    prompt = (
        f"JOB TITLE: {job['title']}\nCOMPANY: {job['company']}\n"
        f"JOB DESCRIPTION:\n{job['description'][:2000]}\n"
        f"CANDIDATE RESUME:\n{profile_text[:2000]}\nReturn JSON only."
    )
    return _parse_json(await _call_ai(prompt, "tailor"))


async def blend_profiles(profiles: list[dict], job: dict) -> dict:
    profiles_text = "\n\n---\n\n".join(
        f"PROFILE ROLE: {p['role_name']}\n{p['parsed_text'][:1500]}" for p in profiles
    )
    prompt = (
        f"JOB: {job['title']} at {job['company']}\n"
        f"JOB DESCRIPTION:\n{job['description'][:2000]}\n"
        f"CANDIDATE PROFILES:\n{profiles_text}\nReturn JSON only."
    )
    return _parse_json(await _call_ai(prompt, "blend"))


async def generate_interview_prep(job: dict, tailored_resume: str) -> dict:
    prompt = (
        f"COMPANY: {job['company']}\nROLE: {job['title']}\n"
        f"JOB DESCRIPTION:\n{job['description'][:1500]}\n"
        f"CANDIDATE RESUME:\n{tailored_resume[:1000]}\nReturn JSON only."
    )
    return _parse_json(await _call_ai(prompt, "prep"))


async def generate_cover_letter(profile_text: str, job: dict, tailored_resume: str) -> str:
    prompt = (
        f"JOB TITLE: {job['title']}\nCOMPANY: {job['company']}\n"
        f"JOB DESCRIPTION:\n{job['description'][:1500]}\n"
        f"CANDIDATE BACKGROUND:\n{profile_text[:800]}\n"
        f"TAILORED RESUME BULLETS:\n{tailored_resume[:600]}\nReturn JSON only."
    )
    try:
        result = _parse_json(await _call_ai(prompt, "cover_letter"))
        return result.get("cover_letter", "")
    except Exception as e:
        log.warning(f"Cover letter generation failed: {e}")
        return ""


async def generate_job_summary(job: dict) -> dict:
    prompt = (
        f"JOB TITLE: {job['title']}\nCOMPANY: {job['company']}\n"
        f"JOB DESCRIPTION:\n{job['description'][:2000]}\nReturn JSON only."
    )
    try:
        return _parse_json(await _call_ai(prompt, "summary"))
    except Exception as e:
        log.warning(f"Job summary failed: {e}")
        return {"summary_bullets": [], "seniority": "unknown", "remote_type": "unknown"}


async def process_job(job: dict, profiles: list[dict], min_score: float) -> dict | None:
    """Full pipeline for one job. Returns None if below match threshold."""
    import asyncio

    if len(profiles) == 1:
        result       = await tailor_resume(profiles[0]["parsed_text"], job)
        result["profiles_used"] = [profiles[0]["id"]]
        result["blend_type"]    = "single"
        profile_text = profiles[0]["parsed_text"]
    else:
        result       = await blend_profiles(profiles, job)
        result["match_score"] = result.pop("overall_match_score", 0)
        profile_text = " ".join(p["parsed_text"][:500] for p in profiles)

    if result.get("match_score", 0) < min_score:
        return None

    tailored_text = "\n".join(result.get("tailored_bullets", []))

    # Interview prep + cover letter run concurrently
    prep, cover_letter = await asyncio.gather(
        generate_interview_prep(job, tailored_text),
        generate_cover_letter(profile_text, job, tailored_text),
    )

    # ATS score always runs locally (pure Python)
    ats = compute_ats_score(job.get("description", ""), tailored_text)

    return {
        **result,
        "tailored_resume": tailored_text,
        "cover_letter":    cover_letter,
        "ats_score":       ats["ats_score"],
        "ats_keywords":    json.dumps(ats),
        "interview_qs":    prep.get("interview_questions", []),
        "kb_datapoints":   prep.get("kb_datapoints", []),
    }
