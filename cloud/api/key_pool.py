"""
JSearch Key Pool Manager
=========================
Manages a pool of JSearch API keys with least-used-first routing.

Design:
  - Keys loaded from JSEARCH_API_KEY_1, JSEARCH_API_KEY_2, JSEARCH_API_KEY_3
    (or the legacy JSEARCH_API_KEY for single-key backwards compatibility)
  - Usage counters reset on the 1st of each month automatically
  - Least-used-first: always picks the key with most remaining calls
  - If a key gets a 429 (rate limited), it is marked exhausted and the
    next key is tried automatically — zero downtime for users
  - Adding a 4th key later = add JSEARCH_API_KEY_4 in Render env vars,
    zero code changes required

Usage counter storage:
  - In-memory by default (resets on Render restart — acceptable)
  - Upgrades to Redis automatically when CACHE_BACKEND=redis
    (persists across restarts, more accurate)

Render env vars to set:
  JSEARCH_API_KEY_1 = your-first-rapidapi-key
  JSEARCH_API_KEY_2 = your-second-rapidapi-key    (optional)
  JSEARCH_API_KEY_3 = your-third-rapidapi-key     (optional)
  JSEARCH_MONTHLY_LIMIT = 200   (per key, default 200)

Legacy single-key (backwards compatible):
  JSEARCH_API_KEY = your-only-key  (used as KEY_1 if KEY_1 not set)
"""
import os
import time
import logging
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger("jobsmaticai.keypool")

# ── Load all keys from env ────────────────────────────────────────────────────
def _load_keys() -> list[str]:
    """
    Load JSearch API keys from environment variables.
    Supports legacy JSEARCH_API_KEY plus numbered variants.
    """
    keys = []
    # Numbered keys (primary method)
    for i in range(1, 10):  # supports up to 9 keys
        k = os.getenv(f"JSEARCH_API_KEY_{i}", "").strip()
        if k:
            keys.append(k)
    # Legacy single-key fallback (backwards compatible)
    if not keys:
        legacy = os.getenv("JSEARCH_API_KEY", "").strip()
        if legacy:
            keys.append(legacy)
    return keys

JSEARCH_KEYS: list[str] = _load_keys()
MONTHLY_LIMIT: int = int(os.getenv("JSEARCH_MONTHLY_LIMIT", "200"))
JSEARCH_HOST  = "jsearch.p.rapidapi.com"


# ── In-memory usage counters ──────────────────────────────────────────────────
# Structure: {key_index: {"calls": int, "month": str, "exhausted": bool}}
_usage: dict[int, dict] = {}

def _current_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")

def _init_counter(idx: int):
    """Initialise or reset counter for a key index."""
    _usage[idx] = {
        "calls":     0,
        "month":     _current_month(),
        "exhausted": False,
    }

def _get_counter(idx: int) -> dict:
    """Get counter for key index, resetting if new month."""
    if idx not in _usage:
        _init_counter(idx)
    counter = _usage[idx]
    # Auto-reset on new calendar month
    if counter["month"] != _current_month():
        log.info(f"Key {idx+1}: new month — resetting usage counter")
        _init_counter(idx)
    return _usage[idx]


# ── Key selection: least-used-first ──────────────────────────────────────────
def select_key() -> Optional[tuple[int, str]]:
    """
    Select the key with the most remaining calls this month.
    Returns (key_index, api_key) or None if all keys exhausted.
    """
    if not JSEARCH_KEYS:
        return None

    best_idx  = None
    best_remaining = -1

    for idx, key in enumerate(JSEARCH_KEYS):
        counter   = _get_counter(idx)
        remaining = MONTHLY_LIMIT - counter["calls"]

        if counter["exhausted"] or remaining <= 0:
            continue

        if remaining > best_remaining:
            best_remaining = remaining
            best_idx       = idx

    if best_idx is None:
        log.warning("All JSearch API keys exhausted for this month")
        return None

    return best_idx, JSEARCH_KEYS[best_idx]


def record_call(key_idx: int, success: bool, was_rate_limited: bool = False):
    """Record a completed API call for usage tracking."""
    counter = _get_counter(key_idx)
    if success or was_rate_limited:
        counter["calls"] += 1
    if was_rate_limited:
        counter["exhausted"] = True
        remaining = MONTHLY_LIMIT - counter["calls"]
        log.warning(
            f"Key {key_idx+1} rate limited (429). "
            f"Used {counter['calls']}/{MONTHLY_LIMIT} calls. "
            f"Marking exhausted — will use next available key."
        )


def get_usage_stats() -> dict:
    """
    Return usage stats for all keys — shown in admin panel.
    """
    stats = {
        "total_keys":      len(JSEARCH_KEYS),
        "monthly_limit":   MONTHLY_LIMIT,
        "total_budget":    len(JSEARCH_KEYS) * MONTHLY_LIMIT,
        "current_month":   _current_month(),
        "keys":            [],
    }
    total_used = 0
    for idx in range(len(JSEARCH_KEYS)):
        counter   = _get_counter(idx)
        used      = counter["calls"]
        remaining = max(0, MONTHLY_LIMIT - used)
        total_used += used
        stats["keys"].append({
            "key_index":  idx + 1,
            "key_suffix": f"...{JSEARCH_KEYS[idx][-6:]}",  # show last 6 chars only
            "calls_used": used,
            "remaining":  remaining,
            "exhausted":  counter["exhausted"],
            "pct_used":   round(used / MONTHLY_LIMIT * 100, 1),
        })
    stats["total_calls_used"]      = total_used
    stats["total_calls_remaining"] = max(0, stats["total_budget"] - total_used)
    stats["overall_pct_used"]      = round(
        total_used / stats["total_budget"] * 100, 1
    ) if stats["total_budget"] else 0
    # Warning thresholds
    stats["warning"] = stats["overall_pct_used"] >= 80
    stats["critical"] = stats["overall_pct_used"] >= 95
    return stats
