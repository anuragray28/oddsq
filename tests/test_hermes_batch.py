from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone

from pmn.reporter.hermes_engine import HermesWriter, _hermes_batch_story_prompt, _surface_preserves_question_context


def _packet(signal_id: str, market_id: str, event_id: str) -> dict:
    signal = {
        "signal_id": signal_id,
        "market_id": market_id,
        "slug": market_id.replace(":", "-"),
        "question": f"Will {market_id} happen?",
        "current_probability": 60,
        "previous_probability": 50,
        "delta_points": 10,
        "window": "1h",
        "volume_24h": 100000,
        "liquidity": 10000,
        "source": "Polymarket",
        "category": "WORLD",
    }
    return {
        "_raw_signal": signal,
        "market": {"id": market_id, "question": signal["question"]},
        "event": {"id": event_id, "slug": event_id, "branch_market_id": market_id, "branch_question": signal["question"]},
        "probability": {"current": 60, "previous_24h": 50, "delta_24h": 10},
        "attention": {"volume_24h": 100000, "liquidity": 10000},
        "signal": {"trigger_type": "major_repricing"},
        "cluster": {},
        "writing_constraints": {},
    }


class HermesBatchTests(unittest.TestCase):
    def test_surface_labels_must_keep_the_primary_named_subject(self):
        packet = _packet("s1", "Iran-leadership-change", "event-a")
        packet["market"]["question"] = "Iran leadership change by June 30, 2027?"
        self.assertTrue(_surface_preserves_question_context("Iran leadership odds rise before June 2027", packet))
        self.assertFalse(_surface_preserves_question_context("Leadership change moves higher before June 2027", packet))

    def test_retired_memo_fields_are_not_requested_or_published(self):
        packet = _packet("s1", "polymarket:first", "event-a")
        prompt = json.loads(_hermes_batch_story_prompt([packet]))
        self.assertIn("body", json.dumps(prompt["instructions"]).lower())

        writer = HermesWriter(llm_client=lambda _: "")
        subtitle = "The market moved from 50% to 60% over 1h, a 10 percentage-point change."
        story = writer._parse_llm_response(json.dumps({
            "headline": "First market gains ground after a sharp one-hour repricing",
            "cardHeadline": "First market gains ground after a sharp one-hour repricing",
            "tickerLabel": "First market gains ground sharply",
            "subtitle": subtitle,
            "caveat": "Market pricing is not certainty.",
        }), packet)

        self.assertIsNotNone(story)
        self.assertEqual(story["body"], subtitle)
        self.assertIsNone(story["story_url"])
        self.assertEqual(writer.write_body(packet), "")

    def test_batch_prompt_contains_exact_window_and_nonduplicated_event_context(self):
        packet = _packet("s1", "polymarket:first", "event-a")
        packet["_raw_signal"].update({
            "window": "30d",
            "current_probability": 73,
            "previous_probability": 41,
            "delta_points": 32,
            "volume_window": 500000,
        })
        packet["event"]["related_branches"] = [
            {"market_id": "polymarket:sibling", "question": "Will the sibling win?", "probability": 51},
        ]
        packet["cluster"]["related_markets"] = packet["event"]["related_branches"]

        prompt = json.loads(_hermes_batch_story_prompt([packet]))
        compact = prompt["candidates"][0]["packet"]
        self.assertEqual(compact["movement"]["window"], "30d")
        self.assertEqual(compact["movement"]["previous_probability"], 41)
        self.assertEqual(compact["movement"]["delta_points"], 32)
        self.assertEqual(len(compact["event"]["related_branches"]), 1)
        self.assertNotIn("cluster", compact)
        self.assertTrue(any("from previous_probability% to current_probability%" in rule for rule in prompt["instructions"]))
        self.assertTrue(any("movement.volume_window" in rule for rule in prompt["instructions"]))

    def test_event_thinking_and_verified_sibling_reach_headline_context(self):
        packet = _packet("s1", "polymarket:case", "hawaii-primary")
        observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        packet["event"]["thinking"] = {
            "event_label": "Hawaii's 1st Congressional District Democratic primary",
            "branch_label": "Ed Case",
            "summary_suggestion": "The primary became more competitive.",
        }
        packet["event"]["qualified_moved_branches"] = [
            {
                "market_id": "polymarket:case",
                "event_id": "hawaii-primary",
                "event_slug": "hawaii-primary",
                "question": "Will Ed Case win?",
                "window": "1h",
                "current_probability": 55,
                "previous_probability": 85,
                "delta_points": -30,
                "liquidity": 10000,
            },
            {
                "market_id": "polymarket:jarrett",
                "event_id": "hawaii-primary",
                "event_slug": "hawaii-primary",
                "source": "Polymarket",
                "question": "Will Jarrett Keohokalole win?",
                "window": "24h",
                "current_probability": 45,
                "previous_probability": 30,
                "delta_points": 15,
                "liquidity": 9000,
                "status": "active",
                "active": 1,
                "closed": 0,
                "archived": 0,
                "accepting_orders": 1,
                "movement_evidence": [{
                    "window": "1h",
                    "current_probability": 47,
                    "previous_probability": 14,
                    "delta_points": 33,
                    "volume_window": 120000,
                    "observed_at": observed_at,
                }],
            },
        ]

        prompt = json.loads(_hermes_batch_story_prompt([packet]))
        compact = prompt["candidates"][0]["packet"]
        context = compact["headline_context"]

        self.assertEqual(context["event_label"], "Hawaii's 1st Congressional District Democratic primary")
        self.assertEqual(context["strongest_verified_sibling"]["market_id"], "polymarket:jarrett")
        self.assertEqual(context["strongest_verified_sibling"]["delta_points"], 33.0)
        self.assertTrue(any("primary_branch" in rule for rule in prompt["instructions"]))

    def test_one_batch_call_returns_independent_keyed_stories(self):
        calls = []

        def client(prompt: str) -> str:
            calls.append(json.loads(prompt))
            return json.dumps({"stories": [
                {
                    "signal_id": "s1",
                    "headline": "First market probability rises over the one-hour window",
                    "subtitle": "The market moved from 50% to 60% with $100K in activity.",
                    "body": "The move added 10 points over one hour and $10K liquidity supported trading. Market-implied probability is not certainty.",
                },
                {
                    "signal_id": "s2",
                    "headline": "Second market probability falls over the one-hour window",
                    "subtitle": "The market moved from 50% to 60% with $100K in activity.",
                    "body": "The move added 10 points over one hour and $10K liquidity supported trading. Market-implied probability is not certainty.",
                },
            ]})

        writer = HermesWriter(llm_client=client)
        first = _packet("s1", "polymarket:first", "event-a")
        second = _packet("s2", "polymarket:second", "event-b")
        report = writer.prepare_batch([first, second])

        self.assertEqual(len(calls), 1)
        self.assertEqual(report["accepted"], 2)
        self.assertEqual(writer.write(first)["headline"], "First market probability rises over the one-hour window")
        self.assertEqual(writer.write(second)["headline"], "Second market probability falls over the one-hour window")
        self.assertEqual(len(calls), 1)

    def test_missing_batch_row_uses_bounded_rescue_before_deterministic_fallback(self):
        calls = []

        def client(prompt: str) -> str:
            calls.append(prompt)
            return json.dumps({"stories": []})

        writer = HermesWriter(llm_client=client)
        packet = _packet("s1", "polymarket:first", "event-a")
        report = writer.prepare_batch([packet])
        story = writer.write(packet)

        self.assertEqual(len(calls), 3)
        self.assertEqual(report["mode"], "batch_rejected")
        self.assertEqual(report["deterministic_raw"], 1)
        self.assertTrue(story["headline"])

    def test_batch_parser_accepts_hermes_session_trailer_after_json(self):
        def client(prompt: str) -> str:
            return json.dumps({"stories": [{
                "signal_id": "s1",
                "headline": "First market gains ground after a sharp one-hour repricing",
                "subtitle": "The market moved from 50% to 60% with $100K in activity.",
                "body": "The move added 10 points over one hour and $10K liquidity supported trading. Market-implied probability is not certainty.",
            }]}) + "\nsession_id: 20260712_example"

        writer = HermesWriter(llm_client=client)
        packet = _packet("s1", "polymarket:first", "event-a")
        report = writer.prepare_batch([packet])

        self.assertEqual(report["accepted"], 1)
        self.assertIn("gains ground", writer.write(packet)["headline"])

    def test_large_candidate_set_is_split_below_prompt_byte_limit(self):
        calls = []

        def client(prompt: str) -> str:
            calls.append(prompt)
            payload = json.loads(prompt)
            return json.dumps({"stories": [
                {
                    "signal_id": row["signal_id"],
                    "headline": "Candidate market gains ground after a sharp one-hour repricing",
                    "subtitle": "The market moved from 50% to 60% with $100K in activity.",
                    "body": "The move added 10 points over one hour and $10K liquidity supported trading. Market-implied probability is not certainty.",
                }
                for row in payload["candidates"]
            ]})

        limit = 16 * 1024
        writer = HermesWriter(llm_client=client, batch_max_prompt_bytes=limit)
        packets = [_packet(f"s{index}", f"polymarket:market-{index}", f"event-{index}") for index in range(40)]
        report = writer.prepare_batch(packets)

        self.assertGreater(len(calls), 1)
        self.assertEqual(report["requests"], len(calls))
        self.assertEqual(report["accepted"], len(packets))
        self.assertEqual(report["failed_chunks"], 0)
        self.assertTrue(all(len(prompt.encode("utf-8")) <= limit for prompt in calls))

    def test_candidate_count_limit_splits_small_compact_packets(self):
        calls = []

        def client(prompt: str) -> str:
            payload = json.loads(prompt)
            calls.append(payload)
            return json.dumps({"stories": [
                {
                    "signal_id": row["signal_id"],
                    "headline": "Candidate market gains ground after a sharp one-hour repricing",
                    "subtitle": "The market moved from 50% to 60% with $100K in activity.",
                    "body": "The move added 10 points over one hour and $10K liquidity supported trading. Market-implied probability is not certainty.",
                }
                for row in payload["candidates"]
            ]})

        writer = HermesWriter(
            llm_client=client,
            batch_max_prompt_bytes=64 * 1024,
            batch_max_candidates=3,
        )
        packets = [_packet(f"s{index}", f"polymarket:market-{index}", f"event-{index}") for index in range(10)]
        report = writer.prepare_batch(packets)

        self.assertEqual(report["accepted"], 10)
        self.assertEqual(report["requests"], 4)
        self.assertTrue(all(len(payload["candidates"]) <= 3 for payload in calls))
        self.assertEqual(report["batching"]["max_candidates"], 3)
