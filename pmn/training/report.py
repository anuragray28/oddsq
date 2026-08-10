"""Evaluation report generation and persistence.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _eval_dir() -> Path:
    env = os.environ.get("PMN_EVAL_OUT", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "evals"


def save_report(report: dict[str, Any]) -> Path:
    """Save eval report to latest.json and append to history.jsonl."""
    dest = _eval_dir()
    dest.mkdir(parents=True, exist_ok=True)

    latest = dest / "latest.json"
    latest.write_text(json.dumps(report, ensure_ascii=False, default=str, indent=2), encoding="utf-8")

    history = dest / "history.jsonl"
    with open(history, "a", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False, default=str) + "\n")

    return latest


def load_latest_report() -> dict[str, Any] | None:
    """Load the most recent eval report."""
    latest = _eval_dir() / "latest.json"
    if not latest.exists():
        return None
    try:
        return json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return None


def make_report(
    dataset_name: str,
    examples: int,
    metrics: dict[str, Any],
    failures: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a standardized eval report envelope."""
    return {
        "generated_at": _utc_now(),
        "dataset": dataset_name,
        "examples": examples,
        "metrics": metrics,
        "failures": failures or [],
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
