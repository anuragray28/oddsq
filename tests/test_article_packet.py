"""Tests for article packet builder and lifecycle integration."""

from __future__ import annotations

import sqlite3
import sys
import unittest
import tempfile
from pathlib import Path

from pmn.reporter.article import _research_queries, build_article_sections
from pmn.reporter.hermes_engine import HermesWriter, _run_hermes_subprocess
from pmn.reporter.packet import build_reporter_packet
from pmn.reporter.schema import Story
from pmn.research.cache import store_research_context
from pmn.publish.stories import publish_all_story_pages, render_story_html
from pmn.storage.db import execute_schema


class ArticlePacketTests(unittest.TestCase):
    def test_hermes_pty_runner_captures_output(self):
        result = _run_hermes_subprocess(
            [sys.executable, "-c", "print('pty-output')"],
            prompt="unused",
            timeout_seconds=10,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("pty-output", result.stdout)

    def test_editorial_judge_receives_card_only_draft_after_memo_retirement(self):
        story = Story({
            "story_id": "story-1", "signal_id": "signal-1", "market_id": "market-1",
            "headline": "OpenAI IPO outlook gains support before 2027", "subtitle": "A compact factual summary.",
            "body": "A compact factual summary.", "window": "24h",
        })
        packet = {"_raw_signal": {"signal_id": "signal-1", "market_id": "market-1", "window": "24h"}}

        candidate = HermesWriter._judge_candidate(packet, story)

        self.assertEqual(candidate["draft"]["subtitle"], "A compact factual summary.")
        self.assertNotIn("body", candidate["draft"])

    def test_reporter_packet_prefers_exact_event_siblings_with_current_branch_context(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        markets = [
            ("polymarket:toy", "toy-story-5", "Will Toy Story 5 lead the 2026 box office?", "event-movies", "movies-2026", 32),
            ("polymarket:spider", "spider-man", "Will Spider-Man lead the 2026 box office?", "event-movies", "movies-2026", 51),
            ("polymarket:other", "other", "Will Toy Story win a different award?", "event-awards", "awards-2026", 70),
        ]
        for market_id, slug, question, event_id, event_slug, probability in markets:
            conn.execute(
                "INSERT INTO markets (market_id, source, slug, question, status, event_id, event_slug, "
                "source_one_day_price_change, first_seen_at, last_seen_at) "
                "VALUES (?, 'Polymarket', ?, ?, 'active', ?, ?, 0.1, '2026-07-01T00:00:00Z', '2026-07-12T00:00:00Z')",
                (market_id, slug, question, event_id, event_slug),
            )
            conn.execute(
                "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, volume_24h, liquidity, observed_at) "
                "VALUES (?, ?, 'Polymarket', ?, 100000, 20000, '2026-07-12T00:00:00Z')",
                (f"snap-{slug}", market_id, probability),
            )
        signal = {
            "signal_id": "sig-toy",
            "market_id": "polymarket:toy",
            "question": markets[0][2],
            "event_id": "event-movies",
            "event_slug": "movies-2026",
            "current_probability": 32,
            "previous_probability": 45,
            "delta_points": -13,
            "window": "24h",
            "volume_24h": 100000,
            "liquidity": 20000,
            "source": "Polymarket",
            "event_thinking": {
                "route_suggestion": "homepage_story",
                "event_family": "culture",
                "confidence": 0.75,
            },
        }

        packet = build_reporter_packet(signal, conn)

        self.assertEqual(packet["event"]["related_branch_count"], 1)
        self.assertEqual(packet["event"]["related_branches"][0]["market_id"], "polymarket:spider")
        self.assertEqual(packet["event"]["related_branches"][0]["probability"], 51)
        self.assertEqual(packet["event"]["related_branches"][0]["native_changes"]["24h"], 0.1)
        self.assertEqual(packet["event"]["thinking"]["route_suggestion"], "homepage_story")

    def test_build_article_sections_returns_empty(self):
        signal = {
            "signal_id": "sig-1",
            "market_id": "polymarket:mkt-1",
            "question": "Will OpenAI IPO by December 2026?",
            "current_probability": 71,
            "previous_probability": 33,
            "delta_points": 38,
            "window": "30d",
            "volume_24h": 1_820_000,
            "liquidity": 900_000,
            "source_url": "https://polymarket.com/event/openai-ipo",
            "category": "TECH",
            "trigger_type": "major_repricing",
            "cluster_key": "tech:openai",
            "event_slug": "openai-ipo",
        }
        story = {"source_url": "https://polymarket.com/event/openai-ipo"}
        article = build_article_sections(story, signal, conn=None)
        # OddsQ no longer builds article sections.
        self.assertEqual(article, {})

    def test_external_context_is_no_longer_fetched(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        store_research_context(
            conn,
            "openai-ipo",
            [{"source": "Reuters", "title": "OpenAI eyes IPO", "url": "https://reuters.com/1", "summary": "Summary"}],
        )

        signal = {
            "question": "Will OpenAI IPO?",
            "current_probability": 50,
            "previous_probability": 40,
            "delta_points": 10,
            "window": "7d",
            "volume_24h": 100_000,
            "event_slug": "openai-ipo",
        }
        story = {}
        article = build_article_sections(story, signal, conn=conn)
        self.assertEqual(article, {})

    def test_empty_research_cache_returns_empty_article(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)

        signal = {
            "question": "Will something happen?",
            "current_probability": 50,
            "delta_points": 5,
            "window": "24h",
            "volume_24h": 10_000,
            "event_slug": "unknown-event",
        }
        story = {}
        article = build_article_sections(story, signal, conn=conn)
        self.assertEqual(article, {})

    def test_readonly_research_cache_does_not_break_article_build(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")

        signal = {
            "question": "Will something happen?",
            "current_probability": 50,
            "delta_points": 5,
            "window": "24h",
            "volume_24h": 10_000,
            "event_slug": "unknown-event",
        }
        article = build_article_sections({}, signal, conn=conn)
        self.assertEqual(article, {})

    def test_article_sections_can_backfill_from_story_row(self):
        story = {
            "question": "Will Lee Zeldin leave the Trump administration before 2027?",
            "probability": 35,
            "previous_probability": 46,
            "delta_points": -10.5,
            "window": "24h",
            "volume_24h": 29_000,
            "source_url": "https://polymarket.com/event/will-lee-zeldin-leave",
            "category": "POLITICS",
        }
        article = build_article_sections(story, {}, conn=None)
        self.assertEqual(article, {})
    def test_story_page_renders_provider_body_and_sources(self):
        html = render_story_html({
            "slug": "openai-ipo",
            "headline": "OpenAI IPO odds jump after market repricing",
            "question": "Will OpenAI IPO by December 2026?",
            "probability": 71,
            "previous_probability": 33,
            "delta_points": 38,
            "window": "30d",
            "volume_24h": 1_820_000,
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/openai-ipo",
            "body": "The approved editorial brief explains the verified OpenAI IPO repricing without claiming a catalyst.",
            "research_brief": "Reuters and Bloomberg coverage frame the IPO debate.",
            "external_context": [
                {"source": "Reuters", "title": "OpenAI eyes IPO", "url": "https://reuters.com/1", "summary": "Summary"}
            ],
        })
        self.assertIn("approved editorial brief", html)
        self.assertNotIn("Reuters and Bloomberg coverage frame", html)
        self.assertIn("OpenAI eyes IPO", html)
        self.assertIn("https://reuters.com/1", html)
        self.assertIn("Article Sources", html)
        self.assertIn("memo-story-image", html)
        self.assertIn("News Brief", html)
        self.assertNotIn("Outside Context", html)
        self.assertNotIn("PMN Read", html)

    def test_story_page_has_single_blue_source_cta(self):
        html = render_story_html({
            "slug": "openai-ipo",
            "headline": "OpenAI IPO odds jump after market repricing",
            "question": "Will OpenAI IPO by December 2026?",
            "probability": 71,
            "previous_probability": 33,
            "delta_points": 38,
            "window": "30d",
            "volume_24h": 1_820_000,
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/openai-ipo",
        })
        self.assertEqual(html.count("<a class=\"memo-source-button\""), 1)
        self.assertIn("background: linear-gradient(145deg, #0b4db9, #052b73)", html)
        self.assertIn("target=\"_blank\"", html)
        self.assertIn("rel=\"noopener\"", html)

    def test_bulk_story_publish_is_no_longer_a_public_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "existing.html").write_text("keep", encoding="utf-8")
            paths = publish_all_story_pages(
                [{
                    "slug": "new-story",
                    "headline": "New story",
                    "question": "Will something happen?",
                    "probability": 55,
                    "previous_probability": 45,
                    "delta_points": 10,
                    "window": "24h",
                    "volume_24h": 100_000,
                    "source": "Polymarket",
                }],
                out,
            )
            # OddsQ no longer publishes story HTML pages.
            self.assertEqual(paths, [])
            self.assertTrue((out / "existing.html").exists())
            self.assertFalse((out / "new-story.html").exists())

    def test_story_page_can_construct_polymarket_url_from_event_slug(self):
        html = render_story_html({
            "slug": "openai-ipo",
            "eventSlug": "will-openai-ipo-by-december-31-2026",
            "headline": "OpenAI IPO odds jump after market repricing",
            "question": "Will OpenAI IPO by December 2026?",
            "probability": 71,
            "previous_probability": 33,
            "delta_points": 38,
            "window": "30d",
            "volume_24h": 1_820_000,
            "source": "Polymarket",
        })
        self.assertIn("https://polymarket.com/event/will-openai-ipo-by-december-31-2026", html)

    def test_story_page_polishes_cached_duplicate_subject_copy(self):
        html = render_story_html({
            "slug": "openai-ipo",
            "eventSlug": "will-openai-ipo-by-december-31-2026",
            "headline": "OpenAI OpenAI IPO odds reprices on prediction markets",
            "subtitle": "OpenAI OpenAI IPO odds reprices after market activity.",
            "question": "Will OpenAI IPO by December 2026?",
            "probability": 71,
            "previous_probability": 33,
            "delta_points": 38,
            "window": "30d",
            "volume_24h": 1_820_000,
            "source": "Polymarket",
        })
        self.assertIn("OpenAI IPO odds reprice on prediction markets", html)
        self.assertNotIn("OpenAI OpenAI", html)
        self.assertNotIn("odds reprices", html)

    def test_fdv_research_queries_include_token_launch_fallback(self):
        queries = _research_queries({
            "question": "Ink FDV above $500M one day after launch?",
            "category": "CRYPTO",
        })
        self.assertIn("Ink token FDV launch crypto", queries)
        self.assertIn("Ink token launch crypto", queries)

    def test_article_preserves_existing_fields_on_refresh(self):
        """Simulate a lifecycle refresh: existing story keeps article fields."""
        from pmn.newsroom.lifecycle import refresh_story_from_signal, LifecycleDecision

        existing_story = {
            "story_id": "story-1",
            "headline": "Original headline",
            "lede": "Original lede",
            "what_moved": "Original what moved",
            "why_it_matters": "Original why",
            "market_context": "Original context",
            "external_context": [{"source": "Reuters"}],
            "pmn_read": "Original read",
            "probability": 40,
            "volume_24h": 100_000,
        }
        sig = {
            "current_probability": 45,
            "previous_probability": 40,
            "delta_points": 5,
            "volume_24h": 120_000,
            "trigger_type": "major_repricing",
            "window": "24h",
        }
        decision = LifecycleDecision(
            action="refresh_existing",
            lifecycle_status="published_active",
            should_generate_copy=False,
            homepage_eligible=True,
            existing_story=existing_story,
            story_id="story-1",
            reason_codes=["within_ttl_data_refresh"],
        )
        refreshed = refresh_story_from_signal(existing_story, sig, decision)
        self.assertEqual(refreshed["lede"], "Original lede")
        self.assertEqual(refreshed["what_moved"], "Original what moved")
        self.assertEqual(refreshed["external_context"], [{"source": "Reuters"}])
        self.assertEqual(refreshed["probability"], 45)
        self.assertEqual(refreshed["volume_24h"], 120_000)


if __name__ == "__main__":
    unittest.main()
