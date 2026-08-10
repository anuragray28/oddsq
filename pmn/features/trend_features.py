"""Trend, acceleration, persistence, and breakout detection from snapshot history."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any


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


def compute_trend_features(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute trend features from ordered snapshot history.

    Returns:
        - slope_1h, slope_6h, slope_24h: linear fit slope (points per hour)
        - acceleration_1h_vs_24h: how much faster recent move is vs longer window
        - volatility_24h: standard deviation of probability over last 24h
        - max_drawdown_24h: largest drop from peak in 24h
        - breakout_30d_high: whether current prob is 30-day high
        - whipsaw_score: 0-1, higher means more back-and-forth
        - persistence_score: 0-1, higher means consistent direction
        - market_age_hours: hours since first snapshot
    """
    if not history:
        return {
            "slope_1h": None,
            "slope_6h": None,
            "slope_24h": None,
            "acceleration_1h_vs_24h": None,
            "volatility_24h": None,
            "max_drawdown_24h": None,
            "breakout_30d_high": False,
            "whipsaw_score": None,
            "persistence_score": None,
            "market_age_hours": None,
        }

    now = _parse_dt(history[-1].get("observed_at")) or datetime.now(timezone.utc)
    first_dt = _parse_dt(history[0].get("observed_at"))
    market_age_hours = None
    if first_dt:
        market_age_hours = round((now - first_dt).total_seconds() / 3600, 2)

    current_prob = history[-1].get("probability")

    # Time-bucketed recent snapshots
    def _recent(hours: int):
        cutoff = now - timedelta(hours=hours)
        return [h for h in history if _parse_dt(h.get("observed_at")) and _parse_dt(h.get("observed_at")) >= cutoff]

    h1 = _recent(1)
    h6 = _recent(6)
    h24 = _recent(24)
    h30d = _recent(720)

    def _slope(points: list[dict[str, Any]]) -> float | None:
        """Linear regression slope in points per hour."""
        valid = [(p, _parse_dt(p.get("observed_at"))) for p in points if p.get("probability") is not None and _parse_dt(p.get("observed_at"))]
        valid = [(p, dt) for p, dt in valid if dt]
        if len(valid) < 2:
            return None
        # Simple two-point slope: first to last
        p0, t0 = valid[0]
        p1, t1 = valid[-1]
        dt_hours = (t1 - t0).total_seconds() / 3600
        if dt_hours < 0.01:
            return None
        return round((float(p1["probability"]) - float(p0["probability"])) / dt_hours, 4)

    slope_1h = _slope(h1)
    slope_6h = _slope(h6)
    slope_24h = _slope(h24)

    acceleration = None
    if slope_1h is not None and slope_24h is not None and abs(slope_24h) > 0.001:
        acceleration = round(slope_1h / slope_24h, 4)

    # Volatility over 24h
    probs_24 = [float(p["probability"]) for p in h24 if p.get("probability") is not None]
    volatility = None
    if len(probs_24) >= 2:
        mean = sum(probs_24) / len(probs_24)
        variance = sum((x - mean) ** 2 for x in probs_24) / len(probs_24)
        volatility = round(math.sqrt(variance), 4)

    # Max drawdown over 24h
    max_dd = None
    if probs_24:
        peak = probs_24[0]
        dd = 0.0
        for p in probs_24:
            if p > peak:
                peak = p
            dd = max(dd, peak - p)
        max_dd = round(dd, 2)

    # Breakout 30d high
    breakout = False
    if current_prob is not None and h30d:
        past_probs = [float(p["probability"]) for p in h30d[:-1] if p.get("probability") is not None]
        if past_probs and current_prob >= max(past_probs):
            breakout = True

    # Whipsaw score: count of direction changes / total moves
    whipsaw = None
    persistence = None
    if len(probs_24) >= 3:
        deltas = [probs_24[i] - probs_24[i - 1] for i in range(1, len(probs_24))]
        changes = sum(1 for i in range(1, len(deltas)) if deltas[i] * deltas[i - 1] < 0)
        whipsaw = round(changes / max(1, len(deltas) - 1), 4)
        persistence = round(1.0 - whipsaw, 4)

    return {
        "slope_1h": slope_1h,
        "slope_6h": slope_6h,
        "slope_24h": slope_24h,
        "acceleration_1h_vs_24h": acceleration,
        "volatility_24h": volatility,
        "max_drawdown_24h": max_dd,
        "breakout_30d_high": breakout,
        "whipsaw_score": whipsaw,
        "persistence_score": persistence,
        "market_age_hours": market_age_hours,
    }
