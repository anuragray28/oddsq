from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pmn.operator.public_qa import evaluate_home_payload, evaluate_story_payload, run_public_qa
from pmn.operator.daily_report import build_daily_operator_report, write_daily_operator_report
from pmn.learning.component_health import evaluate_component_health
from pmn.learning.token_roi import summarize_token_roi


class OperatorReportingTests(unittest.TestCase):
    def _home_payload(self) -> dict:
        item = {
            "headline": "US-Iran nuclear deal odds jump",
            "question": "Will there be a US-Iran nuclear deal before 2027?",
            "source": "Polymarket",
            "sourceUrl": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
            "storyUrl": "stories/us-iran-nuclear-deal-before-2027.html",
            "marketId": "polymarket:123",
            "eventId": "456",
            "eventSlug": "us-iran-nuclear-deal-before-2027",
            "probability": 72,
            "previousProbability": 52,
            "deltaPoints": 20,
            "window": "24h",
            "volumeRaw": 250000,
            "liquidityRaw": 120000,
            "category": "WORLD",
            "hasStory": True,
            "tickerLabel": "Iran nuclear-deal odds jump",
        }
        breaking = dict(item, marketId="polymarket:789", headline="U.S. invasion of Iran odds rise", tickerLabel="U.S.-Iran invasion risk rise", storyUrl="stories/us-invasion-of-iran.html")
        trending = dict(item, marketId="polymarket:999", headline="Hormuz shipping disruption odds fall", tickerLabel="Hormuz disruption odds fall", storyUrl="stories/hormuz-shipping-disruption.html")
        assets = [
            dict(item, hasStory=False, asset="BTC", assetLabel="BTC below $55K", sourceUrl="https://polymarket.com/event/btc", tickerLabel="BTC downside risk"),
            dict(item, hasStory=False, asset="ETH", assetLabel="ETH to $4.5K", sourceUrl="https://polymarket.com/event/eth", tickerLabel="ETH upside odds"),
            dict(item, hasStory=False, asset="SOL", assetLabel="SOL to $320", sourceUrl="https://polymarket.com/event/sol", tickerLabel="SOL upside odds"),
            dict(item, hasStory=False, asset="XRP", assetLabel="XRP below $0.40", sourceUrl="https://polymarket.com/event/xrp", tickerLabel="XRP downside odds"),
        ]
        return {
            "generatedAt": "2026-06-13T00:00:00Z",
            "lead": item,
            "breaking": [breaking],
            "trending": [trending],
            "assetPredictions": assets,
            "signals": [item, breaking, trending],
        }

    def _write_valid_story_pages(self, root: Path, payload: dict) -> None:
        template = """<!doctype html><html><body><h1>{headline}</h1><section><h2>News Brief</h2><p>The source contract is the evidence base for this memo. Traders moved the implied probability inside a defined window with visible volume, making it a live PMN repricing signal for a serious reader.</p><p>This second paragraph gives the page enough article construction to avoid a thin dashboard dump while staying grounded in the market evidence.</p></section><section><h2>Source Contract</h2><p>The source contract is visible and connected to Polymarket.</p></section><section><h2>Market Context</h2><p>Probability, movement window, volume, and source-market context are present. PMN treats this as live evidence, not a settled outcome or trading advice.</p><p>Additional grounded context keeps the memo readable as a page-two intelligence brief rather than a raw API card.</p><p>The memo also explains what changed, why the window matters, what source contract anchors the page, and what PMN is not claiming. That structure is the minimum second-page construction standard: a reader should leave understanding the market question, the priced outcome, the direction of the move, the evidence behind it, and why the move deserves attention without seeing internal scaffolding or placeholder language.</p><p>This final paragraph exists to make the test fixture resemble a real page-two memo instead of a short stub; production pages should earn this depth through real market context and article context when available. It also gives QA enough rendered prose to verify that the final HTML page contains substance, not merely a heading, a probability card, and a disclaimer. A real PMN article should connect the contract to the market move and make the second page worth opening.</p></section></body></html>"""
        for _, item in [("lead", payload["lead"]), *[("breaking", x) for x in payload["breaking"]], *[("trending", x) for x in payload["trending"]], *[("signals", x) for x in payload["signals"]]]:
            story_url = item.get("storyUrl")
            if not story_url:
                continue
            path = root / story_url
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(template.format(headline=item["headline"]), encoding="utf-8")

    def test_public_qa_marks_complete_grounded_payload_safe(self):
        report = evaluate_home_payload(self._home_payload())
        self.assertEqual(report["safe_to_publish"], "yes")
        self.assertGreaterEqual(report["score"], 9)
        self.assertFalse(report["risks"])
        self.assertEqual(report["owner_core_gate"]["rule_source"], "docs/OWNER_CORE.md")
        self.assertFalse(report["owner_core_gate"]["image_generation_allowed"])

    def test_public_qa_enforces_freshness_volume_display_order(self):
        payload = self._home_payload()
        first = dict(
            payload["lead"],
            marketId="polymarket:rank-first",
            displayRank=90.0,
            freshnessRank=45.0,
            volumeRank=45.0,
            rankObservedAt="2026-07-26T15:00:00Z",
        )
        second = dict(
            payload["lead"],
            marketId="polymarket:rank-second",
            displayRank=70.0,
            freshnessRank=30.0,
            volumeRank=40.0,
            rankObservedAt="2026-07-26T14:00:00Z",
        )
        payload["windowSections"] = {"24h": [first, second]}

        report = evaluate_home_payload(payload)
        self.assertEqual(report["safe_to_publish"], "yes", report["risks"])

        payload["windowSections"]["24h"] = [second, first]
        report = evaluate_home_payload(payload)
        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("market/editorial" in risk for risk in report["risks"]))

    def test_public_qa_rejects_underpopulated_asset_rail(self):
        payload = self._home_payload()
        payload["assetPredictions"] = payload["assetPredictions"][:1]
        report = evaluate_home_payload(payload)
        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("Asset predictions rail" in risk for risk in report["risks"]))

    def test_public_qa_allows_empty_asset_rail_when_no_qualifying_asset_candidates_exist(self):
        payload = self._home_payload()
        payload["assetPredictions"] = []
        payload["assetCoverage"] = {"qualifyingAssetCandidates": 0}
        report = evaluate_home_payload(payload)
        self.assertEqual(report["safe_to_publish"], "yes")
        self.assertFalse(any("Asset predictions rail" in risk for risk in report["risks"]))
        self.assertTrue(any("No qualifying asset" in warning for warning in report["warnings"]))

    def test_public_qa_rejects_generic_missing_source_payload(self):
        payload = self._home_payload()
        payload["lead"] = dict(payload["lead"], headline="Market reprices on prediction markets", sourceUrl=None)
        report = evaluate_home_payload(payload)
        self.assertEqual(report["safe_to_publish"], "no")
        self.assertLess(report["score"], 9)
        self.assertTrue(any("generic" in risk.lower() or "source" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_expired_market_on_any_public_surface(self):
        payload = self._home_payload()
        payload["lead"] = dict(payload["lead"], endDate="2020-01-01T00:00:00Z")
        report = evaluate_home_payload(payload)
        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("expired" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_malformed_legacy_copy_on_home_surface(self):
        payload = self._home_payload()
        payload["lead"] = dict(
            payload["lead"],
            headline="England reach the 2026 FIFA World outlook gains ground after a month-long repricing",
            tickerLabel="England reach the 2026 strengthens",
        )

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_truncated_matchup_copy(self):
        payload = self._home_payload()
        payload["lead"] = dict(
            payload["lead"],
            headline="Iasi Open: Varvara Lepchenko vs outlook loses ground after a six-hour repricing",
            tickerLabel="Varvara Lepchenko odds fall",
        )

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_allows_market_shorthand_only_in_supporting_context(self):
        payload = self._home_payload()
        payload["breaking"][0] = dict(
            payload["breaking"][0],
            headline="Tampa Bay Rays face steeper odds covering the run line.",
            cardHeadline="Tampa Bay Rays spread expectations drop against Cleveland",
            subtitle="Next closest: Cleveland Guardians vs. Tampa Bay Rays: O/U 4.5 at 50%.",
            tickerLabel="Tampa Bay Rays spread odds",
        )

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "yes")
        self.assertFalse(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_broken_there_being_copy(self):
        payload = self._home_payload()
        payload["lead"] = dict(
            payload["lead"],
            headline="there being between 0 and 20 probability jumps over the week-long window",
            tickerLabel="being between 0 jumps",
        )

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_mechanical_deterministic_outlook_copy(self):
        payload = self._home_payload()
        payload["signals"][0]["headline"] = (
            "Fed rate hike outlook gains ground after a month-long repricing"
        )

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_double_priced_certain_news_grammar(self):
        payload = self._home_payload()
        payload["certainNews"] = [{
            **payload["lead"],
            "headline": "the price of Bitcoin is priced to be above $62,000 on July 13",
            "tickerLabel": "the price of Bitcoin is",
        }]

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_broken_certain_news_action_grammar(self):
        payload = self._home_payload()
        payload["certainNews"] = [{
            **payload["lead"],
            "headline": "the US announce a blockade on Iran by July 31 is priced near certainty",
            "tickerLabel": "the US announce a blockade",
        }]

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("malformed legacy" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_mechanical_sports_live_ticker(self):
        payload = self._home_payload()
        payload["certainTicker"] = [{
            **payload["lead"],
            "marketId": "polymarket:mls-tail",
            "eventId": "mls-cup",
            "eventSlug": "mls-cup",
            "probability": 2,
            "headline": "Columbus Crew remains unlikely to win the MLS Cup",
            "tickerLabel": "Columbus Crew remains unlikely to",
            "question": "Will Columbus Crew win the MLS Cup?",
            "hasStory": False,
            "storyUrl": None,
            "endDate": (datetime.now(timezone.utc) + timedelta(days=90)).isoformat(),
        }]

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("premium special surfaces" in risk.lower() for risk in report["risks"]))

    def test_public_qa_accepts_complete_non_sports_consensus_ticker(self):
        payload = self._home_payload()
        payload["certainTicker"] = [{
            **payload["lead"],
            "marketId": "polymarket:fed-hold",
            "eventId": "fed-july",
            "eventSlug": "fed-july",
            "probability": 96,
            "headline": "Markets strongly favor no change at the July Fed meeting",
            "tickerLabel": "Fed hold dominates July pricing",
            "question": "Will there be no change in Fed interest rates after the July meeting?",
            "hasStory": False,
            "storyUrl": None,
            "endDate": (datetime.now(timezone.utc) + timedelta(days=12)).isoformat(),
        }]

        report = evaluate_home_payload(payload)

        self.assertFalse(any("premium special surfaces" in risk.lower() for risk in report["risks"]))

    def test_public_qa_accepts_rewritten_copy_from_raw_contract_grammar(self):
        payload = self._home_payload()
        future = (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()
        rows = [
            {
                **payload["lead"],
                "marketId": "polymarket:openai-ipo-range",
                "eventId": "openai-ipo",
                "eventSlug": "openai-ipo",
                "sourceUrl": "https://polymarket.com/event/openai-ipo",
                "probability": 92,
                "question": "Will OpenAI's market cap be between $750B and $1T at market close on IPO day?",
                "headline": "OpenAI $750B to $1T IPO valuation",
                "cardHeadline": "OpenAI $750B to $1T IPO valuation",
                "tickerLabel": "OpenAI $750B-$1T IPO valuation",
                "hasStory": False,
                "storyUrl": None,
                "endDate": future,
            },
            {
                **payload["lead"],
                "marketId": "polymarket:taiwan-office-exit",
                "eventId": "taiwan-office-exit",
                "eventSlug": "taiwan-office-exit",
                "sourceUrl": "https://polymarket.com/event/taiwan-office-exit",
                "probability": 93,
                "question": "Lai Ching-te out as President of Taiwan by December 31, 2026?",
                "headline": "Lai Ching-te leaving Taiwan's presidency by year-end",
                "cardHeadline": "Lai Ching-te leaving Taiwan's presidency by year-end",
                "tickerLabel": "Lai Ching-te leaving Taiwan's presidency",
                "hasStory": False,
                "storyUrl": None,
                "endDate": future,
            },
        ]
        payload["certainNews"] = rows
        payload["certainTicker"] = rows

        report = evaluate_home_payload(payload)

        self.assertFalse(any("premium special surfaces" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_question_shaped_or_dangling_special_copy(self):
        payload = self._home_payload()
        future = (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()
        payload["certainNews"] = [{
            **payload["lead"],
            "marketId": "polymarket:fed-bound",
            "eventId": "fed-bound",
            "eventSlug": "fed-bound",
            "sourceUrl": "https://polymarket.com/event/fed-bound",
            "probability": 4,
            "question": "Will the upper bound of the target federal funds rate be >= 4.5% at the end of 2026?",
            "headline": "The upper bound of the target federal funds rate remains a long shot",
            "cardHeadline": "The upper bound of the target federal funds rate remains a long shot",
            "tickerLabel": "The upper bound of the target federal",
            "hasStory": False,
            "storyUrl": None,
            "endDate": future,
        }]
        payload["newMarkets"] = [{
            **payload["lead"],
            "marketId": "polymarket:uk-pms",
            "eventId": "uk-pms",
            "eventSlug": "uk-pms",
            "sourceUrl": "https://polymarket.com/event/uk-pms",
            "question": "Will there be two UK Prime Ministers by end of 2027?",
            "headline": "Will there be two UK Prime Ministers by end of 2027",
            "cardHeadline": "Will there be two UK Prime Ministers by end of 2027",
            "tickerLabel": "Will there be two UK Prime Ministers",
            "hasStory": False,
            "storyUrl": None,
            "endDate": future,
        }]

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("premium special surfaces" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_truncated_long_shot_copy(self):
        payload = self._home_payload()
        future = (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()
        payload["certainNews"] = [{
            **payload["lead"],
            "marketId": "polymarket:lai-office-exit",
            "eventId": "lai-office-exit",
            "eventSlug": "lai-office-exit",
            "sourceUrl": "https://polymarket.com/event/lai-office-exit",
            "probability": 4,
            "question": "Lai Ching-te out as President of Taiwan by December 31, 2026?",
            "headline": "Lai Ching-te leaving office as President of Taiwan stays a long shot",
            "cardHeadline": "Lai Ching-te leaving office as President of Taiwan stays a long",
            "tickerLabel": "Lai Ching-te exit stays unlikely",
            "hasStory": False,
            "storyUrl": None,
            "endDate": future,
        }]

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("premium special surfaces" in risk.lower() for risk in report["risks"]))

    def test_public_qa_rejects_same_market_on_multiple_primary_panels(self):
        payload = self._home_payload()
        payload["certainNews"] = [{
            **payload["lead"],
            "headline": "US-Iran nuclear deal is priced near certainty",
            "tickerLabel": "Iran deal near certainty",
        }]

        report = evaluate_home_payload(payload)

        self.assertEqual(report["safe_to_publish"], "no")
        self.assertTrue(any("duplicate public surface" in risk.lower() for risk in report["risks"]))

    def test_public_qa_allows_three_certain_news_items_but_not_four(self):
        payload = self._home_payload()
        payload["certainNews"] = [
            {
                **payload["lead"],
                "marketId": f"polymarket:certain-{index}",
                "eventId": f"certain-{index}",
                "eventSlug": f"certain-{index}",
                "sourceUrl": f"https://polymarket.com/event/certain-{index}",
                "headline": f"Candidate {index} is priced to win the nomination",
                "tickerLabel": f"Candidate {index} nomination likely",
            }
            for index in range(3)
        ]
        self.assertFalse(any("certain news exceeds" in risk.lower() for risk in evaluate_home_payload(payload)["risks"]))

        payload["certainNews"].append({
            **payload["certainNews"][0],
            "marketId": "polymarket:certain-4",
            "eventId": "certain-4",
            "eventSlug": "certain-4",
            "sourceUrl": "https://polymarket.com/event/certain-4",
        })
        report = evaluate_home_payload(payload)
        self.assertTrue(any("three-item cap" in risk.lower() for risk in report["risks"]))

    def test_story_payload_rejects_unsupported_causal_copy(self):
        # OddsQ no longer evaluates a separate story-page API surface.
        report = evaluate_story_payload({
            "stories": [{
                "status": "published_active",
                "headline": "Fed rate-cut outlook strengthens after a 24-hour repricing",
                "body": "The market absorbed new information after a critical mass of capital shifted sides.",
                "source_url": "https://polymarket.com/event/fed-rate-cut",
                "volume_24h": 250_000,
                "liquidity": 80_000,
            }]
        })
        self.assertEqual(report["stories_checked"], 0)
        self.assertEqual(report["story_page_risks"], [])

    def test_story_payload_warns_on_low_value_template_inventory(self):
        # OddsQ no longer evaluates a separate story-page API surface.
        report = evaluate_story_payload({
            "stories": [
                {
                    "status": "published_active",
                    "headline": "On $20K flow, Donald Trump visit Oregon in 2026",
                    "body": "The price is a live read on crowd expectations around a defined future event.",
                    "source_url": "https://polymarket.com/event/which-states-will-donald-trump-visit-in-2026",
                    "volume_24h": 20_000,
                    "liquidity": 100,
                }
            ]
        })
        self.assertEqual(report["story_page_risks"], [])
        self.assertEqual(report["story_page_warnings"], [])

    def test_story_payload_uses_qualified_window_volume_before_24h_volume(self):
        report = evaluate_story_payload({
            "stories": [{
                "status": "published_active",
                "headline": "GRVT FDV outlook strengthens after a month-long repricing",
                "body": "The contract retains a verified long-window movement.",
                "source_url": "https://polymarket.com/event/grvt-fdv",
                "window": "30d",
                "relevant_volume": 122_252,
                "volume_24h": 25_616,
                "liquidity": 35_703,
            }]
        })
        self.assertEqual(report["story_page_warnings"], [])

    def test_run_public_qa_merges_story_page_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            home = out / "frontend" / "v2" / "home.json"
            stories = out / "api" / "v1" / "stories.json"
            home.parent.mkdir(parents=True)
            stories.parent.mkdir(parents=True)
            home.write_text(json.dumps(self._home_payload()), encoding="utf-8")
            stories.write_text(json.dumps({"stories": [{
                "status": "published_active",
                "headline": "On $20K flow, Donald Trump visit Oregon in 2026",
                "body": "The price is a live read on crowd expectations around a defined future event.",
                "source_url": "https://polymarket.com/event/which-states-will-donald-trump-visit-in-2026",
                "volume_24h": 20_000,
                "liquidity": 100,
            }]}), encoding="utf-8")
            report = run_public_qa(out_dir=out)
            # OddsQ no longer evaluates a separate story-page API surface.
            self.assertEqual(report.get("stories_checked", 0), 0)
            self.assertEqual(report.get("story_page_warnings", []), [])

    def test_run_public_qa_no_longer_blocks_on_missing_story_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            home = out / "frontend" / "v2" / "home.json"
            home.parent.mkdir(parents=True)
            payload = self._home_payload()
            home.write_text(json.dumps(payload), encoding="utf-8")
            report = run_public_qa(out_dir=out)
            # OddsQ no longer publishes per-story article pages, so missing files are not a blocker.
            self.assertEqual(report["safe_to_publish"], "yes")

    def test_special_surface_qa_uses_question_deadline_when_end_field_is_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            home = out / "frontend" / "v2" / "home.json"
            home.parent.mkdir(parents=True)
            payload = self._home_payload()
            row = dict(payload["lead"])
            row.update({
                "question": "Will Anthropic be acquired before 2027?",
                "headline": "Anthropic acquisition before 2027",
                "cardHeadline": "Anthropic acquisition before 2027",
                "tickerLabel": "Anthropic acquisition before 2027",
                "probability": 92,
                "volumeRaw": 100000,
                "liquidityRaw": 10000,
            })
            row.pop("endDate", None)
            row.pop("market_end_date", None)
            payload["certainNews"] = [row]
            payload["certainTicker"] = [row]
            home.write_text(json.dumps(payload), encoding="utf-8")
            report = run_public_qa(out_dir=out)
            risks = " ".join(report.get("risks") or [])
            self.assertNotIn("Premium special surfaces", risks)

    def test_run_public_qa_writes_latest_and_timestamped_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "frontend" / "v2" / "home.json"
            home.parent.mkdir(parents=True)
            payload = self._home_payload()
            home.write_text(json.dumps(payload), encoding="utf-8")
            self._write_valid_story_pages(Path(tmp), payload)
            report = run_public_qa(out_dir=Path(tmp))
            self.assertEqual(report["safe_to_publish"], "yes")
            self.assertTrue((Path(tmp) / "operator" / "public_qa_latest.json").exists())
            self.assertTrue(list((Path(tmp) / "operator").glob("public_qa_*.json")))

    def test_component_health_flags_failed_stage_and_heisenberg_config(self):
        health = evaluate_component_health({
            "fetch": {"status": "healthy", "count": 5000},
            "detect_heisenberg_long": {"enabled": True, "heisenberg_available": False, "markets_checked": 1},
            "publish_frontend": {"status": "degraded", "error": "database_locked"},
        })
        self.assertEqual(health["overall_status"], "degraded")
        self.assertIn("publish_frontend", health["degraded_components"])
        self.assertTrue(any("Heisenberg" in item for item in health["risks"]))

    def test_component_health_uses_canonical_pipeline_as_critical_path(self):
        health = evaluate_component_health({
            "fetch": {"status": "healthy", "count": 2},
            "normalize": {"status": "healthy", "total": 200000},
            "market_intel_lifecycle": {"status": "ok", "total_active_markets": 200000},
            "detect": {"status": "skipped", "reason": "canonical_market_intel_ledger_active"},
            "curate": {"status": "skipped", "reason": "canonical_market_intel_ledger_active"},
            "publish_frontend": {"status": "healthy", "writer_mode": "provider_cascade"},
            "publish_static_api": {"status": "healthy"},
            "public_qa": {"status": "pass"},
            "detect_heisenberg_long": {"enabled": False, "heisenberg_requests": 0},
        })
        self.assertEqual(health["overall_status"], "healthy")
        self.assertNotIn("detect", health["degraded_components"])
        self.assertNotIn("curate", health["degraded_components"])

    def test_token_roi_summary_from_decisions(self):
        summary = summarize_token_roi([
            {"stage": "story_write", "tokens_estimated": 1000, "before_score": 7, "after_score": 9, "accepted": 1},
            {"stage": "qa", "tokens_estimated": 100, "before_score": 9, "after_score": 9.2, "accepted": 0},
        ])
        self.assertEqual(summary["total_tokens_estimated"], 1100)
        self.assertGreater(summary["average_score_lift"], 0)
        self.assertEqual(summary["accepted_decisions"], 1)

    def test_daily_operator_report_contains_required_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "jobs").mkdir(parents=True)
            (out / "jobs" / "latest_cycle.json").write_text(json.dumps({"cycle_at": "2026-06-13T00:00:00Z", "results": {"fetch": {"count": 5000}}}), encoding="utf-8")
            (out / "operator").mkdir()
            (out / "operator" / "public_qa_latest.json").write_text(json.dumps({"safe_to_publish": "yes", "score": 9.4, "risks": []}), encoding="utf-8")
            report = build_daily_operator_report(out_dir=out)
            for heading in ["Public QA", "Component health", "Token ROI", "Runtime/service/config"]:
                self.assertIn(heading, report)
            written = write_daily_operator_report(out_dir=out)
            self.assertTrue(written["latest_path"].exists())
            self.assertTrue(written["timestamped_path"].exists())


if __name__ == "__main__":
    unittest.main()
