"""Tests for strict section allocator."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.editorial.allocator import allocate_sections


class TestAllocator(unittest.TestCase):
    def test_no_duplicate_markets_on_homepage(self):
        candidates = [
            {"market_id": "m1", "cluster_key": "geo:iran", "route": "hero", "delta_points": 12, "dominant_window": "24h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 80, "homepage_score": 70, "live_move_score": 60, "api_score": 50}, "is_duplicate_suppressed": False},
            {"market_id": "m2", "cluster_key": "geo:iran", "route": "homepage", "delta_points": 8, "dominant_window": "24h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 50, "homepage_score": 60, "live_move_score": 55, "api_score": 50}, "is_duplicate_suppressed": False},
            {"market_id": "m3", "cluster_key": "macro:fed", "route": "homepage", "delta_points": 15, "dominant_window": "24h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 60, "homepage_score": 65, "live_move_score": 50, "api_score": 55}, "is_duplicate_suppressed": False},
        ]
        result = allocate_sections(candidates)
        hero_ids = {c["market_id"] for c in result["hero"]}
        homepage_ids = {c["market_id"] for c in result["homepage"]}
        self.assertNotIn("m2", homepage_ids)  # same cluster as hero
        self.assertIn("m3", homepage_ids)

    def test_weak_threshold_crossings_excluded_from_homepage(self):
        candidates = [
            {"market_id": "m1", "cluster_key": "geo:iran", "route": "homepage", "delta_points": 2, "dominant_window": "1h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 30, "homepage_score": 40, "live_move_score": 20, "api_score": 30}, "is_duplicate_suppressed": False},
            {"market_id": "m2", "cluster_key": "macro:fed", "route": "homepage", "delta_points": 12, "dominant_window": "24h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 60, "homepage_score": 65, "live_move_score": 50, "api_score": 55}, "is_duplicate_suppressed": False},
        ]
        result = allocate_sections(candidates)
        homepage_ids = {c["market_id"] for c in result["homepage"]}
        self.assertNotIn("m1", homepage_ids)
        self.assertIn("m2", homepage_ids)

    def test_five_pt_moves_appear_in_live(self):
        candidates = [
            {"market_id": "m1", "cluster_key": "geo:iran", "route": "live_move", "delta_points": 5, "dominant_window": "1h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 30, "homepage_score": 40, "live_move_score": 60, "api_score": 50}, "is_duplicate_suppressed": False},
            {"market_id": "m2", "cluster_key": "macro:fed", "route": "live_move", "delta_points": 3, "dominant_window": "1h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 20, "homepage_score": 30, "live_move_score": 40, "api_score": 35}, "is_duplicate_suppressed": False},
        ]
        result = allocate_sections(candidates)
        live_ids = {c["market_id"] for c in result["live_moves"]}
        self.assertIn("m1", live_ids)
        self.assertNotIn("m2", live_ids)

    def test_ten_pt_priority(self):
        candidates = [
            {"market_id": "m1", "cluster_key": "geo:iran", "route": "homepage", "delta_points": 10, "dominant_window": "24h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 50, "homepage_score": 55, "live_move_score": 50, "api_score": 50}, "is_duplicate_suppressed": False},
            {"market_id": "m2", "cluster_key": "macro:fed", "route": "homepage", "delta_points": 6, "dominant_window": "24h", "volume_24h": 100_000, "liquidity": 80_000, "scores": {"hero_score": 50, "homepage_score": 60, "live_move_score": 50, "api_score": 55}, "is_duplicate_suppressed": False},
        ]
        result = allocate_sections(candidates)
        homepage = result["homepage"]
        self.assertEqual(homepage[0]["market_id"], "m1")

    def test_decision_json_db_rows_are_allocated(self):
        candidates = [
            {
                "market_id": "m1",
                "cluster_key": "tech:waymo",
                "delta_points": 8,
                "volume_24h": 100_000, "liquidity": 80_000,
                "window": "1h",
                "decision_json": json.dumps({
                    "route": "live_move",
                    "dominant_window": "1h",
                    "scores": {
                        "hero_score": 40,
                        "homepage_score": 55,
                        "live_move_score": 75,
                        "api_score": 65,
                    },
                }),
            },
            {
                "market_id": "m2",
                "cluster_key": "geo:iran",
                "delta_points": 12,
                "volume_24h": 100_000, "liquidity": 80_000,
                "window": "24h",
                "decision_json": json.dumps({
                    "route": "homepage",
                    "dominant_window": "24h",
                    "hero_score": 65,
                    "homepage_score": 70,
                    "live_move_score": 55,
                    "api_score": 60,
                }),
            },
        ]
        result = allocate_sections(candidates)
        self.assertEqual([c["market_id"] for c in result["live_moves"]], ["m1"])
        self.assertEqual([c["market_id"] for c in result["homepage"]], ["m2"])


if __name__ == "__main__":
    unittest.main()
