from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pmn.operator.operations_tracker import build_operations_status, write_operations_status


class OperationsTrackerTests(unittest.TestCase):
    def _connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE market_current_state (
                market_id TEXT PRIMARY KEY,
                probability REAL,
                observed_at TEXT
            );
            CREATE TABLE market_snapshots (
                market_id TEXT,
                probability REAL,
                observed_at TEXT
            );
            """
        )
        return conn

    def _write_home(self, root: Path) -> None:
        home = root / "frontend" / "v2" / "home.json"
        home.parent.mkdir(parents=True)
        home.write_text(json.dumps({
            "generatedAt": "2026-07-29T04:00:00Z",
            "lead": {
                "marketId": "polymarket:one",
                "currentProbability": 55,
                "evidenceObservedAt": "2026-07-29T04:00:00Z",
                "relatedMarkets": [{"marketId": "polymarket:related", "currentProbability": 42}],
            },
            "assetPredictions": [{
                "marketId": "polymarket:direct-event-snapshot",
                "probability": 44,
            }],
            "windowSections": {"1h": [], "6h": [], "24h": [], "7d": [], "30d": []},
        }), encoding="utf-8")

    def test_truth_check_prefers_hot_current_state_over_archive_snapshot(self):
        conn = self._connection()
        try:
            conn.execute(
                "INSERT INTO market_current_state VALUES (?, ?, ?)",
                ("polymarket:one", 55, "2026-07-29T04:00:00Z"),
            )
            conn.execute(
                "INSERT INTO market_snapshots VALUES (?, ?, ?)",
                ("polymarket:one", 42, "2026-07-29T03:00:00Z"),
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self._write_home(root)
                status = build_operations_status(conn, root)
        finally:
            conn.close()
        truth = status["public"]["probability_truth_check"]
        self.assertEqual(truth["mismatch_count"], 0)
        self.assertEqual(truth["checked_markets"], 1)
        self.assertEqual(truth["current_state_rows"], 1)
        self.assertEqual(truth["missing_current_values"], 0)
        self.assertEqual(truth["separately_refreshed_asset_items"], 1)
        self.assertEqual(status["source"]["snapshot_source"], "market_current_state")

    def test_truth_check_does_not_compare_new_public_evidence_to_older_state(self):
        conn = self._connection()
        try:
            conn.execute(
                "INSERT INTO market_current_state VALUES (?, ?, ?)",
                ("polymarket:one", 55, "2026-07-29T04:00:00Z"),
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self._write_home(root)
                home_path = root / "frontend" / "v2" / "home.json"
                home = json.loads(home_path.read_text(encoding="utf-8"))
                home["lead"]["currentProbability"] = 63
                home["lead"]["evidenceObservedAt"] = "2026-07-29T04:20:00Z"
                home_path.write_text(json.dumps(home), encoding="utf-8")
                status = build_operations_status(conn, root)
        finally:
            conn.close()
        truth = status["public"]["probability_truth_check"]
        self.assertEqual(truth["mismatch_count"], 0)
        self.assertEqual(truth["public_evidence_newer_than_state_count"], 1)

    def test_truth_check_still_flags_newer_state_that_differs_from_public_card(self):
        conn = self._connection()
        try:
            conn.execute(
                "INSERT INTO market_current_state VALUES (?, ?, ?)",
                ("polymarket:one", 63, "2026-07-29T04:20:00Z"),
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self._write_home(root)
                status = build_operations_status(conn, root)
        finally:
            conn.close()
        truth = status["public"]["probability_truth_check"]
        self.assertEqual(truth["mismatch_count"], 1)
        self.assertEqual(truth["mismatches"][0]["market_id"], "polymarket:one")

    def test_tracker_uses_current_edition_before_stale_root_output(self):
        conn = self._connection()
        try:
            conn.execute(
                "INSERT INTO market_current_state VALUES (?, ?, ?)",
                ("polymarket:one", 55, "2026-07-29T04:00:00Z"),
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self._write_home(root)
                root_home = root / "frontend" / "v2" / "home.json"
                stale = json.loads(root_home.read_text(encoding="utf-8"))
                stale["lead"]["currentProbability"] = 10
                root_home.write_text(json.dumps(stale), encoding="utf-8")
                self._write_home(root / "current")
                status = build_operations_status(conn, root)
        finally:
            conn.close()
        self.assertEqual(status["public"]["probability_truth_check"]["mismatch_count"], 0)

    def test_write_status_emits_canonical_candidate_health(self):
        conn = self._connection()
        try:
            conn.execute(
                "INSERT INTO market_current_state VALUES (?, ?, ?)",
                ("polymarket:one", 55, "2026-07-29T04:00:00Z"),
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self._write_home(root)
                write_operations_status(
                    conn,
                    root,
                    cycle_results={
                        "_cycle_id": "20260729T040000Z",
                        "_edition_id": "20260729T040000Z",
                        "public_qa": {"status": "pass", "safe_to_publish": "yes"},
                    },
                    docs_dir=root / "docs",
                )
                health = json.loads((root / "operator" / "current_health.json").read_text(encoding="utf-8"))
        finally:
            conn.close()
        self.assertEqual(health["edition_id"], "20260729T040000Z")
        self.assertEqual(health["publication_gate"], "shadow")
        self.assertEqual(health["probability_truth"]["mismatch_count"], 0)


if __name__ == "__main__":
    unittest.main()
