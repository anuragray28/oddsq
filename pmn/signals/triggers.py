"""PMN Gen 2 trigger detection and signal upsert.

Rich signal taxonomy with severity, confidence, and reason codes.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..features.market_features import build_market_feature_vector
from ..storage.db import json_dumps, make_id, utc_now
from ..editorial.movement_policy import WINDOW_GATES
from .delta import compute_all_deltas

THRESHOLDS = [10, 25, 50, 75, 90]


def _crosses_threshold(prev: float | None, cur: float | None) -> int | None:
    if prev is None or cur is None:
        return None
    for t in THRESHOLDS:
        if (prev < t <= cur) or (prev > t >= cur):
            return t
    return None


def _meaningful_volume(vol: float | None) -> bool:
    return (vol or 0) >= 10_000


def _high_volume(vol: float | None) -> bool:
    return (vol or 0) >= 100_000


def _compute_severity(delta: float, window: str, vol: float | None) -> str:
    """Map delta + window + volume to severity level."""
    abs_d = abs(delta)
    if window in ("5m", "15m", "1h"):
        if abs_d >= 10:
            return "critical"
        if abs_d >= 5 and _meaningful_volume(vol):
            return "high"
        if abs_d >= 3:
            return "medium"
        return "low"
    if window in ("3h", "6h", "24h"):
        if abs_d >= 15:
            return "critical"
        if abs_d >= 10:
            return "high"
        if abs_d >= 5:
            return "medium"
        return "low"
    if window in ("3d", "7d", "14d", "30d"):
        if abs_d >= 20:
            return "critical"
        if abs_d >= 10:
            return "high"
        if abs_d >= 5:
            return "medium"
        return "low"
    return "low"


def _confidence(delta: float, window: str, vol: float | None, liq: float | None) -> float:
    """Compute a 0-1 confidence score for the signal."""
    score = 0.5
    abs_d = abs(delta)
    # Larger moves = higher confidence
    if abs_d >= 10:
        score += 0.2
    elif abs_d >= 5:
        score += 0.1
    # Volume adds confidence
    if _high_volume(vol):
        score += 0.15
    elif _meaningful_volume(vol):
        score += 0.05
    # Liquidity adds confidence
    if (liq or 0) >= 500_000:
        score += 0.1
    # Longer windows = more confidence (less noise)
    if window in ("3d", "7d", "14d", "30d"):
        score += 0.05
    return round(min(1.0, max(0.0, score)), 4)


def build_signal(delta: dict[str, Any], trigger_type: str, threshold: int | None = None, reason_codes: list[str] | None = None) -> dict[str, Any]:
    market_id = delta["market_id"]
    window = delta["window"]
    source = delta["source"]
    detected = utc_now()
    sig_id = make_id("sig", detected[:10], source.lower().replace(" ", "-"),
                     market_id.replace(":", "-"), window, trigger_type, threshold or "")
    severity = _compute_severity(delta["delta_points"], window, delta.get("volume_24h"))
    confidence = _confidence(delta["delta_points"], window, delta.get("volume_24h"), delta.get("liquidity"))
    decision = {
        "threshold": threshold,
        "source": source,
        "trigger_rule": trigger_type,
        "severity": severity,
        "confidence": confidence,
        "reason_codes": reason_codes or [],
    }
    return {
        "signal_id": sig_id,
        "market_id": market_id,
        "trigger_type": trigger_type,
        "current_probability": delta["current_probability"],
        "previous_probability": delta["previous_probability"],
        "delta_points": delta["delta_points"],
        "window": window,
        "volume_24h": delta.get("volume_24h"),
        "liquidity": delta.get("liquidity"),
        "detected_at": detected,
        "status": "candidate",
        "decision_json": json_dumps(decision),
        "severity": severity,
        "confidence": confidence,
        "reason_codes": json_dumps(reason_codes or []),
    }


def upsert_signal(conn: sqlite3.Connection, signal: dict[str, Any]) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(signals)").fetchall()}
    has_metadata_cols = {"severity", "confidence", "reason_codes"}.issubset(columns)
    if has_metadata_cols:
        conn.execute("""
            INSERT INTO signals (
                signal_id, market_id, trigger_type, current_probability,
                previous_probability, delta_points, window, volume_24h,
                liquidity, detected_at, status, decision_json,
                severity, confidence, reason_codes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(signal_id) DO UPDATE SET
                current_probability = excluded.current_probability,
                previous_probability = excluded.previous_probability,
                delta_points = excluded.delta_points,
                volume_24h = excluded.volume_24h,
                liquidity = excluded.liquidity,
                detected_at = excluded.detected_at,
                status = excluded.status,
                decision_json = excluded.decision_json,
                severity = excluded.severity,
                confidence = excluded.confidence,
                reason_codes = excluded.reason_codes
        """, (
            signal["signal_id"], signal["market_id"], signal["trigger_type"],
            signal["current_probability"], signal["previous_probability"],
            signal["delta_points"], signal["window"], signal.get("volume_24h"),
            signal.get("liquidity"), signal["detected_at"], signal["status"],
            signal["decision_json"], signal.get("severity"), signal.get("confidence"),
            signal.get("reason_codes"),
        ))
        return

    conn.execute("""
        INSERT INTO signals (
            signal_id, market_id, trigger_type, current_probability,
            previous_probability, delta_points, window, volume_24h,
            liquidity, detected_at, status, decision_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(signal_id) DO UPDATE SET
            current_probability = excluded.current_probability,
            previous_probability = excluded.previous_probability,
            delta_points = excluded.delta_points,
            volume_24h = excluded.volume_24h,
            liquidity = excluded.liquidity,
            detected_at = excluded.detected_at,
            status = excluded.status,
            decision_json = excluded.decision_json
    """, (
        signal["signal_id"], signal["market_id"], signal["trigger_type"],
        signal["current_probability"], signal["previous_probability"],
        signal["delta_points"], signal["window"], signal.get("volume_24h"),
        signal.get("liquidity"), signal["detected_at"], signal["status"],
        signal["decision_json"],
    ))


def _reason_codes(delta: dict[str, Any], trigger_type: str, threshold: int | None = None) -> list[str]:
    """Build human-readable reason codes for a signal."""
    codes = []
    d = delta["delta_points"]
    window = delta["window"]
    prob = delta["current_probability"]
    vol = delta.get("volume_24h")
    direction = "up" if d > 0 else "down"

    codes.append(f"probability_{direction}_{abs(d):.0f}_points_{window}")

    if trigger_type == "threshold_crossing" and threshold is not None:
        codes.append(f"crossed_{threshold}_percent_threshold")

    if _high_volume(vol):
        codes.append("high_volume")
    elif _meaningful_volume(vol):
        codes.append("meaningful_volume")

    if window in ("5m", "15m", "1h") and abs(d) >= 5:
        codes.append("velocity_spike")

    if window in ("3d", "7d", "10d", "14d", "15d", "21d", "30d") and abs(d) >= 10:
        codes.append("sustained_trend")

    if prob is not None and (prob <= 2 or prob >= 98):
        codes.append("near_settled")

    return codes


def detect_triggers(deltas: list[dict[str, Any]], conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """Detect triggers from computed deltas. Returns list of signal dicts."""
    signals = []
    seen_ids = set()

    for d in deltas:
        abs_d = abs(d["delta_points"])
        window = d["window"]
        prob = d["current_probability"]
        prev_prob = d["previous_probability"]

        gate = WINDOW_GATES.get(window)
        public_delta = gate.public_delta if gate else 10.0
        strong_delta = gate.strong_delta if gate else 10.0

        # Major repricing: window-specific strong threshold.
        if abs_d >= strong_delta:
            codes = _reason_codes(d, "major_repricing")
            sig = build_signal(d, "major_repricing", reason_codes=codes)
            if sig["signal_id"] not in seen_ids:
                signals.append(sig); seen_ids.add(sig["signal_id"])

        # Absolute delta: window-specific thresholds
        if window in {"3h", "4h", "6h", "12h", "24h"} and abs_d >= public_delta:
            codes = _reason_codes(d, "absolute_delta")
            sig = build_signal(d, "absolute_delta", reason_codes=codes)
            if sig["signal_id"] not in seen_ids:
                signals.append(sig); seen_ids.add(sig["signal_id"])

        if window == "3d" and abs_d >= public_delta:
            codes = _reason_codes(d, "sustained_grind")
            sig = build_signal(d, "sustained_grind", reason_codes=codes)
            if sig["signal_id"] not in seen_ids:
                signals.append(sig); seen_ids.add(sig["signal_id"])

        if window in {"7d", "10d", "14d", "15d", "21d", "30d"} and abs_d >= public_delta:
            codes = _reason_codes(d, "sustained_grind")
            sig = build_signal(d, "sustained_grind", reason_codes=codes)
            if sig["signal_id"] not in seen_ids:
                signals.append(sig); seen_ids.add(sig["signal_id"])

        # Velocity delta: short windows only
        if window in ("5m", "10m", "15m", "1h") and abs_d >= public_delta and _meaningful_volume(d.get("volume_24h")):
            codes = _reason_codes(d, "velocity_spike")
            sig = build_signal(d, "velocity_spike", reason_codes=codes)
            if sig["signal_id"] not in seen_ids:
                signals.append(sig); seen_ids.add(sig["signal_id"])

        # Threshold crossing
        threshold = _crosses_threshold(prev_prob, prob)
        if threshold is not None:
            codes = _reason_codes(d, "threshold_crossing", threshold)
            sig = build_signal(d, "threshold_crossing", threshold=threshold, reason_codes=codes)
            if sig["signal_id"] not in seen_ids:
                signals.append(sig); seen_ids.add(sig["signal_id"])

        # Breakout detection: current prob is near 30d high (requires conn)
        if conn and window == "24h" and abs_d >= 5:
            try:
                features = build_market_feature_vector(conn, d["market_id"])
                trend = features.get("trend", {})
                if trend.get("breakout_30d_high"):
                    codes = _reason_codes(d, "breakout") + ["30_day_high"]
                    sig = build_signal(d, "breakout", reason_codes=codes)
                    if sig["signal_id"] not in seen_ids:
                        signals.append(sig); seen_ids.add(sig["signal_id"])
            except Exception:
                pass

        # Reversal detection: large 1h move opposite to 24h trend
        if window == "1h" and abs_d >= 5:
            # Find 24h delta for same market
            d24 = next((x for x in deltas if x["market_id"] == d["market_id"] and x["window"] == "24h"), None)
            if d24 and d24["delta_points"] * d["delta_points"] < 0:
                codes = _reason_codes(d, "reversal") + ["opposite_to_24h_trend"]
                sig = build_signal(d, "reversal", reason_codes=codes)
                if sig["signal_id"] not in seen_ids:
                    signals.append(sig); seen_ids.add(sig["signal_id"])

    return signals


def detect_new_high_volume_markets(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("""
        SELECT current.*, m.slug, m.source AS m_source
        FROM market_current_state current
        INNER JOIN markets m ON m.market_id = current.market_id
        WHERE datetime(m.first_seen_at) >= datetime('now', '-2 hours')
          AND (current.volume_24h >= 100000 OR current.liquidity >= 500000)
          AND m.status = 'active'
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
    """).fetchall()
    signals = []
    for row in rows:
        detected = utc_now()
        market_id = row["market_id"]
        source = row["m_source"] or "Unknown"
        sig_id = make_id("sig", detected[:10], source.lower().replace(" ", "-"),
                         market_id.replace(":", "-"), "new", "new_high_volume_market")
        decision = {
            "reason": "high_volume_or_liquidity_with_no_history",
            "source": source,
            "severity": "medium",
            "confidence": 0.7,
            "reason_codes": ["new_liquid_board", "high_volume"],
        }
        signals.append({
            "signal_id": sig_id,
            "market_id": market_id,
            "trigger_type": "new_high_volume_market",
            "current_probability": row["probability"],
            "previous_probability": None,
            "delta_points": None,
            "window": "new",
            "volume_24h": row["volume_24h"],
            "liquidity": row["liquidity"],
            "detected_at": detected,
            "status": "candidate",
            "decision_json": json_dumps(decision),
            "severity": "medium",
            "confidence": 0.7,
            "reason_codes": json_dumps(["new_liquid_board", "high_volume"]),
        })
    return signals


def detect_and_upsert_signals(conn: sqlite3.Connection) -> tuple[int, int]:
    deltas = compute_all_deltas(conn)
    signals = detect_triggers(deltas, conn=conn)
    new_vol = detect_new_high_volume_markets(conn)
    all_signals = signals + new_vol
    for sig in all_signals:
        upsert_signal(conn, sig)
    return len(signals), len(new_vol)
