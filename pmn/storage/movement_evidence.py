"""Persistence helpers for movement-evidence objects.

Movement evidence is the durable proof PMN uses before making public movement
claims, especially for long windows where 24h volume must not be mislabeled as
window activity.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .db import json_dumps, make_id, utc_now


def build_movement_evidence(row: dict[str, Any], *, checked_at: str | None = None) -> dict[str, Any]:
    checked = checked_at or row.get("checked_at") or row.get("observed_at") or utc_now()
    window = str(row.get("window") or "")
    market_id = str(row.get("market_id") or "")
    provider = str(row.get("history_provider") or row.get("provider") or "local")
    raw = dict(row)
    return {
        "evidence_id": make_id("evid", market_id, window, provider, checked),
        "market_id": market_id,
        "event_id": row.get("event_id") or row.get("eventId"),
        "window": window,
        "current_probability": _safe_float(row.get("current_probability")),
        "previous_probability": _safe_float(row.get("previous_probability") or row.get("prior_probability")),
        "delta_points": _safe_float(row.get("delta_points")),
        "volume_24h": _safe_float(row.get("volume_24h") or row.get("volume24h")),
        "volume_window": _safe_float(row.get("volume_window") or row.get("window_volume") or row.get("volumeWindow")),
        "liquidity": _safe_float(row.get("liquidity") or row.get("liquidity_current")),
        "provider": provider,
        "coverage_ratio": _safe_float(row.get("history_coverage_pct") or row.get("coverage_ratio") or row.get("coverage")),
        "checked_at": checked,
        "raw_json": json_dumps(raw),
    }


def upsert_movement_evidence(conn: sqlite3.Connection, row: dict[str, Any], *, checked_at: str | None = None) -> dict[str, Any]:
    evidence = build_movement_evidence(row, checked_at=checked_at)
    if not evidence["market_id"] or not evidence["window"]:
        return evidence
    conn.execute(
        """
        INSERT INTO movement_evidence (
            evidence_id, market_id, event_id, window, current_probability,
            previous_probability, delta_points, volume_24h, volume_window,
            liquidity, provider, coverage_ratio, checked_at, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(evidence_id) DO UPDATE SET
            event_id = excluded.event_id,
            current_probability = excluded.current_probability,
            previous_probability = excluded.previous_probability,
            delta_points = excluded.delta_points,
            volume_24h = excluded.volume_24h,
            volume_window = excluded.volume_window,
            liquidity = excluded.liquidity,
            provider = excluded.provider,
            coverage_ratio = excluded.coverage_ratio,
            checked_at = excluded.checked_at,
            raw_json = excluded.raw_json
        """,
        (
            evidence["evidence_id"],
            evidence["market_id"],
            evidence.get("event_id"),
            evidence["window"],
            evidence.get("current_probability"),
            evidence.get("previous_probability"),
            evidence.get("delta_points"),
            evidence.get("volume_24h"),
            evidence.get("volume_window"),
            evidence.get("liquidity"),
            evidence.get("provider"),
            evidence.get("coverage_ratio"),
            evidence["checked_at"],
            evidence.get("raw_json"),
        ),
    )
    return evidence


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
