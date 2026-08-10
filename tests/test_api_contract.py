"""Tests for API product contract."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.api.schemas import intel_feed_item, live_move_item, api_signal_item
from pmn.publish.api_static import publish_intel_feed, publish_live_moves_api


class TestApiContract(unittest.TestCase):
    def test_intel_feed_item_structure(self):
        sig = {
            "signal_id": "sig_1",
            "market_id": "m1",
            "source": "Polymarket",
            "question": "Will Iran ceasefire hold?",
            "category": "WORLD",
            "current_probability": 55,
            "previous_probability": 45,
            "delta_points": 10,
            "window": "24h",
            "volume_24h": 500000,
            "liquidity": 1000000,
            "detected_at": "2026-06-04T08:00:00Z",
            "decision_json": json.dumps({
                "route": "homepage",
                "story_type": "live_repricing",
                "dominant_window": "24h",
                "supporting_windows": ["1h"],
                "scores": {"attention": 80, "hero_score": 72},
            }),
        }
        item = intel_feed_item(sig)
        self.assertEqual(item["signalId"], "sig_1")
        self.assertEqual(item["route"], "homepage")
        self.assertIn("scores", item)
        self.assertIn("suggestedUsage", item)
        self.assertIn("caveat", item)

    def test_api_feed_includes_more_than_homepage(self):
        signals = [
            {"signal_id": "s1", "market_id": "m1", "source": "Poly", "route": "hero", "delta_points": 15, "scores": {"api_score": 80}, "decision_json": "{}"},
            {"signal_id": "s2", "market_id": "m2", "source": "Poly", "route": "api_only", "delta_points": 8, "scores": {"api_score": 60}, "decision_json": "{}"},
            {"signal_id": "s3", "market_id": "m3", "source": "Kalshi", "route": "track_only", "delta_points": 2, "scores": {"api_score": 20}, "decision_json": "{}"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = publish_intel_feed(signals, out_dir=tmp)
            self.assertTrue(path.exists())
            payload = json.loads(path.read_text())
            self.assertGreaterEqual(payload["meta"]["count"], 2)

    def test_live_moves_endpoint(self):
        signals = [
            {"signal_id": "s1", "market_id": "m1", "source": "Poly", "headline": "Iran", "current_probability": 55, "previous_probability": 45, "delta_points": 10, "window": "1h", "volume_24h": 500000, "liquidity": 1000000, "detected_at": "2026-06-04T08:00:00Z"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = publish_live_moves_api(signals, out_dir=tmp)
            self.assertTrue(path.exists())
            payload = json.loads(path.read_text())
            self.assertEqual(payload["meta"]["count"], 1)
            self.assertIn("liveMoves", payload)


if __name__ == "__main__":
    unittest.main()
