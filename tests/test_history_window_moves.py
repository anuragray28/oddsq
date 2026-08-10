"""Tests for HistoryProvider window move methods (Polymarket-local only)."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.storage.db import init_db
from pmn.history.provider import (
    LocalHistoryProvider,
    WINDOW_OFFSETS,
)


class TestHistoryWindowMoves(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.conn = init_db(self.db_path)
        now = datetime.now(timezone.utc)
        # Use generous margins to avoid timing jitter between setup and query
        self.snap_prior = now - timedelta(hours=20)
        self.snap_latest = now - timedelta(hours=2)
        self.conn.execute(
            "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("m1", "Polymarket", "Test?", "active", "2026-05-01T00:00:00Z", now.isoformat().replace("+00:00", "Z")),
        )
        self.conn.execute(
            "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
            ("snap1", "m1", "Polymarket", 45.0, self.snap_prior.isoformat().replace("+00:00", "Z")),
        )
        self.conn.execute(
            "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
            ("snap2", "m1", "Polymarket", 55.0, self.snap_latest.isoformat().replace("+00:00", "Z")),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        os.close(self.db_fd)
        os.unlink(self.db_path)

    def test_get_window_move_24h(self):
        provider = LocalHistoryProvider(self.conn)
        result = provider.get_window_move("m1", "Polymarket", "24h")
        self.assertIsNotNone(result)
        self.assertFalse(result.get("unavailable"))
        self.assertEqual(result["current_probability"], 55.0)
        self.assertEqual(result["prior_probability"], 45.0)
        self.assertEqual(result["delta_points"], 10.0)

    def test_local_window_move_can_use_prior_snapshot_just_before_target(self):
        end = datetime(2026, 6, 21, 5, 20, tzinfo=timezone.utc)
        conn = init_db(":memory:")
        conn.execute(
            "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("near", "Polymarket", "Near target?", "active", "2026-05-01T00:00:00Z", end.isoformat().replace("+00:00", "Z")),
        )
        conn.execute(
            "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
            ("near-prior", "near", "Polymarket", 40.0, (end - timedelta(minutes=73)).isoformat().replace("+00:00", "Z")),
        )
        conn.execute(
            "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
            ("near-latest", "near", "Polymarket", 52.0, end.isoformat().replace("+00:00", "Z")),
        )
        result = LocalHistoryProvider(conn).get_window_move("near", "Polymarket", "1h", end=end)
        self.assertFalse(result.get("unavailable"), result)
        self.assertEqual(result["prior_probability"], 40.0)
        self.assertEqual(result["current_probability"], 52.0)
        conn.close()

    def test_get_window_move_7d_requires_real_window_coverage(self):
        provider = LocalHistoryProvider(self.conn)
        result = provider.get_window_move("m1", "Polymarket", "7d")
        self.assertTrue(result.get("unavailable"))
        self.assertEqual(result["reason"], "insufficient_window_coverage")

    def test_get_many_window_moves(self):
        provider = LocalHistoryProvider(self.conn)
        results = provider.get_many_window_moves("m1", "Polymarket", ["1h", "24h", "7d"])
        self.assertIn("1h", results)
        self.assertIn("24h", results)
        self.assertIn("7d", results)
        # 1h has insufficient history (<2 snapshots in 1h window)
        self.assertTrue(results["1h"].get("unavailable"))
        # 24h has enough coverage; 7d does not.
        self.assertFalse(results["24h"].get("unavailable"))
        self.assertTrue(results["7d"].get("unavailable"))

    def test_window_offsets_cover_official_windows(self):
        """Local provider must support the owner-approved official windows."""
        for w in ("1h", "6h", "24h", "7d", "30d"):
            self.assertIn(w, WINDOW_OFFSETS)
        # 8h is retired; it should not be a required official window.
        self.assertNotIn("8h", WINDOW_OFFSETS)


if __name__ == "__main__":
    unittest.main()
