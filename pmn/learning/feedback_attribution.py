"""Feature-level performance attribution for published signals."""

from __future__ import annotations

from typing import Any

from .features import build_feature_vector

NUMERIC_KEYS = [
    "probability",
    "delta_5m",
    "delta_1h",
    "delta_24h",
    "delta_7d",
    "volatility_24h",
    "volume_24h",
    "volume_zscore_7d",
    "liquidity",
    "liquidity_zscore_30d",
    "market_age_hours",
    "freshness_score",
    "topic_seriousness",
    "near_settled_penalty",
    "cluster_size",
    "cluster_confirmation_score",
]


def attribute_performance_to_features(signal_id: str, conn) -> dict[str, Any]:
    """Break down which features likely drove success or failure for a signal.

    Compares the signal's feature values against the mean of successful and
    unsuccessful signals (split by median feedback score).
    """
    sig = conn.execute(
        "SELECT * FROM signals WHERE signal_id = ?", (signal_id,)
    ).fetchone()
    if not sig:
        return {"error": "signal_not_found", "signal_id": signal_id}

    feat = build_feature_vector(conn, sig)

    # Load all feedback scores to establish a threshold
    rows = conn.execute(
        "SELECT signal_id, feedback_score FROM signal_feedback WHERE feedback_score IS NOT NULL"
    ).fetchall()
    if len(rows) < 10:
        return {
            "error": "insufficient_feedback",
            "signal_id": signal_id,
            "breakdown": {},
        }

    scores = {r["signal_id"]: r["feedback_score"] for r in rows}
    threshold = sum(scores.values()) / len(scores)

    # Compare against a recent cohort (up to 200 signals)
    recent = conn.execute(
        """
        SELECT s.* FROM signals s
        JOIN signal_feedback f ON f.signal_id = s.signal_id
        WHERE f.feedback_score IS NOT NULL
        ORDER BY s.detected_at DESC
        LIMIT 200
        """,
    ).fetchall()

    success_feats: list[dict[str, Any]] = []
    failure_feats: list[dict[str, Any]] = []
    for r in recent:
        sid = r["signal_id"]
        fb = scores.get(sid)
        if fb is None:
            continue
        fvec = build_feature_vector(conn, r)
        if fb >= threshold:
            success_feats.append(fvec)
        else:
            failure_feats.append(fvec)

    if not success_feats or not failure_feats:
        return {
            "error": "no_variance",
            "signal_id": signal_id,
            "breakdown": {},
        }

    breakdown: dict[str, Any] = {}
    for k in NUMERIC_KEYS:
        sig_val = feat.get(k)
        if sig_val is None:
            continue
        s_vals = [float(f[k]) for f in success_feats if k in f and f[k] is not None]
        f_vals = [float(f[k]) for f in failure_feats if k in f and f[k] is not None]
        if not s_vals or not f_vals:
            continue
        s_mean = sum(s_vals) / len(s_vals)
        f_mean = sum(f_vals) / len(f_vals)
        diff = s_mean - f_mean
        deviation = float(sig_val) - s_mean
        attribution = 0.0
        if diff != 0:
            attribution = deviation / (abs(diff) + 1e-9)
            attribution = max(-1.0, min(1.0, attribution))
        impact = "positive" if attribution > 0.2 else ("negative" if attribution < -0.2 else "neutral")
        breakdown[k] = {
            "signal_value": round(float(sig_val), 4),
            "success_mean": round(s_mean, 4),
            "failure_mean": round(f_mean, 4),
            "attribution": round(attribution, 4),
            "impact": impact,
        }

    return {
        "signal_id": signal_id,
        "threshold": round(threshold, 2),
        "feature_count": len(breakdown),
        "breakdown": breakdown,
    }
