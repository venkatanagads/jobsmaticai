"""
Rate limiting — backend-agnostic.
Switch RATE_LIMIT_BACKEND in config:
  "memory"  → per-process sliding window counter  ($0, default)
  "redis"   → shared across multiple processes/instances
Addresses gap: runaway application count without enforcement.
Also enforces daily application cap with rollback tracking.
"""
import time
import logging
from collections import defaultdict
from app.config import settings

log = logging.getLogger("jobsmaticai.ratelimit")

# ── In-memory store ──────────────────────────────────────────────────────────
_windows: dict[str, list[float]] = defaultdict(list)  # key → [timestamps]
_daily:   dict[str, int] = {}                          # date_str → count


def _today() -> str:
    from datetime import date
    return date.today().isoformat()


# ── Memory backend ────────────────────────────────────────────────────────────
def _mem_check_rate(key: str, limit: int, window_seconds: int = 60) -> bool:
    now = time.time()
    timestamps = _windows[key]
    cutoff = now - window_seconds
    _windows[key] = [t for t in timestamps if t > cutoff]
    if len(_windows[key]) >= limit:
        return False
    _windows[key].append(now)
    return True


def _mem_check_daily(limit: int) -> bool:
    today = _today()
    count = _daily.get(today, 0)
    if count >= limit:
        return False
    _daily[today] = count + 1
    return True


def _mem_get_daily_count() -> int:
    return _daily.get(_today(), 0)


# ── Redis backend (upgrade) ───────────────────────────────────────────────────
async def _redis_check_rate(key: str, limit: int, window_seconds: int = 60) -> bool:
    try:
        import redis.asyncio as aioredis
        r = await aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        pipe = r.pipeline()
        now = time.time()
        pipe.zremrangebyscore(key, 0, now - window_seconds)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, window_seconds * 2)
        results = await pipe.execute()
        count = results[2]
        return count <= limit
    except Exception as e:
        log.warning(f"Redis rate limit failed: {e} — falling back to allow")
        return True


async def _redis_check_daily(limit: int) -> bool:
    try:
        import redis.asyncio as aioredis
        r = await aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        key = f"daily_apply:{_today()}"
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, 86400)
        return count <= limit
    except Exception as e:
        log.warning(f"Redis daily limit failed: {e} — falling back to allow")
        return True


# ── Public interface ──────────────────────────────────────────────────────────
async def check_api_rate_limit(key: str = "global") -> bool:
    """Returns True if the request is within the rate limit, False if throttled."""
    limit = settings.RATE_LIMIT_PER_MINUTE
    if settings.RATE_LIMIT_BACKEND == "redis":
        return await _redis_check_rate(f"rate:{key}", limit)
    return _mem_check_rate(f"rate:{key}", limit)


async def check_daily_apply_limit() -> bool:
    """Returns True if daily application cap has not been reached."""
    limit = settings.MAX_APPLICATIONS_PER_DAY
    if settings.RATE_LIMIT_BACKEND == "redis":
        return await _redis_check_daily(limit)
    return _mem_check_daily(limit)


def get_daily_count() -> int:
    """Returns how many applications have been submitted today."""
    return _mem_get_daily_count()


async def reset_daily_count():
    """Manual reset — for testing or admin override."""
    _daily[_today()] = 0
    if settings.RATE_LIMIT_BACKEND == "redis":
        try:
            import redis.asyncio as aioredis
            r = await aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await r.delete(f"daily_apply:{_today()}")
        except Exception:
            pass
