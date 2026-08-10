"""Long-window movement scanning through Heisenberg.

This module is intentionally narrow: PMN uses local snapshots for intraday
signals and asks Heisenberg only for older windows. That keeps storage small
while still allowing real 3d/7d/15d/30d headlines.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from pmn.editorial.movement_policy import WINDOW_GATES, is_public_movement

from .heisenberg import HeisenbergAPIError
from .provider import HEISENBERG_REQUIRED_WINDOWS, HistoryProvider


DEFAULT_LONG_WINDOWS = ["1h", "8h", "24h", "7d", "30d"]


@dataclass(frozen=True)
class LongWindowCandidate:
    market_id: str
    source: str
    window: str
    current_probability: float
    previous_probability: float
    delta_points: float
    volume_24h: float | None
    volume_window: float | None
    liquidity: float | None
    history_provider: str
    coverage_ratio: float | None = None

    def as_signal_stub(self) -> dict[str, Any]:
        return {
            "market_id": self.market_id,
            "source": self.source,
            "window": self.window,
            "current_probability": self.current_probability,
            "previous_probability": self.previous_probability,
            "delta_points": self.delta_points,
            "volume_24h": self.volume_24h,
            "volume_window": self.volume_window,
            "liquidity": self.liquidity,
            "trigger_type": "long_window_repricing",
            "history_provider": self.history_provider,
            "coverage_ratio": self.coverage_ratio,
        }


def scan_long_window_candidates(
    provider: HistoryProvider,
    markets: Iterable[dict[str, Any]],
    windows: list[str] | None = None,
) -> list[LongWindowCandidate]:
    """Return public-worthy long-window movement candidates.

    `markets` should be lightweight rows from PMN's `markets` table. This
    function does not fetch entire catalogs; it only checks markets PMN already
    considers relevant enough to track.
    """
    wanted = [w for w in (windows or DEFAULT_LONG_WINDOWS) if w in HEISENBERG_REQUIRED_WINDOWS]
    candidates: list[LongWindowCandidate] = []
    for market in markets:
        market_id = str(market.get("market_id") or "")
        source = str(market.get("source") or "")
        if not market_id or not source:
            continue
        for window in wanted:
            try:
                move = provider.get_window_move(market_id, source, window)
            except HeisenbergAPIError:
                continue
            if not move or move.get("unavailable"):
                continue
            gate = WINDOW_GATES[window]
            liquidity = _safe_float(move.get("liquidity"))
            volume_24h = _safe_float(move.get("volume_24h"))
            volume_window = _safe_float(move.get("volume_window") or move.get("window_volume"))
            activity = max(volume_window or 0.0, volume_24h or 0.0, liquidity or 0.0)
            signal = {
                "window": window,
                "delta_points": move.get("delta_points"),
                "liquidity": liquidity,
                "volume_24h": volume_24h,
                "volume_window": volume_window,
                "trigger_type": "long_window_repricing",
            }
            if activity < gate.min_activity or not is_public_movement(signal):
                continue
            candidates.append(
                LongWindowCandidate(
                    market_id=market_id,
                    source=source,
                    window=window,
                    current_probability=float(move["current_probability"]),
                    previous_probability=float(move["prior_probability"]),
                    delta_points=float(move["delta_points"]),
                    volume_24h=volume_24h,
                    volume_window=volume_window,
                    liquidity=liquidity,
                    history_provider=str(move.get("history_provider") or "heisenberg"),
                    coverage_ratio=_safe_float(move.get("coverage_ratio") or move.get("history_coverage_pct")),
                )
            )
    return sorted(candidates, key=lambda c: (abs(c.delta_points), c.volume_window or c.volume_24h or 0.0), reverse=True)


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
