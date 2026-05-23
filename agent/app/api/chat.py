"""
AI Career Coaching Chat — Tier 2 addition.
Persistent Ollama conversation stored in local SQLite.
No new services. No cost. Learns from your application history.
"""
import uuid
import json
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.db.database import get_db
from app.config import settings

router = APIRouter()
log = logging.getLogger("jobsmaticai.chat")

COACH_SYSTEM = """You are a personal career coach for JobsmaticAI.
You have access to the user's application history, profiles, and skill gaps.
Be concise, practical, and specific to their actual data.
Answer questions like:
- Which of my roles has the best response rate?
- What skills appear most in my gaps?
- Should I raise my match score threshold?
- How can I improve my Data Engineer profile?
Keep answers to 2-3 short paragraphs. Be honest and data-driven."""


class ChatMessage(BaseModel):
    message: str


@router.post("/")
async def send_chat_message(body: ChatMessage):
    """Send a message to the AI career coach. History stored in SQLite."""
    # Load recent history (last 10 messages for context)
    async with await get_db() as db:
        async with db.execute(
            "SELECT role, content FROM chat_messages ORDER BY created_at DESC LIMIT 10"
        ) as cur:
            rows = await cur.fetchall()
        history = list(reversed([{"role": r["role"], "content": r["content"]} for r in rows]))

        # Load user context (profiles + top gaps)
        async with db.execute("SELECT role_name FROM profiles WHERE is_active=1") as cur:
            profiles = [r["role_name"] for r in await cur.fetchall()]

        async with db.execute("""
            SELECT req_gaps FROM applications
            WHERE req_gaps IS NOT NULL ORDER BY created_at DESC LIMIT 30
        """) as cur:
            gap_rows = await cur.fetchall()

        async with db.execute("""
            SELECT COUNT(*) as total,
                   SUM(CASE WHEN outcome IN ('interview','offer') THEN 1 ELSE 0 END) as positive,
                   AVG(match_score) as avg_score,
                   AVG(ats_score) as avg_ats
            FROM applications
        """) as cur:
            stats = dict(await cur.fetchone())

    # Aggregate top gaps from recent applications
    gap_counts: dict[str, int] = {}
    for row in gap_rows:
        try:
            gaps = json.loads(row["req_gaps"])
            for g in gaps:
                sk = g.get("skill", "")
                if sk:
                    gap_counts[sk] = gap_counts.get(sk, 0) + 1
        except Exception:
            pass
    top_gaps = sorted(gap_counts.items(), key=lambda x: x[1], reverse=True)[:8]

    # Build context
    context = f"""USER CONTEXT:
Active profiles: {', '.join(profiles) or 'none yet'}
Total applications: {stats.get('total', 0)}
Positive outcomes (interview/offer): {stats.get('positive', 0)}
Average AI match score: {round(stats.get('avg_score') or 0, 1)}%
Average ATS score: {round(stats.get('avg_ats') or 0, 1)}%
Top skill gaps: {', '.join(f"{sk}({n})" for sk, n in top_gaps[:5]) or 'none yet'}"""

    # Build messages for AI
    messages_for_ai = []
    for msg in history[-6:]:  # last 6 turns
        messages_for_ai.append(f"{msg['role'].upper()}: {msg['content']}")
    messages_for_ai.append(f"USER: {body.message}")

    full_prompt = context + "\n\nCONVERSATION:\n" + "\n".join(messages_for_ai) + "\n\nASSISTANT:"

    # Call AI (plain text response, not JSON for chat)
    try:
        import httpx
        if settings.AI_PROVIDER == "ollama":
            payload = {
                "model": settings.OLLAMA_MODEL,
                "prompt": full_prompt,
                "system": COACH_SYSTEM,
                "stream": False,
                "options": {"temperature": 0.5, "num_predict": 512},
            }
            async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
                r = await client.post(f"{settings.OLLAMA_HOST}/api/generate", json=payload)
                r.raise_for_status()
                reply = r.json()["response"].strip()
        else:
            # Cloud AI fallback for chat
            from app.ai.pipeline import _call_ai
            raw = await _call_ai(full_prompt, COACH_SYSTEM)
            reply = raw.strip()
    except Exception as e:
        log.error(f"Chat AI error: {e}")
        raise HTTPException(500, f"AI unavailable: {e}")

    # Save both messages to SQLite
    async with await get_db() as db:
        await db.execute(
            "INSERT INTO chat_messages(id, role, content) VALUES(?,?,?)",
            (str(uuid.uuid4()), "user", body.message)
        )
        await db.execute(
            "INSERT INTO chat_messages(id, role, content) VALUES(?,?,?)",
            (str(uuid.uuid4()), "assistant", reply)
        )
        await db.commit()

    return {"reply": reply, "context_profiles": profiles}


@router.get("/history")
async def get_chat_history(limit: int = 20):
    """Get recent chat history from SQLite."""
    async with await get_db() as db:
        async with db.execute(
            "SELECT role, content, created_at FROM chat_messages ORDER BY created_at DESC LIMIT ?",
            (limit,)
        ) as cur:
            rows = await cur.fetchall()
    return list(reversed([dict(r) for r in rows]))


@router.delete("/history")
async def clear_chat_history():
    """Clear all chat history."""
    async with await get_db() as db:
        await db.execute("DELETE FROM chat_messages")
        await db.commit()
    return {"message": "Chat history cleared"}
