"""Owner-approved official PMN market-intel window contract.

This module is the single cheap source of truth for public movement windows,
thresholds, provider preference, display order, and freshness weighting. It is
kept independent of movement_policy so lower-level lifecycle code can import it
without circular policy dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True)
class OfficialWindow:
    key: str
    duration: timedelta
    public_delta: float
    strong_delta: float
    min_volume: float
    min_liquidity: float
    provider_preference: tuple[str, ...]
    display_order: int
    freshness_bonus: float


OFFICIAL_WINDOWS: tuple[str, ...] = ("1h", "6h", "24h", "7d", "30d")

WINDOWS: dict[str, OfficialWindow] = {
    "1h": OfficialWindow(
        "1h", timedelta(hours=1), 5.0, 10.0, 10_000.0, 1_000.0,
        ("polymarket_native", "local_cache"), 1, 50.0,
    ),
    "6h": OfficialWindow(
        "6h", timedelta(hours=6), 7.0, 12.0, 15_000.0, 1_500.0,
        ("polymarket_clob_history",), 2, 40.0,
    ),
    "24h": OfficialWindow(
        "24h", timedelta(hours=24), 10.0, 15.0, 25_000.0, 2_500.0,
        ("polymarket_native", "local_cache"), 3, 30.0,
    ),
    "7d": OfficialWindow(
        "7d", timedelta(days=7), 14.0, 19.0, 50_000.0, 5_000.0,
        ("polymarket_native", "local_cache"), 4, 15.0,
    ),
    "30d": OfficialWindow(
        "30d", timedelta(days=30), 19.0, 25.0, 100_000.0, 10_000.0,
        ("polymarket_native", "local_cache"), 5, 5.0,
    ),
}


def official_window_keys() -> tuple[str, ...]:
    return OFFICIAL_WINDOWS


def window_duration_map() -> dict[str, timedelta]:
    return {key: WINDOWS[key].duration for key in OFFICIAL_WINDOWS}
