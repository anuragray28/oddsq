"""Hybrid ranker combining deterministic editorial and learned scores."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..curation.scoring import _score_single
from .features import build_feature_vector
from .predict import predict_publishable_score

DEFAULT_RANKER_PATH = "out/models/ranker_weights.json"
MAX_FEATURE_RANKER_ROWS = 500


def load_ranker(path: str | None = None) -> dict[str, Any]:
    """Load learned ranker weights from JSON."""
    path = path or DEFAULT_RANKER_PATH
    if not Path(path).exists():
        return {}
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _expected_reader_value(feat: dict[str, Any]) -> float:
    """Heuristic expected reader value 0-1."""
    freshness = feat.get("freshness_score") or 0.0
    delta = abs(feat.get("delta_24h") or 0.0)
    cluster_conf = feat.get("cluster_confirmation_score")
    seriousness = feat.get("topic_seriousness") or 0.0
    norm_delta = min(delta, 20.0) / 20.0
    norm_conf = min(max(cluster_conf, 0.0), 1.0) if cluster_conf is not None else 0.0
    score = freshness * 0.3 + norm_delta * 0.3 + norm_conf * 0.2 + seriousness * 0.2
    return round(max(0.0, min(1.0, score)), 4)


def _social_value_score(feat: dict[str, Any]) -> float:
    """Heuristic social-share value 0-1."""
    vol = feat.get("volume_24h") or 0.0
    zscore = feat.get("volume_zscore_7d") or 0.0
    seriousness = feat.get("topic_seriousness") or 0.0
    delta = abs(feat.get("delta_24h") or 0.0)
    norm_vol = min(vol, 2_000_000.0) / 2_000_000.0
    norm_zscore = min(max(zscore, 0.0), 5.0) / 5.0
    norm_delta = min(delta, 20.0) / 20.0
    score = norm_vol * 0.25 + norm_zscore * 0.25 + seriousness * 0.25 + norm_delta * 0.25
    return round(max(0.0, min(1.0, score)), 4)


def rank_signals_hybrid(
    conn,
    signals: list[Any],
    weights: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Score signals with a hybrid weighted combination.

    Default mix:
        - 35% deterministic editorial score
        - 35% learned weights
        - 15% expected reader value
        - 15% social value score

    Falls back to 100% deterministic when no learned weights exist.
    Returns signals annotated with ``final_score`` and ``reason_codes``.
    """
    weights = weights or {
        "editorial": 0.35,
        "learned": 0.35,
        "reader": 0.15,
        "social": 0.15,
    }

    learned_weights = load_ranker()
    has_learned = (
        bool(learned_weights)
        and learned_weights.get("_note") != "insufficient_data_fallback"
        and any(k not in {"intercept", "_note"} for k in learned_weights)
    )

    if not has_learned:
        scored: list[dict[str, Any]] = []
        for sig in signals:
            row: dict[str, Any] = dict(sig) if hasattr(sig, "keys") else dict(sig)
            editorial = _score_single(sig)
            final = round((editorial["score"] or 0.0) / 100.0, 4)
            scored.append(
                {
                    **row,
                    "deterministic_score": editorial["score"],
                    "score": editorial["score"],
                    "final_score": final,
                    "breakdown": editorial.get("breakdown") or {},
                    "cluster_key": editorial.get("cluster_key") or row.get("cluster_key"),
                    "is_serious": editorial.get("is_serious", False),
                    "reason_codes": ["deterministic_fallback", "editorial"],
                    "editorial_score": editorial["score"],
                    "learned_score": 0.0,
                    "reader_score": 0.0,
                    "social_score": 0.0,
                    "feature_vector": {},
                }
            )
        scored.sort(key=lambda x: (-x["final_score"], x.get("detected_at", "")), reverse=False)
        return scored

    # Feature extraction is the expensive part of learned ranking. Keep it
    # bounded so a 15-minute VPS cycle cannot explode when the signal table has
    # thousands of candidates.
    deterministic_prefilter: list[dict[str, Any]] = []
    signal_rows = list(signals)
    if len(signal_rows) > MAX_FEATURE_RANKER_ROWS:
        for sig in signal_rows:
            row: dict[str, Any] = dict(sig) if hasattr(sig, "keys") else dict(sig)
            editorial = _score_single(sig)
            deterministic_prefilter.append({
                **row,
                "_prefilter_editorial": editorial,
                "_prefilter_score": editorial["score"],
            })
        deterministic_prefilter.sort(key=lambda x: (-float(x.get("_prefilter_score") or 0), x.get("detected_at", "")), reverse=False)
        feature_rows = deterministic_prefilter[:MAX_FEATURE_RANKER_ROWS]
        fallback_rows = deterministic_prefilter[MAX_FEATURE_RANKER_ROWS:]
    else:
        feature_rows = [dict(sig) if hasattr(sig, "keys") else dict(sig) for sig in signal_rows]
        fallback_rows = []

    scored: list[dict[str, Any]] = []
    for sig in feature_rows:
        row: dict[str, Any] = dict(sig) if hasattr(sig, "keys") else dict(sig)

        editorial = row.pop("_prefilter_editorial", None) or _score_single(sig)
        det_score = editorial["score"] / 100.0

        feat = build_feature_vector(conn, sig)

        learned_score = 0.0
        if has_learned:
            learned_score = predict_publishable_score(feat, learned_weights)

        reader_score = _expected_reader_value(feat)
        social_score = _social_value_score(feat)

        final = (
            weights.get("editorial", 0.0) * det_score
            + weights.get("learned", 0.0) * learned_score
            + weights.get("reader", 0.0) * reader_score
            + weights.get("social", 0.0) * social_score
        )
        final = round(max(0.0, min(1.0, final)), 4)

        reasons: list[str] = []
        if not has_learned:
            reasons.append("deterministic_fallback")
        reasons.append("editorial")
        if has_learned:
            reasons.append("learned")
        reasons.append("reader")
        reasons.append("social")

        scored.append(
            {
                **row,
                "deterministic_score": editorial["score"],
                "score": round(final * 100.0, 2),
                "final_score": final,
                "breakdown": editorial.get("breakdown") or {},
                "cluster_key": editorial.get("cluster_key") or row.get("cluster_key"),
                "is_serious": editorial.get("is_serious", False),
                "reason_codes": reasons,
                "editorial_score": editorial["score"],
                "learned_score": round(learned_score, 4),
                "reader_score": round(reader_score, 4),
                "social_score": round(social_score, 4),
                "feature_vector": feat,
            }
        )

    for row in fallback_rows:
        editorial = row.pop("_prefilter_editorial", None) or _score_single(row)
        row.pop("_prefilter_score", None)
        final = round((editorial["score"] or 0.0) / 100.0, 4)
        scored.append(
            {
                **row,
                "deterministic_score": editorial["score"],
                "score": editorial["score"],
                "final_score": final,
                "breakdown": editorial.get("breakdown") or {},
                "cluster_key": editorial.get("cluster_key") or row.get("cluster_key"),
                "is_serious": editorial.get("is_serious", False),
                "reason_codes": ["learned_ranker_prefilter_overflow", "editorial"],
                "editorial_score": editorial["score"],
                "learned_score": 0.0,
                "reader_score": 0.0,
                "social_score": 0.0,
                "feature_vector": {},
            }
        )

    scored.sort(key=lambda x: (-x["final_score"], x.get("detected_at", "")), reverse=False)
    return scored
