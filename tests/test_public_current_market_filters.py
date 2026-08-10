from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

from pmn.publish.frontend import build_frontend_v2
from pmn.publish.api_static import publish_signals_api, publish_stories_api
from pmn.orchestrator.jobs_gen2 import _window_facts_for_markets
from pmn.publish.market_filters import (
    editorial_exclusion_reason,
    effective_deadline_at,
    is_direct_asset_price_market,
    is_editorial_public_market,
    is_low_value_speculative_market,
    is_noneditorial_public_market,
    is_noneditorial_sports_contract,
    is_public_current_market,
    is_past_deadline,
)
from pmn.operator.public_qa import _is_public_qa_current_market


class PublicCurrentMarketFilterTests(unittest.TestCase):
    def test_effective_deadline_prefers_shorter_question_deadline(self):
        row = {
            "question": "Will Iran withdraw from talks by July 17?",
            "endDate": "2026-07-31T23:59:00Z",
        }
        self.assertEqual(effective_deadline_at(row).date(), date(2026, 7, 17))

    def test_yearless_question_deadline_uses_same_month_explicit_year(self):
        row = {
            "question": "Will the government shut down by January 31?",
            "endDate": "2027-01-31T23:59:00Z",
        }
        self.assertEqual(effective_deadline_at(row).date(), date(2027, 1, 31))

    def _signal(self, **overrides):
        row = {
            "signal_id": "sig-active",
            "market_id": "polymarket:active",
            "source": "Polymarket",
            "question": "Will OpenAI IPO by December 31 2026?",
            "headline": "OpenAI IPO odds rise",
            "slug": "openai-ipo-by",
            "source_url": "https://polymarket.com/event/openai-ipo-by",
            "current_probability": 50,
            "previous_probability": 40,
            "delta_points": 10,
            "window": "24h",
            "volume_24h": 250000,
            "liquidity": 100000,
            "editorial_score": 80,
            "status": "curated",
            "decision_json": json.dumps({"route": "homepage"}),
            "category": "TECH",
        }
        row.update(overrides)
        return row

    def test_deadline_and_near_settled_rows_are_not_public_current(self):
        expired = self._signal(question="Will Tesla launch robotaxis in California by June 30, 2025?")
        settled = self._signal(current_probability=100, probability=100, question="SpaceX IPO closing market cap above $2T?")
        self.assertTrue(is_past_deadline(expired, today=date(2026, 6, 19)))
        self.assertFalse(is_public_current_market(expired))
        self.assertFalse(is_public_current_market(settled))

    def test_explicit_past_month_is_expired(self):
        expired = self._signal(question="Will Israel strike four countries in November 2025?")
        self.assertTrue(is_past_deadline(expired, today=date(2026, 7, 11)))
        self.assertFalse(is_public_current_market(expired))

    def test_explicit_iso_question_date_and_market_end_date_are_expired(self):
        dated_question = self._signal(question="Will Goiás EC win on 2026-07-12?")
        dated_field = self._signal(
            question="Will CR Brasil vs. Goiás EC end in a draw?",
            market_end_date="2026-07-12T22:00:00Z",
        )

        self.assertTrue(is_past_deadline(dated_question, today=date(2026, 7, 13)))
        self.assertTrue(is_past_deadline(dated_field, today=date(2026, 7, 13)))
        self.assertFalse(is_public_current_market(dated_question))
        self.assertFalse(is_public_current_market(dated_field))

    def test_question_branch_deadline_outranks_broader_event_close_date(self):
        row = self._signal(
            question="Iran military action against a Gulf State on July 9?",
            market_end_date="2026-07-31T23:59:00Z",
        )
        now = datetime(2026, 7, 16, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(is_past_deadline(row, now=now, safety_buffer_minutes=0))
        self.assertFalse(is_public_current_market(row, now=now, safety_buffer_minutes=0))

    def test_after_date_is_not_misread_as_a_deadline(self):
        row = self._signal(
            question="Will talks restart after July 9?",
            market_end_date="2026-07-31T23:59:00Z",
        )
        now = datetime(2026, 7, 16, 12, 0, tzinfo=timezone.utc)
        self.assertFalse(is_past_deadline(row, now=now, safety_buffer_minutes=0))

    def test_current_question_outranks_legacy_slug_year(self):
        current = self._signal(
            question="Will Israel strike four countries in 2026?",
            slug="will-israel-strike-4-countries-in-november-2025",
            market_slug="will-israel-strike-4-countries-in-november-2025",
        )
        self.assertFalse(is_past_deadline(current, today=date(2026, 7, 11)))
        self.assertTrue(is_public_current_market(current))

    def test_exact_same_day_deadline_and_publication_buffer_are_enforced(self):
        now = datetime(2026, 7, 13, 3, 30, tzinfo=timezone.utc)
        ended = self._signal(market_end_date="2026-07-13T03:00:00Z")
        expiring_during_cycle = self._signal(market_end_date="2026-07-13T04:15:00Z")
        safely_future = self._signal(market_end_date="2026-07-13T05:00:00Z")

        self.assertTrue(is_past_deadline(ended, now=now, safety_buffer_minutes=60))
        self.assertFalse(is_public_current_market(ended, now=now, safety_buffer_minutes=60))
        self.assertFalse(is_public_current_market(expiring_during_cycle, now=now, safety_buffer_minutes=60))
        self.assertTrue(is_public_current_market(safely_future, now=now, safety_buffer_minutes=60))

    def test_public_qa_uses_exact_deadline_only_for_lifecycle_retained_cards(self):
        now = datetime(2026, 8, 5, 19, 40, tzinfo=timezone.utc)
        deadline = (now + timedelta(minutes=20)).isoformat().replace("+00:00", "Z")
        fresh = self._signal(market_end_date=deadline, lifecycleAction="publish_new")
        retained = self._signal(market_end_date=deadline, lifecycleAction="refresh_existing")

        self.assertFalse(_is_public_qa_current_market(fresh, now=now))
        self.assertTrue(_is_public_qa_current_market(retained, now=now))
        self.assertFalse(
            _is_public_qa_current_market(
                retained,
                now=datetime(2026, 8, 5, 20, 0, tzinfo=timezone.utc),
            )
        )

    def test_date_only_deadline_remains_valid_through_its_utc_date(self):
        row = self._signal(market_end_date="2026-07-13")
        now = datetime(2026, 7, 13, 3, 30, tzinfo=timezone.utc)
        self.assertTrue(is_public_current_market(row, now=now, safety_buffer_minutes=60))

    def test_named_same_day_question_branch_retires_before_public_refresh(self):
        row = self._signal(
            question="Will Bitcoin touch $62,000 on July 28?",
            market_end_date="2026-07-31T23:59:00Z",
        )
        now = datetime(2026, 7, 28, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(is_past_deadline(row, now=now, safety_buffer_minutes=0))
        self.assertFalse(is_public_current_market(row, now=now, safety_buffer_minutes=0))

    def test_numeric_polymarket_lifecycle_flags_are_enforced(self):
        self.assertFalse(is_public_current_market(self._signal(active=0)))
        self.assertFalse(is_public_current_market(self._signal(acceptingOrders=0)))
        self.assertFalse(is_public_current_market(self._signal(closed=1)))
        self.assertTrue(is_public_current_market(self._signal(active=1, acceptingOrders=1, closed=0)))

    def test_frontend_excludes_expired_and_near_settled_surfaces(self):
        active = self._signal()
        expired = self._signal(
            signal_id="sig-expired",
            market_id="polymarket:tesla-expired",
            question="Will Tesla launch robotaxis in California by June 30, 2025?",
            slug="will-tesla-launch-robotaxis-in-california-by-june-30",
        )
        settled = self._signal(
            signal_id="sig-settled",
            market_id="polymarket:spacex-settled",
            question="SpaceX IPO closing market cap above $2T?",
            slug="spacex-ipo-closing-market-cap-above-2t",
            current_probability=100,
            probability=100,
            previous_probability=60,
            delta_points=40,
        )
        payload = build_frontend_v2([active, expired, settled], allocated={"homepage": [active, expired, settled], "hero": [settled, active]})
        text = json.dumps(payload).lower()
        self.assertIn("openai-ipo-by", text)
        self.assertNotIn("tesla-launch-robotaxis", text)
        self.assertNotIn("spacex-ipo-closing", text)
        self.assertEqual(payload["lead"]["marketId"], "polymarket:active")

    def test_frontend_excludes_same_day_ended_market(self):
        active = self._signal(market_end_date="2027-01-01T00:00:00Z")
        ended = self._signal(
            signal_id="sig-ended",
            market_id="polymarket:ended",
            question="Indiana Fever vs. Las Vegas Aces",
            market_end_date="2026-07-13T01:00:00Z",
        )
        payload = build_frontend_v2([active, ended], allocated={"homepage": [active, ended], "hero": [ended, active]})
        text = json.dumps(payload).lower()
        self.assertNotIn("polymarket:ended", text)
        self.assertEqual(payload["lead"]["marketId"], "polymarket:active")

    def test_game_level_sports_are_never_public_but_future_awards_remain_eligible(self):
        game = self._signal(
            source="Kalshi",
            category="WORLD",
            market_id="kalshi:KXMLBGAMETOTAL-26AUG02KC-COL-8",
            question="Kansas City Royals vs Colorado Rockies: Total Runs?",
            market_end_date="2026-08-02T22:00:00Z",
        )
        future = self._signal(
            category="SPORTS",
            question="Will Harry Kane win the 2026 Ballon d'Or?",
            market_end_date="2026-12-31T23:59:00Z",
        )
        now = datetime(2026, 8, 2, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(is_noneditorial_sports_contract(game))
        self.assertFalse(is_public_current_market(game, now=now, safety_buffer_minutes=0))
        self.assertFalse(is_noneditorial_sports_contract(future))
        self.assertTrue(is_public_current_market(future, now=now, safety_buffer_minutes=0))

    def test_future_transfers_are_editorial_but_live_matchups_remain_blocked(self):
        now = datetime(2026, 8, 2, 12, 0, tzinfo=timezone.utc)
        transfer = self._signal(
            category="SPORTS",
            question="Will Vinicius Junior join Arsenal before the 2027 season?",
            market_end_date="2027-01-31T23:59:00Z",
        )
        extension = self._signal(
            category="SPORTS",
            question="Will Erling Haaland sign a contract extension with Manchester City in 2026?",
            market_end_date="2026-12-31T23:59:00Z",
        )
        live_match = self._signal(
            category="SPORTS",
            question="Will Arsenal win its Champions League match versus Barcelona tonight?",
            market_end_date="2026-08-02T22:00:00Z",
        )

        self.assertFalse(is_noneditorial_sports_contract(transfer))
        self.assertFalse(is_noneditorial_sports_contract(extension))
        self.assertTrue(is_public_current_market(transfer, now=now, safety_buffer_minutes=0))
        self.assertTrue(is_public_current_market(extension, now=now, safety_buffer_minutes=0))
        self.assertTrue(is_noneditorial_sports_contract(live_match))
        self.assertFalse(is_public_current_market(live_match, now=now, safety_buffer_minutes=0))

    def test_transfer_allowlist_does_not_weaken_other_editorial_filters(self):
        self.assertTrue(is_noneditorial_public_market(self._signal(
            category="CRYPTO",
            question="Bitcoin Up or Down on August 7?",
        )))
        self.assertTrue(is_noneditorial_public_market(self._signal(
            category="WEATHER",
            question="Will a typhoon make landfall this week?",
        )))
        self.assertTrue(is_noneditorial_public_market(self._signal(
            category="CULTURE",
            question="Will Cristiano Ronaldo announce his wedding?",
        )))
        self.assertTrue(is_low_value_speculative_market(self._signal(
            question="Will MrBeast mention Blizzter in his next YouTube video?",
        )))
        self.assertTrue(is_direct_asset_price_market(self._signal(
            question="Will WTI crude oil trade above $80 in August 2026?",
        )))

    def test_shared_editorial_gate_rejects_observed_low_value_markets(self):
        samples = {
            "direct_asset_price_market": self._signal(
                category="CRYPTO",
                question="Will Bitcoin be above $120,000 on August 31?",
            ),
            "weather_market": self._signal(
                category="WEATHER",
                question="Will Super Typhoon Dolphin make landfall this week?",
            ),
            "lifestyle_relationship_market": self._signal(
                category="CULTURE",
                question="Will Cristiano Ronaldo announce his wedding in 2026?",
            ),
            "low_value_speculative_market": self._signal(
                question="Will MrBeast's next YouTube video exceed 50 million views?",
            ),
        }
        for reason, row in samples.items():
            with self.subTest(reason=reason):
                self.assertEqual(editorial_exclusion_reason(row), reason)
                self.assertFalse(is_editorial_public_market(row))

        for question in (
            "Will a Gengar collectible card sell for more than $1 million?",
            "Will the movie score above 80% on Rotten Tomatoes?",
            "Will Ariana Grande's album sell more than 500,000 units?",
        ):
            with self.subTest(question=question):
                self.assertEqual(
                    editorial_exclusion_reason(self._signal(question=question)),
                    "low_value_speculative_market",
                )

    def test_crypto_policy_and_etf_events_remain_editorial(self):
        for question in (
            "Will Congress pass the crypto market structure bill in 2026?",
            "Will the SEC approve the Solana ETF in 2026?",
        ):
            row = self._signal(category="CRYPTO", question=question)
            with self.subTest(question=question):
                self.assertIsNone(editorial_exclusion_reason(row))
                self.assertTrue(is_editorial_public_market(row))

    def test_window_evidence_is_latest_per_market_and_window_not_latest_global_cycle_row(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE market_window_scan_ledger (
                market_id TEXT, window TEXT, provider TEXT, checked_at TEXT,
                current_probability REAL, previous_probability REAL, delta_points REAL,
                volume_window REAL, volume_24h REAL, liquidity REAL, result_status TEXT
            )
            """
        )
        conn.executemany(
            "INSERT INTO market_window_scan_ledger VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("polymarket:harry-kane", "30d", "polymarket", "2026-08-02T03:14:19Z", 53.55, 22.4, 31.15, 1200, 120000, 50000, "checked"),
                ("kalshi:later-row", "30d", "kalshi", "2026-08-02T03:15:08Z", 41, 25, 16, 800, 0, 2200, "checked"),
            ],
        )
        facts = _window_facts_for_markets(
            conn,
            {("polymarket:harry-kane", "30d"), ("kalshi:later-row", "30d")},
        )
        self.assertEqual(facts[("polymarket:harry-kane", "30d")]["current_probability"], 53.55)
        self.assertEqual(facts[("kalshi:later-row", "30d")]["checked_at"], "2026-08-02T03:15:08Z")

    def test_static_apis_exclude_expired_and_near_settled_rows(self):
        active = self._signal()
        expired = self._signal(signal_id="sig-expired", question="Will Tesla be largest company by June 30, 2025?")
        settled = self._signal(signal_id="sig-settled", current_probability=0, probability=0)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            publish_signals_api([active, expired, settled], out_dir=out)
            signals = json.loads((out / "signals.json").read_text(encoding="utf-8"))["signals"]
            self.assertEqual([row["signal_id"] for row in signals], ["sig-active"])

            # OddsQ no longer publishes a stories.json API surface.
            stories = [dict(active, story_id="story-active", probability=49, source_url=active["source_url"]), dict(expired, story_id="story-expired", probability=49), dict(settled, story_id="story-settled", probability=0)]
            path = publish_stories_api(stories, out_dir=out)
            self.assertIsNone(path)
            self.assertFalse((out / "stories.json").exists())


if __name__ == "__main__":
    unittest.main()
