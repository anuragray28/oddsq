"""Tests for Gen 2 signal engine."""

from __future__ import annotations

import sqlite3
import unittest
from datetime import datetime, timedelta, timezone

from pmn.storage.db import init_db, utc_now
from pmn.signals.delta import compute_all_deltas, WINDOWS
from pmn.signals.triggers import detect_triggers, detect_new_high_volume_markets, detect_and_upsert_signals


class TestGen2Signals(unittest.TestCase):
    def setUp(self):
        self.conn = init_db(":memory:")
        self._seed_data()

    def tearDown(self):
        self.conn.close()

    def _seed_data(self):
        now = datetime.now(timezone.utc)
        self.conn.execute(
            "INSERT INTO markets (market_id, source, slug, question, category, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("poly_test", "polymarket", "test-market", "Will BTC hit 100k?", "crypto", utc_now(), utc_now()),
        )
        # Seed with a big 24h move
        for i, (hours_ago, prob, vol) in enumerate([
            (48, 30.0, 100000),
            (24, 35.0, 150000),
            (1, 50.0, 500000),
            (0, 55.0, 600000),
        ]):
            ts = (now - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")
            self.conn.execute(
                "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, volume_24h, liquidity, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"snap_{i}", "poly_test", "polymarket", prob, vol, 500000, ts),
            )
        self.conn.commit()

    def test_all_windows_present(self):
        self.assertIn("5m", WINDOWS)
        self.assertIn("3d", WINDOWS)
        self.assertIn("30d", WINDOWS)

    def test_compute_all_deltas(self):
        deltas = compute_all_deltas(self.conn)
        self.assertTrue(len(deltas) > 0)
        windows_found = {d["window"] for d in deltas}
        self.assertIn("24h", windows_found)

    def test_detect_triggers(self):
        deltas = compute_all_deltas(self.conn)
        signals = detect_triggers(deltas, conn=self.conn)
        self.assertTrue(len(signals) > 0)
        # Should detect major repricing (25pt move over ~48h)
        types = {s["trigger_type"] for s in signals}
        self.assertIn("major_repricing", types)

    def test_detect_and_upsert(self):
        count_signals, count_new = detect_and_upsert_signals(self.conn)
        self.assertGreaterEqual(count_signals, 1)
        # Verify signals were written
        rows = self.conn.execute("SELECT * FROM signals").fetchall()
        self.assertEqual(len(rows), count_signals + count_new)


if __name__ == "__main__":
    unittest.main()
