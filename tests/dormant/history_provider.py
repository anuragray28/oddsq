"""Tests for PMN history/backfill provider layer."""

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
    HeisenbergHistoryProvider,
    LocalHistoryProvider,
    get_history_provider,
)


class TestHistoryProvider(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.conn = init_db(self.db_path)
        # Seed a snapshot
        self.conn.execute(
            "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("m1", "Polymarket", "Test?", "active", "2026-05-01T00:00:00Z", "2026-05-01T00:00:00Z"),
        )
        self.conn.execute(
            "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
            ("snap1", "m1", "Polymarket", 50.0, "2026-05-01T00:00:00Z"),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        os.close(self.db_fd)
        os.unlink(self.db_path)

    def test_local_provider_available(self):
        provider = LocalHistoryProvider(self.conn)
        self.assertTrue(provider.is_available())

    def test_local_provider_fetches_history(self):
        provider = LocalHistoryProvider(self.conn)
        start = datetime(2026, 4, 1, tzinfo=timezone.utc)
        end = datetime(2026, 6, 1, tzinfo=timezone.utc)
        history = provider.fetch_market_history("Polymarket", "m1", start, end)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["probability"], 50.0)

    def test_heisenberg_no_key_graceful(self):
        provider = HeisenbergHistoryProvider(api_key=None)
        self.assertFalse(provider.is_available())
        start = datetime(2026, 4, 1, tzinfo=timezone.utc)
        end = datetime(2026, 6, 1, tzinfo=timezone.utc)
        self.assertEqual(provider.fetch_market_history("Poly", "m1", start, end), [])

    def test_heisenberg_with_key_available(self):
        provider = HeisenbergHistoryProvider(api_key="fake-key")
        self.assertTrue(provider.is_available())

    def test_get_provider_local_fallback(self):
        provider = get_history_provider(self.conn, prefer="local")
        self.assertIsInstance(provider, LocalHistoryProvider)

    def test_get_provider_heisenberg_fallback_when_no_key(self):
        old = os.environ.pop("HEISENBERG_API_KEY", None)
        try:
            provider = get_history_provider(self.conn, prefer="heisenberg")
            self.assertIsInstance(provider, LocalHistoryProvider)
        finally:
            if old:
                os.environ["HEISENBERG_API_KEY"] = old


if __name__ == "__main__":
    unittest.main()
