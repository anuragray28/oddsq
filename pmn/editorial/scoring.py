"""PMN layered editorial scoring.

Computes attention, narrative, conviction, motion, freshness, brand_fit,
duplication penalty, and composite surface scores for each candidate.
No LLM calls.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from ..engine.types import FreshnessLabel, LayeredScores
from ..curation.clustering import cluster_key
from ..curation.policy import freshness_score, is_excluded_market
from .dedupe import DuplicationTracker
from .topics import attention_score, brand_fit_score, topic_class_for


_NARRATIVE_BONUS_RE = re.compile(
    r"\b(will|to|if|who|what|when|where|which|how)\b", re.I
)
_NARRATIVE_JUNK_RE = re.compile(
    r"\b(this|that|above \$[0-9,]+ on|up or down|vs\.?|winner of)\b", re.I
)


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def _parse_age_hours(value: str | None) -> float | None:
    if not value:
        return None
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
    except Exception:
        return None


def narrative_score(text: str, category: str | None = None) -> float:
    """Return 0-100 narrative clarity score.

    Based on whether the question is readable, has clear grammar,
    avoids malformed wording, and has an understandable outcome.
    """
    raw = str(text or "").strip()
    if not raw:
        return 0.0

    lowered = raw.lower()
    score = 60.0  # baseline

    # Length penalty/bonus
    words = raw.split()
    if len(words) < 4:
        score -= 25
    elif len(words) > 25:
        score -= 10
    else:
        score += 5

    # Question word bonus (clear outcome)
    if _NARRATIVE_BONUS_RE.search(raw):
        score += 10

    # Junk markers
    if _NARRATIVE_JUNK_RE.search(raw):
        score -= 20

    # Exclude patterns = severe clarity penalty
    if is_excluded_market(raw):
        score -= 40

    # Punctuation clarity
    q_count = raw.count("?")
    if q_count == 1 and raw.endswith("?"):
        score += 8
    elif q_count == 0:
        score -= 5

    # Category clarity
    cat = str(category or "").upper()
    if cat in {"WORLD", "POLITICS", "MACRO", "CRYPTO", "TECH"}:
        score += 5

    return _clamp(score)


def conviction_score(
    volume_24h: float | None,
    liquidity: float | None,
    window: str,
    confidence: float,
    prob: float | None,
) -> float:
    """Return 0-100 conviction score.

    Based on volume, liquidity, window length, and near-settled status.
    """
    score = 35.0  # baseline
    vol = volume_24h or 0
    liq = liquidity or 0

    # Volume tiers
    if vol >= 1_000_000:
        score += 25
    elif vol >= 500_000:
        score += 18
    elif vol >= 100_000:
        score += 12
    elif vol >= 50_000:
        score += 7
    elif vol >= 10_000:
        score += 3

    # Liquidity tiers
    if liq >= 2_000_000:
        score += 20
    elif liq >= 1_000_000:
        score += 14
    elif liq >= 500_000:
        score += 9
    elif liq >= 100_000:
        score += 4

    # Confidence from trigger module (0-1)
    score += confidence * 20

    # Longer windows = more trustworthy
    if window in {"3d", "7d", "14d", "30d"}:
        score += 8
    elif window in {"3h", "6h", "24h"}:
        score += 4

    # Near-settled penalty
    if prob is not None:
        if prob <= 2 or prob >= 98:
            score -= 25
        elif prob <= 5 or prob >= 95:
            score -= 12

    return _clamp(score)


def motion_score(delta_points: float | None, window: str, trigger_types: list[str]) -> float:
    """Return 0-100 motion score.

    Based on absolute delta, window, trigger type, and shape.
    """
    delta = abs(delta_points or 0)
    score = min(40, delta * 2.5)

    # Trigger bonuses
    triggers = set(trigger_types or [])
    if "reversal" in triggers:
        score += 15
    if "threshold_crossing" in triggers:
        score += 12
    if "breakout" in triggers:
        score += 12
    if "major_repricing" in triggers:
        score += 10
    if "sustained_grind" in triggers:
        score += 8
    if "velocity_spike" in triggers:
        score += 10

    # Window-specific expectations
    if window in {"5m", "15m", "1h"}:
        if delta >= 10:
            score += 12
        elif delta >= 5:
            score += 6
    elif window in {"3h", "6h", "24h"}:
        if delta >= 15:
            score += 12
        elif delta >= 8:
            score += 6
    elif window in {"3d", "7d"}:
        if delta >= 15:
            score += 14
        elif delta >= 8:
            score += 8
    elif window in {"14d", "30d"}:
        if delta >= 20:
            score += 16
        elif delta >= 10:
            score += 10

    return _clamp(score)


def freshness_label_and_score(
    detected_at: str | None,
    window: str,
) -> tuple[FreshnessLabel, float]:
    """Return (freshness_label, freshness_score_0_100)."""
    age = _parse_age_hours(detected_at)
    if age is None:
        return FreshnessLabel.UNKNOWN, 15.0

    band = "mid"
    if window in {"5m", "15m", "1h"}:
        band = "short"
    elif window in {"3h", "6h", "24h"}:
        band = "mid"
    elif window in {"3d", "7d"}:
        band = "trend"
    elif window in {"14d", "30d"}:
        band = "long"

    # Stricter freshness for short windows; looser for long windows
    if band == "short":
        if age <= 0.25:    # 15 min
            return FreshnessLabel.BREAKING_NOW, 100.0
        if age <= 1:
            return FreshnessLabel.FRESH, 85.0
        if age <= 3:
            return FreshnessLabel.DEVELOPING, 60.0
        if age <= 6:
            return FreshnessLabel.AGING, 35.0
        return FreshnessLabel.STALE, 10.0

    if band == "mid":
        if age <= 1:
            return FreshnessLabel.BREAKING_NOW, 100.0
        if age <= 6:
            return FreshnessLabel.FRESH, 85.0
        if age <= 24:
            return FreshnessLabel.DEVELOPING, 65.0
        if age <= 72:
            return FreshnessLabel.SLOW_BURN, 40.0
        return FreshnessLabel.STALE, 10.0

    if band == "trend":
        if age <= 6:
            return FreshnessLabel.FRESH, 90.0
        if age <= 24:
            return FreshnessLabel.DEVELOPING, 75.0
        if age <= 72:
            return FreshnessLabel.SLOW_BURN, 55.0
        if age <= 168:
            return FreshnessLabel.AGING, 30.0
        return FreshnessLabel.STALE, 10.0

    # long band
    if age <= 24:
        return FreshnessLabel.FRESH, 90.0
    if age <= 72:
        return FreshnessLabel.DEVELOPING, 70.0
    if age <= 168:
        return FreshnessLabel.SLOW_BURN, 50.0
    if age <= 336:
        return FreshnessLabel.AGING, 30.0
    return FreshnessLabel.STALE, 10.0


def compute_layered_scores(
    candidate: dict[str, Any],
    tracker: DuplicationTracker | None = None,
) -> LayeredScores:
    """Compute full LayeredScores for a candidate dict."""
    text = candidate.get("question", "")
    category = candidate.get("category")
    window = candidate.get("dominant_window", "")
    delta = candidate.get("delta_points")
    vol = candidate.get("volume_24h")
    liq = candidate.get("liquidity")
    confidence = candidate.get("confidence") or 0
    prob = candidate.get("current_probability")
    detected_at = candidate.get("detected_at")

    att = attention_score(text, category, vol)
    nar = narrative_score(text, category)
    conv = conviction_score(vol, liq, window, confidence, prob)
    mot = motion_score(delta, window, candidate.get("trigger_types", []))
    fresh_label, fresh = freshness_label_and_score(detected_at, window)
    brand = brand_fit_score(text, category)

    cat_str = str(category or "").upper()
    text_lower = str(text or "").lower()
    is_crypto = cat_str in {"CRYPTO", "CRYPTO_PRICING"} or any(k in text_lower for k in ["bitcoin", "btc", "ethereum", "eth", "solana", "crypto"])

    # 2X Crypto Qualifier / Penalty: Halve motion and attention for crypto so it requires 2X movement
    if is_crypto:
        mot = mot * 0.5
        att = att * 0.6
        brand = brand * 0.6

    # Long-window Political & Geopolitical boost: Ensure high-value 7d/30d political signals qualify
    if cat_str in {"POLITICS", "WORLD", "MACRO"} and window in {"3d", "7d", "14d", "30d"}:
        conv = min(100.0, conv + 15.0)

    # Duplication penalty from tracker if provided
    pen = 0.0
    if tracker is not None:
        pen = tracker.penalty(
            candidate.get("market_id", ""),
            candidate.get("cluster_key", ""),
            candidate.get("narrative_angle", ""),
        )

    return LayeredScores(
        attention=att,
        narrative=nar,
        conviction=conv,
        motion=mot,
        freshness=fresh,
        brand_fit=brand,
        duplication_penalty=pen,
    )


def score_candidate(
    candidate: dict[str, Any],
    tracker: DuplicationTracker | None = None,
) -> dict[str, Any]:
    """Enrich a candidate with layered scores and freshness label."""
    scores = compute_layered_scores(candidate, tracker)
    fresh_label, _ = freshness_label_and_score(
        candidate.get("detected_at"), candidate.get("dominant_window", "")
    )
    enriched = dict(candidate)
    enriched["scores"] = scores.to_dict()
    enriched["freshness_label"] = fresh_label.value
    enriched["editorial_score"] = round(scores.homepage, 2)
    enriched["is_duplicate_suppressed"] = scores.duplication_penalty >= 30
    enriched["topic_class"] = topic_class_for(candidate.get("question", ""), candidate.get("category")).value
    return enriched


def score_candidates(
    candidates: list[dict[str, Any]],
    tracker: DuplicationTracker | None = None,
) -> list[dict[str, Any]]:
    """Score a list of candidates."""
    return [score_candidate(c, tracker) for c in candidates]
