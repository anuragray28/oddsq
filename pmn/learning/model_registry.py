"""Model versioning registry backed by SQLite."""

from __future__ import annotations

import sqlite3
from typing import Any

from ..storage.db import connect, json_dumps, make_id, utc_now


def register_model(
    model_type: str,
    version: str,
    artifact_path: str,
    eval_report_path: str,
    status: str = "candidate",
) -> str:
    """Insert a new model version row and return its generated id."""
    conn = connect()
    try:
        model_id = make_id("model", model_type, version, utc_now())
        conn.execute(
            """
            INSERT INTO model_versions (
                id, model_type, version, created_at,
                artifact_path, eval_report_path, status, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                model_id,
                model_type,
                version,
                utc_now(),
                artifact_path,
                eval_report_path,
                status,
                json_dumps({}),
            ),
        )
        conn.commit()
        return model_id
    finally:
        conn.close()


def get_champion(model_type: str) -> dict[str, Any] | None:
    """Return the current champion row for a model type, or None."""
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT * FROM model_versions
            WHERE model_type = ? AND status = 'champion'
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (model_type,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def promote_to_champion(model_id: str) -> bool:
    """Promote a model to champion, retiring the previous champion of the same type."""
    conn = connect()
    try:
        row = conn.execute(
            "SELECT model_type FROM model_versions WHERE id = ?", (model_id,)
        ).fetchone()
        if not row:
            return False
        model_type = row["model_type"]
        conn.execute(
            "UPDATE model_versions SET status = 'retired' WHERE model_type = ? AND status = 'champion'",
            (model_type,),
        )
        conn.execute(
            "UPDATE model_versions SET status = 'champion' WHERE id = ?",
            (model_id,),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def list_models(model_type: str | None = None) -> list[dict[str, Any]]:
    """List models, optionally filtered by type."""
    conn = connect()
    try:
        if model_type:
            rows = conn.execute(
                "SELECT * FROM model_versions WHERE model_type = ? ORDER BY created_at DESC",
                (model_type,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM model_versions ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
