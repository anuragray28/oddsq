"""Tests for API static publisher with enriched edge metadata."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.api.schemas import intel_feed_item, live_move_item
from pmn.orchestrator.jobs import job_publish_static_api
from pmn.publish.api_static import _expand_signal, publish_health_api, publish_signals_api
from pmn.storage.db import init_db


class TestApiStaticV2(unittest.TestCase):
    def test_expand_signal_includes_edge_metadata(self):
        signal = {
            "signal_id": "sig_1",
            "market_id": "m1",
            "source": "Polymarket",
            "question": "Trump?",
            "category": "POLITICS",
            "current_probability": 55,
            "previous_probability": 45,
            "delta_points": 10,
            "window": "24h",
            "volume_24h": 500_000,
            "liquidity": 1_000_000,
            "detected_at": "2026-06-04T08:00:00Z",
            "decision_json": json.dumps({
                "attention": 80, "narrative": 70, "conviction": 60,
                "hero_score": 72, "homepage_score": 70,
                "api_score": 65, "live_move_score": 55,
            }),
            "freshness_label": "fresh",
            "route": "homepage",
            "story_type": "live_repricing",
            "lifecycle_status": "published_active",
            "dominant_window": "24h",
            "supporting_windows": ["1h", "7d"],
            "is_duplicate_suppressed": False,
        }
        expanded = _expand_signal(signal)
        self.assertIn("edge", expanded)
        edge = expanded["edge"]
        self.assertEqual(edge["signal_id"], "sig_1")
        self.assertEqual(edge["route"], "homepage")
        self.assertEqual(edge["freshness_label"], "fresh")
        self.assertEqual(edge["dominant_window"], "24h")
        self.assertEqual(edge["supporting_windows"], ["1h", "7d"])
        self.assertIn("scores", edge)
        self.assertEqual(edge["scores"]["attention"], 80)

    def test_expand_signal_polishes_public_copy(self):
        expanded = _expand_signal({
            "signal_id": "sig_2",
            "market_id": "m2",
            "source": "Polymarket",
            "headline": "OpenAI OpenAI IPO odds reprices on prediction markets",
            "question": "Will OpenAI IPO before 2027?",
            "current_probability": 45,
            "previous_probability": 30,
            "delta_points": 15,
            "window": "24h",
            "decision_json": "{}",
        })
        self.assertEqual(expanded["headline"], "OpenAI IPO odds reprice on prediction markets")
        self.assertNotIn("OpenAI OpenAI", expanded["headline"])

    def test_live_and_intel_items_include_canonical_source_metadata(self):
        signal = {
            "signal_id": "sig_meta",
            "market_id": "polymarket:openai-ipo-before-2027",
            "source": "Polymarket",
            "slug": "openai-ipo-before-2027",
            "question": "OpenAI IPO before 2027?",
            "source_url": "https://polymarket.com/event/openai-ipo-before-2027",
            "decision_json": json.dumps({
                "event_id": "123",
                "event_slug": "ipos-before-2027",
                "event_title": "IPOs before 2027",
            }),
        }

        live = live_move_item(signal)
        intel = intel_feed_item(signal)

        for item in (live, intel):
            self.assertEqual(item["eventId"], "123")
            self.assertEqual(item["eventSlug"], "ipos-before-2027")
            self.assertEqual(item["marketSlug"], "openai-ipo-before-2027")
            self.assertEqual(item["sourceContract"], "OpenAI IPO before 2027?")

    def test_publish_stories_api_is_no_longer_a_public_surface(self):
        from pmn.publish.api_static import publish_stories_api

        with tempfile.TemporaryDirectory() as tmp:
            path = publish_stories_api([{"slug": "test"}], out_dir=tmp)
        self.assertIsNone(path)

    def test_publish_signals_api_writes_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            signals = [
                {
                    "signal_id": "sig_1",
                    "market_id": "m1",
                    "source": "Polymarket",
                    "question": "Trump?",
                    "current_probability": 55,
                    "delta_points": 10,
                    "window": "24h",
                    "decision_json": "{}",
                }
            ]
            path = publish_signals_api(signals, out_dir=tmp)
            self.assertTrue(path.exists())
            detail = Path(tmp) / "signals" / "sig_1.json"
            self.assertTrue(detail.exists())
            payload = json.loads(path.read_text())
            self.assertEqual(payload["meta"]["count"], 1)

    def test_publish_signals_api_filters_non_launch_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            signals = [
                {
                    "signal_id": "poly",
                    "market_id": "m1",
                    "source": "Polymarket",
                    "question": "Polymarket?",
                    "current_probability": 55,
                    "delta_points": 10,
                    "window": "24h",
                    "decision_json": "{}",
                },
                {
                    "signal_id": "kalshi",
                    "market_id": "m2",
                    "source": "Kalshi",
                    "question": "Kalshi?",
                    "current_probability": 55,
                    "delta_points": 10,
                    "window": "24h",
                    "decision_json": "{}",
                },
            ]
            path = publish_signals_api(signals, out_dir=tmp)
            payload = json.loads(path.read_text())
            self.assertEqual(payload["meta"]["count"], 1)
            self.assertEqual(payload["signals"][0]["sourceKey"], "polymarket")
            self.assertFalse((Path(tmp) / "signals" / "kalshi.json").exists())

    def test_publish_health_api_filters_disabled_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = publish_health_api(
                [
                    {"source": "polymarket", "status": "healthy", "last_count": 100},
                    {"source": "kalshi", "status": "healthy", "last_count": 1000},
                ],
                out_dir=tmp,
            )
            payload = json.loads(path.read_text())
            self.assertEqual(set(payload["health"].keys()), {"polymarket"})

    def test_job_publish_static_api_exports_active_lifecycle_stories(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pmn.db"
            out_dir = Path(tmp) / "api"
            conn = init_db(db_path)
            try:
                conn.execute(
                    "INSERT INTO markets (market_id, source, slug, question, category, url, first_seen_at, last_seen_at, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "polymarket:openai-ipo",
                        "Polymarket",
                        "will-openai-ipo-before-2027",
                        "Will OpenAI IPO before 2027?",
                        "TECH",
                        "https://polymarket.com/event/will-openai-ipo-before-2027",
                        "2026-06-06T00:00:00Z",
                        "2026-06-06T00:00:00Z",
                        "active",
                    ),
                )
                conn.execute(
                    "INSERT INTO stories (story_id, market_id, slug, headline, published_at, first_published_at, status, story_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "story-1",
                        "polymarket:openai-ipo",
                        "openai-ipo",
                        "OpenAI OpenAI IPO odds reprices on prediction markets",
                        "2026-06-06T00:00:00Z",
                        "2026-06-06T00:00:00Z",
                        "published_active",
                        json.dumps({
                            "story_id": "story-1",
                            "slug": "openai-ipo",
                            "headline": "OpenAI OpenAI IPO odds reprices on prediction markets",
                            "source": "Polymarket",
                        }),
                    ),
                )
                conn.commit()
            finally:
                conn.close()

            old_out = os.environ.get("PMN_API_OUT_DIR")
            os.environ["PMN_API_OUT_DIR"] = str(out_dir)
            try:
                job_publish_static_api({"db_path": str(db_path)})
            finally:
                if old_out is None:
                    os.environ.pop("PMN_API_OUT_DIR", None)
                else:
                    os.environ["PMN_API_OUT_DIR"] = old_out

            # OddsQ no longer publishes a stories.json API surface.
            self.assertFalse((out_dir / "stories.json").exists())

    def test_job_publish_static_api_preserves_complete_staged_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pmn.db"
            out_dir = Path(tmp) / "api"
            out_dir.mkdir()
            conn = init_db(db_path)
            conn.close()
            files = (
                "signals.json",
                "health.json",
                "intel-feed.json",
                "live-moves.json",
            )
            for name in files:
                (out_dir / name).write_text(json.dumps({"sentinel": name}), encoding="utf-8")

            old_out = os.environ.get("PMN_API_OUT_DIR")
            os.environ["PMN_API_OUT_DIR"] = str(out_dir)
            try:
                result = job_publish_static_api({"db_path": str(db_path)})
            finally:
                if old_out is None:
                    os.environ.pop("PMN_API_OUT_DIR", None)
                else:
                    os.environ["PMN_API_OUT_DIR"] = old_out

            self.assertTrue(result["preserved_existing_candidate"])
            for name in files:
                self.assertEqual(
                    json.loads((out_dir / name).read_text(encoding="utf-8")),
                    {"sentinel": name},
                )


if __name__ == "__main__":
    unittest.main()
