import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pmn.editorial.movement_policy import evaluate_public_qualification
from pmn.orchestrator.locks import acquire_lock, release_lock


REPO_ROOT = Path(__file__).resolve().parents[1]


class HardInfraContractTests(unittest.TestCase):
    def test_hourly_timer_is_seeded_and_tracks_cycle_activation(self):
        timer = (REPO_ROOT / "ops" / "systemd" / "pmn-cycle.timer").read_text(encoding="utf-8")
        self.assertIn("OnActiveSec=1h", timer)
        self.assertIn("OnUnitActiveSec=1h", timer)
        self.assertIn("Unit=pmn-cycle.service", timer)
        self.assertNotIn("OnCalendar=hourly", timer)
        self.assertNotIn("OnBootSec=", timer)

    def test_telegram_timer_has_a_seed_and_post_dispatch_cadence(self):
        timer = (REPO_ROOT / "ops" / "systemd" / "oddsq-telegram-dispatch.timer").read_text(encoding="utf-8")
        self.assertIn("OnActiveSec=5min", timer)
        self.assertIn("OnUnitInactiveSec=5min", timer)
        self.assertIn("Unit=oddsq-telegram-dispatch.service", timer)
        self.assertNotIn("OnBootSec=", timer)

    def test_owner_gate_uses_window_volume_and_ten_percent_liquidity(self):
        decision = evaluate_public_qualification({
            "source": "Polymarket",
            "window": "30d",
            "delta_points": 24,
            "current_probability": 60,
            "previous_probability": 36,
            "volume_24h": 4_000,
            "volume_window": 120_000,
            "liquidity": 12_000,
        })
        self.assertTrue(decision.qualified)
        self.assertEqual(decision.relevant_volume, 120_000)
        self.assertEqual(decision.liquidity_required, 12_000)

    def test_owner_gate_rejects_liquidity_below_actual_volume_ratio(self):
        decision = evaluate_public_qualification({
            "source": "Polymarket",
            "window": "1h",
            "delta_points": 6,
            "current_probability": 55,
            "previous_probability": 49,
            "volume_24h": 20_000,
            "liquidity": 1_999,
        })
        self.assertFalse(decision.qualified)
        self.assertIn("below_liquidity_ratio", decision.reason_codes)

    def test_live_lock_is_never_stolen_only_because_it_is_old(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "pmn.lock"
            lock_path.write_text(str(os.getpid()), encoding="utf-8")
            old = 1_600_000_000
            os.utime(lock_path, (old, old))
            with patch("pmn.orchestrator.locks._lock_path", return_value=lock_path):
                self.assertFalse(acquire_lock())

    def test_release_does_not_remove_another_process_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "pmn.lock"
            lock_path.write_text(str(os.getpid() + 10_000), encoding="utf-8")
            with patch("pmn.orchestrator.locks._lock_path", return_value=lock_path):
                release_lock()
            self.assertTrue(lock_path.exists())


if __name__ == "__main__":
    unittest.main()
