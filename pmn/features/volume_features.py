"""Volume and liquidity anomaly features."""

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


def compute_volume_features(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute volume and liquidity anomaly features.

    Returns:
        - volume_24h: latest 24h volume
        - volume_zscore_7d: how unusual is current volume vs 7-day baseline
        - liquidity_zscore_30d: how unusual is current liquidity vs 30-day baseline
        - volume_velocity_1h: volume change rate
        - liquidity_velocity_24h: liquidity change rate
        - volume_anomaly: boolean flag
    """
    if not history:
        return {
            "volume_24h": None,
            "volume_zscore_7d": None,
            "liquidity_zscore_30d": None,
            "volume_velocity_1h": None,
            "liquidity_velocity_24h": None,
            "volume_anomaly": False,
        }

    now = _parse_dt(history[-1].get("observed_at")) or datetime.now(timezone.utc)
    latest = history[-1]
    vol_now = latest.get("volume_24h")
    liq_now = latest.get("liquidity")

    def _recent(hours: int):
        cutoff = now - timedelta(hours=hours)
        return [h for h in history if _parse_dt(h.get("observed_at")) and _parse_dt(h.get("observed_at")) >= cutoff]

    h7d = _recent(168)
    h30d = _recent(720)
    h1h = _recent(1)
    h24h = _recent(24)

    def _zscore(current, values):
        if current is None:
            return None
        vals = [float(v) for v in values if v is not None]
        if len(vals) < 3:
            return None
        mean = sum(vals) / len(vals)
        variance = sum((x - mean) ** 2 for x in vals) / len(vals)
        std = math.sqrt(variance) if variance > 0 else 0
        if std == 0:
            return 0.0
        return round((float(current) - mean) / std, 4)

    vol_z = _zscore(vol_now, [h.get("volume_24h") for h in h7d])
    liq_z = _zscore(liq_now, [h.get("liquidity") for h in h30d])

    # Volume velocity: change per hour over last hour
    vol_vel = None
    if len(h1h) >= 2 and h1h[0].get("volume_24h") is not None and vol_now is not None:
        dt_hours = (_parse_dt(h1h[-1]["observed_at"]) - _parse_dt(h1h[0]["observed_at"])).total_seconds() / 3600
        if dt_hours > 0:
            vol_vel = round((float(vol_now) - float(h1h[0]["volume_24h"])) / dt_hours, 2)

    # Liquidity velocity over 24h
    liq_vel = None
    if len(h24h) >= 2 and h24h[0].get("liquidity") is not None and liq_now is not None:
        dt_hours = (_parse_dt(h24h[-1]["observed_at"]) - _parse_dt(h24h[0]["observed_at"])).total_seconds() / 3600
        if dt_hours > 0:
            liq_vel = round((float(liq_now) - float(h24h[0]["liquidity"])) / dt_hours, 2)

    anomaly = False
    if vol_z is not None and vol_z >= 3.0:
        anomaly = True

    return {
        "volume_24h": vol_now,
        "volume_zscore_7d": vol_z,
        "liquidity_zscore_30d": liq_z,
        "volume_velocity_1h": vol_vel,
        "liquidity_velocity_24h": liq_vel,
        "volume_anomaly": anomaly,
    }
