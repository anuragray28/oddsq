"""Generate dashboard payload from SQLite and artifacts.

Writes to out/dashboard/state.json
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..storage.db import connect, default_db_path
from ..publish.atomic import write_json_atomic


def _dashboard_dir() -> Path:
    env = os.environ.get("PMN_DASHBOARD_DIR", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "dashboard"


def build_dashboard_payload(conn) -> dict[str, Any]:
    """Build the full dashboard payload."""
    # Signals
    signals = [dict(r) for r in conn.execute(
        """
        SELECT s.*, m.question, m.category, m.url AS source_url, m.slug
        FROM signals s
        LEFT JOIN markets m ON m.market_id = s.market_id
        WHERE s.status = 'curated'
        ORDER BY s.editorial_score DESC
        LIMIT 100
        """
    ).fetchall()]

    # Sources
    sources = [dict(r) for r in conn.execute("SELECT * FROM source_health ORDER BY source").fetchall()]

    # Publishing
    stories = [dict(r) for r in conn.execute(
        "SELECT * FROM stories ORDER BY published_at DESC LIMIT 50"
    ).fetchall()]
    social_posts = [dict(r) for r in conn.execute(
        "SELECT * FROM social_posts ORDER BY created_at DESC LIMIT 50"
    ).fetchall()]

    # API keys (redacted)
    api_keys = [dict(r) for r in conn.execute(
        "SELECT key_id, name, tier, status, created_at FROM api_keys ORDER BY created_at DESC"
    ).fetchall()]

    # Usage summary (last 24h)
    from ..commercial.usage import usage_summary
    usage = usage_summary(conn, days=1)

    # Training/eval
    eval_report = None
    eval_path = Path(__file__).resolve().parent.parent.parent / "out" / "evals" / "latest.json"
    if eval_path.exists():
        try:
            eval_report = json.loads(eval_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    return {
        "generated_at": _utc_now(),
        "status": "healthy" if all(s.get("status") == "healthy" for s in sources) else "degraded",
        "signals": signals,
        "sources": sources,
        "publishing": {
            "stories": stories,
            "social_posts": social_posts,
        },
        "api": {
            "keys": api_keys,
            "usage_summary": usage,
        },
        "training": {
            "latest_eval": eval_report,
        },
    }


def publish_dashboard_state(conn=None) -> Path:
    """Write dashboard state.json."""
    close_conn = conn is None
    if conn is None:
        conn = connect(default_db_path())
    try:
        payload = build_dashboard_payload(conn)
        dest = _dashboard_dir()
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / "state.json"
        write_json_atomic(path, payload)
        return path
    finally:
        if close_conn:
            conn.close()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
