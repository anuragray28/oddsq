from __future__ import annotations

import unittest
from datetime import timedelta
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


class TestOfficialWindowsContract(unittest.TestCase):
    def test_owner_contract_has_exact_official_windows_and_thresholds(self):
        from pmn.editorial.windows import OFFICIAL_WINDOWS, WINDOWS

        self.assertEqual(OFFICIAL_WINDOWS, ("1h", "6h", "24h", "7d", "30d"))
        self.assertEqual(tuple(WINDOWS), OFFICIAL_WINDOWS)
        self.assertEqual(WINDOWS["1h"].duration, timedelta(hours=1))
        self.assertEqual(WINDOWS["6h"].duration, timedelta(hours=6))
        self.assertEqual(WINDOWS["24h"].duration, timedelta(hours=24))
        self.assertEqual(WINDOWS["7d"].duration, timedelta(days=7))
        self.assertEqual(WINDOWS["30d"].duration, timedelta(days=30))
        self.assertEqual(WINDOWS["1h"].public_delta, 5.0)
        self.assertEqual(WINDOWS["6h"].public_delta, 7.0)
        self.assertEqual(WINDOWS["24h"].public_delta, 10.0)
        self.assertEqual(WINDOWS["7d"].public_delta, 14.0)
        self.assertEqual(WINDOWS["30d"].public_delta, 19.0)

    def test_active_windows_use_only_official_polymarket_sources(self):
        from pmn.editorial.windows import WINDOWS

        for key in ("7d", "30d"):
            providers = WINDOWS[key].provider_preference
            self.assertIn("polymarket_native", providers)
            self.assertNotIn("heisenberg", providers)
            self.assertNotEqual(providers[0], "local_cache")

    def test_movement_policy_reuses_the_official_contract(self):
        from pmn.editorial.movement_policy import OFFICIAL_PUBLIC_WINDOWS, WINDOW_GATES
        from pmn.editorial.windows import OFFICIAL_WINDOWS, WINDOWS

        self.assertEqual(tuple(WINDOW_GATES), OFFICIAL_WINDOWS)
        self.assertEqual(OFFICIAL_PUBLIC_WINDOWS, set(OFFICIAL_WINDOWS))
        for key in OFFICIAL_WINDOWS:
            self.assertEqual(WINDOW_GATES[key].public_delta, WINDOWS[key].public_delta)
            self.assertEqual(WINDOW_GATES[key].strong_delta, WINDOWS[key].strong_delta)
            self.assertEqual(WINDOW_GATES[key].min_volume, WINDOWS[key].min_volume)
            self.assertEqual(WINDOW_GATES[key].min_liquidity, WINDOWS[key].min_liquidity)

    def test_frontend_contract_uses_the_same_active_windows(self):
        from pmn.publish.frontend_contract import OFFICIAL_WINDOWS as FRONTEND_WINDOWS
        from pmn.editorial.windows import OFFICIAL_WINDOWS

        self.assertEqual(FRONTEND_WINDOWS, OFFICIAL_WINDOWS)

    def test_active_jobs_module_does_not_import_heisenberg_provider(self):
        source = (REPO_ROOT / "pmn" / "orchestrator" / "jobs_gen2.py").read_text(encoding="utf-8")
        prefix = source.split("def job_detect_heisenberg_long_window_signals", 1)[0]
        self.assertNotIn("history.heisenberg_moves import", prefix)
        self.assertNotIn("history.provider import get_history_provider", prefix)

    def test_active_belief_shift_selector_has_no_eight_hour_sql(self):
        source = (REPO_ROOT / "pmn" / "editorial" / "belief_shifts.py").read_text(encoding="utf-8")

        self.assertIn("'6h'", source)
        self.assertNotIn("'8h'", source)


if __name__ == "__main__":
    unittest.main()
