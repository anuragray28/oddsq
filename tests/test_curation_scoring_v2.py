"""Tests for Gen2 curation scoring: backward compatibility + layered scores."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.curation.scoring import _score_single, update_signal_scores_in_db


class DummyRow:
    """Minimal sqlite3.Row-like object for _score_single tests."""

    def __init__(self, data: dict):
        self._data = data

    def __getitem__(self, key):
        return self._data.get(key)

    def keys(self):
        return self._data.keys()

    def __iter__(self):
        return iter(self._data)

    def __contains__(self, key):
        return key in self._data


class TestCurationScoringV2(unittest.TestCase):
    def test_score_single_preserves_legacy_fields(self):
        row = DummyRow({
            "signal_id": "sig_1",
            "market_id": "m1",
            "question": "Trump election odds",
            "category": "POLITICS",
            "delta_points": 10,
            "volume_24h": 500_000,
            "liquidity": 1_000_000,
            "current_probability": 55,
            "detected_at": "2026-06-04T08:00:00Z",
            "updated_at": "2026-06-04T08:00:00Z",
            "window": "24h",
            "trigger_type": "major_repricing",
        })
        scored = _score_single(row)
        self.assertIn("signal_id", scored)
        self.assertIn("score", scored)
        self.assertIn("breakdown", scored)
        self.assertIn("cluster_key", scored)
        # Legacy score still computed
        self.assertGreaterEqual(scored["score"], 0)
        self.assertLessEqual(scored["score"], 100)

    def test_score_single_adds_layered_scores(self):
        row = DummyRow({
            "signal_id": "sig_1",
            "market_id": "m1",
            "question": "Trump election odds",
            "category": "POLITICS",
            "delta_points": 10,
            "volume_24h": 500_000,
            "liquidity": 1_000_000,
            "current_probability": 55,
            "detected_at": "2026-06-04T08:00:00Z",
            "updated_at": "2026-06-04T08:00:00Z",
            "window": "24h",
            "trigger_type": "major_repricing",
        })
        scored = _score_single(row)
        self.assertIn("layered_scores", scored)
        ls = scored["layered_scores"]
        for key in ["attention", "narrative", "conviction", "motion", "freshness", "brand_fit",
                    "hero_score", "homepage_score", "brief_score", "live_move_score", "api_score", "edge_score"]:
            self.assertIn(key, ls)

    def test_score_single_exposes_surface_scores(self):
        row = DummyRow({
            "signal_id": "sig_1",
            "market_id": "m1",
            "question": "Trump election odds",
            "category": "POLITICS",
            "delta_points": 10,
            "volume_24h": 500_000,
            "liquidity": 1_000_000,
            "current_probability": 55,
            "detected_at": "2026-06-04T08:00:00Z",
            "updated_at": "2026-06-04T08:00:00Z",
            "window": "24h",
            "trigger_type": "major_repricing",
        })
        scored = _score_single(row)
        self.assertIn("hero_score", scored)
        self.assertIn("homepage_score", scored)
        self.assertIn("api_score", scored)

    def test_update_signal_scores_in_db_writes_decision_json(self):
        db_fd, db_path = tempfile.mkstemp(suffix=".db")
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("""
                CREATE TABLE signals (
                    signal_id TEXT PRIMARY KEY,
                    market_id TEXT,
                    editorial_score REAL,
                    cluster_key TEXT,
                    decision_json TEXT
                )
            """)
            conn.execute(
                "INSERT INTO signals (signal_id, market_id) VALUES (?, ?)",
                ("sig_1", "m1"),
            )
            conn.commit()

            scored = [{
                "signal_id": "sig_1",
                "score": 75.0,
                "cluster_key": "politics:us",
                "breakdown": {
                    "layered_scores": {
                        "attention": 80, "narrative": 70, "conviction": 60,
                        "hero_score": 72, "homepage_score": 70,
                    }
                },
            }]
            updated = update_signal_scores_in_db(conn, scored)
            self.assertEqual(updated, 1)

            row = conn.execute("SELECT * FROM signals WHERE signal_id = ?", ("sig_1",)).fetchone()
            self.assertEqual(row["editorial_score"], 75.0)
            self.assertEqual(row["cluster_key"], "politics:us")
            decision = json.loads(row["decision_json"])
            self.assertIn("attention", decision)
            self.assertEqual(decision["attention"], 80)
            conn.close()
        finally:
            os.close(db_fd)
            os.unlink(db_path)


if __name__ == "__main__":
    unittest.main()
