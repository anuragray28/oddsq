"""Tests for the PMN editorial engine: topics, scoring, dedupe, windows, routing,
sense, synthesize, report_plan, and learn modules.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

# Ensure repo root is importable
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.editorial.topics import (
    TopicClass,
    attention_score,
    brand_fit_score,
    topic_class_for,
)
from pmn.editorial.dedupe import DuplicationTracker, deduplicate_candidates
from pmn.editorial.window_selector import (
    group_signals_by_market,
    select_dominant_window,
)
from pmn.editorial.routing import Route, route_candidate, route_candidates, pick_hero
from pmn.editorial.scoring import (
    compute_layered_scores,
    freshness_label_and_score,
    motion_score,
    narrative_score,
    score_candidates,
)
from pmn.engine.types import LayeredScores, MarketEventCandidate, NarrativeCandidate, StoryType
from pmn.engine.sense import build_market_event_candidates
from pmn.engine.synthesize import synthesize_narrative_candidates
from pmn.engine.report_plan import build_report_plan
from pmn.engine.learn import (
    SignalOutcome,
    evaluate_routed_candidates,
    update_learned_weights,
    weak_label_from_outcome,
)


class TestTopicClassification(unittest.TestCase):
    def test_core_topics(self):
        self.assertEqual(topic_class_for("Iran ceasefire odds", "WORLD"), TopicClass.CORE)
        self.assertEqual(topic_class_for("Fed rate cut probability", "MACRO"), TopicClass.CORE)
        self.assertEqual(topic_class_for("Bitcoin ETF approval", "CRYPTO"), TopicClass.CORE)

    def test_sports_detected(self):
        self.assertEqual(topic_class_for("NBA champion 2026", "SPORTS"), TopicClass.SPORTS)
        self.assertEqual(topic_class_for("Will the Lakers win the finals?", ""), TopicClass.SPORTS)

    def test_low_value_weird(self):
        self.assertEqual(topic_class_for("Will aliens land in 2026?", ""), TopicClass.LOW_VALUE)
        self.assertEqual(topic_class_for("Spencer Pratt reality show", ""), TopicClass.LOW_VALUE)

    def test_attention_trump_high(self):
        score = attention_score("Trump election odds", "POLITICS", volume_24h=1_500_000)
        self.assertGreaterEqual(score, 80)

    def test_attention_local_low(self):
        score = attention_score("Mayor of Springfield city council race", "POLITICS")
        self.assertLessEqual(score, 50)

    def test_brand_fit_core_high(self):
        score = brand_fit_score("Iran war risk", "WORLD")
        self.assertGreaterEqual(score, 80)

    def test_brand_fit_sports_capped(self):
        score = brand_fit_score("NBA finals MVP", "SPORTS")
        self.assertLessEqual(score, 60)


class TestDedupe(unittest.TestCase):
    def test_same_market_penalty(self):
        tracker = DuplicationTracker(
            live_market_ids={"poly-1"},
            live_cluster_keys={"geo:iran"},
        )
        self.assertEqual(tracker.penalty("poly-1", "geo:iran"), 100.0)
        self.assertEqual(tracker.penalty("poly-2", "geo:iran"), 50.0)
        self.assertEqual(tracker.penalty("poly-2", "geo:china"), 0.0)

    def test_deduplicate_candidates(self):
        tracker = DuplicationTracker(live_cluster_keys={"geo:iran"})
        cands = [
            {"market_id": "m1", "cluster_key": "geo:iran"},
            {"market_id": "m2", "cluster_key": "geo:china"},
        ]
        out = deduplicate_candidates(cands, tracker, keep_threshold=30.0)
        # Sorted by penalty ascending: m2 first (0), m1 second (50)
        self.assertFalse(out[0]["is_duplicate_suppressed"])
        self.assertTrue(out[1]["is_duplicate_suppressed"])


class TestWindowSelector(unittest.TestCase):
    def test_select_dominant_long_window(self):
        signals = [
            {"market_id": "m1", "window": "1h", "delta_points": 3, "volume_24h": 50_000},
            {"market_id": "m1", "window": "24h", "delta_points": 5, "volume_24h": 50_000},
            {"market_id": "m1", "window": "7d", "delta_points": 18, "volume_24h": 50_000},
        ]
        result = select_dominant_window(signals)
        self.assertEqual(result["dominant_window"], "7d")
        self.assertIn("1h", result["supporting_windows"])
        self.assertIn("24h", result["supporting_windows"])

    def test_select_dominant_short_shock(self):
        signals = [
            {"market_id": "m1", "window": "1h", "delta_points": 15, "volume_24h": 200_000, "trigger_type": "velocity_spike"},
            {"market_id": "m1", "window": "24h", "delta_points": 2, "volume_24h": 200_000},
        ]
        result = select_dominant_window(signals)
        self.assertEqual(result["dominant_window"], "1h")


class TestRouting(unittest.TestCase):
    def test_hero_route_for_core(self):
        scores = LayeredScores(
            attention=90, narrative=80, conviction=75, motion=85,
            freshness=90, brand_fit=95, duplication_penalty=0,
        )
        cand = {
            "question": "Iran war risk",
            "category": "WORLD",
            "dominant_window": "1h",
            "trigger_types": ["major_repricing"],
            "is_duplicate_suppressed": False,
        }
        route = route_candidate(cand, scores)
        self.assertEqual(route, Route.HERO)

    def test_sports_capped(self):
        scores = LayeredScores(
            attention=80, narrative=70, conviction=60, motion=70,
            freshness=80, brand_fit=40, duplication_penalty=0,
        )
        cand = {
            "question": "NBA finals",
            "category": "SPORTS",
            "dominant_window": "24h",
            "trigger_types": ["absolute_delta"],
        }
        route = route_candidate(cand, scores)
        self.assertEqual(route, Route.HOMEPAGE)

    def test_low_value_ignored(self):
        scores = LayeredScores(
            attention=30, narrative=20, conviction=10, motion=10,
            freshness=50, brand_fit=5, duplication_penalty=0,
        )
        cand = {
            "question": "Alien invasion odds",
            "category": "WEIRD",
            "dominant_window": "24h",
            "trigger_types": ["absolute_delta"],
        }
        route = route_candidate(cand, scores)
        self.assertEqual(route, Route.IGNORE)

    def test_api_only_for_useful_niche(self):
        # Low narrative/attention but strong conviction+motion -> useful edge,
        # not a strong public story. Use 24h so it does not get routed to live strip.
        scores = LayeredScores(
            attention=25, narrative=25, conviction=70, motion=75,
            freshness=90, brand_fit=30, duplication_penalty=0,
        )
        cand = {
            "question": "Some obscure macro contract",
            "category": "MACRO",
            "dominant_window": "24h",
            "trigger_types": ["velocity_spike"],
        }
        route = route_candidate(cand, scores)
        self.assertEqual(route, Route.API_ONLY)

    def test_pick_hero(self):
        candidates = [
            {"route": Route.HERO.value, "scores": {"hero_score": 90, "attention": 80, "motion": 70}},
            {"route": Route.HERO.value, "scores": {"hero_score": 85, "attention": 90, "motion": 80}},
            {"route": Route.HOMEPAGE.value, "scores": {"hero_score": 70, "attention": 60, "motion": 60}},
        ]
        hero = pick_hero(candidates)
        self.assertIsNotNone(hero)
        self.assertEqual(hero["scores"]["hero_score"], 90)


class TestLayeredScoring(unittest.TestCase):
    def test_score_formulas(self):
        scores = LayeredScores(
            attention=80, narrative=70, conviction=60, motion=50,
            freshness=90, brand_fit=85, duplication_penalty=10,
        )
        self.assertGreater(scores.hero, 0)
        self.assertGreater(scores.homepage, 0)
        self.assertGreater(scores.brief, 0)
        self.assertGreater(scores.live_move, 0)
        self.assertGreater(scores.api, 0)
        # Penalty applied
        self.assertLess(scores.hero, scores.edge)

    def test_motion_score_reversal(self):
        score = motion_score(8, "1h", ["reversal"])
        self.assertGreater(score, motion_score(8, "1h", ["absolute_delta"]))

    def test_freshness_label_long_window_looser(self):
        # Freshness is looser for long windows
        label_short, score_short = freshness_label_and_score("2026-06-01T00:00:00Z", "1h")
        label_long, score_long = freshness_label_and_score("2026-06-01T00:00:00Z", "30d")
        self.assertGreaterEqual(score_long, score_short)

    def test_compute_layered_scores(self):
        cand = {
            "question": "Trump election odds",
            "category": "POLITICS",
            "dominant_window": "24h",
            "delta_points": 18,
            "volume_24h": 1_000_000,
            "liquidity": 2_000_000,
            "confidence": 0.85,
            "current_probability": 65,
            "detected_at": "2026-06-04T08:00:00Z",
            "trigger_types": ["major_repricing", "threshold_crossing"],
        }
        scores = compute_layered_scores(cand)
        self.assertGreaterEqual(scores.attention, 70)
        self.assertGreaterEqual(scores.conviction, 70)
        self.assertGreaterEqual(scores.motion, 55)
        self.assertGreaterEqual(scores.brand_fit, 80)


class TestSenseAndSynthesize(unittest.TestCase):
    def test_build_market_event_candidates(self):
        signals = [
            {"market_id": "m1", "window": "1h", "delta_points": 3, "volume_24h": 50_000,
             "source": "Polymarket", "question": "Iran war?", "category": "WORLD",
             "current_probability": 55, "previous_probability": 52, "detected_at": "2026-06-04T08:00:00Z"},
            {"market_id": "m1", "window": "7d", "delta_points": 18, "volume_24h": 50_000,
             "source": "Polymarket", "question": "Iran war?", "category": "WORLD",
             "current_probability": 55, "previous_probability": 37, "detected_at": "2026-06-04T08:00:00Z"},
            {"market_id": "m2", "window": "24h", "delta_points": 5, "volume_24h": 10_000,
             "source": "Kalshi", "question": "Fed cut?", "category": "MACRO",
             "current_probability": 40, "previous_probability": 35, "detected_at": "2026-06-04T08:00:00Z"},
        ]
        candidates = build_market_event_candidates(signals)
        self.assertEqual(len(candidates), 2)
        m1 = next(c for c in candidates if c.market_id == "m1")
        self.assertEqual(m1.dominant_window, "7d")
        self.assertIn("1h", m1.supporting_windows)

    def test_synthesize_narratives(self):
        cands = [
            MarketEventCandidate(
                market_id="m1", source="Poly", question="Iran war?", category="WORLD",
                cluster_key="geo:iran", current_probability=55, previous_probability=37,
                deltas={"7d": 18}, dominant_window="7d", trigger_types=["sustained_grind"],
                detected_at="2026-06-04T08:00:00Z",
            ),
            MarketEventCandidate(
                market_id="m2", source="Poly", question="Iran peace deal?", category="WORLD",
                cluster_key="geo:iran", current_probability=20, previous_probability=30,
                deltas={"7d": -10}, dominant_window="7d", trigger_types=["major_repricing"],
                detected_at="2026-06-04T08:00:00Z",
            ),
            MarketEventCandidate(
                market_id="m3", source="Kalshi", question="Fed rate cut", category="MACRO",
                cluster_key="macro:fed", current_probability=40, previous_probability=35,
                deltas={"24h": 5}, dominant_window="24h", trigger_types=["absolute_delta"],
                detected_at="2026-06-04T08:00:00Z",
            ),
        ]
        narratives = synthesize_narrative_candidates(cands)
        self.assertEqual(len(narratives), 2)
        iran = next(n for n in narratives if n.cluster_key == "geo:iran")
        self.assertEqual(iran.lead_market_id, "m1")
        self.assertEqual(len(iran.supporting_candidates), 1)


class TestReportPlan(unittest.TestCase):
    def test_build_report_plan(self):
        lead = MarketEventCandidate(
            market_id="m1", source="Poly", question="Iran war?", category="WORLD",
            cluster_key="geo:iran", current_probability=55, previous_probability=37,
            deltas={"7d": 18}, dominant_window="7d", trigger_types=["sustained_grind"],
            detected_at="2026-06-04T08:00:00Z",
        )
        nar = NarrativeCandidate(
            cluster_key="geo:iran", lead_market_id="m1", lead_candidate=lead,
            narrative_angle="Iran risk rises over the week",
            strongest_evidence=["18-point move in 7d", "probability shifted from 37% to 55%"],
        )
        nar.route = Route.HOMEPAGE
        nar.story_type = StoryType.SUSTAINED_BELIEF_SHIFT
        plan = build_report_plan(nar)
        self.assertIn("Iran", plan.headline_intent)
        self.assertEqual(plan.article_type, "homepage_card")
        self.assertIn("homepage", plan.target_outputs)
        self.assertTrue(plan.forbidden_phrases)


class TestLearningHooks(unittest.TestCase):
    def test_weak_label_continued_move(self):
        signal = {"signal_id": "s1", "market_id": "m1", "current_probability": 60}
        out = weak_label_from_outcome(signal, later_prob=65, initial_delta=5)
        self.assertEqual(out.label, "valuable_edge")

    def test_weak_label_noise(self):
        signal = {"signal_id": "s1", "market_id": "m1", "current_probability": 60}
        out = weak_label_from_outcome(signal, later_prob=55, initial_delta=5)
        self.assertEqual(out.label, "noise")

    def test_evaluate_routed_candidates(self):
        candidates = [
            {"route": "homepage", "scores": {"duplication_penalty": 0}, "confidence": 0.8, "topic_class": "core", "is_duplicate_suppressed": False},
            {"route": "api_only", "scores": {"duplication_penalty": 0}, "confidence": 0.6, "topic_class": "core", "is_duplicate_suppressed": False},
            {"route": "ignore", "scores": {"duplication_penalty": 50}, "confidence": 0.3, "topic_class": "low_value", "is_duplicate_suppressed": True},
        ]
        metrics = evaluate_routed_candidates(candidates)
        self.assertEqual(metrics["total"], 3)
        self.assertIn("homepage", metrics["routes"])
        self.assertGreater(metrics["avg_confidence"], 0)

    def test_update_learned_weights(self):
        outcomes = [
            SignalOutcome("s1", "m1", "valuable_edge", 1.0, {"scores": {"attention": 80, "conviction": 70}}),
        ]
        weights = update_learned_weights(outcomes)
        self.assertAlmostEqual(sum(weights.values()), 1.0, places=3)


if __name__ == "__main__":
    unittest.main()
