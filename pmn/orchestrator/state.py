"""Persist job results to out/jobs/latest_cycle.json + history.jsonl.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_out_dir


def _jobs_dir() -> Path:
    env = os.environ.get("PMN_JOBS_DIR", "")
    if env:
        return Path(env)
    return get_out_dir() / "jobs"


def save_cycle_result(results: dict[str, Any]) -> Path:
    """Save cycle result to latest_cycle.json and append to history.jsonl."""
    jobs_dir = _jobs_dir()
    jobs_dir.mkdir(parents=True, exist_ok=True)

    envelope = {
        "cycle_at": _utc_now(),
        "results": results,
    }

    latest = jobs_dir / "latest_cycle.json"
    latest.write_text(json.dumps(envelope, ensure_ascii=False, default=str, indent=2), encoding="utf-8")

    history = jobs_dir / "history.jsonl"
    with open(history, "a", encoding="utf-8") as f:
        f.write(json.dumps(envelope, ensure_ascii=False, default=str) + "\n")

    return latest


def load_latest_cycle() -> dict[str, Any] | None:
    """Load the most recent cycle result."""
    latest = _jobs_dir() / "latest_cycle.json"
    if not latest.exists():
        return None
    try:
        return json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
