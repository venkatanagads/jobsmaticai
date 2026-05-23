"""
Job listing cache — backend-agnostic.
Switch CACHE_BACKEND in config:
  "memory"  → in-process TTL dict  ($0, resets on restart, default)
  "redis"   → Upstash/Redis persistent cache
No other code changes needed.
Prevents hitting JSearch API more than once per role+location per 24h.
"""
import json
import time
import logging
from app.config import settings

log = logging.getLogger("jobsmaticai.cache")

# ── In-memory store ─────────────────────────────────────────────────────────
_mem: dict[str, tuple[float, str]] = {}   # key → (expires_at, json_value)

TTL = settings.JSEARCH_CACHE_TTL_HOURS * 3600


def _cache_key(role: str, location: str) -> str:
    return f"jobs:{role.lower().strip()}:{location.lower().strip()}"


# ── Memory backend ─────────────────────────────────────────────────────────
async def _mem_get(key: str) -> list | None:
    if key in _mem:
        expires_at, val = _mem[key]
        if time.time() < expires_at:
            return json.loads(val)
        del _mem[key]
    return None

async def _mem_set(key: str, value: list):
    _mem[key] = (time.time() + TTL, json.dumps(value))


# ── Redis backend (upgrade) ───────────────────────────────────────────────
_redis = None

async def _get_redis():
    global _redis
    if _redis is None:
        import redis.asyncio as aioredis
        _redis = await aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis

async def _redis_get(key: str) -> list | None:
    try:
        r = await _get_redis()
        val = await r.get(key)
        return json.loads(val) if val else None
    except Exception as e:
        log.warning(f"Redis get failed: {e} — bypassing cache")
        return None

async def _redis_set(key: str, value: list):
    try:
        r = await _get_redis()
        await r.setex(key, TTL, json.dumps(value))
    except Exception as e:
        log.warning(f"Redis set failed: {e}")


# ── Public interface ──────────────────────────────────────────────────────
async def get_cached_jobs(role: str, location: str) -> list | None:
    """Return cached job list if still fresh, else None."""
    key = _cache_key(role, location)
    if settings.CACHE_BACKEND == "redis":
        return await _redis_get(key)
    return await _mem_get(key)


async def cache_jobs(role: str, location: str, jobs: list):
    """Store job list in cache for TTL hours."""
    key = _cache_key(role, location)
    if settings.CACHE_BACKEND == "redis":
        await _redis_set(key, jobs)
    else:
        await _mem_set(key, jobs)
    log.debug(f"Cached {len(jobs)} jobs for '{role}' in '{location}' ({settings.JSEARCH_CACHE_TTL_HOURS}h TTL)")


async def invalidate(role: str = "", location: str = ""):
    """Clear cache for a role+location or everything."""
    if settings.CACHE_BACKEND == "redis":
        try:
            r = await _get_redis()
            if role:
                await r.delete(_cache_key(role, location))
            else:
                keys = await r.keys("jobs:*")
                if keys:
                    await r.delete(*keys)
        except Exception as e:
            log.warning(f"Redis invalidate failed: {e}")
    else:
        if role:
            _mem.pop(_cache_key(role, location), None)
        else:
            _mem.clear()
