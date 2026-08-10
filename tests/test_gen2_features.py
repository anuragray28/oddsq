"""Tests for Gen 2 feature extraction."""

from __future__ import annotations

import sqlite3
import unittest
from datetime import datetime, timedelta, timezone

from pmn.storage.db import init_db, utc_now
from pmn.features.market_features import build_market_feature_vector, get_snapshot_history
from pmn.features.trend_features import compute_trend_features
from pmn.features.volume_features import compute_volume_features
from pmn.features.cluster_features import compute_cluster_features


class TestFeatureExtraction(unittest.TestCase):
    def setUp(self):
        self.conn = init_db(":memory:")
        self._seed_data()

    def tearDown(self):
        self.conn.close()

    def _seed_data(self):
        """Seed minimal market + snapshots for testing."""
        now = datetime.now(timezone.utc)
        self.conn.execute(
            "INSERT INTO markets (market_id, source, slug, question, category, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("poly_test", "polymarket", "test-market", "Will BTC hit 100k?", "crypto", utc_now(), utc_now()),
        )
        # Insert snapshots over 48h
        for i in range(49):
            ts = (now - timedelta(hours=48 - i)).isoformat().replace("+00:00", "Z")
            prob = 45.0 + i * 0.5  # steady climb
            vol = 100000 + i * 1000
            liq = 500000 + i * 500
            self.conn.execute(
                "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, volume_24h, liquidity, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"snap_{i}", "poly_test", "polymarket", prob, vol, liq, ts),
            )
        self.conn.commit()

    def test_build_market_feature_vector(self):
        features = build_market_feature_vector(self.conn, "poly_test")
        self.assertEqual(features["market_id"], "poly_test")
        self.assertIn("probability", features)
        self.assertIn("deltas", features)
        self.assertIn("trend", features)
        self.assertIn("volume", features)
        self.assertIn("meta", features)

        # Should have deltas for multiple windows
        self.assertIn("delta_24h", features["deltas"])
        self.assertIn("delta_7d", features["deltas"])

    def test_trend_features(self):
        history = get_snapshot_history(self.conn, "poly_test", hours=168)
        trend = compute_trend_features(history)
        self.assertIn("slope_1h", trend)
        self.assertIn("persistence_score", trend)
        self.assertIn("breakout_30d_high", trend)
        self.assertTrue(trend["breakout_30d_high"])

    def test_volume_features(self):
        history = get_snapshot_history(self.conn, "poly_test", hours=168)
        vol = compute_volume_features(history)
        self.assertIn("volume_24h", vol)
        self.assertIn("volume_zscore_7d", vol)

    def test_cluster_features(self):
        cluster = compute_cluster_features(self.conn, "poly_test", text="Will BTC hit 100k?", category="crypto")
        self.assertEqual(cluster["cluster_key"], "crypto:bitcoin")
        self.assertIn("cluster_market_count", cluster)


if __name__ == "__main__":
    unittest.main()
