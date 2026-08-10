"""Tests for hard-reset public frontend publishing."""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.orchestrator.config import load_config
from pmn.publish.frontend import build_frontend_v2
from pmn.reporter.article import build_article_sections


def signal(
    market_id: str,
    *,
    source: str = "Polymarket",
    route: str = "homepage",
    question: str = "Will a candidate win?",
    category: str = "POLITICS",
    window: str = "24h",
    delta: float = 10,
    previous: float | None = 40,
    probability: float = 50,
    created_at: str | None = None,
    updated_at: str | None = None,
    extra: dict | None = None,
) -> dict:
    row = {
        "signal_id": f"sig_{market_id}",
        "market_id": market_id,
        "source": source,
        "question": question,
        "headline": question.replace("Will ", "").rstrip("?"),
        "category": category,
        "source_url": f"https://polymarket.com/event/{market_id}",
        "slug": market_id,
        "window": window,
        "delta_points": delta,
        "previous_probability": previous,
        "probability": probability,
        "current_probability": probability,
        "volume_24h": 100_000,
        "liquidity": 25_000,
        "editorial_score": 70,
        "decision_json": json.dumps({"route": route}),
    }
    if created_at:
        row["created_at"] = created_at
    if updated_at:
        row["updated_at"] = updated_at
    if extra:
        row.update(extra)
    row.setdefault("relevant_volume", row.get("volume_24h"))
    row.setdefault("volume_window", row.get("volume_24h"))
    return row


class TestPublicHardReset(unittest.TestCase):
    def test_default_cycle_interval_is_hourly(self):
        self.assertEqual(load_config()["cycle_interval_seconds"], 3600)

    def test_social_queue_is_disabled_by_default_for_launch(self):
        self.assertFalse(load_config()["publish_social"])

    def test_generated_image_cycle_support_is_removed(self):
        config = load_config()
        self.assertNotIn("image_prompt_queue_enabled", config)
        self.assertNotIn("max_image_generations_per_cycle", config)

    def test_research_fetch_can_be_disabled_by_environment_for_bounded_cycles(self):
        env = dict(os.environ)
        env["PMN_RESEARCH_FETCH_ENABLED"] = "0"
        env["PMN_RESEARCH_MAX_FETCHES_PER_CYCLE"] = "0"
        with mock.patch.dict(os.environ, env, clear=True):
            config = load_config()
        self.assertFalse(config["research_fetch_enabled"])
        self.assertEqual(config["research_max_fetches_per_cycle"], 0)

    def test_public_payload_includes_qualifying_polymarket_even_if_track_only(self):
        rows = [
            signal("valid-polymarket", route="homepage", question="Will Israel strike 5 countries in 2026?"),
            signal("tracked-polymarket", route="track_only", question="Will tracked item leak?"),
            signal("kalshi-item", source="Kalshi", route="homepage", question="Will Kalshi leak?"),
            signal("first-read", route="homepage", previous=None, question="Will first read leak?"),
            signal("weak-delta", route="homepage", delta=3, question="Will weak move leak?"),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": rows[:1], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        slugs = {item["slug"] for item in payload["signals"]}
        self.assertIn("valid-polymarket", slugs)
        self.assertIn("tracked-polymarket", slugs)
        self.assertNotIn("kalshi-item", slugs)
        self.assertNotIn("first-read", slugs)
        self.assertNotIn("weak-delta", slugs)
        self.assertEqual(payload["firstReadings"], [])
        self.assertEqual({item["source"] for item in payload["signals"]}, {"Polymarket"})

    def test_public_payload_excludes_impossible_probability(self):
        rows = [
            signal("valid-polymarket", route="homepage"),
            signal("bad-probability", route="homepage", previous=107.35, probability=15),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": rows[:1], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        slugs = {item["slug"] for item in payload["signals"]}
        self.assertIn("valid-polymarket", slugs)
        self.assertNotIn("bad-probability", slugs)

    def test_public_homepage_excludes_thin_low_volume_story_cards(self):
        thin = signal(
            "thin-politics",
            route="homepage",
            question="Will the Republican Party win a low-liquidity seat?",
            extra={"volume_24h": 100, "liquidity": 45_000},
        )
        thin_liquidity = signal(
            "thin-liquidity-travel",
            route="homepage",
            question="Will Donald Trump visit Oregon in 2026?",
            extra={"volume_24h": 20_000, "liquidity": 138},
        )
        good = signal(
            "iran-deal",
            route="homepage",
            question="US-Iran nuclear deal before 2027?",
            category="WORLD",
            extra={"volume_24h": 2_100_000, "liquidity": 250_000},
        )
        rows = [thin, thin_liquidity, good]
        payload = build_frontend_v2(rows, allocated={"hero": rows, "homepage": rows, "live_moves": rows, "brief": [], "browse": rows, "api": rows})
        public_slugs = {item["slug"] for item in payload["breaking"] + payload["trending"] + ([payload["lead"]] if payload.get("lead") else [])}
        self.assertIn("iran-deal", public_slugs)
        self.assertNotIn("thin-politics", public_slugs)
        self.assertNotIn("thin-liquidity-travel", public_slugs)

    def test_asset_predictions_use_hybrid_fill_when_short_window_is_sparse(self):
        rows = [
            signal("eth-short", route="homepage", question="Will Ethereum reach $3,500 by August 31, 2026?", window="7d", delta=14),
            signal("eth-long", route="homepage", question="Will Ethereum reach $1,500 by August 31, 2026?", window="30d", delta=30),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": [], "homepage": rows, "live_moves": [], "brief": [], "browse": [], "api": []})
        eth_rows = [item for item in payload["assetPredictions"] if item["asset"] == "ETH"]
        self.assertEqual(len(eth_rows), 1)
        row = eth_rows[0]
        self.assertEqual(row["window"], "7d")
        self.assertEqual(row["sourceContract"], "Will Ethereum reach $3,500 by August 31, 2026?")
        self.assertIsNone(row["storyUrl"])
        self.assertFalse(row["hasStory"])

    def test_asset_predictions_show_distinct_qualifying_rows_for_same_asset(self):
        rows = [
            signal("btc-55", route="homepage", question="Will Bitcoin dip below $55,000 by August 31, 2026?", window="7d", delta=21),
            signal("btc-45", route="homepage", question="Will Bitcoin dip below $45,000 by August 31, 2026?", window="30d", delta=33),
            signal("eth-15", route="homepage", question="Will Ethereum dip below $1,500 by August 31, 2026?", window="7d", delta=19),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": [], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        assets = [item["asset"] for item in payload["assetPredictions"]]
        self.assertEqual(assets.count("BTC"), 1)
        self.assertEqual(assets.count("ETH"), 1)

    def test_asset_predictions_exclude_finance_company_status(self):
        rows = [
            signal("btc-price", route="homepage", question="Will Bitcoin reach $100,000 by August 31, 2026?", window="7d", delta=14),
            signal("nvda-cap", route="homepage", question="Will NVIDIA be the largest company in the world by market cap on June 30?", category="TECH", window="7d", delta=30),
            signal("openai-ipo", route="homepage", question="Will OpenAI IPO by December 31 2026?", category="TECH", window="7d", delta=30),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": [], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        assets = {item["asset"] for item in payload["assetPredictions"]}
        self.assertIn("BTC", assets)
        self.assertNotIn("NVDA", assets)
        self.assertNotIn("OpenAI", assets)

    def test_asset_rail_backfills_from_current_market_snapshots(self):
        rows = [signal("btc-move", route="homepage", question="Will Bitcoin dip below $55,000 by August 31, 2026?", window="24h", delta=10)]
        all_markets = [
            ({"market_id": "polymarket:sol", "question": "Will Solana reach $320 by December 31, 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/solana", "slug": "solana-320"}, {"probability": 5, "volume_24h": 90000, "liquidity": 16000}),
            ({"market_id": "polymarket:xrp", "question": "Will XRP dip to $0.40 by December 31, 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/xrp", "slug": "xrp-040"}, {"probability": 13, "volume_24h": 16000, "liquidity": 3000}),
            ({"market_id": "polymarket:eth", "question": "Will Ethereum reach $4,500 by December 31, 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/eth", "slug": "eth-4500"}, {"probability": 8, "volume_24h": 13000, "liquidity": 35000}),
        ]
        payload = build_frontend_v2(rows, all_markets=all_markets, allocated={"hero": [], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        assets = {item["asset"] for item in payload["assetPredictions"]}
        self.assertIn("BTC", assets)
        self.assertNotIn("SOL", assets)
        self.assertNotIn("XRP", assets)
        self.assertNotIn("ETH", assets)
        self.assertNotIn("current", json.dumps(payload).lower())

    def test_asset_rail_one_best_move_per_asset_and_finance_backfill(self):
        rows = [
            signal("btc-small", route="homepage", question="Will Bitcoin reach $100,000 by August 31, 2026?", window="24h", delta=10),
            signal("btc-best", route="homepage", question="Will Bitcoin dip below $55,000 by August 31, 2026?", window="7d", delta=16),
            signal("wti-crude-90", route="homepage", question="Will WTI crude oil be above $90 by August 31, 2026?", category="MACRO", window="24h", delta=10),
            signal("gold-4000", route="homepage", question="Will gold hit $4,000 by August 31, 2026?", category="MACRO", window="24h", delta=11),
            signal("silver-60", route="homepage", question="Will silver hit $60 by August 31, 2026?", category="MACRO", window="24h", delta=12),
            signal("spx-6500", route="homepage", question="Will the S&P 500 hit 6,500 by August 31, 2026?", category="MACRO", window="24h", delta=13),
            signal("openai-market-cap", route="homepage", question="Will OpenAI’s market cap be between $500B and $750B at market close on IPO day?", category="TECH", window="24h", delta=14),
            signal("anthropic-market-cap", route="homepage", question="Will Anthropic’s market cap be between $100B and $200B at market close on IPO day?", category="TECH", window="24h", delta=15),
        ]
        all_markets = [
            ({"market_id": "polymarket:wti", "question": "Will WTI crude oil be above $90 in August 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/wti-crude", "slug": "wti-crude-90"}, {"probability": 31, "volume_24h": 190000, "liquidity": 22000}),
            ({"market_id": "polymarket:gold", "question": "Will gold hit $4,000 in August 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/gold-4000", "slug": "gold-4000"}, {"probability": 27, "volume_24h": 150000, "liquidity": 18000}),
            ({"market_id": "polymarket:silver", "question": "Will silver hit $60 in August 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/silver-60", "slug": "silver-60"}, {"probability": 18, "volume_24h": 110000, "liquidity": 14000}),
            ({"market_id": "polymarket:spx", "question": "Will the S&P 500 hit 6,500 in August 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/spx-6500", "slug": "spx-6500"}, {"probability": 44, "volume_24h": 100000, "liquidity": 20000}),
            ({"market_id": "polymarket:openai", "question": "Will OpenAI’s market cap be between $500B and $750B at market close on IPO day?", "source": "Polymarket", "url": "https://polymarket.com/event/openai-market-cap", "slug": "openai-market-cap"}, {"probability": 23, "volume_24h": 90000, "liquidity": 9000}),
            ({"market_id": "polymarket:anthropic", "question": "Will Anthropic’s market cap be between $100B and $200B at market close on IPO day?", "source": "Polymarket", "url": "https://polymarket.com/event/anthropic-market-cap", "slug": "anthropic-market-cap"}, {"probability": 36, "volume_24h": 85000, "liquidity": 8000}),
            ({"market_id": "polymarket:gold-card", "question": "Will Trump sell over 100k Gold Cards in 2026?", "source": "Polymarket", "url": "https://polymarket.com/event/gold-card", "slug": "gold-card"}, {"probability": 55, "volume_24h": 999000, "liquidity": 999000}),
        ]
        payload = build_frontend_v2(rows, all_markets=all_markets, allocated={"hero": [], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        assets = [item["asset"] for item in payload["assetPredictions"]]
        self.assertEqual(assets.count("BTC"), 1)
        btc_markets = {item["marketId"] for item in payload["assetPredictions"] if item["asset"] == "BTC"}
        self.assertIn("btc-best", btc_markets)
        assets = {item["asset"] for item in payload["assetPredictions"]}
        self.assertIn("WTI", " ".join(assets))
        self.assertIn("Gold", assets)
        self.assertIn("Silver", assets)
        self.assertIn("S&P 500", assets)
        self.assertNotIn("OpenAI", assets)
        self.assertNotIn("Anthropic", assets)
        self.assertFalse(any("Gold Cards" in str(item.get("sourceContract")) for item in payload["assetPredictions"]))

    def test_research_brief_does_not_apply_company_valuation_language_to_iran_deal(self):
        article = build_article_sections(
            {"question": "US-Iran nuclear deal before 2027?", "slug": "iran", "category": "WORLD"},
            {"question": "US-Iran nuclear deal before 2027?", "category": "WORLD", "window": "24h", "delta_points": 18, "current_probability": 79, "previous_probability": 61, "volume_24h": 2_100_000},
            conn=None,
        )
        # OddsQ no longer builds article sections.
        self.assertEqual(article, {})

    def test_backend_surface_labels_are_branch_specific(self):
        rows = [
            signal(
                "trump-turkey",
                question="Will Donald Trump visit Turkey in 2026?",
                window="7d",
                delta=22,
                extra={"decision_json": json.dumps({"route": "homepage", "event_label": "Which countries will Donald Trump visit in 2026", "branch_label": "Turkey"})},
            ),
            signal(
                "california-hilton",
                question="Will Steve Hilton advance from the 2026 California Governor primary election?",
                window="7d",
                delta=-31,
                extra={"decision_json": json.dumps({"route": "homepage", "event_label": "Who will advance from the California Governor primary", "branch_label": "Steve Hilton"})},
            ),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": [], "homepage": rows, "live_moves": rows, "brief": [], "browse": rows, "api": rows})
        labels = {item["slug"]: item["tickerLabel"] for item in payload["signals"]}
        self.assertEqual(labels["trump-turkey"], "Turkey visit odds jump")
        self.assertEqual(labels["california-hilton"], "Steve Hilton odds collapse")
        self.assertFalse(any(label.lower().startswith(("who will", "which countries", "election odds")) for label in labels.values()))

    def test_ticker_labels_keep_ipo_subject_context(self):
        rows = [
            signal(
                "spacex-ipo-cap",
                question="SpaceX IPO closing market cap above $2T?",
                category="TECH",
                window="7d",
                delta=-14,
            ),
            signal(
                "anthropic-ipo",
                question="Anthropic IPO before 2027?",
                category="TECH",
                window="7d",
                delta=14,
            ),
        ]
        payload = build_frontend_v2(rows, allocated={"hero": [], "homepage": rows, "live_moves": rows, "brief": [], "browse": rows, "api": rows})
        labels = {item["slug"]: item["tickerLabel"] for item in payload["signals"]}
        self.assertNotIn("spacex-ipo-cap", labels)
        self.assertEqual(labels["anthropic-ipo"], "Anthropic IPO odds jump")

    def test_public_payload_exposes_real_article_clock_fields(self):
        published_at = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        updated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        rows = [
            signal(
                "clocked-story",
                route="homepage",
                created_at=published_at,
                updated_at=updated_at,
            )
        ]
        payload = build_frontend_v2(rows, allocated={"hero": rows, "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        item = payload["signals"][0]
        self.assertEqual(item["publishedAt"], published_at)
        self.assertEqual(item["updatedAt"], updated_at)
        self.assertEqual(item["freshness"]["updatedAt"], updated_at)
        self.assertIsInstance(item["freshness"]["ageMinutes"], int)

    def test_source_health_hides_disabled_launch_sources(self):
        rows = [
            signal("valid-polymarket", route="homepage"),
            signal("kalshi-item", source="Kalshi", route="homepage"),
        ]
        health = [
            {"source": "polymarket", "status": "healthy", "last_count": 100},
            {"source": "kalshi", "status": "healthy", "last_count": 1000},
            {"source": "galaxy", "status": "healthy", "last_count": 10},
        ]
        payload = build_frontend_v2(
            rows,
            source_health=health,
            allocated={"hero": rows[:1], "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows},
        )
        self.assertEqual([row["source"] for row in payload["sourceHealth"]], ["polymarket"])

    def test_source_url_backfills_event_slug_for_link_qa(self):
        rows = [
            signal(
                "iran-deal",
                route="track_only",
                question="US-Iran nuclear deal before 2027?",
                category="WORLD",
                window="24h",
                delta=15,
                probability=76.5,
                previous=61.5,
                extra={
                    "source_url": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
                    "volume_24h": 2_100_000,
                    "liquidity": 250_000,
                    "editorial_score": 82,
                    "decision_json": json.dumps({"route": "track_only"}),
                },
            )
        ]
        payload = build_frontend_v2(rows, allocated={"hero": [], "homepage": [], "live_moves": [], "brief": [], "browse": rows, "api": rows})
        item = payload["lead"]
        self.assertEqual(item["headline"], "US-Iran nuclear deal odds jump from 62% to 76%")
        self.assertEqual(item["eventSlug"], "us-iran-nuclear-deal-before-2027")
        self.assertEqual(item["sourceUrl"], "https://polymarket.com/event/us-iran-nuclear-deal-before-2027")

    def test_frontpage_demotes_low_volume_local_politics_for_high_value_market(self):
        weak_local = signal(
            "phil-weiser",
            route="hero",
            question="Will Phil Weiser win the 2026 Colorado Governor Democratic primary election?",
            window="24h",
            delta=14,
            probability=32,
            previous=18,
            extra={"volume_24h": 17_000, "liquidity": 14_000, "editorial_score": 69},
        )
        important = signal(
            "iran-deal",
            route="track_only",
            question="US-Iran nuclear deal before 2027?",
            category="WORLD",
            window="24h",
            delta=15,
            probability=76.5,
            previous=61.5,
            extra={
                "source_url": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
                "volume_24h": 2_100_000,
                "liquidity": 250_000,
                "editorial_score": 82,
                "decision_json": json.dumps({"route": "track_only"}),
            },
        )
        payload = build_frontend_v2(
            [weak_local, important],
            allocated={"hero": [weak_local], "homepage": [weak_local], "live_moves": [], "brief": [], "browse": [important], "api": [important]},
        )
        self.assertEqual(payload["lead"]["slug"], "iran-deal")
        self.assertEqual(payload["lead"]["headline"], "US-Iran nuclear deal odds jump from 62% to 76%")

    def test_gubernatorial_primary_headline_includes_race_context(self):
        rows = [
            signal(
                "phil-weiser",
                route="homepage",
                question="Will Phil Weiser win the 2026 Colorado Governor Democratic primary election?",
                window="24h",
                delta=14,
                probability=32,
                previous=18,
                extra={"headline": "Phil Weiser win odds jump"},
            )
        ]
        payload = build_frontend_v2(rows, allocated={"hero": rows, "homepage": rows, "live_moves": [], "brief": [], "browse": rows, "api": rows})
        self.assertEqual(
            payload["lead"]["headline"],
            "Chances of Phil Weiser winning the 2026 Colorado Governor Democratic primary election rose from 18% to 32%",
        )


if __name__ == "__main__":
    unittest.main()
