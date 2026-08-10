"""Tests for Kalshi parlay/bundle filtering."""

from __future__ import annotations

import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.normalizers.kalshi import is_kalshi_parlay_bundle, normalize_kalshi_market


class TestKalshiFilter(unittest.TestCase):
    def test_parlay_detected(self):
        self.assertTrue(is_kalshi_parlay_bundle("NBA parlay: Lakers and Celtics to win", "NBA-PARLAY-001"))

    def test_multi_leg_detected(self):
        self.assertTrue(is_kalshi_parlay_bundle("Multi-leg bundle for Sunday games", "MULTI-001"))

    def test_combo_detected(self):
        self.assertTrue(is_kalshi_parlay_bundle("Combo bet on finals", "COMBO-001"))

    def test_multiple_vs_detected(self):
        self.assertTrue(is_kalshi_parlay_bundle("Lakers vs Celtics and Yankees vs Red Sox", "SPORTS-001"))

    def test_multiple_sports_detected(self):
        self.assertTrue(is_kalshi_parlay_bundle("NBA finals and NFL opener", "SPORTS-002"))

    def test_clean_market_not_parlay(self):
        self.assertFalse(is_kalshi_parlay_bundle("Will the Fed cut rates in June?", "FED-001"))

    def test_normalize_filters_parlay(self):
        raw = {
            "title": "NBA parlay bundle",
            "ticker": "NBA-PARLAY-001",
            "yes_bid": 50,
            "yes_ask": 52,
            "category": "SPORTS",
        }
        result = normalize_kalshi_market(raw)
        self.assertIsNone(result)

    def test_normalize_keeps_clean_market(self):
        raw = {
            "title": "Will the Fed cut rates in June?",
            "ticker": "FED-001",
            "yes_bid": 45,
            "yes_ask": 47,
            "category": "ECONOMY",
        }
        result = normalize_kalshi_market(raw)
        self.assertIsNotNone(result)
        self.assertEqual(result["source"], "Kalshi")


if __name__ == "__main__":
    unittest.main()
