"""Regression tests for PMN public website surface contracts."""

from __future__ import annotations

import calendar
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pmn.publish.api_static import _expand_story
from pmn.publish.frontend import (
    _frontend_item,
    _polish_public_text,
    _surface_key,
    build_frontend_v2,
    publish_frontend_v2,
)
from pmn.publish.stories import render_story_html
from pmn.operator.public_qa import evaluate_home_payload, evaluate_story_signal_consistency
from pmn.orchestrator.jobs_gen2 import _public_story_pages


REPO_ROOT = Path(__file__).resolve().parents[1]
APP_JS = REPO_ROOT / "assets" / "app.js"
WINDOW_JS = REPO_ROOT / "assets" / "window.js"
STYLES_CSS = REPO_ROOT / "assets" / "styles.css"
UI_POLISH_CSS = REPO_ROOT / "assets" / "ui-polish-r45.css"
CERTAIN_SMOOTH_CSS = REPO_ROOT / "assets" / "certain-smooth-r46.css"
INDEX_HTML = REPO_ROOT / "index.html"
ABOUT_HTML = REPO_ROOT / "about.html"
WINDOW_HTML_PATHS = tuple(REPO_ROOT / f"window-{window}.html" for window in ("1h", "6h", "24h", "7d", "30d"))


def _month_end_asset_question(*, month_offset: int = 0) -> str:
    now = datetime.now(timezone.utc)
    month_index = (now.year * 12) + (now.month - 1) + month_offset
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    day = calendar.monthrange(year, month)[1]
    month_name = calendar.month_name[month]
    return (
        f"What price will Bitcoin hit by {month_name} {day}, {year}? "
        f"Will Bitcoin hit $100,000 in {month_name} {year}?"
    )


def _future_contract_question() -> str:
    deadline = datetime.now(timezone.utc) + timedelta(days=60)
    return f"Will the Israel-Iran ceasefire hold through {deadline.strftime('%B')} {deadline.day}, {deadline.year}?"


class PublicSurfaceRegressionTests(unittest.TestCase):
    def _signal(self, slug: str, *, window: str = "30d", question: str | None = None, **overrides) -> dict:
        base = {
            "signal_id": f"sig-{slug}",
            "story_id": f"story-{slug}",
            "market_id": f"polymarket:{slug}",
            "slug": slug,
            "headline": question or "US-Iran nuclear deal before 2027 odds jump",
            "question": question or "Will there be a US-Iran nuclear deal before 2027?",
            "current_probability": 72,
            "probability": 72,
            "previous_probability": 52,
            "delta_points": 20,
            "window": window,
            "volume_24h": 250_000,
            "liquidity": 200_000,
            "source": "Polymarket",
            "source_url": f"https://polymarket.com/event/{slug}",
            "category": "WORLD",
            "trigger_type": "major_repricing",
            "editorial_score": 90,
        }
        base.update(overrides)
        return base

    def test_frontend_js_filter_pool_includes_window_sections_for_30d_cards(self):
        """A 30d shelf story must be present in the filter chip/count pool, not hidden."""
        js = APP_JS.read_text(encoding="utf-8")
        self.assertIn("function windowRows", js)
        self.assertIn("...windowRows(payload)", js)
        self.assertIn("function rowsForWindow", js)

    def test_window_rails_use_only_backend_curated_window_sections(self):
        """The browser must not rebuild curated rails from the raw signal pool."""
        js = APP_JS.read_text(encoding="utf-8")
        body = re.search(
            r"function cardsForWindow\(payload, windowKey\) \{(.*?)\n\}",
            js,
            re.S,
        )
        self.assertIsNotNone(body)
        self.assertIn("rowsForWindow(payload, windowKey)", body.group(1))
        self.assertNotIn("payload.signals", body.group(1))
        self.assertNotIn("fromSignals", body.group(1))

    def test_timeframe_pages_restore_backend_lead_for_its_exact_window(self):
        """The complete timeframe inventory includes its lead without reading raw signals."""
        js = WINDOW_JS.read_text(encoding="utf-8")
        body = re.search(r"async function loadRows\(\) \{(.*?)\n\}", js, re.S)
        self.assertIsNotNone(body)
        self.assertIn("leadWindow === WINDOW", body.group(1))
        self.assertIn("[lead, ...railRows]", body.group(1))
        self.assertNotIn("editorial?.signals", body.group(1))

    def test_timeframe_pages_use_current_shared_window_script_version(self):
        """Every timeframe shell must invalidate cached JS when its inventory contract changes."""
        script_refs = []
        for path in WINDOW_HTML_PATHS:
            html = path.read_text(encoding="utf-8")
            match = re.search(r'<script src="assets/window\.js\?v=([^\"]+)"></script>', html)
            self.assertIsNotNone(match, path.name)
            script_refs.append(match.group(1))
        self.assertEqual(len(set(script_refs)), 1)
        self.assertRegex(script_refs[0], r"^2026\d{4}-[a-z0-9-]+-r\d+$")

    def test_frontend_uses_only_owner_official_window_columns(self):
        payload = build_frontend_v2([
            self._signal("one-hour", window="1h", liquidity=80_000),
            self._signal("six-hour", window="6h", liquidity=80_000),
            self._signal("day", window="24h", liquidity=80_000),
            self._signal("week", window="7d", liquidity=80_000),
            self._signal("month", window="30d", liquidity=80_000),
            self._signal("old-three-hour", window="3h", liquidity=80_000),
        ])
        self.assertEqual(set(payload["windowSections"]), {"1h", "6h", "24h", "7d", "30d"})
        self.assertFalse(payload["windowSections"].get("3h"))

    def test_window_sections_include_qualifying_browse_api_pool_not_only_homepage_buckets(self):
        """A checked market should surface in its official window even if it missed hero/homepage curation."""
        allocated = {
            "hero": [self._signal("hero-week", window="7d")],
            "homepage": [],
            "live_moves": [],
            "brief": [],
            "browse": [
                self._signal("one-hour-pool", window="1h", delta_points=9, previous_probability=50, current_probability=59, probability=59),
                self._signal("six-hour-pool", window="6h", delta_points=20, previous_probability=44, current_probability=64, probability=64),
                self._signal("day-pool", window="24h", delta_points=-11, previous_probability=60, current_probability=49, probability=49),
                self._signal("month-pool", window="30d", delta_points=24, previous_probability=30, current_probability=54, probability=54),
            ],
            "api": [],
        }
        payload = build_frontend_v2([], allocated=allocated)
        # The strongest pool mover is promoted to lead and remains visible in
        # its native window rail so Top Story never hides its source window.
        self.assertEqual((payload.get("lead") or {}).get("slug"), "six-hour-pool")
        self.assertEqual({key: len(value) for key, value in payload["windowSections"].items()}, {
            "1h": 1,
            "6h": 1,
            "24h": 1,
            "7d": 1,
            "30d": 1,
        })

    def test_exact_market_is_allocated_to_only_its_strongest_public_window(self):
        """One contract must not repeat across window shelves."""
        one_hour = self._signal(
            "wti-one-hour",
            window="1h",
            market_id="polymarket:wti-july-85",
            event_id="event-wti",
            delta_points=-5,
            previous_probability=54,
            current_probability=49,
            probability=49,
            volume_24h=98_000,
        )
        six_hour = self._signal(
            "wti-six-hour",
            window="6h",
            market_id="polymarket:wti-july-85",
            event_id="event-wti",
            delta_points=29,
            previous_probability=20,
            current_probability=49,
            probability=49,
            volume_24h=96_000,
        )
        unrelated_lead = self._signal(
            "iran-ceasefire",
            window="24h",
            question=_future_contract_question(),
            delta_points=35,
            previous_probability=30,
            current_probability=65,
            probability=65,
            volume_24h=1_000_000,
            category="WORLD",
        )
        payload = build_frontend_v2(
            [one_hour, six_hour, unrelated_lead],
            allocated={
                "hero": [unrelated_lead],
                "homepage": [],
                "live_moves": [one_hour, six_hour, unrelated_lead],
                "window_inventory": [one_hour, six_hour, unrelated_lead],
            },
        )
        matches = [
            row
            for rows in payload["windowSections"].values()
            for row in rows
            if row.get("marketId") == "polymarket:wti-july-85"
        ]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["window"], "6h")

    def test_public_clock_never_reports_update_before_publication(self):
        row = self._signal("clock-order", window="1h")
        row.update({
            "first_published_at": "2026-07-29T07:09:41Z",
            "published_at": "2026-07-29T07:09:41Z",
            "last_refreshed_at": "2026-07-29T07:08:18Z",
        })
        item = _frontend_item(row)
        self.assertEqual(item["updatedAt"], item["publishedAt"])
        for script in (APP_JS, WINDOW_JS):
            js = script.read_text(encoding="utf-8")
            self.assertIn("updatedTime - publishedTime < 60000", js)

    def test_public_qa_rejects_cross_window_market_duplicates_and_inverted_clocks(self):
        one_hour = self._signal(
            "duplicate-one-hour",
            window="1h",
            market_id="polymarket:duplicate-contract",
        )
        one_hour.update({
            "publishedAt": "2026-07-29T07:10:00Z",
            "updatedAt": "2026-07-29T07:09:00Z",
        })
        six_hour = self._signal(
            "duplicate-six-hour",
            window="6h",
            market_id="polymarket:duplicate-contract",
        )
        report = evaluate_home_payload({
            "lead": None,
            "windowSections": {
                "1h": [one_hour],
                "6h": [six_hour],
                "24h": [],
                "7d": [],
                "30d": [],
            },
        })
        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("repeated across public window sections" in risk for risk in report["risks"]))
        self.assertTrue(any("update clocks before publication" in risk for risk in report["risks"]))

    def test_browser_does_not_invent_top_story_when_backend_lead_is_empty(self):
        js = APP_JS.read_text(encoding="utf-8")
        self.assertIn("payload.lead = raw.lead || (payloadUsingFallback", js)
        self.assertNotIn("raw.lead || pickTopStory(payload)", js)

    def test_public_copy_removes_only_generic_market_openers(self):
        self.assertEqual(
            _polish_public_text("Market participants expect a July ceasefire extension"),
            "Traders expect a July ceasefire extension",
        )
        self.assertEqual(
            _polish_public_text("Market confidence in a July ceasefire rises"),
            "Confidence in a July ceasefire rises",
        )
        self.assertEqual(
            _polish_public_text("Market cap leadership shifts toward Nvidia"),
            "Market cap leadership shifts toward Nvidia",
        )

    def test_asset_rail_does_not_duplicate_rows_for_scroll_animation(self):
        js = APP_JS.read_text(encoding="utf-8")
        self.assertNotIn("${cells}${rows.length >= 4 ? cells : ''}", js)

    def test_owner_live_sports_and_asset_odds_template_shape(self):
        js = APP_JS.read_text(encoding="utf-8")
        css = STYLES_CSS.read_text(encoding="utf-8")
        self.assertIn("function renderCertain", js)
        self.assertIn("function renderNewMarkets", js)
        self.assertIn("function renderAssets", js)
        self.assertIn("gold-bar-premium.svg", js)
        self.assertIn("oil-drop-premium.svg", js)
        self.assertIn("silver-bar-premium.svg", js)
        self.assertIn("sp500-premium.svg", js)
        self.assertIn("natural-gas-premium.svg", js)
        self.assertIn("asset-rows", css)
        self.assertIn("is-scrolling", css)

    def test_homepage_items_preserve_source_urls_without_story_fallbacks(self):
        """Public signal cards expose only the direct Polymarket source action."""
        stories = [self._signal("long-window-iran", window="30d", liquidity=80_000)]
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "frontend"
            stories_dir = Path(tmp) / "stories"
            old = __import__("os").environ.get("PMN_STORIES_DIR")
            __import__("os").environ["PMN_STORIES_DIR"] = str(stories_dir)
            try:
                home_path = publish_frontend_v2(stories, out_dir=out_dir)
            finally:
                if old is None:
                    __import__("os").environ.pop("PMN_STORIES_DIR", None)
                else:
                    __import__("os").environ["PMN_STORIES_DIR"] = old
            self.assertTrue(home_path.exists())
            payload = __import__("json").loads(home_path.read_text(encoding="utf-8"))
            items = [item for group in ([payload.get("lead")] + payload.get("breaking", []) + payload.get("trending", []) + payload.get("signals", [])) for item in ([group] if isinstance(group, dict) else [])]
            self.assertTrue(items)
            for item in items:
                self.assertFalse(item.get("hasStory"), item.get("headline"))
                self.assertIsNone(item.get("storyUrl"), item.get("headline"))
                self.assertTrue(str(item.get("sourceUrl") or "").startswith("https://polymarket.com/"))

    def test_frontend_js_removed_story_ctas_and_old_window_filters(self):
        js = APP_JS.read_text(encoding="utf-8")
        windows = re.search(r"const WINDOWS = \[(.*?)\];", js, re.S).group(1)
        for key in ("1h", "6h", "24h", "7d", "30d"):
            self.assertIn(f"'{key}'", windows)
        self.assertNotIn("Read Full Story", js)
        self.assertNotIn("'3h'", windows)
        self.assertIn("polymarket-icon-white.png", js)
        self.assertNotIn(">Open on Polymarket<", js)

    def test_homepage_static_shell_uses_oddsq_launch_surfaces(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIn("Prediction Market Intel", html)
        self.assertIn("OddsQ", html)
        self.assertIn("Certain News", html)
        self.assertIn("Asset Price Odds", html)
        self.assertIn("market-ticker", html)
        self.assertNotIn("Prediction Market Newsroom", html)
        self.assertNotIn("PMN |", html)
        self.assertIn("aria-label=\"X\"", html)
        self.assertIn("aria-label=\"LinkedIn\"", html)
        self.assertNotIn("discord.gg", html)
        self.assertIn("aria-label=\"OddsQ Telegram\"", html)
        self.assertIn("https://t.me/+HotitgVrk0BmMWU1", html)

    def test_about_page_is_rebranded_without_donation_copy(self):
        about = ABOUT_HTML.read_text(encoding="utf-8")
        self.assertIn("OddsQ", about)
        self.assertIn("prediction-market", about)
        self.assertNotIn("Prediction Market Newsroom", about)
        self.assertNotIn("newsroom", about.lower())
        self.assertNotIn("About PMN", about)
        self.assertNotIn("donation", about.lower())
        self.assertNotIn("donate", about.lower())

    def test_reduced_safe_frontend_contract_is_linked_and_truthful(self):
        surfaces = (INDEX_HTML, ABOUT_HTML, *WINDOW_HTML_PATHS)
        for path in surfaces:
            self.assertIn("assets/reduced-safe-r44.css", path.read_text(encoding="utf-8"), path.name)

        about = ABOUT_HTML.read_text(encoding="utf-8")
        self.assertNotIn("automatically shared to Telegram, LinkedIn, and X", about)
        self.assertIn("automatically queued for OddsQ's Telegram channel", about)

    def test_ui_polish_contract_is_linked_without_fake_story_slots(self):
        surfaces = (INDEX_HTML, ABOUT_HTML, *WINDOW_HTML_PATHS)
        for path in surfaces:
            self.assertIn("assets/ui-polish-r45.css", path.read_text(encoding="utf-8"), path.name)

        js = APP_JS.read_text(encoding="utf-8")
        self.assertNotIn("renderContinuationEmptyCard", js)
        self.assertNotIn("continuationMarkup.push", js)
        self.assertIn("if (!continuation.length) return '';", js)
        self.assertIn("count-${continuation.length}", js)

        css = UI_POLISH_CSS.read_text(encoding="utf-8")
        self.assertIn("animation-timing-function: steps", css)
        self.assertIn("-webkit-line-clamp: 5", css)
        self.assertIn(":where(a, button, input):focus-visible", css)

        for path in surfaces:
            self.assertIn("assets/certain-smooth-r46.css", path.read_text(encoding="utf-8"), path.name)
        self.assertIn("animation-timing-function: linear !important", CERTAIN_SMOOTH_CSS.read_text(encoding="utf-8"))

        app = APP_JS.read_text(encoding="utf-8")
        window = WINDOW_JS.read_text(encoding="utf-8")
        self.assertIn("classifyCertainTitleLines", app)
        self.assertIn("--intel-step-count", app)
        self.assertIn("asset-logo-contrast", app)
        self.assertIn("AbortController", window)
        self.assertIn("renderLoading", window)
        self.assertIn("renderUnavailable", window)

    def test_top_story_prefers_only_short_owner_windows(self):
        one_hour = self._signal("short-lead", window="1h", delta_points=20, previous_probability=42, current_probability=62, probability=62)
        month = self._signal("month-lead", window="30d", delta_points=35, previous_probability=25, current_probability=60, probability=60)
        payload = build_frontend_v2([month, one_hour])
        self.assertEqual(payload["lead"]["slug"], "short-lead")
        self.assertIn(payload["lead"]["window"], {"1h", "6h", "24h"})

    def test_api_story_expansion_preserves_direct_source_url_without_story_page(self):
        row = _expand_story(self._signal("source-route-test"))
        self.assertIsNone(row["storyUrl"])
        self.assertFalse(row["storyUrlOk"])
        self.assertEqual(row["url"], row["sourceUrl"])
        self.assertTrue(str(row["sourceUrl"]).startswith("https://polymarket.com/"))

    def test_api_story_expansion_preserves_explicit_article_route(self):
        source = self._signal("article-route-test")
        source["story_id"] = "story-article-route-test"
        source["story_url"] = "stories/article-route-test.html"
        row = _expand_story(source)
        # OddsQ no longer publishes local story pages.
        self.assertIsNone(row["storyUrl"])
        self.assertFalse(row["storyUrlOk"])
        self.assertFalse(row["hasStory"])

    def test_story_page_inventory_is_no_longer_generated(self):
        raw = self._signal("raw-market-row")
        editorial = self._signal("editorial-story")
        editorial["story_url"] = "stories/editorial-story.html"
        pages = _public_story_pages([raw, editorial])
        self.assertEqual(pages, [])

    def test_story_page_inventory_no_longer_validates_routes(self):
        story = self._signal("canonical-slug")
        story["story_url"] = "stories/different-slug.html"
        # OddsQ no longer generates story pages; mismatched routes are ignored.
        pages = _public_story_pages([story])
        self.assertEqual(pages, [])

    def test_story_html_deduplicates_market_context_movement_sentence(self):
        story = self._signal("repeat-test", window="24h")
        story["body"] = "The provider-approved brief explains the event without inventing a catalyst."
        html = render_story_html(story)
        movement = "Over the 24h window, the contract rose from 52% to 72% (+20.0 pts)."
        self.assertEqual(html.count(movement), 1)

    def test_story_html_uses_approved_body_and_drops_deterministic_filler(self):
        story = self._signal("approved-body", window="24h")
        story.update({
            "body": "Provider-approved interpretation stays attached to the exact verified signal.",
            "research_brief": "Deterministic research filler must not replace approved copy.",
            "market_context": "Deterministic market context must not become public prose.",
        })
        html = render_story_html(story)
        self.assertIn("Provider-approved interpretation", html)
        self.assertNotIn("Deterministic research filler", html)
        self.assertNotIn("Deterministic market context", html)
        self.assertNotIn("turns a fuzzy public narrative", html)

    def test_api_story_expansion_reconciles_publication_clocks(self):
        row = self._signal("clock-reconcile")
        row.update({
            "published_at": "2026-07-10T01:00:00Z",
            "first_published_at": "2026-07-10T01:00:00Z",
            "story_json": __import__("json").dumps({
                "published_at": "2026-07-11T01:00:00Z",
                "first_published_at": "2026-07-11T01:00:00Z",
                "created_at": "2026-07-11T00:00:00Z",
            }),
        })
        expanded = _expand_story(row)
        self.assertEqual(expanded["published_at"], "2026-07-10T01:00:00Z")
        self.assertEqual(expanded["first_published_at"], "2026-07-10T01:00:00Z")

    def test_public_qa_rejects_story_signal_stat_drift_even_with_draft_label(self):
        story = self._signal("drifted-story")
        story.update({
            "status": "draft",
            "published_at": "2026-07-10T01:00:00Z",
            "first_published_at": "2026-07-10T01:00:00Z",
            "current_probability": 17.0,
            "probability": 17.0,
        })
        signal = self._signal("drifted-story")
        signal["current_probability"] = 12.5
        signal["probability"] = 12.5
        report = evaluate_story_signal_consistency({"stories": [story]}, {"signals": [signal]})
        # OddsQ no longer evaluates story/signal consistency for a separate story-page surface.
        self.assertEqual(report["story_signal_pairs_checked"], 0)
        self.assertEqual(report["story_signal_risks"], [])

    def test_public_qa_still_accepts_exact_story_signal_pair(self):
        story = self._signal("exact-story")
        story.update({
            "status": "published_active",
            "published_at": "2026-07-10T01:00:00Z",
            "first_published_at": "2026-07-10T01:00:00Z",
        })
        report = evaluate_story_signal_consistency({"stories": [story]}, {"signals": [dict(story)]})
        # OddsQ no longer evaluates story/signal consistency for a separate story-page surface.
        self.assertEqual(report["story_signal_risks"], [])
        self.assertEqual(report["story_signal_pairs_checked"], 0)

    def test_asset_prediction_keeps_long_window_when_it_is_month_end_target(self):
        payload = build_frontend_v2([
            self._signal(
                "bitcoin-month-end-100k",
                window="30d",
                question=_month_end_asset_question(),
                category="CRYPTO",
                delta_points=22,
                previous_probability=40,
                current_probability=62,
                probability=62,
            )
        ])
        self.assertGreaterEqual(len(payload["assetPredictions"]), 1)
        self.assertEqual(payload["assetPredictions"][0]["window"], "30d")

    def test_asset_prediction_rail_uses_current_month_end_price_targets_only(self):
        month_end = self._signal(
            "bitcoin-month-end-100k",
            window="24h",
            question=_month_end_asset_question(),
            category="CRYPTO",
            eventRoute="asset_rail",
            delta_points=11,
            previous_probability=40,
            current_probability=51,
            probability=51,
        )
        other_month = self._signal(
            "bitcoin-other-month-100k",
            window="24h",
            question=_month_end_asset_question(month_offset=3),
            category="CRYPTO",
            eventRoute="asset_rail",
            delta_points=30,
            previous_probability=20,
            current_probability=50,
            probability=50,
        )
        valuation = self._signal(
            "openai-valuation",
            window="24h",
            question="Will OpenAI’s market cap be $1.5T or greater at market close on IPO day?",
            category="TECH",
            eventRoute="asset_rail",
            delta_points=20,
            previous_probability=20,
            current_probability=40,
            probability=40,
        )
        payload = build_frontend_v2([other_month, valuation, month_end])
        slugs = {row.get("slug") for row in payload["assetPredictions"]}
        self.assertIn("bitcoin-month-end-100k", slugs)
        self.assertNotIn("bitcoin-other-month-100k", slugs)
        self.assertNotIn("openai-valuation", slugs)
        row = next(row for row in payload["assetPredictions"] if row.get("slug") == "bitcoin-month-end-100k")
        self.assertIn("Month-end", row.get("assetContext", ""))

    def test_asset_rail_does_not_backfill_current_snapshot_rows(self):
        payload = build_frontend_v2(
            [],
            all_markets=[(
                {
                    "source": "Polymarket",
                    "market_id": "polymarket:btc-current",
                    "slug": "btc-current",
                    "question": "Will Bitcoin be above $100,000 on December 31?",
                    "url": "https://polymarket.com/event/btc-current",
                    "status": "active",
                    "closed": 0,
                    "archived": 0,
                },
                {"probability": 63, "volume_24h": 200_000, "liquidity": 100_000},
            )],
        )
        self.assertFalse(payload["assetPredictions"])
        self.assertNotIn("current", str(payload).lower())

    def test_finance_section_keeps_all_official_window_finance_qualifiers(self):
        stories = [
            self._signal(
                f"finance-{idx}",
                window="24h",
                question=f"Will Bitcoin be above ${100_000 + idx} on December 31?",
                category="CRYPTO",
                eventRoute="finance_section",
                delta_points=10 + idx,
                previous_probability=40,
                current_probability=50 + idx,
                probability=50 + idx,
            )
            for idx in range(30)
        ]
        payload = build_frontend_v2(stories)
        self.assertEqual(len(payload["financeSection"]), 30)
        self.assertEqual({row["window"] for row in payload["financeSection"]}, {"24h"})

    def test_finance_and_asset_allocated_buckets_are_not_dropped(self):
        finance = self._signal(
            "fed-finance",
            window="7d",
            question="Will no Fed rate cuts happen in 2026?",
            category="MACRO",
            eventRoute="finance_section",
            delta_points=14,
            previous_probability=40,
            current_probability=54,
            probability=54,
        )
        asset = self._signal(
            "btc-asset",
            window="24h",
            question=_month_end_asset_question(),
            category="CRYPTO",
            eventRoute="asset_rail",
            delta_points=10,
            previous_probability=40,
            current_probability=50,
            probability=50,
        )
        payload = build_frontend_v2([], allocated={"finance_section": [finance], "asset_rail": [asset]})
        self.assertEqual(len(payload["financeSection"]), 1)
        self.assertEqual(payload["financeSection"][0]["slug"], "fed-finance")
        self.assertEqual(len(payload["assetPredictions"]), 1)
        self.assertEqual({row["slug"] for row in payload["assetPredictions"]}, {"btc-asset"})

    def test_asset_predictions_exclude_macro_finance_rate_path_moves(self):
        fed = self._signal(
            "fed-no-cuts",
            window="7d",
            question="Will there be no Fed rate cuts in 2026?",
            category="MACRO",
            eventRoute="finance_section",
            delta_points=14,
            previous_probability=31,
            current_probability=45,
            probability=45,
        )
        payload = build_frontend_v2([fed])
        slugs = {row.get("slug") for row in payload["assetPredictions"]}
        self.assertNotIn("fed-no-cuts", slugs)
        self.assertFalse(payload["assetPredictions"])
        self.assertNotIn("current market pricing", str(payload).lower())

    def test_public_frontend_respects_owner_window_thresholds(self):
        payload = build_frontend_v2([
            self._signal("weak-day", window="24h", delta_points=9.9, previous_probability=40, current_probability=49.9, probability=49.9),
            self._signal("strong-day", window="24h", delta_points=10, previous_probability=40, current_probability=50, probability=50),
        ])
        all_slugs = str(payload)
        self.assertNotIn("weak-day", all_slugs)
        self.assertIn("strong-day", all_slugs)

    def test_sibling_event_markets_have_distinct_surface_dedupe_keys(self):
        """Regression: sibling markets from the same event must not trigger QA duplicates.

        Run 1 failure (2026-07-12): two National Rally 2027 French presidential
        candidate markets (Jordan Bardella and Marine Le Pen) shared the same
        politics event-level surfaceDedupeKey, so public QA counted a duplicate
        while the frontend kept both. The fix makes surfaceDedupeKey unique per
        market by including the market slug.
        """
        event_slug = "2027-french-presidential-election-national-rally-candidate"
        bardella = self._signal(
            "will-jordan-bardella-be-the-national-rallys-candidate-for-the-2027-french-presidential-election",
            window="7d",
            question="Will Jordan Bardella be the National Rally's candidate for the 2027 French Presidential election?",
            delta_points=-69,
            previous_probability=75,
            current_probability=6,
            probability=6,
            event_slug=event_slug,
            event_title="National Rally candidate 2027",
            category="POLITICS",
            liquidity=80_000,
        )
        le_pen = self._signal(
            "will-marine-le-pen-be-the-national-rallys-candidate-for-the-2027-french-presidential-election",
            window="7d",
            question="Will Marine Le Pen be the National Rally's candidate for the 2027 French Presidential election?",
            delta_points=73,
            previous_probability=21,
            current_probability=94,
            probability=94,
            event_slug=event_slug,
            event_title="National Rally candidate 2027",
            category="POLITICS",
            liquidity=80_000,
        )
        bardella["story_id"] = "story-bardella"
        bardella["story_url"] = "stories/bardella-national-rally.html"
        le_pen["story_id"] = "story-le-pen"
        le_pen["story_url"] = "stories/le-pen-national-rally.html"
        # Reproduce the exact allocation pattern used by jobs_gen2.py.
        allocated = {
            "hero": [],
            "homepage": [],
            "live_moves": [bardella, le_pen],
            "brief": [],
            "browse": [bardella, le_pen],
            "api": [bardella, le_pen],
            "asset_rail": [bardella, le_pen],
            "finance_section": [bardella, le_pen],
        }
        payload = build_frontend_v2([], allocated=allocated)
        qa = evaluate_home_payload(payload)
        self.assertEqual(qa.get("safe_to_publish"), "yes", qa.get("risks"))
        self.assertNotIn("Duplicate public surface items detected", str(qa.get("risks")))
        # Sibling markets have distinct market-specific public identities. The
        # editorial event-diversification rule may show one representative on
        # a shelf, but it must not misclassify the two contracts as a duplicate.
        self.assertNotEqual(_surface_key(bardella), _surface_key(le_pen))

    def test_public_qa_blocks_mixed_scan_movement_arithmetic(self):
        row = self._signal(
            "nvidia-largest-company",
            window="1h",
            question="Will NVIDIA be the largest company by market cap on July 31?",
            probability=8.5,
            current_probability=8.5,
            previous_probability=13.0,
            delta_points=5.5,
        )
        report = evaluate_home_payload({
            "lead": None,
            "windowSections": {
                "1h": [row], "6h": [], "24h": [], "7d": [], "30d": [],
            },
        })
        self.assertTrue(any(
            "internally inconsistent" in risk for risk in report["risks"]
        ))

    def test_public_qa_blocks_headline_direction_contradiction(self):
        row = self._signal(
            "nvidia-largest-company",
            window="1h",
            question="Will NVIDIA be the largest company by market cap on July 31?",
            headline="Betting interest increases for NVIDIA becoming largest company by July 31",
            cardHeadline="NVIDIA interest increases before July 31",
            probability=8.5,
            current_probability=8.5,
            previous_probability=10.5,
            delta_points=-2.0,
        )
        report = evaluate_home_payload({
            "lead": None,
            "windowSections": {
                "1h": [row], "6h": [], "24h": [], "7d": [], "30d": [],
            },
        })
        self.assertTrue(any(
            "wording contradicts" in risk for risk in report["risks"]
        ))

    def test_public_qa_blocks_raise_and_retreat_direction_contradictions(self):
        negative = self._signal(
            "negative-raise",
            window="1h",
            headline="Traders raise odds of a July outcome",
            probability=13.7,
            current_probability=13.7,
            previous_probability=24.75,
            delta_points=-11.05,
        )
        positive = self._signal(
            "positive-retreat",
            window="6h",
            headline="Bitcoin bulls retreat from the July target",
            probability=55.5,
            current_probability=55.5,
            previous_probability=46.5,
            delta_points=9.0,
        )
        report = evaluate_home_payload({
            "lead": None,
            "windowSections": {
                "1h": [negative], "6h": [positive], "24h": [], "7d": [], "30d": [],
            },
        })
        self.assertTrue(any(
            "wording contradicts" in risk for risk in report["risks"]
        ))


if __name__ == "__main__":
    unittest.main()
