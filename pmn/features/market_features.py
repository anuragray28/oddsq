"""Build comprehensive feature vectors for a market at a point in time."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from ..storage.db import utc_now
from .trend_features import compute_trend_features
from .volume_features import compute_volume_features


WINDOWS = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "3h": timedelta(hours=3),
    "6h": timedelta(hours=6),
    "24h": timedelta(hours=24),
    "3d": timedelta(days=3),
    "7d": timedelta(days=7),
    "14d": timedelta(days=14),
    "30d": timedelta(days=30),
}

TOLERANCES = {
    "5m": timedelta(minutes=2),
    "15m": timedelta(minutes=5),
    "1h": timedelta(minutes=15),
    "3h": timedelta(minutes=30),
    "6h": timedelta(minutes=30),
    "24h": timedelta(hours=1),
    "3d": timedelta(hours=3),
    "7d": timedelta(hours=6),
    "14d": timedelta(hours=12),
    "30d": timedelta(days=1),
}


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def get_latest_snapshot(conn: sqlite3.Connection, market_id: str) -> dict[str, Any] | None:
    has_current = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_current_state'"
    ).fetchone()
    row = None
    if has_current:
        row = conn.execute(
            "SELECT * FROM market_current_state WHERE market_id = ? LIMIT 1",
            (market_id,),
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM market_snapshots WHERE market_id = ? ORDER BY observed_at DESC LIMIT 1",
            (market_id,),
        ).fetchone()
    return dict(row) if row else None


def find_prior_snapshot(conn: sqlite3.Connection, market_id: str, current_dt: datetime, window: str) -> dict[str, Any] | None:
    if window not in WINDOWS:
        return None
    target = current_dt - WINDOWS[window]
    tolerance = TOLERANCES[window]
    lo = (target - tolerance).isoformat().replace("+00:00", "Z")
    hi = (target + tolerance).isoformat().replace("+00:00", "Z")
    row = conn.execute(
        """
        SELECT *, ABS(julianday(observed_at) - julianday(?)) AS dist
        FROM market_snapshots
        WHERE market_id = ?
          AND observed_at < ?
          AND observed_at BETWEEN ? AND ?
        ORDER BY dist ASC
        LIMIT 1
        """,
        (
            target.isoformat().replace("+00:00", "Z"),
            market_id,
            current_dt.isoformat().replace("+00:00", "Z"),
            lo,
            hi,
        ),
    ).fetchone()
    return dict(row) if row else None


def get_snapshot_history(
    conn: sqlite3.Connection,
    market_id: str,
    hours: int = 168,
    anchor_dt: datetime | None = None,
) -> list[dict[str, Any]]:
    """Get recent snapshot history for a market."""
    anchor = anchor_dt or datetime.now(timezone.utc)
    since = (anchor - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        """
        SELECT * FROM market_snapshots
        WHERE market_id = ? AND observed_at >= ? AND observed_at <= ?
        ORDER BY observed_at ASC
        """,
        (market_id, since, anchor.isoformat().replace("+00:00", "Z")),
    ).fetchall()
    return [dict(r) for r in rows]


def build_market_feature_vector(
    conn: sqlite3.Connection,
    market_id: str,
    feature_version: str = "features_v2",
) -> dict[str, Any]:
    """Build a comprehensive feature vector for a market.

    Returns dict with probability, trend, volume, and meta features.
    """
    latest = get_latest_snapshot(conn, market_id)
    if not latest:
        return {"market_id": market_id, "error": "no_snapshots"}

    current_dt = _parse_dt(latest.get("observed_at"))
    if current_dt is None:
        return {"market_id": market_id, "error": "bad_timestamp"}

    # Probability at each window
    prob_now = latest.get("probability")
    prob_windows: dict[str, float | None] = {}
    delta_windows: dict[str, float | None] = {}

    for window in WINDOWS:
        prior = find_prior_snapshot(conn, market_id, current_dt, window)
        if prior:
            prob_windows[f"prob_{window}"] = prior.get("probability")
            if prob_now is not None and prior.get("probability") is not None:
                delta_windows[f"delta_{window}"] = round(float(prob_now) - float(prior["probability"]), 2)
            else:
                delta_windows[f"delta_{window}"] = None
        else:
            prob_windows[f"prob_{window}"] = None
            delta_windows[f"delta_{window}"] = None

    history = get_snapshot_history(conn, market_id, hours=168, anchor_dt=current_dt)
    trend = compute_trend_features(history)
    volume = compute_volume_features(history)

    features = {
        "market_id": market_id,
        "source": latest.get("source"),
        "observed_at": latest.get("observed_at"),
        "feature_version": feature_version,
        "probability": {
            "current": prob_now,
            **prob_windows,
        },
        "deltas": delta_windows,
        "trend": trend,
        "volume": volume,
        "meta": {
            "market_age_hours": trend.get("market_age_hours"),
            "snapshot_count_7d": len([h for h in history if _parse_dt(h.get("observed_at")) and (_parse_dt(h.get("observed_at")) > current_dt - timedelta(days=7))]),
        },
    }
    return features


def persist_features(conn: sqlite3.Connection, entity_type: str, entity_id: str, feature_version: str, features: dict[str, Any]) -> None:
    """Store features in feature_store table."""
    conn.execute(
        """
        INSERT INTO feature_store (ts, entity_type, entity_id, feature_version, features_json)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT DO NOTHING
        """,
        (utc_now(), entity_type, entity_id, feature_version, json.dumps(features, ensure_ascii=False, default=str)),
    )
