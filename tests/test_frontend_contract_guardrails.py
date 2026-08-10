from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from pmn.operator.public_qa import run_public_qa
from pmn.publish.frontend import (
    PUBLIC_LAUNCH_SOURCE_KEYS,
    _contextual_support_line,
    _frontend_item,
    _infer_category,
    _is_excluded_public_editorial_topic,
    _is_new_market_item,
    _is_public_reset_signal,
    _polish_public_text,
    _public_copy_direction_conflicts,
    build_frontend_v2,
)
from pmn.publish.frontend_contract import validate_frontend_contract, validate_home_payload_contract


class FrontendContractGuardrailTests(unittest.TestCase):
    def test_retained_story_uses_its_lifecycle_ttl_not_the_two_hour_signal_gate(self):
        observed = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        item = {
            "source": "Polymarket",
            "sourceUrl": "https://polymarket.com/event/retained-story",
            "marketId": "polymarket:retained-story",
            "question": "Will Congress pass the bill by December 31, 2026?",
            "headline": "Congressional bill odds gain support",
            "probability": 60,
            "previousProbability": 40,
            "deltaPoints": 20,
            "volumeRaw": 250_000,
            "liquidityRaw": 100_000,
            "window": "24h",
            "evidenceObservedAt": observed,
            "endDate": "2026-12-31T23:59:00Z",
            "active": True,
            "closed": False,
            "acceptingOrders": True,
        }
        self.assertFalse(_is_public_reset_signal(item))
        self.assertTrue(_is_public_reset_signal({**item, "lifecycleRetained": True}))

    def test_public_text_uses_compact_money_and_numeric_date_notation(self):
        self.assertEqual(
            _polish_public_text("WTI crude hitting eighty dollars by July twenty eighth"),
            "WTI crude hitting $80 by July 28",
        )
        self.assertEqual(_polish_public_text("Apple leads by July 31st"), "Apple leads by July 31")
        self.assertEqual(
            _polish_public_text("Missouri's 1 District race reprices"),
            "Missouri's 1st District race reprices",
        )
        self.assertEqual(
            _polish_public_text("England World Cup odds rise over thirty days."),
            "England World Cup odds rise",
        )
        self.assertEqual(
            _polish_public_text("US x Iran effective ceasefire odds rise"),
            "US-Iran effective ceasefire odds rise",
        )

    def test_frontend_item_preserves_first_publication_time_across_refreshes(self):
        item = _frontend_item({
            "signal_id": "signal-time", "story_id": "story-time", "market_id": "market-time",
            "slug": "market-time", "headline": "Market time holds support", "question": "Will market time hold?",
            "source": "Polymarket", "source_url": "https://polymarket.com/event/market-time",
            "probability": 61, "previous_probability": 49, "delta_points": 12, "window": "1h",
            "volume_24h": 250000, "liquidity": 80000,
            "firstPublishedAt": "2026-07-27T12:00:00Z", "lastRefreshedAt": "2026-07-28T15:00:00Z",
        })
        self.assertEqual(item["publishedAt"], "2026-07-27T12:00:00Z")
        self.assertEqual(item["updatedAt"], "2026-07-28T15:00:00Z")

    def test_visible_signal_without_story_row_receives_its_window_expiry(self):
        item = _frontend_item({
            "signal_id": "belief-6h", "market_id": "market-6h", "slug": "market-6h",
            "headline": "Mayoral race pricing changes materially", "question": "Will a candidate win?",
            "source": "Polymarket", "source_url": "https://polymarket.com/event/market-6h",
            "probability": 61, "previous_probability": 49, "delta_points": 12, "window": "6h",
            "volume_24h": 250000, "liquidity": 80000,
            "observed_at": "2026-07-28T15:00:00Z",
        })
        self.assertEqual(item["expiresAt"], "2026-07-30T15:00:00Z")

    def test_question_shaped_headline_becomes_a_grammatical_probability_sentence(self):
        item = _frontend_item({
            "signal_id": "hamas-disarm", "market_id": "hamas-disarm", "slug": "hamas-disarm",
            "headline": "Will Hamas agree to disarm by December 31 odds collapse from 86% to 67%",
            "question": "Will Hamas agree to disarm by December 31?",
            "source": "Polymarket", "source_url": "https://polymarket.com/event/hamas-disarm",
            "probability": 67, "previous_probability": 86, "delta_points": -19, "window": "24h",
            "volume_24h": 250000, "liquidity": 80000,
        })
        self.assertEqual(
            item["headline"],
            "Chances of Hamas agreeing to disarm by December 31 fell from 86% to 67%",
        )

    def test_public_editorial_exclusions_cover_token_launches_and_personal_post_counts(self):
        self.assertTrue(_is_excluded_public_editorial_topic({
            "question": "Will a new crypto token launch before August 1?",
        }))
        self.assertTrue(_is_excluded_public_editorial_topic({
            "question": "Will Elon Musk post 120-139 tweets this week?",
        }))
        self.assertTrue(_is_excluded_public_editorial_topic({
            "question": "Will an NFT launch this month?",
        }))
        self.assertFalse(_is_excluded_public_editorial_topic({
            "question": "Will Ethereum reach $2,100 in July?",
        }))

    def test_kalshi_new_event_uses_native_contract_activity_and_resting_depth(self):
        item = {
            "source": "Kalshi", "sourceKey": "kalshi", "marketId": "kalshi:KXGOVSHUTDOWN-26OCT01",
            "question": "Will the U.S. government shut down by October 1, 2026?",
            "headline": "U.S. government shutdown by October 1, 2026",
            "category": "POLITICS", "probability": 52, "volumeRaw": 0, "liquidityRaw": 0,
            "activityValue": 750, "bookDepthRaw": 1600,
            "firstSeenAt": datetime.now(timezone.utc).isoformat(),
            "market_end_date": "2026-10-01T23:00:00Z",
            "sourceUrl": "https://kalshi.com/markets/kxgovshutdown-26oct01",
        }
        with patch.dict("os.environ", {"PMN_PUBLIC_SOURCE_KEYS": "polymarket,kalshi"}):
            self.assertTrue(_is_new_market_item(item))

    def test_new_polymarket_event_requires_both_modest_turnover_and_liquidity(self):
        item = {
            "source": "Polymarket", "marketId": "polymarket:openai-gpt6-2026",
            "question": "Will OpenAI launch GPT-6 by December 2026?", "category": "TECH",
            "probability": 43, "volumeRaw": 40_000, "liquidityRaw": 7_500,
            "firstSeenAt": datetime.now(timezone.utc).isoformat(),
            "market_end_date": "2026-08-16T03:59:00Z",
            "sourceUrl": "https://polymarket.com/event/openai-gpt6-2026",
        }
        self.assertTrue(_is_new_market_item(item))
        self.assertFalse(_is_new_market_item(dict(item, volumeRaw=4_999)))

    def test_retained_public_inventory_applies_editorial_exclusions(self):
        retained_token_launch = {
            "question": "MagicBlock FDV above $10M one day after launch?",
            "probability": 51,
            "previous_probability": 62,
            "delta_points": -11,
            "window": "1h",
            "volume_24h": 100_000,
            "liquidity": 25_000,
            "status": "active",
        }
        self.assertFalse(_is_public_reset_signal(retained_token_launch))

    def test_contextual_support_line_uses_event_siblings_instead_of_repeating_move(self):
        line = _contextual_support_line({
            "related_markets": [
                {"question": "Will Don't Be Dumb by ASAP Rocky be the top Spotify album for 2026?", "probability": 9.8},
                {"question": "Will Octane by Don Toliver be the top Spotify album for 2026?", "probability": 9.7},
                {"question": "Will Bully by Ye be the top Spotify album for 2026?", "probability": 9.6},
            ]
        })

        self.assertIsNone(line)

    def test_contextual_support_line_reports_sibling_movement_when_available(self):
        observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        line = _contextual_support_line({
            "market_id": "primary",
            "event_id": "player-a-transfer",
            "question": "Will Player A join Arsenal?",
            "related_markets": [
                {
                    "market_id": "primary",
                    "event_id": "player-a-transfer",
                    "question": "Will Player A join Arsenal?",
                    "probability": 21,
                },
                {
                    "market_id": "sibling",
                    "event_id": "player-a-transfer",
                    "source": "Polymarket",
                    "question": "Will Player A stay at Real Madrid?",
                    "probability": 79,
                    "previous_probability": 70,
                    "observed_at": observed_at,
                    "status": "active",
                    "active": 1,
                    "closed": 0,
                    "archived": 0,
                    "accepting_orders": 1,
                },
            ],
        })
        self.assertEqual(line, "Player A stay at Real Madrid's odds went up 9 points and now stand at 79%.")

    def test_contextual_support_line_uses_native_window_change_for_sibling(self):
        observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        line = _contextual_support_line({
            "market_id": "ed-case",
            "event_slug": "hawaii-primary",
            "question": "Will Ed Case be the Democratic nominee of Hawaii's 1st Congressional District?",
            "window": "24h",
            "related_markets": [
                {
                    "market_id": "jarrett",
                    "event_slug": "hawaii-primary",
                    "source": "Polymarket",
                    "question": "Will Jarrett Keohokalole be the Democratic nominee of Hawaii's 1st Congressional District?",
                    "probability": 47,
                    "native_changes": {"24h": 0.33},
                    "observed_at": observed_at,
                    "status": "active",
                    "active": 1,
                    "closed": 0,
                    "archived": 0,
                    "accepting_orders": 1,
                },
            ],
        })
        self.assertEqual(line, "Jarrett Keohokalole's odds went up 33 points and now stand at 47%.")

    def test_frontend_item_uses_decision_event_identity_for_sibling_subtitle(self):
        observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        item = _frontend_item({
            "signal_id": "signal-hormuz",
            "market_id": "hormuz-aug15",
            "slug": "hormuz-aug15",
            "question": "Will the Strait of Hormuz close by August 15?",
            "headline": "Strait of Hormuz closure odds fall before August 15",
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/hormuz-closure",
            "probability": 15,
            "previous_probability": 45,
            "delta_points": -30,
            "window": "24h",
            "volume_24h": 250_000,
            "liquidity": 80_000,
            "decision_json": json.dumps({"event_id": "794064", "event_slug": "hormuz-closure"}),
            "related_markets": [{
                "market_id": "hormuz-aug31",
                "event_id": "794064",
                "source": "Polymarket",
                "question": "Will the Strait of Hormuz close by August 31?",
                "probability": 31,
                "native_changes": {"24h": -0.275},
                "observed_at": observed_at,
                "status": "active",
                "active": 1,
                "closed": 0,
                "archived": 0,
                "accepting_orders": 1,
            }],
        })

        self.assertIn("August 31's odds went down 28 points", item["subtitle"])

    def test_inferred_categories_distinguish_business_entertainment_and_science(self):
        self.assertEqual(_infer_category("Will Spider-Man lead the box office?"), "ENTERTAINMENT")
        self.assertEqual(_infer_category("Will OpenAI complete an acquisition in 2026?"), "BUSINESS")
        self.assertEqual(_infer_category("Will NASA complete a Moon landing in 2026?"), "SCIENCE")
        self.assertEqual(_infer_category("Will the governing party win the election?"), "POLITICS")

    def test_contextual_support_line_rejects_cross_event_or_stale_siblings(self):
        stale_at = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
        story = {
            "market_id": "primary",
            "event_id": "event-a",
            "question": "Will Candidate A win?",
            "window": "24h",
            "related_markets": [
                {
                    "market_id": "cross-event",
                    "event_id": "event-b",
                    "source": "Polymarket",
                    "question": "Will Candidate B win?",
                    "probability": 70,
                    "previous_probability": 40,
                    "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "status": "active",
                    "active": 1,
                    "closed": 0,
                    "archived": 0,
                    "accepting_orders": 1,
                },
                {
                    "market_id": "stale-sibling",
                    "event_id": "event-a",
                    "source": "Polymarket",
                    "question": "Will Candidate C win?",
                    "probability": 60,
                    "previous_probability": 30,
                    "observed_at": stale_at,
                    "status": "active",
                    "active": 1,
                    "closed": 0,
                    "archived": 0,
                    "accepting_orders": 1,
                },
            ],
        }

        self.assertIsNone(_contextual_support_line(story))

    def test_frontend_item_preserves_packet_event_identity_without_decision_json(self):
        item = _frontend_item({
            "signal_id": "signal-1",
            "story_id": "story-1",
            "market_id": "market-1",
            "slug": "market-one",
            "headline": "Market one gains support before the deadline",
            "question": "Will market one happen?",
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/exact-event",
            "event_id": "event-1",
            "event_slug": "exact-event",
            "event_title": "Exact event",
            "probability": 61.0,
            "previous_probability": 48.0,
            "delta_points": 13.0,
            "window": "1h",
            "volume_24h": 250_000,
            "liquidity": 80_000,
        })

        self.assertEqual(item["eventId"], "event-1")
        self.assertEqual(item["eventSlug"], "exact-event")
        self.assertEqual(item["eventTitle"], "Exact event")

    def test_retained_story_populates_window_shelf_but_not_live_signals(self):
        def story(market_id: str, window: str, detected_at: str):
            return {
                "signal_id": f"signal-{market_id}",
                "story_id": f"story-{market_id}",
                "market_id": market_id,
                "slug": market_id,
                "headline": f"{market_id} gains support before the deadline",
                "question": f"Will {market_id} happen before the deadline?",
                "source": "Polymarket",
                "source_url": f"https://polymarket.com/event/{market_id}",
                "event_id": f"event-{market_id}",
                "event_slug": f"event-{market_id}",
                "probability": 61.0,
                "previous_probability": 48.0,
                "delta_points": 13.0,
                "window": window,
                "volume_24h": 250_000,
                "volume_window": 250_000,
                "liquidity": 80_000,
                "detected_at": detected_at,
                "market_end_date": "2027-12-31T00:00:00Z",
                "active": True,
                "closed": False,
                "archived": False,
                "accepting_orders": True,
                "route": "live_move",
                "coverage_status": "checked",
            }

        current_time = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        current = story("current-market", "1h", current_time)
        retained = story("retained-market", "24h", current_time)
        allocated = {
            "hero": [],
            "homepage": [],
            "live_moves": [current],
            "window_inventory": [current, retained],
            "brief": [],
            "asset_rail": [],
            "finance_section": [],
            "api": [current],
            "browse": [current],
        }

        payload = build_frontend_v2([current], allocated=allocated)

        self.assertEqual(
            {row["marketId"] for row in payload["signals"]},
            {"current-market"},
        )
        self.assertEqual(
            {row["marketId"] for row in payload["windowSections"]["24h"]},
            {"retained-market"},
        )

    def test_retained_short_window_story_remains_eligible_for_top_story(self):
        def story(market_id: str, window: str, volume: int):
            return {
                "signal_id": f"signal-{market_id}",
                "story_id": f"story-{market_id}",
                "market_id": market_id,
                "slug": market_id,
                "headline": f"{market_id} gains support before the deadline",
                "question": f"Will {market_id} happen before the deadline?",
                "source": "Polymarket",
                "source_url": f"https://polymarket.com/event/{market_id}",
                "event_id": f"event-{market_id}",
                "event_slug": f"event-{market_id}",
                "probability": 61.0,
                "previous_probability": 48.0,
                "delta_points": 21.0,
                "window": window,
                "volume_24h": volume,
                "volume_window": volume,
                "liquidity": 80_000,
                "detected_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "market_end_date": "2027-12-31T00:00:00Z",
                "active": True,
                "closed": False,
                "archived": False,
                "accepting_orders": True,
                "route": "live_move",
                "coverage_status": "checked",
            }

        current_long_window = story("current-seven-day", "7d", 50_000)
        retained_short_window = story("retained-twenty-four-hour", "24h", 500_000)
        allocated = {
            "hero": [],
            "homepage": [],
            "live_moves": [current_long_window],
            "window_inventory": [current_long_window, retained_short_window],
            "brief": [],
            "asset_rail": [],
            "finance_section": [],
            "api": [current_long_window],
            "browse": [current_long_window],
        }

        payload = build_frontend_v2([current_long_window], allocated=allocated)

        self.assertEqual(payload["lead"]["marketId"], "retained-twenty-four-hour")

    def _item(self, **overrides):
        item = {
            "headline": "US-Iran nuclear deal odds jump",
            "question": "Will there be a US-Iran nuclear deal before 2027?",
            "sourceUrl": "https://polymarket.com/event/us-iran-nuclear-deal-before-2027",
            "storyUrl": "stories/us-iran-nuclear-deal-before-2027.html",
            "marketId": "polymarket:us-iran-nuclear-deal-before-2027",
            "eventId": "evt_iran",
            "eventSlug": "us-iran-nuclear-deal-before-2027",
            "probability": 72,
            "previousProbability": 52,
            "deltaPoints": 20,
            "window": "24h",
            "volumeRaw": 250000,
            "liquidityRaw": 120000,
            "hasStory": True,
            "tickerLabel": "Iran nuclear-deal odds jump",
        }
        item.update(overrides)
        return item

    def _home_payload(self):
        lead = self._item()
        assets = [
            self._item(headline="BTC downside risk rises", hasStory=False, storyUrl=None, marketId="polymarket:btc", sourceUrl="https://polymarket.com/event/btc", asset="BTC", tickerLabel="BTC downside risk"),
            self._item(headline="ETH upside odds rise", hasStory=False, storyUrl=None, marketId="polymarket:eth", sourceUrl="https://polymarket.com/event/eth", asset="ETH", tickerLabel="ETH upside odds"),
            self._item(headline="SOL upside odds rise", hasStory=False, storyUrl=None, marketId="polymarket:sol", sourceUrl="https://polymarket.com/event/sol", asset="SOL", tickerLabel="SOL upside odds"),
            self._item(headline="XRP downside odds rise", hasStory=False, storyUrl=None, marketId="polymarket:xrp", sourceUrl="https://polymarket.com/event/xrp", asset="XRP", tickerLabel="XRP downside odds"),
        ]
        return {
            "version": 2,
            "generatedAt": "2026-07-01T00:00:00Z",
            "lead": lead,
            "breaking": [self._item(marketId="polymarket:iran-invasion", headline="U.S.-Iran invasion odds rise", tickerLabel="U.S.-Iran invasion risk rise", storyUrl="stories/iran-invasion.html")],
            "trending": [self._item(marketId="polymarket:hormuz", headline="Hormuz disruption odds fall", tickerLabel="Hormuz disruption odds fall", storyUrl="stories/hormuz.html")],
            "assetPredictions": assets,
            "signals": [lead],
            "windowSections": {"1h": [], "6h": [], "24h": [lead], "7d": [], "30d": []},
        }

    def _write_contract_tree(self, root: Path, *, include_all_mounts: bool = True) -> Path:
        out = root / "out"
        home = out / "frontend" / "v2" / "home.json"
        home.parent.mkdir(parents=True)
        payload = self._home_payload()
        home.write_text(json.dumps(payload), encoding="utf-8")
        for _, item in [
            ("lead", payload["lead"]),
            *[("breaking", row) for row in payload["breaking"]],
            *[("trending", row) for row in payload["trending"]],
            *[("signals", row) for row in payload["signals"]],
        ]:
            story_url = item.get("storyUrl")
            if not story_url:
                continue
            story_path = root / story_url
            story_path.parent.mkdir(parents=True, exist_ok=True)
            story_path.write_text("<!doctype html><html><body>verified story</body></html>", encoding="utf-8")
        for rel, key in {
            "api/v1/live-moves.json": "liveMoves",
            "api/v1/signals.json": "signals",
            "api/v1/intel-feed.json": "signals",
            "api/v1/stories.json": "stories",
        }.items():
            path = out / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({key: []}), encoding="utf-8")
        (root / "assets").mkdir(exist_ok=True)
        (root / "assets" / "styles.css").write_text("body{}", encoding="utf-8")
        (root / "assets" / "app.js").write_text("fetch('/out/current/frontend/v2/home.json'); fetch('/out/current/data.json'); const WINDOWS=['1h','6h','24h','7d','30d'];", encoding="utf-8")
        ids = ["leadStory", "tickerTrack", "certainList", "newMarketList", "assetList", "categoryFilter", "marketWindows", "marketSearch", "searchResults"] if include_all_mounts else ["leadStory", "tickerTrack"]
        mounts = "".join(f'<div id="{id_}"></div>' for id_ in ids)
        (root / "index.html").write_text(f'<!doctype html><html><head><link rel="stylesheet" href="assets/styles.css"></head><body>{mounts}<script src="assets/app.js"></script></body></html>', encoding="utf-8")
        return out

    def test_home_payload_contract_requires_official_windows_and_version_two(self):
        payload = self._home_payload()
        del payload["windowSections"]["6h"]
        payload["version"] = 1
        report = validate_home_payload_contract(payload)
        self.assertTrue(any("version=2" in risk for risk in report["risks"]))
        self.assertTrue(any("missing official windows" in risk for risk in report["risks"]))

    def test_home_payload_contract_accepts_kalshi_and_rejects_source_url_mismatch(self):
        payload = self._home_payload()
        payload["lead"] = self._item(
            marketId="kalshi:kx-test",
            sourceKey="kalshi",
            sourceUrl="https://kalshi.com/markets/kx-test",
        )
        self.assertFalse(any("sourceUrl" in risk for risk in validate_home_payload_contract(payload)["risks"]))

        payload["lead"]["sourceUrl"] = "https://polymarket.com/market/kx-test"
        report = validate_home_payload_contract(payload)
        self.assertTrue(any("sourceUrl" in risk for risk in report["risks"]))

    def test_static_shell_missing_critical_mount_blocks_frontend_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = self._write_contract_tree(root, include_all_mounts=False)
            report = validate_frontend_contract(out_dir=out, repo_root=root)
            self.assertEqual(report["status"], "fail")
            self.assertTrue(any("critical PMN app mount id" in risk for risk in report["risks"]))

    def test_home_payload_contract_allows_three_certain_news_items(self):
        payload = self._home_payload()
        payload["certainNews"] = [
            self._item(
                marketId=f"polymarket:certain-{index}",
                eventId=f"certain-{index}",
                eventSlug=f"certain-{index}",
                sourceUrl=f"https://polymarket.com/event/certain-{index}",
            )
            for index in range(3)
        ]
        self.assertFalse(any("certainNews exceeds" in risk for risk in validate_home_payload_contract(payload)["risks"]))

        payload["certainNews"].append(self._item(marketId="polymarket:certain-4"))
        self.assertTrue(any("three-item homepage cap" in risk for risk in validate_home_payload_contract(payload)["risks"]))

    def test_full_frontend_contract_passes_for_complete_static_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = self._write_contract_tree(root)
            report = validate_frontend_contract(out_dir=out, repo_root=root)
            self.assertEqual(report["status"], "pass")
            self.assertTrue(report["safe_for_frontend_change"])
            self.assertEqual(report["api_rows"]["api/v1/live-moves.json"], 0)

    def test_public_qa_merges_frontend_contract_risks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = self._write_contract_tree(root, include_all_mounts=False)
            report = run_public_qa(out_dir=out)
            self.assertEqual(report["safe_to_publish"], "no")
            self.assertIn("frontend_contract", report)
            self.assertTrue(any("critical PMN app mount id" in risk for risk in report["frontend_contract_risks"]))

    def test_runtime_prefers_backend_lead_and_rejects_numeric_inactive_flags(self):
        app_js = (Path(__file__).resolve().parents[1] / "assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("payload.lead = raw.lead || (payloadUsingFallback", app_js)
        self.assertNotIn("raw.lead || pickTopStory(payload)", app_js)
        self.assertIn("value === 0", app_js)
        self.assertIn("item.acceptingOrders", app_js)

    def test_frontend_source_branding_is_venue_aware_without_enabling_kalshi(self):
        root = Path(__file__).resolve().parents[1]
        app_js = (root / "assets" / "app.js").read_text(encoding="utf-8")
        window_js = (root / "assets" / "window.js").read_text(encoding="utf-8")
        styles = (root / "assets" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("source-kalshi", app_js)
        self.assertIn("/assets/source-logos/kalshi-badge.svg", app_js)
        self.assertIn("source-kalshi", window_js)
        self.assertIn("Market Moves", window_js)
        self.assertIn("window-continuation", app_js)
        self.assertIn(".source-kalshi", styles)
        self.assertEqual(PUBLIC_LAUNCH_SOURCE_KEYS, {"polymarket"})

    def test_frontend_rewrites_headline_when_direction_conflicts_with_delta(self):
        item = _frontend_item({
            "signal_id": "signal-nvidia",
            "story_id": "story-nvidia",
            "market_id": "polymarket:nvidia-largest-company",
            "slug": "will-nvidia-be-the-largest-company-by-market-cap-on-july-31",
            "headline": "Betting interest increases for NVIDIA becoming largest company by July 31",
            "cardHeadline": "Betting interest increases for NVIDIA becoming largest company by July 31",
            "question": "Will NVIDIA be the largest company by market cap on July 31?",
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/largest-company-july-31",
            "probability": 8.5,
            "previous_probability": 10.5,
            "delta_points": -2.0,
            "window": "1h",
            "volume_24h": 250_000,
            "liquidity": 80_000,
        })
        self.assertEqual(
            item["headline"],
            "Chances of NVIDIA being the largest company by market cap on July 31 fell from 10% to 8%",
        )
        self.assertNotIn("increases", item["cardHeadline"].lower())

    def test_frontend_never_reintroduces_wrong_direction_after_editorial_fallback(self):
        cases = [
            {
                "signal_id": "signal-spider-man",
                "story_id": "story-spider-man",
                "market_id": "polymarket:will-the-total-domestic-gross-for-spider-man-brand-new-day-be-at-least-900m-by-august-31-20260717232947960",
                "slug": "will-the-total-domestic-gross-for-spider-man-brand-new-day-be-at-least-900m-by-august-31",
                "headline": "Traders lower box office expectations for Spider-Man: Brand New Day",
                "cardHeadline": "Traders lower box office expectations for Spider-Man: Brand New Day",
                "question": "Will the total domestic gross for Spider-Man: Brand New Day be at least 900m by August 31?",
                "probability": 29.35,
                "previous_probability": 22.0,
                "delta_points": 7.35,
                "window": "6h",
            },
            {
                "signal_id": "signal-iran",
                "story_id": "story-iran",
                "market_id": "polymarket:iran-full-airspace-closure-by-august-31-20260625195254151-668",
                "slug": "iran-full-airspace-closure-by-august-31",
                "headline": "Iran airspace closure probability drops sharply ahead of August 31 deadline",
                "cardHeadline": "Iran airspace closure probability drops sharply ahead of August 31 deadline",
                "question": "Iran full airspace closure by August 31?",
                "probability": 36.5,
                "previous_probability": 23.0,
                "delta_points": 13.5,
                "window": "24h",
            },
        ]
        for story in cases:
            with self.subTest(market_id=story["market_id"]):
                item = _frontend_item({
                    **story,
                    "source": "Polymarket",
                    "source_url": "https://polymarket.com/event/example",
                    "volume_24h": 250_000,
                    "liquidity": 80_000,
                })
                self.assertFalse(_public_copy_direction_conflicts(item["headline"], item["deltaPoints"]))
                self.assertFalse(_public_copy_direction_conflicts(item["cardHeadline"], item["deltaPoints"]))

    def test_raise_and_retreat_are_treated_as_directional_verbs(self):
        self.assertTrue(
            _public_copy_direction_conflicts(
                "Traders raise odds of a July outcome",
                -11.05,
            )
        )
        self.assertTrue(
            _public_copy_direction_conflicts(
                "Bitcoin bulls retreat from the July target",
                9.0,
            )
        )

    def test_frontend_rewrites_subtitle_when_it_quotes_an_older_evidence_frame(self):
        item = _frontend_item({
            "signal_id": "signal-fed",
            "story_id": "story-fed",
            "market_id": "polymarket:fed",
            "slug": "fed-rate-hike",
            "headline": "Traders lower expectations for a Federal Reserve rate hike in 2026",
            "subtitle": "Expectations dropped from 75.5% to 61.5%, down 14.0 percentage points.",
            "question": "Will there be a Fed rate hike in 2026?",
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/fed-rate-hike",
            "probability": 65,
            "previous_probability": 76,
            "delta_points": -11,
            "window": "24h",
            "volume_24h": 881_000,
            "liquidity": 382_000,
        })
        self.assertIn("from 76% to 65%", item["subtitle"])
        self.assertNotIn("75.5%", item["subtitle"])


if __name__ == "__main__":
    unittest.main()
