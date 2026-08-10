"""Queue social drafts to JSONL and persist to social_posts table."""

import os
import sqlite3
from pathlib import Path
from typing import Any

from ..storage.db import make_id, utc_now
from .atomic import write_atomic


def _queue_path() -> Path:
    env = os.environ.get("PMN_SOCIAL_QUEUE", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "social_queue.jsonl"


def queue_social_draft(draft: dict[str, Any], queue_path: str | Path | None = None) -> Path:
    """Append a social draft to the JSONL queue."""
    path = Path(queue_path) if queue_path else _queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    import json
    line = json.dumps(draft, ensure_ascii=False, default=str) + "\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line)
    return path


def persist_social_draft(conn: sqlite3.Connection, draft: dict[str, Any]) -> None:
    """Insert a social draft into the social_posts table."""
    conn.execute(
        """
        INSERT INTO social_posts (
            post_id, signal_id, story_id, cluster_key, x_text, image_prompt,
            image_path, approval_status, created_at, posted_at, x_url, post_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(post_id) DO UPDATE SET
            cluster_key = excluded.cluster_key,
            x_text = excluded.x_text,
            approval_status = excluded.approval_status,
            post_json = excluded.post_json
        """,
        (
            draft["post_id"],
            draft.get("signal_id"),
            draft.get("story_id"),
            draft.get("cluster_key"),
            draft.get("x_text"),
            draft.get("image_prompt"),
            draft.get("image_path"),
            draft.get("approval_status", "pending"),
            draft.get("created_at") or utc_now(),
            draft.get("posted_at"),
            draft.get("x_url"),
            draft.get("post_json") or _json(draft),
        ),
    )


def _json(obj: Any) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False, default=str)
