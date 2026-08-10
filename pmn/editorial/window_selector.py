"""PMN dominant window selection.

Groups multiple signals for the same market and chooses one dominant editorial
window, keeping other windows as supporting evidence.
"""

from __future__ import annotations

from typing import Any

from ..signals.delta import WINDOWS

# Window priority order from shortest to longest
_WINDOW_ORDER = ["5m", "15m", "1h", "3h", "6h", "24h", "3d", "7d", "14d", "30d"]

# Window bands and their typical story roles
_SHORT_WINDOWS = {"5m", "15m", "1h"}
_MID_WINDOWS = {"3h", "6h", "24h"}
_TREND_WINDOWS = {"3d", "7d"}
_LONG_WINDOWS = {"14d", "30d"}


def _window_sort_key(window: str) -> int:
    try:
        return _WINDOW_ORDER.index(window)
    except ValueError:
        return 99


def group_signals_by_market(signals: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group raw signals by market_id."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for sig in signals:
        mid = sig.get("market_id")
        if not mid:
            continue
        grouped.setdefault(mid, []).append(sig)
    # Sort each group by window order
    for mid in grouped:
        grouped[mid].sort(key=lambda s: _window_sort_key(s.get("window", "")))
    return grouped


def _abs_delta(sig: dict[str, Any]) -> float:
    try:
        return abs(float(sig.get("delta_points") or 0))
    except Exception:
        return 0.0


def _window_band(window: str) -> str:
    if window in _SHORT_WINDOWS:
        return "short"
    if window in _MID_WINDOWS:
        return "mid"
    if window in _TREND_WINDOWS:
        return "trend"
    if window in _LONG_WINDOWS:
        return "long"
    return "mid"


def _score_window_for_dominance(sig: dict[str, Any]) -> float:
    """Score a window's suitability as the dominant editorial angle."""
    window = sig.get("window", "")
    delta = _abs_delta(sig)
    vol = sig.get("volume_24h") or 0
    liq = sig.get("liquidity") or 0
    trigger = sig.get("trigger_type", "")
    confidence = sig.get("confidence") or 0

    score = 0.0

    # Motion size matters across all windows
    score += min(30, delta * 1.5)

    # Confidence boost
    score += confidence * 15

    # Volume/liquidity conviction
    if vol >= 100_000:
        score += 10
    elif vol >= 10_000:
        score += 5
    if liq >= 500_000:
        score += 8
    elif liq >= 50_000:
        score += 4

    # Trigger type bonuses
    if trigger in {"reversal", "threshold_crossing", "breakout"}:
        score += 12
    elif trigger == "major_repricing":
        score += 8
    elif trigger == "sustained_grind":
        score += 5

    # Window band preference
    band = _window_band(window)
    if band == "short" and delta >= 5:
        score += 8  # sharp short move is newsworthy
    elif band == "mid":
        score += 10  # default best band for stories
    elif band == "trend" and delta >= 8:
        score += 12  # sustained trend can be strong story
    elif band == "long" and delta >= 12:
        score += 14  # long belief shift is valuable when big

    # Long windows should not dominate with tiny moves
    if band in ("trend", "long") and delta < 5:
        score -= 15

    return score


def select_dominant_window(signals_for_market: list[dict[str, Any]]) -> dict[str, Any]:
    """Choose dominant window and return enriched candidate dict.

    Returns a dict with:
        - dominant_signal: the chosen signal
        - dominant_window: chosen window name
        - supporting_windows: list of other window names
        - all_signals: original signals sorted by window
    """
    if not signals_for_market:
        raise ValueError("signals_for_market must not be empty")

    sorted_sigs = sorted(signals_for_market, key=lambda s: _window_sort_key(s.get("window", "")))

    # Pick the highest-scored window
    best = max(sorted_sigs, key=_score_window_for_dominance)
    dominant_window = best.get("window", "")

    supporting = [
        s.get("window")
        for s in sorted_sigs
        if s.get("window") != dominant_window and s.get("window")
    ]

    return {
        "dominant_signal": best,
        "dominant_window": dominant_window,
        "supporting_windows": supporting,
        "all_signals": sorted_sigs,
    }


def merge_deltas_for_candidate(signals_for_market: list[dict[str, Any]]) -> dict[str, float]:
    """Build a map of window -> delta for a market."""
    deltas: dict[str, float] = {}
    for sig in signals_for_market:
        w = sig.get("window")
        if w:
            try:
                deltas[w] = float(sig.get("delta_points") or 0)
            except Exception:
                pass
    return deltas
