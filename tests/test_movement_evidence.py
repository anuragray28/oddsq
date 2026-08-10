import sqlite3
import unittest

from pmn.storage.db import execute_schema
from pmn.storage.movement_evidence import build_movement_evidence, upsert_movement_evidence


class MovementEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        execute_schema(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_build_evidence_keeps_window_volume_separate_from_24h_volume(self):
        evidence = build_movement_evidence(
            {
                "market_id": "polymarket:btc-55k",
                "event_id": "evt-btc",
                "window": "30d",
                "current_probability": 39,
                "previous_probability": 19,
                "delta_points": 20,
                "volume_24h": 50_000,
                "volume_window": 450_000,
                "liquidity": 100_000,
                "history_provider": "heisenberg",
                "coverage_ratio": 0.93,
            },
            checked_at="2026-06-13T00:00:00Z",
        )

        self.assertEqual(evidence["volume_24h"], 50_000)
        self.assertEqual(evidence["volume_window"], 450_000)
        self.assertEqual(evidence["provider"], "heisenberg")
        self.assertEqual(evidence["coverage_ratio"], 0.93)

    def test_upsert_evidence_persists_public_claim_proof(self):
        upsert_movement_evidence(
            self.conn,
            {
                "market_id": "polymarket:btc-55k",
                "event_id": "evt-btc",
                "window": "30d",
                "current_probability": 39,
                "prior_probability": 19,
                "delta_points": 20,
                "volume_24h": 50_000,
                "volume_window": 450_000,
                "liquidity": 100_000,
                "history_provider": "heisenberg",
            },
            checked_at="2026-06-13T00:00:00Z",
        )
        row = self.conn.execute("SELECT * FROM movement_evidence WHERE market_id = ?", ("polymarket:btc-55k",)).fetchone()
        self.assertEqual(row["window"], "30d")
        self.assertEqual(row["volume_24h"], 50_000)
        self.assertEqual(row["volume_window"], 450_000)
        self.assertEqual(row["provider"], "heisenberg")


if __name__ == "__main__":
    unittest.main()
