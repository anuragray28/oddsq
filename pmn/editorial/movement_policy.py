"""Movement thresholds for PMN public and API signal routing.

This module is the product rulebook for what counts as a real belief shift.
It keeps "new to PMN's database" separate from "newsworthy to users".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .windows import OFFICIAL_WINDOWS, WINDOWS


OFFICIAL_PUBLIC_WINDOWS = set(OFFICIAL_WINDOWS)
SHORT_WINDOWS = {"1h", "6h", "24h"}
LONG_WINDOWS = {"7d", "30d"}
SUPPORTED_WINDOWS = OFFICIAL_PUBLIC_WINDOWS

# Kalshi publishes a 24-hour *contract* count, not dollar volume. Its public
# contract therefore has separate floors backed by a freshly fetched resting
# bid book. These values must never be compared to Polymarket's dollar-volume
# thresholds or used to choose a "more liquid" venue.
KALSHI_MIN_CONTRACTS_24H = 500.0
KALSHI_MIN_RESTING_BID_DEPTH_DOLLARS = 1_000.0


@dataclass(frozen=True)
class MovementGate:
    public_delta: float
    strong_delta: float
    min_volume: float
    min_liquidity: float

    @property
    def min_activity(self) -> float:
        """Backward-compatible label for the larger owner money floor."""
        return max(self.min_volume, self.min_liquidity)


@dataclass(frozen=True)
class QualificationDecision:
    qualified: bool
    window: str
    relevant_volume: float
    liquidity: float
    liquidity_required: float
    primary_reason: str
    reason_codes: tuple[str, ...]
    gate_version: str = "owner_public_v2"


WINDOW_GATES: dict[str, MovementGate] = {
    key: MovementGate(
        public_delta=window.public_delta,
        strong_delta=window.strong_delta,
        min_volume=window.min_volume,
        min_liquidity=window.min_liquidity,
    )
    for key, window in WINDOWS.items()
}


def numeric(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def activity_amount(signal: dict[str, Any]) -> float:
    """Return the best available money/activity proxy for a signal."""
    return max(
        numeric(signal.get("volume_24h")),
        numeric(signal.get("volume24h")),
        numeric(signal.get("volume_window")),
        numeric(signal.get("volumeWindow")),
        numeric(signal.get("volumeWindowRaw")),
        numeric(signal.get("volumeRaw")),
        numeric(signal.get("liquidity")),
        numeric(signal.get("liquidityRaw")),
    )


def _gate_volume(signal: dict[str, Any], gate: MovementGate) -> float:
    window = canonical_window(signal)
    base = max(numeric(signal.get("volume_24h")), numeric(signal.get("volume24h")), numeric(signal.get("volumeRaw")))
    if window in LONG_WINDOWS:
        return max(
            base,
            numeric(signal.get("volume_window")),
            numeric(signal.get("volumeWindow")),
            numeric(signal.get("volumeWindowRaw")),
            numeric(signal.get("source_volume_1wk")),
            numeric(signal.get("source_volume_1mo")),
        )
    return base


def relevant_volume(signal: dict[str, Any], gate: MovementGate | None = None) -> float:
    """Return the exact volume used by the public gate for this window."""
    window = canonical_window(signal)
    contract = gate or WINDOW_GATES.get(window)
    if contract is None:
        return 0.0
    if _is_kalshi(signal):
        return _kalshi_contract_activity(signal)
    return _gate_volume(signal, contract)


def _source_key(signal: dict[str, Any]) -> str:
    return str(signal.get("source") or signal.get("source_key") or "polymarket").strip().lower()


def _is_kalshi(signal: dict[str, Any]) -> bool:
    return "kalshi" in _source_key(signal)


def _is_polymarket(signal: dict[str, Any]) -> bool:
    return "poly" in _source_key(signal)


def _kalshi_contract_activity(signal: dict[str, Any]) -> float:
    return max(
        numeric(signal.get("activity_value")),
        numeric(signal.get("activityValue")),
        numeric(signal.get("volume_24h_contracts")),
        numeric(signal.get("contracts_24h")),
    )


def _kalshi_resting_depth(signal: dict[str, Any]) -> float:
    return max(
        numeric(signal.get("top_of_book_depth_dollars")),
        numeric(signal.get("book_depth_dollars")),
        numeric(signal.get("liquidity")),
        numeric(signal.get("liquidityRaw")),
    )


def _kalshi_evidence_is_publicly_verifiable(signal: dict[str, Any]) -> bool:
    """Require the exact source-bound evidence contract before public use."""
    return (
        str(signal.get("activity_unit") or signal.get("activityUnit") or "") == "contracts_24h"
        and str(signal.get("liquidity_unit") or signal.get("liquidityUnit") or "") == "resting_bid_dollars"
        and str(signal.get("evidence_provider") or signal.get("evidenceProvider") or "") == "kalshi_batch_candles"
        and str(signal.get("source_public_contract") or signal.get("sourcePublicContract") or "") == "kalshi_public_v1"
    )


def evaluate_public_qualification(signal: dict[str, Any]) -> QualificationDecision:
    """Evaluate the single owner-approved public movement contract.

    Topic, brand fit, AI output, and routing never participate here. They may
    rank a qualified row but cannot silently remove it from public inventory.
    """
    window = canonical_window(signal)
    gate = WINDOW_GATES.get(window)
    volume = relevant_volume(signal, gate) if gate else 0.0
    liquidity = _kalshi_resting_depth(signal) if _is_kalshi(signal) else max(
        numeric(signal.get("liquidity")), numeric(signal.get("liquidityRaw"))
    )
    liquidity_required = (
        KALSHI_MIN_RESTING_BID_DEPTH_DOLLARS
        if _is_kalshi(signal)
        else max(gate.min_liquidity if gate else 0.0, volume * 0.10)
    )
    reasons: list[str] = []
    if not (_is_polymarket(signal) or _is_kalshi(signal)):
        reasons.append("source_not_polymarket")
    if _is_kalshi(signal) and not _kalshi_evidence_is_publicly_verifiable(signal):
        reasons.append("kalshi_unverified_public_contract")
    if is_first_read(signal):
        reasons.append("first_read_not_movement")
    if not valid_probability_range(signal):
        reasons.append("invalid_probability")
    if gate is None:
        reasons.append("unsupported_window")
    else:
        if abs(numeric(signal.get("delta_points", signal.get("deltaPoints")))) < gate.public_delta:
            reasons.append("below_min_delta")
        if _is_kalshi(signal):
            if volume < KALSHI_MIN_CONTRACTS_24H:
                reasons.append("below_min_contract_activity")
            if liquidity < liquidity_required:
                reasons.append("below_resting_book_depth")
        else:
            if volume < gate.min_volume:
                reasons.append("below_min_volume")
            if liquidity < liquidity_required:
                reasons.append("below_liquidity_ratio")
    qualified = not reasons
    return QualificationDecision(
        qualified=qualified,
        window=window,
        relevant_volume=volume,
        liquidity=liquidity,
        liquidity_required=liquidity_required,
        primary_reason="passed" if qualified else reasons[0],
        reason_codes=tuple(reasons),
    )


def passes_activity_gate(signal: dict[str, Any], gate: MovementGate) -> bool:
    """Owner activity gate: relevant volume AND liquidity must clear the window floor."""
    if _is_kalshi(signal):
        return (
            _kalshi_evidence_is_publicly_verifiable(signal)
            and _kalshi_contract_activity(signal) >= KALSHI_MIN_CONTRACTS_24H
            and _kalshi_resting_depth(signal) >= KALSHI_MIN_RESTING_BID_DEPTH_DOLLARS
        )
    volume = _gate_volume(signal, gate)
    liquidity = max(numeric(signal.get("liquidity")), numeric(signal.get("liquidityRaw")))
    return volume >= gate.min_volume and liquidity >= max(gate.min_liquidity, volume * 0.10)


def valid_probability_range(signal: dict[str, Any]) -> bool:
    """Reject impossible probability math before it reaches public surfaces."""
    for key in ("current_probability", "previous_probability", "probability", "previousProbability"):
        if signal.get(key) is None:
            continue
        value = numeric(signal.get(key))
        if value < 0 or value > 100:
            return False
    return True


def canonical_window(signal: dict[str, Any]) -> str:
    return str(signal.get("dominant_window") or signal.get("window") or "").lower()


def is_first_read(signal: dict[str, Any]) -> bool:
    return str(signal.get("trigger_type") or "") == "new_high_volume_market" or canonical_window(signal) == "new"


def is_public_movement(signal: dict[str, Any]) -> bool:
    """True when a signal can appear in the public newsroom/live surfaces."""
    return evaluate_public_qualification(signal).qualified


def is_strong_movement(signal: dict[str, Any]) -> bool:
    """True when a movement is strong enough for hero/social priority."""
    if is_first_read(signal):
        return False
    if not valid_probability_range(signal):
        return False
    window = canonical_window(signal)
    gate = WINDOW_GATES.get(window)
    if gate is None:
        return False
    if not passes_activity_gate(signal, gate):
        return False
    return abs(numeric(signal.get("delta_points"))) >= gate.strong_delta


def is_api_signal(signal: dict[str, Any]) -> bool:
    """API can include weaker or first-read items, but never totally blind junk."""
    if not valid_probability_range(signal):
        return False
    if is_public_movement(signal):
        return True
    if is_first_read(signal):
        return activity_amount(signal) >= 100_000
    return activity_amount(signal) >= 15_000 and abs(numeric(signal.get("delta_points"))) >= 3.0
