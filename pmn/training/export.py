"""Export training datasets from SQLite to JSONL files.
"""

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..storage.db import connect, default_db_path, utc_now


def _out_dir() -> Path:
    env = os.environ.get("PMN_TRAINING_OUT", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "training"


def _split_from_id(value: str) -> str:
    """Deterministic train/validation/test split by hashing value."""
    h = hashlib.sha256(value.encode("utf-8")).hexdigest()
    bucket = int(h[:8], 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "validation"
    return "test"


def _make_example_id(task: str, source_id: str) -> str:
    ts = utc_now()
    return f"ex_{task}_{source_id}_{ts}"


def export_signals(conn: sqlite3.Connection, limit: int = 10_000) -> Path:
    """Export curated signals as training examples."""
    out = _out_dir()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "signals.jsonl"

    rows = conn.execute(
        """
        SELECT s.*, m.question, m.category, m.url AS source_url
        FROM signals s
        LEFT JOIN markets m ON m.market_id = s.market_id
        ORDER BY s.detected_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            r = dict(row)
            example = {
                "example_id": _make_example_id("signal_worthiness", r["signal_id"]),
                "created_at": utc_now(),
                "task": "signal_worthiness",
                "split": _split_from_id(r["signal_id"]),
                "input": {
                    "question": r.get("question"),
                    "source": r.get("source"),
                    "category": r.get("category"),
                    "current_probability": r.get("current_probability"),
                    "previous_probability": r.get("previous_probability"),
                    "delta_points": r.get("delta_points"),
                    "window": r.get("window"),
                    "volume_24h": r.get("volume_24h"),
                    "liquidity": r.get("liquidity"),
                    "cluster_key": r.get("cluster_key"),
                },
                "target": {
                    "is_publishable": r.get("status") == "curated",
                    "seriousness": "serious" if r.get("editorial_score", 0) > 50 else "weird",
                    "priority": "lead_candidate" if r.get("editorial_score", 0) > 85 else "story_candidate",
                },
                "provenance": {
                    "market_id": r.get("market_id"),
                    "signal_id": r.get("signal_id"),
                    "source_url": r.get("source_url"),
                },
            }
            f.write(json.dumps(example, ensure_ascii=False, default=str) + "\n")

    return path


def export_headline_rewrites(conn: sqlite3.Connection, limit: int = 10_000) -> Path:
    """Export published stories as headline rewrite training examples."""
    out = _out_dir()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "headline_rewrites.jsonl"

    rows = conn.execute(
        """
        SELECT st.*, m.question, m.category
        FROM stories st
        LEFT JOIN markets m ON m.market_id = st.market_id
        WHERE st.status = 'published'
        ORDER BY st.published_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            r = dict(row)
            example = {
                "example_id": _make_example_id("headline_rewrite", r["story_id"]),
                "created_at": utc_now(),
                "task": "headline_rewrite",
                "split": _split_from_id(r["story_id"]),
                "input": {
                    "question": r.get("question"),
                    "category": r.get("category"),
                    "probability": r.get("probability"),
                    "delta_points": r.get("delta_points"),
                },
                "target": {
                    "headline": r.get("headline"),
                    "subtitle": r.get("subtitle"),
                },
                "provenance": {
                    "story_id": r.get("story_id"),
                    "signal_id": r.get("signal_id"),
                },
            }
            f.write(json.dumps(example, ensure_ascii=False, default=str) + "\n")

    return path


def export_curation_labels(conn: sqlite3.Connection, limit: int = 10_000) -> Path:
    """Export curation labels derived from signals."""
    out = _out_dir()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "curation_labels.jsonl"

    rows = conn.execute(
        """
        SELECT s.*, m.question, m.category
        FROM signals s
        LEFT JOIN markets m ON m.market_id = s.market_id
        ORDER BY s.detected_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            r = dict(row)
            score = r.get("editorial_score") or 0
            example = {
                "example_id": _make_example_id("curation", r["signal_id"]),
                "created_at": utc_now(),
                "task": "curation",
                "split": _split_from_id(r["signal_id"]),
                "input": {
                    "question": r.get("question"),
                    "category": r.get("category"),
                    "delta_points": r.get("delta_points"),
                    "volume_24h": r.get("volume_24h"),
                    "cluster_key": r.get("cluster_key"),
                },
                "target": {
                    "is_publishable": score > 40,
                    "seriousness": "serious" if score > 50 else "weird",
                    "priority": "lead_candidate" if score > 85 else "story_candidate" if score > 50 else "browse_only",
                },
                "provenance": {
                    "signal_id": r.get("signal_id"),
                    "market_id": r.get("market_id"),
                },
            }
            f.write(json.dumps(example, ensure_ascii=False, default=str) + "\n")

    return path


def export_all(conn: sqlite3.Connection | None = None) -> dict[str, Path]:
    """Export all training datasets."""
    close_conn = conn is None
    if conn is None:
        conn = connect(default_db_path())
    try:
        return {
            "signals": export_signals(conn),
            "headline_rewrites": export_headline_rewrites(conn),
            "curation_labels": export_curation_labels(conn),
        }
    finally:
        if close_conn:
            conn.close()
