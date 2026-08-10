"""Tests for PMN movement threshold policy."""

from __future__ import annotations

import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.editorial.movement_policy import is_api_signal, is_public_movement, is_strong_movement


class TestMovementPolicy(unittest.TestCase):
    def test_owner_official_windows_use_5_7_10_14_19_thresholds(self):
        cases = {
            "1h": 5.0,
            "6h": 7.0,
            "24h": 10.0,
            "7d": 14.0,
            "30d": 19.0,
        }
        for window, threshold in cases.items():
            with self.subTest(window=window):
                self.assertTrue(is_public_movement({"window": window, "delta_points": threshold, "volume_24h": 1_000_000, "liquidity": 100_000}))
                self.assertTrue(is_public_movement({"window": window, "delta_points": -threshold, "volume_24h": 1_000_000, "liquidity": 100_000}))
                self.assertFalse(is_public_movement({"window": window, "delta_points": threshold - 0.1, "volume_24h": 1_000_000, "liquidity": 100_000}))

    def test_non_owner_windows_do_not_drive_public_sections(self):
        for window in ["3h", "4h", "8h", "12h", "3d", "10d", "15d", "21d"]:
            with self.subTest(window=window):
                self.assertFalse(is_public_movement({"window": window, "delta_points": 50, "volume_24h": 1_000_000, "liquidity": 1_000_000}))

    def test_one_hour_still_needs_owner_activity_floor(self):
        self.assertFalse(is_public_movement({"window": "1h", "delta_points": 8, "volume_24h": 4_999, "liquidity": 10_000}))
        self.assertFalse(is_public_movement({"window": "1h", "delta_points": 8, "volume_24h": 100_000, "liquidity": 499}))
        self.assertTrue(is_public_movement({"window": "1h", "delta_points": 8, "volume_24h": 10_000, "liquidity": 1_000}))

    def test_seven_day_strong_threshold_remains_above_public_threshold(self):
        self.assertTrue(is_public_movement({"window": "7d", "delta_points": 14, "volume_24h": 100_000, "liquidity": 10_000}))
        self.assertTrue(is_strong_movement({"window": "7d", "delta_points": 19, "volume_24h": 100_000, "liquidity": 10_000}))
        self.assertFalse(is_strong_movement({"window": "7d", "delta_points": 18.9, "volume_24h": 100_000, "liquidity": 10_000}))

    def test_first_reads_are_not_public_news(self):
        sig = {"window": "new", "trigger_type": "new_high_volume_market", "liquidity": 2_000_000}
        self.assertFalse(is_public_movement(sig))
        self.assertTrue(is_api_signal(sig))


if __name__ == "__main__":
    unittest.main()
