"""Training script that learns ranker weights from feedback and editor labels."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from ..storage.db import connect, utc_now
from .features import build_feature_vector

DEFAULT_WEIGHTS: dict[str, Any] = {
    "intercept": 0.3,
    "probability": 0.0,
    "delta_5m": 0.005,
    "delta_1h": 0.01,
    "delta_24h": 0.015,
    "delta_7d": 0.005,
    "volatility_24h": 0.01,
    "volume_24h": 0.0,
    "volume_zscore_7d": 0.05,
    "liquidity": 0.0,
    "liquidity_zscore_30d": 0.05,
    "market_age_hours": -0.001,
    "freshness_score": 0.2,
    "topic_seriousness": 0.3,
    "near_settled_penalty": -0.005,
    "cluster_size": 0.02,
    "cluster_confirmation_score": 0.2,
}

FEATURE_KEYS = [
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


def _safe_mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def train_ranker_from_feedback(conn, out_path: str) -> dict[str, Any]:
    """Read feedback tables, fit simple per-feature OLS weights, and persist JSON.

    Falls back to ``DEFAULT_WEIGHTS`` when fewer than 30 labelled samples exist.
    """
    feedback_rows = conn.execute(
        "SELECT signal_id, feedback_score FROM signal_feedback WHERE feedback_score IS NOT NULL"
    ).fetchall()

    label_rows = conn.execute(
        "SELECT entity_id, label_value FROM editor_labels WHERE entity_type = 'signal' AND label_type = 'quality'"
    ).fetchall()

    labels: dict[str, float] = {}
    for r in label_rows:
        try:
            labels[r["entity_id"]] = float(r["label_value"])
        except Exception:
            continue

    samples: list[tuple[dict[str, Any], float]] = []
    for row in feedback_rows:
        sig_id = row["signal_id"]
        fb = row["feedback_score"]
        sig = conn.execute("SELECT * FROM signals WHERE signal_id = ?", (sig_id,)).fetchone()
        if not sig:
            continue
        feat = build_feature_vector(conn, sig)
        norm_fb = min(max((fb or 0.0) / 100.0, 0.0), 1.0)

        lab = labels.get(sig_id)
        norm_lab: float | None = None
        if lab is not None:
            if lab > 10:
                norm_lab = min(max(lab / 100.0, 0.0), 1.0)
            elif lab > 1:
                norm_lab = min(max(lab / 5.0, 0.0), 1.0)
            else:
                norm_lab = min(max(lab, 0.0), 1.0)

        target = 0.6 * norm_fb + 0.4 * norm_lab if norm_lab is not None else norm_fb
        samples.append((feat, target))

    if len(samples) < 30:
        weights = dict(DEFAULT_WEIGHTS)
        weights["_note"] = "insufficient_data_fallback"
    else:
        weights: dict[str, Any] = {}
        xs_means: dict[str, float] = {}
        for k in FEATURE_KEYS:
            pairs: list[tuple[float, float]] = []
            for feat, t in samples:
                val = feat.get(k)
                if val is not None:
                    try:
                        pairs.append((float(val), t))
                    except (TypeError, ValueError):
                        continue
            if len(pairs) < 5:
                weights[k] = 0.0
                continue
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            mean_x = _safe_mean(xs)
            mean_y = _safe_mean(ys)
            cov = sum((x - mean_x) * (y - mean_y) for x, y in pairs) / len(pairs)
            var_x = sum((x - mean_x) ** 2 for x in xs) / len(xs)
            if var_x > 1e-12 and math.isfinite(cov):
                slope = cov / var_x
                if math.isfinite(slope):
                    slope = max(-1.0, min(1.0, slope))
                    weights[k] = round(slope, 6)
                else:
                    weights[k] = 0.0
            else:
                weights[k] = 0.0
            xs_means[k] = mean_x

        mean_target = _safe_mean([t for _, t in samples])
        intercept = mean_target - sum(
            weights.get(k, 0.0) * xs_means.get(k, 0.0) for k in FEATURE_KEYS
        )
        weights["intercept"] = round(intercept, 6)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(weights, indent=2), encoding="utf-8")
    return weights
