"""Tests for headline quality: subject inclusion and generic template rejection."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from types import SimpleNamespace

from pmn.engine.event_thinking import EventBranch, _headline
from pmn.orchestrator.jobs_gen2 import (
    _dedupe_story_memory,
    _ensure_public_copy_safety,
    _existing_copy_needs_editorial_rewrite,
    _materialize_approved_story,
)
from pmn.publish.frontend import (
    _frontend_item,
    _frontpage_importance_score,
    _is_public_homepage_item,
    build_frontend_v2,
)
from pmn.reporter.article import _context_first_headline, apply_article_context_editorial_pass
from pmn.reporter.quality_gate import QualityGate
from pmn.reporter.rule_based import build_raw_story, build_story
from pmn.reporter.schema import Story
from pmn.reporter.validation import validate_story


class HeadlineQualityTests(unittest.TestCase):
    @staticmethod
    def _validation_story(**overrides):
        data = {
            "story_id": "story-1",
            "signal_id": "signal-1",
            "market_id": "market-1",
            "headline": "Trump Netanyahu Meeting Odds Fall Ahead of July Deadline",
            "subtitle": "The branch moved from 42.5% to 28.0% over one hour.",
            "probability": 28.0,
            "delta_points": -14.5,
            "caveat": "Market-implied probability is not certainty.",
            "source_url": "https://polymarket.com/event/example",
        }
        data.update(overrides)
        return Story(data)

    def test_independently_accepted_event_specific_caveat_passes_story_validation(self):
        result = validate_story(self._validation_story(
            caveat=(
                "The supplied packet identifies no catalyst for the one-hour repricing; "
                "this is not confirmation that the meeting will occur."
            ),
            editorial_judge_status="accepted",
        ))
        self.assertTrue(result["valid"], result["errors"])

    def test_event_specific_caveat_requires_independent_acceptance(self):
        result = validate_story(self._validation_story(
            caveat="The supplied packet identifies no catalyst for the one-hour repricing."
        ))
        self.assertFalse(result["valid"])
        self.assertTrue(any("Missing probability caveat" in item for item in result["errors"]))

    def test_vague_accepted_caveat_still_fails_story_validation(self):
        result = validate_story(self._validation_story(
            caveat="No guarantees.",
            editorial_judge_status="accepted",
        ))
        self.assertFalse(result["valid"])

    def test_judge_accepted_natural_repricing_caveat_passes_story_validation(self):
        # V19 regression (2026-07-17): twelve judge-approved Kimi stories with
        # natural caveats were silently discarded by the phrase whitelist at the
        # publish gate, and stale carry-forward copy published in their place.
        for caveat in (
            "Weekly price brackets remain live until the July 20 close and can still reprice.",
            "Mention markets can reprice until the speech text is final.",
            "House-race pricing can move quickly as election information arrives.",
            "Award voting can still shift pricing until the tournament honors are confirmed.",
        ):
            result = validate_story(self._validation_story(
                caveat=caveat,
                editorial_judge_status="accepted",
            ))
            self.assertTrue(result["valid"], (caveat, result["errors"]))

    def test_judge_accepted_insubstantial_caveat_still_fails_story_validation(self):
        result = validate_story(self._validation_story(
            caveat="Can reprice.",
            editorial_judge_status="accepted",
        ))
        self.assertFalse(result["valid"])

    def test_unjudged_natural_caveat_still_fails_story_validation(self):
        result = validate_story(self._validation_story(
            caveat="Weekly price brackets remain live until the July 20 close and can still reprice."
        ))
        self.assertFalse(result["valid"])

    def test_active_surface_contract_limits_do_not_trigger_legacy_rewrite(self):
        self.assertFalse(_existing_copy_needs_editorial_rewrite({
            "question": "Will Spain win the 2026 FIFA World Cup?",
            "headline": "Spain World Cup winner probability reprices sharply higher across the weekly window",
            "cardHeadline": "Spain strengthens its World Cup favorite position after a material seven-day repricing",
            "tickerLabel": "Spain World Cup Winner View Strengthens",
            "body": "Spain remains the leading contract after a verified event-level repricing.",
        }))

    def test_materialize_approved_story_preserves_judged_editorial_copy(self):
        approved = Story({
            "story_id": "story-ai",
            "signal_id": "signal-ai",
            "market_id": "polymarket:ai",
            "headline": "Spain World Cup winner probability reprices sharply higher",
            "cardHeadline": "Spain strengthens its World Cup favorite position this week",
            "tickerLabel": "Spain World Cup Winner View Strengthens",
            "subtitle": "AI-approved subtitle remains exact.",
            "body": "AI-approved body remains exact after adjudication.",
            "caveat": "Market-implied probability is not certainty.",
            "writer_tier": "kimi_primary",
            "editorial_judge_status": "accepted",
        })
        signal = {
            "signal_id": "signal-ai",
            "market_id": "polymarket:ai",
            "slug": "spain-world-cup",
            "question": "Will Spain win the World Cup?",
            "current_probability": 31,
            "previous_probability": 22,
            "delta_points": 9,
            "window": "7d",
            "url": "https://polymarket.com/market/spain-world-cup",
        }
        decision = SimpleNamespace(
            story_id="story-public",
            lifecycle_status="published_active",
            action="publish_new",
            reason_codes=["qualified"],
            existing_story=None,
        )
        result = _materialize_approved_story(approved, signal, decision)
        self.assertEqual(result["subtitle"], approved.get("subtitle"))
        self.assertEqual(result["body"], approved.get("body"))
        self.assertEqual(result["editorial_judge_status"], "accepted")
        self.assertEqual(result["writer_tier"], "kimi_primary")
        self.assertEqual(result["probability"], 31)
        self.assertEqual(result["story_id"], "story-public")

    def test_materialize_approved_story_repairs_blank_caveat(self):
        approved = Story({
            "story_id": "story-blank-caveat",
            "signal_id": "signal-blank-caveat",
            "market_id": "polymarket:blank-caveat",
            "headline": "OpenAI IPO odds strengthen after a verified repricing",
            "cardHeadline": "OpenAI IPO odds strengthen after a verified repricing",
            "tickerLabel": "OpenAI IPO Probability Moves Higher",
            "subtitle": "The market moved from 40% to 55% over 24 hours, a 15 percentage-point change.",
            "body": "The market moved from 40% to 55% over 24 hours, a 15 percentage-point change.",
            "caveat": "   ",
            "editorial_judge_status": "accepted",
        })
        signal = {
            "signal_id": "signal-blank-caveat",
            "market_id": "polymarket:blank-caveat",
            "slug": "openai-ipo",
            "question": "Will OpenAI complete an IPO in 2026?",
            "current_probability": 55,
            "previous_probability": 40,
            "delta_points": 15,
            "window": "24h",
            "url": "https://polymarket.com/event/openai-ipo",
        }
        decision = SimpleNamespace(
            story_id="story-blank-caveat",
            lifecycle_status="published_active",
            action="publish_new",
            reason_codes=["qualified"],
            existing_story=None,
        )

        result = _materialize_approved_story(approved, signal, decision)

        self.assertEqual(
            result["caveat"],
            "Market-implied probability is not certainty; conditions can change quickly.",
        )

    def test_materialize_update_preserves_original_publication_clocks(self):
        approved = self._validation_story(
            story_id="new-generated-id",
            headline="Trump Netanyahu Meeting Odds Fall Ahead of July Deadline",
            body="The verified contract moved lower while the event remains unresolved.",
        )
        decision = SimpleNamespace(
            story_id="existing-story",
            lifecycle_status="published_developing",
            action="update_existing",
            reason_codes=["public_factual_frame_changed"],
            existing_story={
                "created_at": "2026-07-10T00:00:00Z",
                "first_published_at": "2026-07-10T00:05:00Z",
                "published_at": "2026-07-10T00:05:00Z",
            },
        )
        result = _materialize_approved_story(
            approved,
            {
                "signal_id": "signal-new",
                "market_id": "market-1",
                "slug": "meeting-market",
                "question": "Will the meeting occur?",
                "current_probability": 28,
                "previous_probability": 42.5,
                "delta_points": -14.5,
                "window": "1h",
                "url": "https://polymarket.com/event/example",
            },
            decision,
        )
        self.assertEqual(result["story_id"], "existing-story")
        self.assertEqual(result["created_at"], "2026-07-10T00:00:00Z")
        self.assertEqual(result["first_published_at"], "2026-07-10T00:05:00Z")
        self.assertEqual(result["published_at"], "2026-07-10T00:05:00Z")

    def test_rule_based_fallback_is_compact_specific_and_gate_safe(self):
        signal = {
            "signal_id": "sig-mcconnell",
            "market_id": "polymarket:mcconnell",
            "slug": "mitch-mcconnell-resignation",
            "question": "Will Mitch McConnell resign from the Senate before 2027?",
            "current_probability": 49.5,
            "previous_probability": 61.0,
            "delta_points": -11.5,
            "window": "24h",
            "volume_24h": 180_000,
            "volume_window": 180_000,
            "liquidity": 25_000,
            "source": "Polymarket",
            "category": "POLITICS",
            "trigger_type": "major_repricing",
            "url": "https://polymarket.com/event/mitch-mcconnell-resignation",
        }
        story = build_story(signal)
        packet = {
            "_raw_signal": signal,
            "movement": {
                "current_probability": signal["current_probability"],
                "previous_probability": signal["previous_probability"],
                "delta_points": signal["delta_points"],
                "volume_window": signal["volume_window"],
                "liquidity": signal["liquidity"],
            },
            "probability": {"current": signal["current_probability"]},
            "attention": {"volume_24h": signal["volume_24h"], "liquidity": signal["liquidity"]},
        }

        self.assertEqual(story["headline"], "Mitch McConnell resignation loses support, now at 50%")
        self.assertIn("support", story["headline"].lower())
        self.assertGreaterEqual(len(story["headline"].split()), 7)
        self.assertLessEqual(len(story["headline"].split()), 16)
        self.assertEqual(story["tickerLabel"], "Mitch McConnell resignation falls")
        self.assertTrue(QualityGate().evaluate(story, packet=packet, recent_headlines=[])["passed"])

    def test_rule_based_fallback_does_not_treat_golden_ball_as_commodity_gold(self):
        signal = {
            "signal_id": "sig-golden-ball",
            "market_id": "polymarket:golden-ball",
            "question": "Will Kylian Mbappe win the 2026 World Cup Golden Ball?",
            "current_probability": 27,
            "previous_probability": 19,
            "delta_points": 8,
            "window": "30d",
            "volume_24h": 30_000,
            "volume_window": 150_000,
            "liquidity": 30_000,
            "source": "Polymarket",
            "category": "SPORTS",
            "trigger_type": "major_repricing",
        }
        story = build_story(signal)
        self.assertNotIn("Gold price", story["headline"])
        self.assertNotIn("Gold price", story["tickerLabel"])

    def test_fallback_ticker_does_not_end_on_truncated_grammar(self):
        story = build_story({
            "signal_id": "sig-coldplay",
            "market_id": "polymarket:coldplay",
            "question": "Will Coldplay perform at the 2026 FIFA World Cup Final?",
            "current_probability": 44,
            "previous_probability": 36,
            "delta_points": 8,
            "window": "24h",
            "volume_24h": 75_000,
            "volume_window": 75_000,
            "liquidity": 20_000,
            "source": "Polymarket",
            "category": "ENTERTAINMENT",
            "trigger_type": "major_repricing",
        })
        self.assertEqual(story["tickerLabel"], "Coldplay World Cup performance rises")

    def test_fallback_matchup_keeps_both_competitors(self):
        story = build_story({
            "signal_id": "sig-iasi",
            "market_id": "polymarket:wta-lepchen-ibragim",
            "question": "Iasi Open, Qualification: Varvara Lepchenko vs Alevtina Ibragimova",
            "current_probability": 0.05,
            "previous_probability": 54.5,
            "delta_points": -54.45,
            "window": "6h",
            "volume_24h": 203_725,
            "volume_window": 203_725,
            "liquidity": 985_067,
            "source": "Polymarket",
            "category": "SPORTS",
            "trigger_type": "belief_shift",
        })

        self.assertIn("Lepchenko vs Alevtina Ibragimova", story["headline"])
        self.assertNotIn("vs outlook", story["headline"].lower())

    def test_fallback_world_cup_and_nomination_subjects_are_complete(self):
        cases = (
            (
                "Will Spain reach the 2026 FIFA World Cup final?",
                "Spain World Cup final rises",
            ),
            (
                "Will Marine Le Pen be the National Rally candidate for president?",
                "Marine Le Pen nomination rises",
            ),
            (
                "Will Lionel Messi win the 2026 World Cup Golden Ball?",
                "Lionel Messi Golden Ball rises",
            ),
        )
        for index, (question, expected_ticker) in enumerate(cases):
            with self.subTest(question=question):
                story = build_story({
                    "signal_id": f"sig-subject-{index}",
                    "market_id": f"polymarket:subject-{index}",
                    "question": question,
                    "current_probability": 44,
                    "previous_probability": 36,
                    "delta_points": 8,
                    "window": "24h",
                    "volume_24h": 75_000,
                    "volume_window": 75_000,
                    "liquidity": 20_000,
                    "source": "Polymarket",
                    "category": "SPORTS",
                    "trigger_type": "major_repricing",
                })
                self.assertEqual(story["tickerLabel"], expected_ticker)
                self.assertNotRegex(story["tickerLabel"], r"\b(?:at|being|the|\d{4}) (?:strengthens|weakens)$")

    def test_existing_golden_ball_copy_is_forced_through_rewrite(self):
        self.assertTrue(_existing_copy_needs_editorial_rewrite({
            "question": "Will Lionel Messi win the 2026 World Cup Golden Ball?",
            "headline": "Gold price target outlook strengthens after a month-long repricing",
            "cardHeadline": "Gold price target outlook strengthens after month-long repricing",
            "tickerLabel": "Gold price target strengthens",
        }))

    def test_deterministic_fallback_uses_crisp_noun_phrases_for_live_questions(self):
        cases = [
            (
                "Will the US announce a blockade on Iran by July 31?",
                17,
                "6h",
                "US blockade of Iran gains support, now at 44%",
                "US blockade of Iran climbs",
            ),
            (
                "Will Iran announce withdrawal from MOU negotiations by July 31?",
                8,
                "6h",
                "Iran MOU withdrawal gains support, now at 44%",
                "Iran MOU withdrawal rises",
            ),
            (
                "Will the Fed increase interest rates by 25 bps after the September meeting?",
                -18,
                "30d",
                "Fed rate hike loses support, now at 44%",
                "Fed rate hike slides",
            ),
            (
                "Will there be 10 missed penalties during the 2026 FIFA World Cup?",
                -25,
                "30d",
                "World Cup 10-penalty threshold loses support, now at 44%",
                "World Cup 10-penalty threshold drops",
            ),
        ]
        for index, (question, movement, window, headline, ticker) in enumerate(cases):
            with self.subTest(question=question):
                story = build_story({
                    "signal_id": f"sig-crisp-{index}",
                    "market_id": f"polymarket:crisp-{index}",
                    "question": question,
                    "current_probability": 44,
                    "previous_probability": 44 - movement,
                    "delta_points": movement,
                    "window": window,
                    "volume_24h": 75_000,
                    "volume_window": 75_000,
                    "liquidity": 20_000,
                    "source": "Polymarket",
                    "category": "WORLD",
                    "trigger_type": "major_repricing",
                })
                self.assertEqual(story["headline"], headline)
                self.assertEqual(story["tickerLabel"], ticker)
                self.assertNotRegex(story["headline"], r"\boutlook\b|\bbeing\b")

    def test_hormuz_transit_band_is_crisp_and_percent_rounding_matches_frontend(self):
        story = build_raw_story({
            "signal_id": "sig-hormuz-band",
            "market_id": "polymarket:untitled-market-1",
            "question": "Will there be between 0 and 20 average daily transits of the Strait of Hormuz on July 31?",
            "current_probability": 68.5,
            "previous_probability": 60.5,
            "delta_points": 8.0,
            "window": "7d",
            "volume_24h": 6_176,
            "volume_window": 54_364,
            "liquidity": 13_368,
            "source": "Polymarket",
            "category": "WORLD",
            "trigger_type": "major_repricing",
        })

        self.assertEqual(
            story["headline"],
            "Hormuz 0-20 daily transits gains support, now at 69%",
        )
        self.assertEqual(story["tickerLabel"], "Hormuz 0-20 daily transits rises")
        self.assertIn("moved from 61% to 69% over 7d", story["subtitle"])
        self.assertNotIn("there being", story["headline"].lower())

    def test_existing_unsupported_body_and_dangling_ticker_force_rewrite(self):
        base = {
            "question": "Will Coldplay perform at the 2026 FIFA World Cup Final?",
            "headline": "Coldplay World Cup performance strengthens after a 24-hour repricing",
            "cardHeadline": "Coldplay World Cup performance strengthens after 24-hour repricing",
            "tickerLabel": "Coldplay perform at the strengthens",
            "body": "The market absorbed new information or a critical mass of capital shifted sides.",
        }
        self.assertTrue(_existing_copy_needs_editorial_rewrite(base))

    def test_existing_mechanical_outlook_copy_without_provenance_forces_rewrite(self):
        self.assertTrue(_existing_copy_needs_editorial_rewrite({
            "headline": "Fed rate-hike outlook gains ground after a week-long repricing",
            "cardHeadline": "Fed rate-hike probability rises over the seven-day window",
            "tickerLabel": "Fed rate hike rises",
        }))

    def test_story_memory_dedupe_keeps_fresh_safe_copy_over_legacy_duplicate(self):
        fresh = {
            "signal_id": "belief-england-30d",
            "story_id": "story-england-fresh",
            "headline": "England World Cup final probability rises over the month-long window",
            "cardHeadline": "England World Cup final probability rises over thirty days",
            "tickerLabel": "England World Cup final rises",
        }
        legacy = {
            "signal_id": "belief-england-30d",
            "story_id": "story-england-legacy",
            "headline": "England reach the 2026 FIFA World outlook gains ground after a month-long repricing",
            "cardHeadline": "England reach the 2026 FIFA World outlook gains ground",
            "tickerLabel": "England reach the 2026 strengthens",
        }

        stories, removed = _dedupe_story_memory([fresh, legacy])

        self.assertEqual(removed, 1)
        self.assertEqual(stories, [fresh])

    def test_final_public_copy_safety_rewrites_malformed_cross_window_memory(self):
        legacy = {
            "signal_id": "belief-marine-le-pen-30d",
            "story_id": "story-marine-le-pen-30d",
            "headline": "Marine Le Pen being the National outlook gains ground after a month-long repricing",
            "cardHeadline": "Marine Le Pen being the National outlook gains ground",
            "tickerLabel": "Marine Le Pen being strengthens",
            "first_published_at": "2026-07-11T00:00:00Z",
            "lifecycle_status": "published_active",
        }
        signal = {
            "signal_id": "belief-marine-le-pen-30d",
            "market_id": "polymarket:marine-le-pen-national-rally-candidate",
            "question": "Will Marine Le Pen be the National Rally candidate for president?",
            "current_probability": 44,
            "previous_probability": 36,
            "delta_points": 8,
            "window": "30d",
            "volume_24h": 75_000,
            "volume_window": 150_000,
            "liquidity": 20_000,
            "source": "Polymarket",
            "category": "POLITICS",
            "trigger_type": "major_repricing",
            "url": "https://polymarket.com/event/marine-le-pen-national-rally-candidate",
        }

        rewritten, changed = _ensure_public_copy_safety(legacy, signal)

        self.assertTrue(changed)
        self.assertEqual(rewritten["writer_tier"], "deterministic_raw")
        self.assertEqual(rewritten["tickerLabel"], "Marine Le Pen nomination rises")
        self.assertNotIn("being the National", rewritten["headline"])
        self.assertEqual(rewritten["story_id"], legacy["story_id"])
        self.assertEqual(rewritten["first_published_at"], legacy["first_published_at"])
        self.assertEqual(rewritten["lifecycle_action"], "quality_rewrite")
        self.assertIn("final_public_copy_safety_rewrite", rewritten["lifecycle_reasons"])

    def test_final_public_copy_safety_rewrites_obsolete_raw_template(self):
        legacy = {
            "signal_id": "belief-btc-24h",
            "story_id": "story-btc-24h",
            "headline": "Bitcoin July downside outlook strengthens after a 24-hour repricing",
            "cardHeadline": "Bitcoin July downside outlook strengthens over 24 hours",
            "tickerLabel": "Bitcoin July downside risk rises",
            "subtitle": "The price is a live read on crowd expectations. 90% implied odds.",
            "body": (
                "The price is a live read on crowd expectations around a defined future event. "
                "Market-implied probability is not certainty -- conditions can change quickly."
            ),
            "writer_tier": "deterministic_raw",
        }
        signal = {
            "signal_id": "belief-btc-24h",
            "market_id": "polymarket:btc-july-downside",
            "question": "Will Bitcoin dip below $62,500 in July 2026?",
            "current_probability": 90,
            "previous_probability": 80,
            "delta_points": 10,
            "window": "24h",
            "volume_24h": 80_000,
            "volume_window": 80_000,
            "liquidity": 38_000,
            "source": "Polymarket",
            "category": "CRYPTO",
            "trigger_type": "major_repricing",
            "url": "https://polymarket.com/event/btc-july-downside",
        }

        rewritten, changed = _ensure_public_copy_safety(legacy, signal)

        self.assertTrue(changed)
        self.assertEqual(rewritten["writer_tier"], "deterministic_raw")
        self.assertNotIn("live read on crowd expectations", rewritten["body"].lower())
        self.assertIn("not a verified explanation", rewritten["body"].lower())

    def test_final_public_copy_safety_rewrites_old_deterministic_outlook_template(self):
        legacy = {
            "signal_id": "belief-fed-30d",
            "story_id": "story-fed-30d",
            "headline": "the Fed increase interest rates outlook gains ground after a month-long repricing",
            "cardHeadline": "the Fed increase interest rates outlook gains ground after month-long repricing",
            "tickerLabel": "the Fed increase interest rises",
            "writer_provider": "deterministic",
            "writer_tier": "deterministic_raw",
        }
        signal = {
            "signal_id": "belief-fed-30d",
            "market_id": "polymarket:fed-hike",
            "question": "Will the Fed increase interest rates by 25 bps after the September meeting?",
            "current_probability": 42,
            "previous_probability": 16,
            "delta_points": 26,
            "window": "30d",
            "volume_24h": 75_000,
            "volume_window": 450_000,
            "liquidity": 90_000,
            "source": "Polymarket",
            "category": "MACRO",
            "trigger_type": "major_repricing",
            "url": "https://polymarket.com/market/fed-hike",
        }

        rewritten, changed = _ensure_public_copy_safety(legacy, signal)

        self.assertTrue(changed)
        self.assertEqual(
            rewritten["headline"],
            "Fed rate hike gains support, now at 42%",
        )
        self.assertEqual(rewritten["tickerLabel"], "Fed rate hike jumps")

    def test_deterministic_article_pass_preserves_factual_raw_body(self):
        story = {
            "writer_tier": "deterministic_raw",
            "raw_factual_only": True,
            "headline": "Spain World Cup final outlook strengthens after a 24-hour repricing",
            "subtitle": "The contract moved from 36% to 44% over 24h.",
            "body": "The verified move added 8 percentage points. No cause is asserted.",
        }
        article = {
            "lede": "Replacement lede.",
            "why_it_matters": "A critical mass of capital shifted sides.",
            "market_context": "The market absorbed new information.",
        }
        updated = apply_article_context_editorial_pass(story, article)
        # OddsQ no longer applies article context editorial passes; the story is returned unchanged.
        self.assertEqual(updated, story)

    def test_rule_based_long_window_fallback_uses_relevant_window_volume(self):
        signal = {
            "signal_id": "sig-mamdani",
            "market_id": "polymarket:mamdani",
            "slug": "zohran-mamdani-rent-freeze",
            "question": "Will Zohran Mamdani freeze rents in New York?",
            "current_probability": 51,
            "previous_probability": 39,
            "delta_points": 12,
            "window": "7d",
            "volume_24h": 320_000,
            "volume_window": 900_000,
            "liquidity": 85_000,
            "source": "Polymarket",
            "category": "POLITICS",
            "trigger_type": "major_repricing",
            "url": "https://polymarket.com/event/zohran-mamdani-rent-freeze",
        }
        story = build_story(signal)
        self.assertIn("$900K 7d volume", story["subtitle"])

    def test_article_context_keeps_a_valid_writer_headline(self):
        story = {
            "headline": "Toy Story 5 box-office outlook weakens after a 24-hour repricing",
            "subtitle": "The market moved from 15% to 8% in a day.",
            "body": "Original writer body.",
            "question": "Will Toy Story 5 be the top grossing movie of 2026?",
            "current_probability": 8,
            "previous_probability": 15,
            "delta_points": -7,
            "window": "24h",
        }
        article = {
            "lede": "The contract moved lower over the day.",
            "why_it_matters": "The event has a competitive box-office field.",
            "market_context": "The source contract remains liquid.",
            "research_brief": "",
            "external_context": [],
        }
        updated = apply_article_context_editorial_pass(story, article)
        self.assertEqual(updated["headline"], story["headline"])

    def test_article_context_never_overwrites_independently_accepted_copy(self):
        story = {
            "writer_tier": "kimi_primary",
            "editorial_judge_status": "accepted",
            "headline": "Spain World Cup winner probability reprices sharply higher",
            "subtitle": "Approved subtitle.",
            "body": "Approved body.",
        }
        article = {
            "lede": "Deterministic lede.",
            "why_it_matters": "Deterministic explanation.",
            "market_context": "Deterministic context.",
        }
        updated = apply_article_context_editorial_pass(story, article)
        self.assertEqual(updated["headline"], story["headline"])
        self.assertEqual(updated["subtitle"], story["subtitle"])
        self.assertEqual(updated["body"], story["body"])

    def test_frontend_keeps_valid_writer_headline_without_duplicate_probability_pair(self):
        story = {
            "signal_id": "sig-editorial",
            "market_id": "polymarket:toy",
            "slug": "toy-story-5",
            "headline": "Toy Story 5 box-office outlook weakens after a 24-hour repricing",
            "cardHeadline": "Toy Story 5 box-office outlook weakens after 24-hour repricing",
            "tickerLabel": "Toy Story 5 outlook weakens",
            "question": "Will Toy Story 5 be the top grossing movie of 2026?",
            "current_probability": 8,
            "previous_probability": 15,
            "delta_points": -7,
            "window": "24h",
            "volume_24h": 240_000,
            "liquidity": 50_000,
            "source": "Polymarket",
            "category": "ENTERTAINMENT",
            "trigger_type": "major_repricing",
            "source_url": "https://polymarket.com/event/toy-story-5",
        }
        item = _frontend_item(story)
        self.assertEqual(item["headline"], story["headline"])
        self.assertNotIn("from 15% to 8%", item["headline"])

    def test_event_thinking_headline_includes_branch_label(self):
        branch = EventBranch(
            market_id="polymarket:test",
            slug="test",
            question="Will X happen?",
            branch_label="OpenAI",
            probability=42.0,
            volume=100_000,
            liquidity=80_000,
            current_price=0.42,
        )
        headline = _headline("finance", "IPO odds", branch)
        self.assertIn("OpenAI", headline)
        self.assertNotIn("draws fresh prediction-market interest", headline)

    def test_event_thinking_headline_does_not_duplicate_existing_subject(self):
        branch = EventBranch(
            market_id="polymarket:openai",
            slug="openai-ipo",
            question="Will OpenAI IPO before 2027?",
            branch_label="OpenAI",
            probability=35.0,
            volume=800_000,
            liquidity=500_000,
            current_price=0.35,
        )
        headline = _headline("finance", "OpenAI IPO odds", branch)
        self.assertEqual(headline, "OpenAI IPO odds reprice on prediction markets")
        self.assertNotIn("OpenAI OpenAI", headline)

    def test_event_thinking_asset_pricing_headline_is_specific(self):
        branch = EventBranch(
            market_id="polymarket:btc",
            slug="btc",
            question="Will Bitcoin hit $100K?",
            branch_label="BTC to $100K",
            probability=35.0,
            volume=500_000,
            liquidity=400_000,
            current_price=0.35,
        )
        headline = _headline("asset_pricing", "BTC price target", branch)
        self.assertIn("BTC", headline)
        self.assertNotIn("draws fresh prediction-market interest", headline)

    def test_quality_gate_rejects_generic_headline_template(self):
        gate = QualityGate()
        story = Story({
            "story_id": "test",
            "signal_id": "sig",
            "market_id": "mkt",
            "headline": "Mega-cap race draws fresh prediction-market interest",
            "subtitle": "Odds moved",
            "body": "Body text.",
            "probability": 50,
            "delta_points": 5,
            "caveat": "Not certainty.",
            "source_url": "https://example.com",
        })
        result = gate.evaluate(story, packet=None, recent_headlines=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any("Generic headline template" in f for f in result["failures"]))

    def test_quality_gate_rejects_mechanical_outlook_template(self):
        story = Story({
            "story_id": "mechanical-outlook",
            "signal_id": "sig-mechanical-outlook",
            "market_id": "mkt-mechanical-outlook",
            "headline": "Fed rate-hike outlook gains ground after a week-long repricing",
            "cardHeadline": "Fed rate-hike probability rises over the seven-day window",
            "tickerLabel": "Fed rate hike rises",
            "subtitle": "The contract moved from 30% to 45% over 7d.",
            "body": "The verified market move added 15 percentage points.",
        })

        result = QualityGate().evaluate(story, packet=None, recent_headlines=[])

        self.assertFalse(result["passed"])
        self.assertTrue(any("mechanical outlook" in failure for failure in result["failures"]))

    def test_quality_gate_passes_specific_headline(self):
        gate = QualityGate()
        story = Story({
            "story_id": "test",
            "signal_id": "sig",
            "market_id": "mkt",
            "headline": "OpenAI IPO odds rise 12 points to 71%",
            "subtitle": "Odds moved",
            "body": "Body text.",
            "probability": 71,
            "delta_points": 12,
            "caveat": "Not certainty.",
            "source_url": "https://example.com",
        })
        result = gate.evaluate(story, packet=None, recent_headlines=[])
        self.assertTrue(result["passed"])
        self.assertFalse(any("Generic headline template" in f for f in result["failures"]))

    def test_quality_gate_rejects_golden_ball_as_commodity_gold(self):
        story = Story({
            "story_id": "golden-ball-mismatch",
            "signal_id": "sig-golden-ball-mismatch",
            "market_id": "mkt-golden-ball-mismatch",
            "headline": "Gold price target outlook strengthens after a month-long repricing",
            "cardHeadline": "Gold price target outlook strengthens after month-long repricing",
            "tickerLabel": "Gold price target strengthens",
            "subtitle": "The contract moved from 19% to 27% over 30d.",
            "body": "The verified move added 8 percentage points.",
        })
        result = QualityGate().evaluate(
            story,
            packet={"market": {"question": "Will Kylian Mbappe win the 2026 World Cup Golden Ball?"}},
            recent_headlines=[],
        )
        self.assertFalse(result["passed"])
        self.assertTrue(any("Golden Ball" in failure for failure in result["failures"]))

    def test_quality_gate_rejects_unsupported_inference_and_dangling_ticker(self):
        story = Story({
            "story_id": "bad-raw-copy",
            "signal_id": "sig-bad-raw-copy",
            "market_id": "mkt-bad-raw-copy",
            "headline": "Coldplay World Cup performance strengthens after a 24-hour repricing",
            "cardHeadline": "Coldplay World Cup performance strengthens after 24-hour repricing",
            "tickerLabel": "Coldplay perform at the strengthens",
            "subtitle": "The verified market repriced during the 24-hour window.",
            "body": "The market absorbed new information after a critical mass of capital shifted sides.",
        })
        result = QualityGate().evaluate(story, packet=None, recent_headlines=[])
        self.assertFalse(result["passed"])
        self.assertTrue(any("Unsupported causality" in failure for failure in result["failures"]))
        self.assertTrue(any("dangling grammar" in failure for failure in result["failures"]))

    def test_quality_gate_accepts_comma_grouped_volume_and_liquidity(self):
        signal = {
            "current_probability": 64,
            "previous_probability": 52,
            "delta_points": 12,
            "volume_window": 250_000,
            "liquidity": 80_000,
        }
        packet = {"_raw_signal": signal}
        story = Story({
            "story_id": "test-grouped-numbers",
            "signal_id": "sig-grouped-numbers",
            "market_id": "mkt-grouped-numbers",
            "headline": "Fed September rate-cut probability climbs after a sharp repricing",
            "subtitle": "The contract moved from 52% to 64%.",
            "body": "The move added 12 points with $250,000 in volume and $80,000 in liquidity.",
            "caveat": "Not certainty.",
        })

        result = QualityGate().evaluate(story, packet=packet, recent_headlines=[])
        self.assertTrue(result["passed"], result["failures"])

    def test_quality_gate_rejects_redundant_abbreviated_window_ending(self):
        story = Story({
            "story_id": "test-window-ending",
            "signal_id": "sig-window-ending",
            "market_id": "mkt-window-ending",
            "headline": "U.S. anti-cartel operation odds jump from 34% to 68% over 24h",
            "subtitle": "A sharp repricing changes the market's near-term outlook.",
            "body": "The contract moved from 34% to 68% with verified market evidence.",
            "caveat": "Not certainty.",
        })
        result = QualityGate().evaluate(story, packet=None, recent_headlines=[])
        self.assertFalse(result["passed"])
        self.assertTrue(
            any("redundant window phrase" in reason for reason in result["failures"]),
            result["failures"],
        )

    def test_quality_gate_accepts_close_money_abbreviations_but_rejects_wrong_money(self):
        signal = {
            "current_probability": 56.5,
            "previous_probability": 15.5,
            "delta_points": 41,
            "volume_window": 2_775_419.80,
            "liquidity": 956_162.36,
        }
        packet = {"_raw_signal": signal}
        base = {
            "story_id": "test-rounded-money",
            "signal_id": "sig-rounded-money",
            "market_id": "mkt-rounded-money",
            "headline": "World Cup scoring probability rises sharply over the month-long window",
            "subtitle": "The contract moved from 15.5% to 56.5%, a 41-point change.",
            "caveat": "Not certainty.",
        }
        rounded = Story({**base, "body": "$2.78M in 30d volume and $956K in liquidity supported the move."})
        wrong = Story({**base, "body": "$250K in 30d volume and $80K in liquidity supported the move."})

        self.assertTrue(QualityGate().evaluate(rounded, packet=packet, recent_headlines=[])["passed"])
        self.assertFalse(QualityGate().evaluate(wrong, packet=packet, recent_headlines=[])["passed"])

    def test_frontend_item_prefers_story_headline_over_event_decision(self):
        story = {
            "signal_id": "sig-1",
            "market_id": "mkt-1",
            "slug": "spacex-ipo",
            "headline": "SpaceX IPO value odds slide",
            "question": "Will SpaceX IPO at $100B?",
            "decision_json": '{"headline": "IPO odds draws fresh prediction-market interest"}',
            "current_probability": 45,
            "previous_probability": 55,
            "delta_points": -10,
            "window": "24h",
            "volume_24h": 250_000,
            "liquidity": 200_000,
            "source": "Polymarket",
            "category": "TECH",
            "trigger_type": "major_repricing",
        }
        item = _frontend_item(story)
        self.assertEqual(item["headline"], "SpaceX IPO odds fall from 55% to 45%")

    def test_frontend_item_polishes_cached_duplicate_subject_copy(self):
        story = {
            "signal_id": "sig-2",
            "market_id": "mkt-2",
            "slug": "openai-ipo",
            "headline": "OpenAI OpenAI IPO odds reprices on prediction markets",
            "question": "Will OpenAI IPO before 2027?",
            "current_probability": 35,
            "previous_probability": 24,
            "delta_points": 11,
            "window": "24h",
            "volume_24h": 900_000,
            "liquidity": 700_000,
            "source": "Polymarket",
            "category": "TECH",
            "trigger_type": "major_repricing",
        }
        item = _frontend_item(story)
        self.assertEqual(item["headline"], "OpenAI 2026 IPO odds rise from 24% to 35%")
        self.assertNotIn("reprices on prediction markets", item["headline"])
        self.assertNotIn("OpenAI OpenAI", item["headline"])

    def test_frontend_item_rewrites_asset_reprices_copy(self):
        story = {
            "signal_id": "sig-3",
            "market_id": "polymarket:btc-dip",
            "slug": "will-bitcoin-dip-to-55000-by-december-31-2026",
            "headline": "BTC downside risk: ↓ 55,000 reprices",
            "question": "Will Bitcoin dip to $55,000 by December 31, 2026?",
            "current_probability": 72.5,
            "previous_probability": 66.0,
            "delta_points": 6.5,
            "window": "24h",
            "volume_24h": 3_700_000,
            "liquidity": 60_000,
            "source": "Polymarket",
            "category": "CRYPTO",
            "trigger_type": "breakout",
        }
        item = _frontend_item(story)
        self.assertEqual(item["headline"], "BTC $55K downside risk rises from 66% to 72%")
        self.assertNotIn("reprices", item["headline"].lower())

    def test_frontend_item_rewrites_bare_question_headlines(self):
        cases = [
            (
                "Rippling IPO before 2027?",
                "Rippling IPO before 2027?",
                "Rippling IPO odds jump",
                27,
                12.5,
                14.5,
                "TECH",
            ),
            (
                "Will Toy Story 5 be the top grossing movie of 2026?",
                "Will Toy Story 5 be the top grossing movie of 2026?",
                "Chances of Toy Story 5 being the top grossing movie of 2026 rose from 15% to 37%",
                36.8,
                15.45,
                21.35,
                "WEIRD",
            ),
            (
                "Will Benjamin Netanyahu be the next Prime Minister of Israel?",
                "Will Benjamin Netanyahu be the next Prime Minister of Israel?",
                "Chances of Benjamin Netanyahu being the next Prime Minister of Israel rose from 34% to 39%",
                39,
                33.5,
                5.5,
                "WORLD",
            ),
        ]
        for idx, (headline, question, expected, prob, prev, delta, category) in enumerate(cases):
            with self.subTest(expected=expected):
                item = _frontend_item({
                    "signal_id": f"sig-case-{idx}",
                    "market_id": f"polymarket:case-{idx}",
                    "slug": f"case-{idx}",
                    "headline": headline,
                    "question": question,
                    "current_probability": prob,
                    "previous_probability": prev,
                    "delta_points": delta,
                    "window": "24h",
                    "volume_24h": 100_000,
                    "liquidity": 50_000,
                    "source": "Polymarket",
                    "category": category,
                    "trigger_type": "breakout",
                })
                self.assertEqual(item["headline"], expected)

    def test_owner_component_headline_includes_subject_move_odds_and_window(self):
        story = {
            "signal_id": "sig-iran",
            "market_id": "polymarket:iran-nuclear",
            "slug": "us-iran-nuclear-deal-before-2027",
            "headline": "US-Iran nuclear deal odds jump",
            "question": "US-Iran nuclear deal before 2027?",
            "current_probability": 87.5,
            "previous_probability": 73.0,
            "delta_points": 14.5,
            "window": "3d",
            "volume_24h": 84_000,
            "liquidity": 50_000,
            "source": "Polymarket",
            "category": "WORLD",
            "trigger_type": "major_repricing",
        }
        item = _frontend_item(story)
        self.assertIn("US-Iran nuclear deal", item["headline"])
        self.assertIn("73%", item["headline"])
        self.assertIn("88%", item["headline"])
        self.assertNotIn("3d", item["headline"])
        self.assertNotIn("nuclear-deal", item["headline"])

    def test_owner_ticker_label_contains_context_not_bare_odds_move(self):
        story = {
            "signal_id": "sig-iran-war",
            "market_id": "polymarket:iran-war",
            "slug": "will-the-us-invade-iran-before-2027",
            "headline": "U.S. invasion of Iran odds fall",
            "question": "Will the U.S. invade Iran before 2027?",
            "current_probability": 16.5,
            "previous_probability": 26.5,
            "delta_points": -10.0,
            "window": "6h",
            "volume_24h": 36_300_000,
            "liquidity": 100_000,
            "source": "Polymarket",
            "category": "WORLD",
            "trigger_type": "major_repricing",
        }
        item = _frontend_item(story)
        self.assertIn("U.S.-Iran invasion risk", item["tickerLabel"])
        self.assertLessEqual(len(item["tickerLabel"].split()), 7)
        self.assertNotIn("Who will", item["tickerLabel"])

    def test_article_context_headline_uses_journalism_components(self):
        headline = _context_first_headline({
            "question": "US-Iran nuclear deal before 2027?",
            "current_probability": 87.5,
            "previous_probability": 73.0,
            "delta_points": 14.5,
            "window": "3d",
        }, [])
        self.assertEqual(headline, "US-Iran nuclear deal odds jump from 73% to 88%")

    def test_major_world_cup_move_is_allowed_as_public_signal(self):
        item = {
            "signal_id": "sig-world-cup",
            "market_id": "polymarket:usa-group-d",
            "slug": "will-usa-win-group-d-in-the-2026-fifa-world-cup",
            "headline": "USA World Cup group odds jump",
            "question": "Will USA win Group D in the 2026 FIFA World Cup?",
            "probability": 68.5,
            "previousProbability": 37.5,
            "deltaPoints": 31.0,
            "window": "7d",
            "volumeRaw": 58_500,
            "liquidityRaw": 89_000,
            "source": "Polymarket",
            "category": "WORLD",
            "route": "homepage",
        }
        self.assertTrue(_is_public_homepage_item(item))
        self.assertGreater(_frontpage_importance_score(item), 0)

    def test_frontend_keeps_liquidity_first_lead_when_previous_lead_exists(self):
        old_lead = self._story("iran", "US-Iran nuclear deal odds jump", 88, 73, 15, "24h", 84_000)
        alternative = self._story("fed", "Fed rate-hike odds jump", 59, 34, 25, "24h", 1_800_000)
        alternative["liquidity"] = 200_000
        with tempfile.TemporaryDirectory() as tmp:
            previous_home = {"lead": {"slug": "iran", "marketId": "polymarket:iran"}}
            with open(os.path.join(tmp, "home.json"), "w") as f:
                json.dump(previous_home, f)
            old_env = os.environ.get("PMN_FRONTEND_V2_DIR")
            os.environ["PMN_FRONTEND_V2_DIR"] = tmp
            try:
                payload = build_frontend_v2([old_lead, alternative])
            finally:
                if old_env is None:
                    os.environ.pop("PMN_FRONTEND_V2_DIR", None)
                else:
                    os.environ["PMN_FRONTEND_V2_DIR"] = old_env
        self.assertEqual(payload["lead"]["slug"], "fed")

    def _story(self, slug, question, prob, previous, delta, window, volume):
        return {
            "signal_id": f"sig-{slug}",
            "story_id": f"story-{slug}",
            "market_id": f"polymarket:{slug}",
            "slug": slug,
            "headline": question,
            "question": question,
            "current_probability": prob,
            "previous_probability": previous,
            "delta_points": delta,
            "window": window,
            "volume_24h": volume,
            "liquidity": 100_000,
            "source": "Polymarket",
            "category": "WORLD" if "Iran" in question or "US-Iran" in question else "MACRO",
            "trigger_type": "major_repricing",
            "source_url": f"https://polymarket.com/event/{slug}",
        }


if __name__ == "__main__":
    unittest.main()
