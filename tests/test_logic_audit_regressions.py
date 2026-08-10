from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pmn.editorial.allocator import allocate_sections
from pmn.engine.event_thinking import apply_event_decisions_to_signals, build_event_packets
from pmn.operator.logic_audit import build_logic_audit_baseline
from pmn.operator.public_qa import run_public_qa
from pmn.publish import stories as story_publish
from pmn.reporter.hermes_engine import HermesWriter
from pmn.storage.db import execute_schema


class LogicAuditRegressionTests(unittest.TestCase):
    def _candidate(self, idx: int, *, cluster: str = "geo:iran", score: float = 90.0) -> dict:
        return {
            "signal_id": f"sig-{idx}",
            "market_id": f"polymarket:iran-{idx}",
            "question": f"Will US-Iran nuclear-deal branch {idx} happen?",
            "headline": f"US-Iran nuclear-deal branch {idx} odds jump",
            "route": "homepage",
            "cluster_key": cluster,
            "scores": {"homepage_score": score - idx, "hero_score": score - idx, "live_move_score": 40, "api_score": 40},
            "current_probability": 80,
            "previous_probability": 60,
            "delta_points": 20,
            "dominant_window": "24h",
            "window": "24h",
            "volume_24h": 250_000,
            "liquidity": 100_000,
            "confidence": 0.8,
            "trigger_type": "major_repricing",
            "topic_class": "core",
        }

    def _valid_home_payload(self) -> dict:
        lead = {
            "headline": "US-Iran nuclear deal odds jump",
            "question": "Will there be a US-Iran nuclear deal before 2027?",
            "sourceUrl": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
            "storyUrl": "stories/us-iran-nuclear-deal-before-2027.html",
            "marketId": "polymarket:iran-main",
            "eventId": "iran-event",
            "eventSlug": "us-iran-nuclear-deal-before-2027",
            "probability": 88,
            "previousProbability": 73,
            "deltaPoints": 15,
            "window": "3d",
            "volumeRaw": 250_000,
            "liquidityRaw": 100_000,
            "tickerLabel": "Iran deal odds jump",
        }
        asset = dict(lead, hasStory=False, storyUrl=None)
        return {
            "lead": lead,
            "breaking": [dict(lead, marketId="polymarket:iran-2", storyUrl="stories/iran-2.html")],
            "trending": [dict(lead, marketId="polymarket:iran-3", storyUrl="stories/iran-3.html")],
            "assetPredictions": [
                dict(asset, marketId="polymarket:btc", headline="BTC $100K odds rise", sourceUrl="https://polymarket.com/event/btc"),
                dict(asset, marketId="polymarket:eth", headline="ETH $5K odds rise", sourceUrl="https://polymarket.com/event/eth"),
                dict(asset, marketId="polymarket:sol", headline="SOL $300 odds rise", sourceUrl="https://polymarket.com/event/sol"),
                dict(asset, marketId="polymarket:xrp", headline="XRP $1 odds rise", sourceUrl="https://polymarket.com/event/xrp"),
            ],
            "signals": [],
        }

    def test_allocator_does_not_cluster_cap_distinct_homepage_markets(self):
        allocated = allocate_sections([self._candidate(i) for i in range(6)])
        homepage_markets = [row.get("market_id") for row in allocated["homepage"]]
        self.assertEqual(len(homepage_markets), len(set(homepage_markets)))
        self.assertGreaterEqual(len(homepage_markets), 5)

    def test_logic_audit_baseline_counts_public_quality_risks(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "frontend" / "v2").mkdir(parents=True)
            (out / "api" / "v1").mkdir(parents=True)
            (out / "operator").mkdir(parents=True)
            payload = self._valid_home_payload()
            payload["breaking"].append(dict(payload["breaking"][0], marketId="polymarket:iran-dup", surfaceDedupeKey="geo:iran"))
            payload["lead"]["surfaceDedupeKey"] = "geo:iran"
            (out / "frontend" / "v2" / "home.json").write_text(json.dumps(payload), encoding="utf-8")
            (out / "api" / "v1" / "stories.json").write_text(json.dumps({"stories": [{
                "headline": "Market shifts on prediction-market repricing",
                "source_url": "",
            }]}), encoding="utf-8")
            (out / "operator" / "public_qa_latest.json").write_text(json.dumps({"score": 8.0, "safe_to_publish": "no"}), encoding="utf-8")
            baseline = build_logic_audit_baseline(out)
            self.assertEqual(baseline["surface_counts"]["breaking"], 2)
            self.assertGreaterEqual(baseline["duplicate_keys"].get("geo:iran", 0), 2)
            self.assertGreaterEqual(baseline["generic_story_rows"], 1)
            self.assertGreaterEqual(baseline["missing_story_source_urls"], 1)

    def test_legacy_generator_contains_explicit_orchestrator_warning(self):
        script = (Path(__file__).resolve().parents[1] / "generate_real_pmn_data.py").read_text(encoding="utf-8")
        self.assertIn("legacy monolith fallback", script)
        self.assertIn("python3 -m pmn.orchestrator.cli run-once", script)

    def test_public_qa_reports_premium_scores_and_token_roi_inconsistency(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "frontend" / "v2").mkdir(parents=True)
            (out / "api" / "v1").mkdir(parents=True)
            (out / "jobs").mkdir(parents=True)
            (out / "frontend" / "v2" / "home.json").write_text(json.dumps(self._valid_home_payload()), encoding="utf-8")
            (out / "api" / "v1" / "stories.json").write_text(json.dumps({"stories": []}), encoding="utf-8")
            (out / "jobs" / "latest_cycle.json").write_text(json.dumps({
                "results": {
                    "publish_frontend": {"writer_mode": "hermes_cli", "budget": {"story_generations": 2, "story_rewrites": 1}},
                    "token_roi": {"calls": 0},
                }
            }), encoding="utf-8")
            report = run_public_qa(out_dir=out)
            self.assertIn("premium_public_score", report)
            self.assertIn("uptime_score", report)
            self.assertEqual(report["safe_to_publish"], "no")
            self.assertTrue(any("Token ROI" in risk for risk in report["risks"]))

    def test_story_public_base_url_does_not_default_to_localhost(self):
        self.assertNotIn("127.0.0.1", story_publish._public_base_url())
        self.assertNotIn("localhost", story_publish._public_base_url())

    def test_hermes_writer_logs_ai_decision_for_token_roi(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)

        def fake_llm(_prompt: str) -> str:
            return json.dumps({
                "headline": "US-Iran nuclear deal probability climbs over the three-day window",
                "subtitle": "Polymarket moved from 73% to 88% over the latest window.",
                "body": "The contract added 15 points over 3d. Market-implied probability is not certainty.",
                "caveat": "Market odds are not certainty.",
            })

        writer = HermesWriter(llm_client=fake_llm, ai_log_conn=conn)
        story = writer.write({
            "_raw_signal": {
                "signal_id": "sig-iran",
                "market_id": "polymarket:iran",
                "slug": "us-iran-nuclear-deal-before-2027",
                "question": "Will there be a US-Iran nuclear deal before 2027?",
                "source_url": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
                "current_probability": 88,
                "previous_probability": 73,
                "delta_points": 15,
                "window": "3d",
            }
        })
        self.assertEqual(story["headline"], "US-Iran nuclear deal probability climbs over the three-day window")
        row = conn.execute("SELECT stage, action, accepted, tokens_estimated FROM ai_decision_log").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["stage"], "story_write")
        self.assertEqual(row["action"], "accepted")
        self.assertEqual(row["accepted"], 1)
        self.assertGreater(row["tokens_estimated"], 0)

    def test_event_thinking_preserves_existing_engine_route_with_provenance(self):
        payload = {
            "events": [],
            "markets": [{
                "id": "oil-140",
                "slug": "oil-140",
                "question": "Will Crude Oil hit $140 by end of June?",
                "groupItemTitle": "Crude oil $140",
                "volume24hr": 500_000,
                "liquidity": 400_000,
                "lastTradePrice": 0.12,
                "active": True,
                "closed": False,
                "archived": False,
                "events": [{"id": "oil-risk", "slug": "oil-risk", "title": "Oil price targets", "volume24hr": 500_000, "liquidity": 400_000}],
            }],
        }
        packet = build_event_packets(payload)[0]
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        conn.execute(
            "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("polymarket:oil-140", "Polymarket", "oil-140", "oil-140", "Will Crude Oil hit $140?", "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-oil", "polymarket:oil-140", "major_repricing", 12, 2, 10, "24h", "2026-06-05T00:00:00Z", json.dumps({"route": "hero", "scores": {"hero_score": 97}, "headline": "Engine headline"})),
        )
        apply_event_decisions_to_signals(conn, [packet])
        row = conn.execute("SELECT decision_json FROM signals WHERE signal_id = 'sig-oil'").fetchone()
        decision = json.loads(row["decision_json"])
        self.assertEqual(decision["route"], "hero")
        self.assertEqual(decision["headline"], "Engine headline")
        self.assertIn("event_thinking", decision)
        self.assertIn("route_suggestion", decision["event_thinking"])


if __name__ == "__main__":
    unittest.main()
