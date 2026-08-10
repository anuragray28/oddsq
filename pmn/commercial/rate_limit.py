"""SQLite-backed rate limiting per API key.
"""

import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Any

TIER_LIMITS = {
    "free": {"requests_per_minute": 30, "requests_per_day": 1000},
    "pro": {"requests_per_minute": 300, "requests_per_day": 50000},
    "enterprise": {"requests_per_minute": 3000, "requests_per_day": 1000000},
    "internal": {"requests_per_minute": 999999, "requests_per_day": 999999999},
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _window_start(window: str) -> str:
    now = _now()
    if window == "minute":
        start = now.replace(second=0, microsecond=0)
    elif window == "day":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        start = now
    return start.isoformat().replace("+00:00", "Z")


def check_rate_limit(conn: sqlite3.Connection, key_id: str, tier: str) -> dict[str, Any]:
    """Check if a key is within its rate limit. Returns result dict."""
    limits = TIER_LIMITS.get(tier, TIER_LIMITS["free"])
    now = _now()

    # Minute window
    minute_start = _window_start("minute")
    minute_count = conn.execute(
        "SELECT COUNT(*) FROM api_usage WHERE key_id = ? AND requested_at >= ?",
        (key_id, minute_start),
    ).fetchone()[0]

    # Day window
    day_start = _window_start("day")
    day_count = conn.execute(
        "SELECT COUNT(*) FROM api_usage WHERE key_id = ? AND requested_at >= ?",
        (key_id, day_start),
    ).fetchone()[0]

    minute_ok = minute_count < limits["requests_per_minute"]
    day_ok = day_count < limits["requests_per_day"]

    if not minute_ok or not day_ok:
        reset_at = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
        return {
            "allowed": False,
            "error": "rate_limited",
            "message": "Rate limit exceeded",
            "reset_at": reset_at.isoformat().replace("+00:00", "Z"),
            "minute_count": minute_count,
            "day_count": day_count,
        }

    return {
        "allowed": True,
        "minute_count": minute_count,
        "day_count": day_count,
        "minute_limit": limits["requests_per_minute"],
        "day_limit": limits["requests_per_day"],
    }
