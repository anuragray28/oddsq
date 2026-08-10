"""Feature vector builder for PMN signals."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from ..features.cluster_features import compute_cluster_features
from ..features.market_features import find_prior_snapshot, get_latest_snapshot, get_snapshot_history
from ..features.trend_features import compute_trend_features
from ..features.volume_features import compute_volume_features
from ..curation.policy import freshness_score, is_serious_news_topic, is_weird_or_low_quality
from ..curation.scoring import _score_single
from ..storage.db import utc_now

FEATURE_VERSION = "features_v2"


def _parse_dt(value: Any) -> datetime | None:
    """Parse a datetime-ish value to an aware UTC datetime."""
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


def build_feature_vector(
    conn: sqlite3.Connection,
    signal_row: sqlite3.Row | dict[str, Any],
) -> dict[str, Any]:
    """Return a dense feature dict for a single signal row.

    Features are deterministic and gracefully degrade to None/0 when data is
    missing so downstream rankers always receive a complete vector.
    """
    raw: dict[str, Any] = dict(signal_row)
    market_id: str | None = raw.get("market_id")

    # Pull market text for topic scoring
    market = None
    if market_id:
        market = conn.execute(
            "SELECT question, category, last_seen_at FROM markets WHERE market_id = ?",
            (market_id,),
        ).fetchone()

    text = (market["question"] if market else None) or raw.get("question") or raw.get("slug") or ""
    category = (market["category"] if market else None) or raw.get("category")

    # Latest snapshot gives us the current ground-truth state
    latest = get_latest_snapshot(conn, market_id) if market_id else None
    current_prob = raw.get("current_probability")
    if current_prob is None and latest:
        current_prob = latest.get("probability")

    # Anchor datetime for delta lookups
    current_dt = _parse_dt(latest.get("observed_at")) if latest else None
    if current_dt is None:
        current_dt = _parse_dt(raw.get("detected_at"))
    if current_dt is None:
        current_dt = _parse_dt(utc_now())

    # Probability deltas over standard windows
    deltas: dict[str, float | None] = {}
    for window in ("5m", "1h", "24h", "7d"):
        delta: float | None = None
        if market_id and current_dt:
            prior = find_prior_snapshot(conn, market_id, current_dt, window)
            if prior and prior.get("probability") is not None and current_prob is not None:
                delta = round(float(current_prob) - float(prior["probability"]), 4)
        deltas[f"delta_{window}"] = delta

    # Historical context
    history = get_snapshot_history(conn, market_id, hours=168, anchor_dt=current_dt) if market_id else []
    trend = compute_trend_features(history)
    volume = compute_volume_features(history)
    cluster = compute_cluster_features(conn, market_id, text, category)

    # Freshness uses market last_seen (if available) and signal detected_at
    updated_at = market["last_seen_at"] if market else raw.get("detected_at")
    observed_at = raw.get("detected_at")
    fresh = freshness_score(updated_at, observed_at)

    # Topic seriousness as a numeric signal
    if is_weird_or_low_quality(text, category):
        topic_seriousness = 0.0
    elif is_serious_news_topic(text, category):
        topic_seriousness = 1.0
    else:
        topic_seriousness = 0.5

    # Near-settled penalty (replicated from editorial scoring for feature parity)
    near_settled_penalty = 0.0
    if current_prob is not None:
        if current_prob <= 2 or current_prob >= 98:
            near_settled_penalty = 60.0
        elif current_prob <= 5 or current_prob >= 95:
            near_settled_penalty = 30.0

    return {
        "feature_version": FEATURE_VERSION,
        "market_id": market_id,
        "signal_id": raw.get("signal_id"),
        "probability": current_prob,
        "delta_5m": deltas["delta_5m"],
        "delta_1h": deltas["delta_1h"],
        "delta_24h": deltas["delta_24h"],
        "delta_7d": deltas["delta_7d"],
        "volatility_24h": trend.get("volatility_24h"),
        "volume_24h": volume.get("volume_24h"),
        "volume_zscore_7d": volume.get("volume_zscore_7d"),
        "liquidity": (latest.get("liquidity") if latest else None) or raw.get("liquidity"),
        "liquidity_zscore_30d": volume.get("liquidity_zscore_30d"),
        "market_age_hours": trend.get("market_age_hours"),
        "freshness_score": fresh.get("score"),
        "topic_seriousness": topic_seriousness,
        "near_settled_penalty": near_settled_penalty,
        "cluster_size": cluster.get("cluster_market_count", 0),
        "cluster_confirmation_score": cluster.get("cluster_confirmation_score"),
    }
