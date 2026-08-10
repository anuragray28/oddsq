"""Tests for Heisenberg long-window movement scanning."""

from __future__ import annotations

import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.history.heisenberg_moves import scan_long_window_candidates


class StubProvider:
    def __init__(self, moves):
        self.moves = moves

    def is_available(self):
        return True

    def fetch_market_history(self, source, market_id, start, end):
        return []

    def get_window_move(self, market_id, source, window):
        return self.moves.get((market_id, window), {"unavailable": True, "reason": "missing"})


class TestHeisenbergMoves(unittest.TestCase):
    def test_scan_keeps_only_public_long_window_moves(self):
        provider = StubProvider({
            ("m1", "7d"): {
                "current_probability": 61,
                "prior_probability": 49,
                "delta_points": 14,
                "window": "7d",
                "liquidity": 50000,
                "volume_24h": 50000,
                "history_provider": "heisenberg",
            },
            ("m2", "7d"): {
                "current_probability": 52,
                "prior_probability": 48,
                "delta_points": 4,
                "window": "7d",
                "liquidity": 100000,
                "volume_24h": 100000,
                "history_provider": "heisenberg",
            },
        })
        results = scan_long_window_candidates(
            provider,
            [{"market_id": "m1", "source": "Polymarket"}, {"market_id": "m2", "source": "Polymarket"}],
            windows=["7d"],
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].market_id, "m1")
        self.assertEqual(results[0].as_signal_stub()["trigger_type"], "long_window_repricing")


if __name__ == "__main__":
    unittest.main()
