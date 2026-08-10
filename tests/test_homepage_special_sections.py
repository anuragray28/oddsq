from __future__ import annotations

import unittest
import calendar
from datetime import datetime, timedelta, timezone

from pmn.publish.frontend import (
    _asset_predictions_from_market_snapshots,
    _certainty_ticker_label,
    collect_frontend_rail_candidates,
    _certain_news_headline,
    _infer_category,
    _new_market_headline,
    _select_certain_news,
    _select_certain_ticker,
    _select_new_markets,
    _section_top_items,
    _special_surface_item,
    _top_story_candidates,
    _freshness_volume_rank,
    _is_general_public_story,
    _unlikely_news_headline,
)


def _item(**overrides):
    now = datetime.now(timezone.utc)
    row = {
        "source": "Polymarket",
        "sourceUrl": "https://polymarket.com/event/test-market",
        "url": "https://polymarket.com/event/test-market",
        "marketId": "polymarket:test",
        "eventSlug": "test-event",
        "slug": "test-market",
        "headline": "Test market odds move",
        "question": "Will test market resolve?",
        "status": "active",
        "probability": 55,
        "previousProbability": 45,
        "deltaPoints": 10,
        "volumeRaw": 100_000,
        "liquidityRaw": 10_000,
        "window": "24h",
        "firstSeenAt": now.isoformat(),
        "endDate": (now + timedelta(days=30)).isoformat(),
    }
    row.update(overrides)
    return row


class HomepageSpecialSectionTests(unittest.TestCase):
    def test_asset_snapshot_candidates_are_used_without_reiterating_markets(self):
        candidates = [
            {"asset": "Gold", "volumeRaw": 200_000, "liquidityRaw": 10_000},
            {"asset": "WTI", "volumeRaw": 150_000, "liquidityRaw": 8_000},
        ]

        rows = _asset_predictions_from_market_snapshots(candidates, [{"asset": "Gold"}])

        self.assertEqual([row["asset"] for row in rows], ["WTI"])

    def test_match_question_overrides_bad_upstream_macro_category(self):
        self.assertEqual(
            _infer_category("Rome: Yelyzaveta Kotliar vs Federica Urgesi", "MACRO"),
            "SPORTS",
        )

    def test_top_story_never_uses_long_window(self):
        short = _item(window="24h", marketId="short", slug="short", eventSlug="short-event", deltaPoints=20)
        long = _item(window="30d", marketId="long", slug="long", eventSlug="long-event", deltaPoints=40)
        self.assertEqual(_top_story_candidates([long, short])[0]["marketId"], "short")

    def test_top_story_excludes_crypto_even_when_it_has_the_highest_score(self):
        crypto = _item(
            marketId="crypto", slug="crypto", eventSlug="crypto-event", category="CRYPTO",
            question="Will Bitcoin reach $100,000?", headline="Bitcoin outlook gains support",
            volumeRaw=10_000_000, liquidityRaw=5_000_000, window="1h",
        )
        world = _item(
            marketId="world", slug="world", eventSlug="world-event", category="WORLD",
            question="Will the ceasefire hold through December 31, 2026?", headline="Ceasefire outlook gains support",
            volumeRaw=100_000, liquidityRaw=50_000, window="1h", deltaPoints=20,
        )
        self.assertEqual(_top_story_candidates([crypto, world])[0]["marketId"], "world")

    def test_direct_asset_prices_stay_off_editorial_shelves_but_policy_remains(self):
        nasdaq = _item(
            marketId="nasdaq", eventSlug="nasdaq", category="MACRO",
            question="Will the Nasdaq close above 25,000 by August 31?",
            headline="Nasdaq target gains support", deltaPoints=25,
        )
        etf = _item(
            marketId="etf", eventSlug="etf", category="CRYPTO",
            question="Will the SEC approve a Solana ETF by December 31, 2026?",
            headline="Solana ETF approval gains support", deltaPoints=25,
        )
        self.assertFalse(_is_general_public_story(nasdaq))
        self.assertTrue(_is_general_public_story(etf))
        self.assertEqual(
            [row["marketId"] for row in _section_top_items([nasdaq, etf], "24h")],
            ["etf"],
        )

    def test_political_boost_is_bounded_and_does_not_bypass_top_story_gate(self):
        politics = _item(
            marketId="politics-boost", eventSlug="politics-boost", category="POLITICS",
            question="Will Candidate Alpha win the presidential election?",
            headline="Candidate Alpha gains in the election market",
            deltaPoints=20, volumeRaw=100_000, liquidityRaw=20_000,
        )
        peer = _item(
            marketId="world-peer", eventSlug="world-peer", category="WORLD",
            question="Will the ceasefire hold through December 31, 2026?",
            headline="Ceasefire expectations gain support",
            deltaPoints=20, volumeRaw=100_000, liquidityRaw=20_000,
        )
        weak = dict(politics, marketId="weak-politics", deltaPoints=19)
        ranked = _freshness_volume_rank([peer, politics])
        self.assertEqual(ranked[0]["marketId"], "politics-boost")
        self.assertEqual(ranked[0]["politicalBoost"], 1.3)
        self.assertNotIn("weak-politics", [row["marketId"] for row in _top_story_candidates([weak, peer])])

    def test_snapshot_asset_rail_uses_canonical_current_month_deadline(self):
        from pmn.publish.frontend import _asset_prediction_from_market_snapshot

        now = datetime.now(timezone.utc)
        base = {
            "source": "polymarket",
            "market_id": "asset-current",
            "question": "Will Bitcoin hit $100,000 this month?",
            "url": "https://polymarket.com/event/asset-current",
            "slug": "asset-current",
            "status": "active",
            "active": 1,
            "accepting_orders": 1,
        }
        snapshot = {"probability": 40, "volume_24h": 100_000, "liquidity": 10_000}
        current_month_end = now.replace(
            day=calendar.monthrange(now.year, now.month)[1],
            hour=23,
            minute=59,
            second=59,
        )
        current = {**base, "market_end_date": current_month_end.isoformat()}
        past = {**base, "market_id": "asset-past", "market_end_date": (now - timedelta(days=1)).isoformat()}
        self.assertIsNotNone(_asset_prediction_from_market_snapshot(current, snapshot))
        self.assertIsNone(_asset_prediction_from_market_snapshot(past, snapshot))

    def test_top_story_rejects_niche_match_even_when_it_has_more_liquidity(self):
        tennis = _item(
            marketId="tennis",
            slug="tennis",
            eventSlug="tennis-event",
            category="SPORTS",
            question="Iasi Open: Varvara Lepchenko vs Alevtina Ibragimova",
            headline="Lepchenko vs Ibragimova outlook falls",
            liquidityRaw=1_000_000,
            volumeRaw=250_000,
            window="6h",
        )
        politics = _item(
            marketId="politics",
            slug="politics",
            eventSlug="politics-event",
            category="POLITICS",
            question="Will Candidate Alpha win the presidential election?",
            headline="Candidate Alpha election outlook rises",
            liquidityRaw=100_000,
            volumeRaw=100_000,
            window="24h", deltaPoints=20,
        )

        self.assertEqual(_top_story_candidates([tennis, politics])[0]["marketId"], "politics")

    def test_certain_news_keeps_liquid_future_near_settled_contract(self):
        row = _item(probability=96, previousProbability=88)
        selected = _select_certain_news([row])
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["probability"], 96)

    def test_certain_news_rejects_illiquid_or_closed_contracts(self):
        illiquid = _item(probability=96, volumeRaw=10_000)
        closed = _item(probability=96, status="closed", marketId="closed", eventSlug="closed-event")
        self.assertEqual(_select_certain_news([illiquid, closed]), [])

    def test_certain_news_rejects_stale_probability_evidence(self):
        stale = _item(
            probability=96,
            updatedAt=(datetime.now(timezone.utc) - timedelta(days=4)).isoformat(),
        )
        self.assertEqual(_select_certain_news([stale]), [])

    def test_new_markets_require_recent_liquid_open_contract(self):
        new_row = _item(window="new")
        old_row = _item(
            marketId="old",
            eventSlug="old-event",
            firstSeenAt=(datetime.now(timezone.utc) - timedelta(days=20)).isoformat(),
        )
        selected = _select_new_markets([new_row, old_row])
        self.assertEqual([row["marketId"] for row in selected], ["polymarket:test"])

    def test_new_markets_reject_stale_discovery_rows_even_when_the_quote_refreshes(self):
        stale = _item(
            firstSeenAt=(datetime.now(timezone.utc) - timedelta(hours=73)).isoformat(),
        )
        self.assertEqual(_select_new_markets([stale]), [])

    def test_new_markets_prioritize_last_24_hours_before_72_hour_fallback(self):
        fresh = _item(
            marketId="fresh", eventSlug="fresh-event", category="WORLD",
            question="Will a ceasefire hold through December 31, 2026?",
            firstSeenAt=(datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(),
        )
        fallback = _item(
            marketId="fallback", eventSlug="fallback-event", category="POLITICS",
            question="Will the Senate vote on the bill by August 15?",
            firstSeenAt=(datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(),
            volumeRaw=1_000_000,
        )
        selected = _select_new_markets([fallback, fresh])
        self.assertEqual([row["marketId"] for row in selected], ["fresh", "fallback"])

    def test_rail_collector_uses_one_pass_and_retains_only_eligible_rows(self):
        now = datetime.now(timezone.utc)
        market = {
            "source": "polymarket",
            "market_id": "new-world",
            "slug": "new-world",
            "question": "Will a ceasefire hold through December 31, 2026?",
            "category": "WORLD",
            "url": "https://polymarket.com/event/new-world",
            "market_created_at": (now - timedelta(hours=2)).isoformat(),
            "market_end_date": (now + timedelta(days=30)).isoformat(),
            "status": "active",
            "active": 1,
            "accepting_orders": 1,
        }
        snapshot = {
            "probability": 88,
            "volume_24h": 200_000,
            "liquidity": 20_000,
            "observed_at": now.isoformat(),
        }

        class OnePass:
            def __init__(self):
                self.used = False

            def __iter__(self):
                if self.used:
                    raise AssertionError("rail collector iterated the market universe twice")
                self.used = True
                yield market, snapshot

        rails = collect_frontend_rail_candidates(OnePass())
        self.assertEqual(rails["scanned_market_count"], 1)
        self.assertEqual([row["marketId"] for row in rails["new_markets"]], ["new-world"])
        self.assertEqual([row["marketId"] for row in rails["certain_news"]], ["new-world"])

    def test_new_markets_use_three_day_fallback_but_not_older_rows(self):
        retained = _item(
            marketId="retained",
            eventSlug="retained-event",
            category="POLITICS",
            question="Will the Senate vote on the bill by August 15?",
            firstSeenAt=(datetime.now(timezone.utc) - timedelta(hours=70)).isoformat(),
        )
        stale = _item(
            marketId="stale",
            eventSlug="stale-event",
            category="POLITICS",
            question="Will the governor sign the bill by August 20?",
            firstSeenAt=(datetime.now(timezone.utc) - timedelta(hours=73)).isoformat(),
        )
        self.assertEqual(
            [row["marketId"] for row in _select_new_markets([stale, retained])],
            ["retained"],
        )

    def test_new_markets_exclude_crypto_even_without_launch_language(self):
        crypto = _item(
            marketId="btc",
            eventSlug="bitcoin-target",
            category="WORLD",
            question="Will Bitcoin reach $70,000 by August 31?",
            headline="Bitcoin $70,000 target by August 31",
        )
        self.assertEqual(_select_new_markets([crypto]), [])

    def test_new_markets_reject_direct_commodity_price_levels(self):
        wti = _item(
            marketId="wti-august",
            eventSlug="wti-crude-oil-august",
            category="COMMODITIES",
            question="Will WTI Crude Oil price be above $80 in August 2026?",
            headline="WTI Crude Oil price levels in August 2026",
        )
        self.assertEqual(_select_new_markets([wti]), [])

    def test_new_markets_allow_future_tournament_and_award_events(self):
        award = _item(
            marketId="ballon-dor",
            eventSlug="2026-ballon-dor-winner",
            category="SPORTS",
            question="Will Harry Kane win the 2026 Ballon d'Or?",
            headline="Harry Kane winning the 2026 Ballon d'Or",
        )
        self.assertEqual(
            [row["marketId"] for row in _select_new_markets([award])],
            ["ballon-dor"],
        )

    def test_certain_news_prefers_a_near_term_deadline_over_a_long_term_peer(self):
        near = _item(
            marketId="near", eventSlug="near", probability=92,
            endDate=(datetime.now(timezone.utc) + timedelta(days=20)).isoformat(),
        )
        long = _item(
            marketId="long", eventSlug="long", probability=92,
            endDate=(datetime.now(timezone.utc) + timedelta(days=400)).isoformat(),
        )
        self.assertEqual(_select_certain_news([long, near])[0]["marketId"], "near")

    def test_certain_news_uses_sixty_to_ninety_day_fallback_only_when_needed(self):
        near = _item(
            marketId="near", eventSlug="near", probability=92,
            endDate=(datetime.now(timezone.utc) + timedelta(days=20)).isoformat(),
        )
        fallback = _item(
            marketId="fallback", eventSlug="fallback", probability=92,
            endDate=(datetime.now(timezone.utc) + timedelta(days=75)).isoformat(),
        )
        distant = _item(
            marketId="distant", eventSlug="distant", probability=92,
            endDate=(datetime.now(timezone.utc) + timedelta(days=91)).isoformat(),
        )
        selected = _select_certain_news([distant, fallback, near])
        self.assertEqual({row["marketId"] for row in selected}, {"near", "fallback"})
        self.assertEqual(_select_certain_ticker([distant]), [])

    def test_top_story_requires_substantial_move_and_market_activity(self):
        weak_move = _item(marketId="weak-move", eventSlug="weak-move", deltaPoints=19.9)
        weak_volume = _item(marketId="weak-volume", eventSlug="weak-volume", deltaPoints=20, volumeRaw=99_999)
        eligible = _item(marketId="eligible", eventSlug="eligible", deltaPoints=20, volumeRaw=100_000)
        self.assertEqual([row["marketId"] for row in _top_story_candidates([weak_move, weak_volume, eligible])], ["eligible"])

    def test_special_sections_have_hard_caps(self):
        certain = [_item(marketId=f"certain-{n}", eventSlug=f"certain-{n}", probability=96) for n in range(3)]
        recent = [_item(marketId=f"new-{n}", eventSlug=f"new-{n}") for n in range(4)]
        self.assertEqual(len(_select_certain_news(certain)), 3)
        self.assertEqual(len(_select_new_markets(recent)), 3)

    def test_certain_news_excludes_values_that_render_as_one_hundred(self):
        rows = [
            _item(marketId="valid", eventSlug="valid", probability=98.99),
            _item(marketId="rounded", eventSlug="rounded", probability=99.5),
        ]
        self.assertEqual([row["marketId"] for row in _select_certain_news(rows)], ["valid"])

    def test_certain_ticker_includes_only_high_consensus_live_extremes(self):
        rows = [
            _item(marketId="high", eventSlug="high", probability=92),
            _item(marketId="low", eventSlug="low", probability=7),
            _item(marketId="middle", eventSlug="middle", probability=55),
            _item(marketId="settled", eventSlug="settled", probability=99.95),
        ]
        self.assertEqual(
            {row["marketId"] for row in _select_certain_ticker(rows)},
            {"high"},
        )

    def test_window_sections_keep_one_representative_per_event_and_display_rank_order(self):
        rows = [
            _item(
                marketId="mbappe",
                eventSlug="golden-ball",
                eventId="event-golden",
                category="SPORTS",
                question="Will Kylian Mbappe win the 2026 Ballon d'Or?",
                headline="Kylian Mbappe leads the 2026 Ballon d'Or market",
                liquidityRaw=900_000,
            ),
            _item(
                marketId="messi",
                eventSlug="golden-ball",
                eventId="event-golden",
                category="SPORTS",
                question="Will Lionel Messi win the 2026 Ballon d'Or?",
                headline="Lionel Messi follows in the 2026 Ballon d'Or market",
                liquidityRaw=800_000,
            ),
            _item(marketId="tennis-a", eventSlug="tennis-a", eventId="tennis-a", category="SPORTS", liquidityRaw=700_000),
            _item(marketId="tennis-b", eventSlug="tennis-b", eventId="tennis-b", category="SPORTS", liquidityRaw=600_000),
            _item(marketId="politics", eventSlug="politics", eventId="politics", category="POLITICS", liquidityRaw=500_000),
            _item(marketId="macro", eventSlug="macro", eventId="macro", category="MACRO", liquidityRaw=400_000),
            _item(marketId="world", eventSlug="world", eventId="world", category="WORLD", liquidityRaw=300_000),
            _item(marketId="tech", eventSlug="tech", eventId="tech", category="TECH", liquidityRaw=250_000),
        ]
        selected = _section_top_items(rows, "24h")
        self.assertEqual(sum(row.get("eventId") == "event-golden" for row in selected), 1)
        # Live/head-to-head sports rows are intentionally excluded from the
        # editorial product; the future Ballon d'Or market remains eligible.
        expected = _freshness_volume_rank([
            row for row in rows if row["marketId"] not in {"tennis-a", "tennis-b"}
        ])
        expected_event_ids: set[str] = set()
        expected_ids: list[str] = []
        for row in expected:
            if row["eventId"] in expected_event_ids:
                continue
            expected_event_ids.add(row["eventId"])
            expected_ids.append(row["marketId"])
        self.assertEqual([row["marketId"] for row in selected], expected_ids)

    def test_special_sections_exclude_reserved_primary_market(self):
        lead_market = _item(marketId="lead-market", eventSlug="lead-event", probability=96)
        alternative = _item(marketId="alternative", eventSlug="alternative-event", probability=96)

        selected = _select_certain_news(
            [lead_market, alternative],
            excluded={"lead-market"},
        )

        self.assertEqual([row["marketId"] for row in selected], ["alternative"])

    def test_new_markets_prefer_politics_and_tech_over_more_liquid_crypto(self):
        crypto = _item(marketId="crypto", eventSlug="crypto", category="CRYPTO", headline="New token FDV market", volumeRaw=9_000_000)
        politics = _item(marketId="politics", eventSlug="politics", category="POLITICS", headline="New Senate primary market", volumeRaw=100_000)
        tech = _item(marketId="tech", eventSlug="tech", category="TECH", headline="New OpenAI launch market", volumeRaw=90_000)
        world = _item(marketId="world", eventSlug="world", category="WORLD", headline="New ceasefire market", volumeRaw=80_000)

        selected = _select_new_markets([crypto, politics, tech, world])

        self.assertEqual({row["marketId"] for row in selected}, {"politics", "tech", "world"})

    def test_certain_news_copy_is_declarative(self):
        headline = _certain_news_headline("Will Alexander Vindman be the Democratic nominee for Senate in Florida?")
        self.assertEqual(headline, "Alexander Vindman to be the Democratic nominee for Senate in Florida")
        self.assertNotIn("?", headline)

    def test_certain_news_copy_handles_asset_price_without_double_priced_grammar(self):
        headline = _certain_news_headline("Will the price of Bitcoin be above $62,000 on July 13?")
        self.assertTrue(headline.endswith("Bitcoin to finish above $62,000 on July 13"), headline)
        self.assertNotIn("price of Bitcoin is priced", headline)

    def test_certain_news_copy_handles_qualifying_outcomes(self):
        headline = _certain_news_headline(
            "Will Luiz Inácio Lula da Silva qualify for Brazil's presidential runoff?"
        )
        self.assertTrue(headline.endswith("Luiz Inácio Lula da Silva to qualify for Brazil's presidential runoff"), headline)

    def test_certain_news_copy_handles_transitive_action_without_broken_grammar(self):
        headline = _certain_news_headline("Will the US announce a blockade on Iran by July 31?")
        self.assertTrue(headline.endswith("The US to announce a blockade on Iran by July 31"), headline)

    def test_certain_news_copy_handles_there_be_questions(self):
        high = _certain_news_headline("Will there be 10 missed penalties during the World Cup?")
        low = _unlikely_news_headline("Will there be 10 missed penalties during the World Cup?")
        self.assertTrue(high.endswith("10 missed penalties during the World Cup"), high)
        self.assertTrue(low.endswith("10 missed penalties during the World Cup"), low)

    def test_surface_labels_always_start_uppercase(self):
        # V21 regression: the fed-funds certainty card rendered with a lowercase
        # leading "the upper bound..." because generic subject extraction kept
        # the source question's casing.
        low = _unlikely_news_headline(
            "Will the upper bound of the target federal funds rate be ≥ 4.5% at the end of 2026?"
        )
        self.assertTrue(low[:1].isupper(), low)
        self.assertNotRegex(low.lower(), r"likely|long shot|strongly favored")
        high = _certain_news_headline("will the Fed cut rates in July 2026?")
        self.assertTrue(high[:1].isupper(), high)
        ticker = _certainty_ticker_label("Will the upper bound of the target federal funds rate be ≥ 4.5% at the end of 2026?", 4)
        self.assertTrue(ticker[:1].isupper(), ticker)
        new_market = _new_market_headline("will the US announce withdrawal from MOU negotiations by July 17?")
        self.assertTrue(new_market[:1].isupper(), new_market)

    def test_special_sections_reject_sports_props_and_betting_shorthand(self):
        sports = _item(
            marketId="sports",
            eventSlug="sports",
            probability=96,
            question="Dota 2: PARIVISION vs Rune Eaters (BO3)",
            category="WORLD",
        )
        exact_score = _item(
            marketId="score",
            eventSlug="score",
            probability=6,
            question="Exact Score: Spain 2 - 3 Argentina?",
            category="WORLD",
        )
        self.assertEqual(_select_certain_news([sports, exact_score]), [])
        self.assertEqual(_select_certain_ticker([sports, exact_score]), [])
        self.assertEqual(_select_new_markets([sports, exact_score]), [])

    def test_new_markets_reject_tour_de_france_even_when_upstream_calls_it_world(self):
        cycling = _item(
            marketId="cycling",
            eventSlug="tour-de-france-winner",
            question="Will Isaac del Toro win the 2026 Tour De France?",
            category="WORLD",
        )

        self.assertEqual(_select_new_markets([cycling]), [])

    def test_special_sections_require_more_than_one_day_of_remaining_life(self):
        expiring = _item(endDate=(datetime.now(timezone.utc) + timedelta(hours=8)).isoformat())
        self.assertEqual(_select_certain_news([{**expiring, "probability": 96}]), [])
        self.assertEqual(_select_new_markets([expiring]), [])

    def test_certain_news_rejects_low_probability_tail(self):
        row = _item(
            probability=6,
            question="Will OpenAI be acquired before 2027?",
            marketId="openai",
            eventSlug="openai-acquisition",
            category="TECH",
        )
        self.assertEqual(_select_certain_news([row]), [])

    def test_ticker_copy_is_complete_and_not_mechanical(self):
        fed = _certainty_ticker_label("Will there be no change in Fed interest rates after the July 2026 meeting?", 96)
        self.assertIn("Fed", fed)
        self.assertIn("July", fed)
        label = _certainty_ticker_label("Will OpenAI be acquired before 2027?", 6)
        self.assertIn("OpenAI", label)
        self.assertIn("acquired", label)
        self.assertNotIn("remains unlikely", label.lower())
        self.assertNotIn("low odds", label.lower())
        self.assertNotIn("long shot", label.lower())

    def test_low_probability_special_copy_preserves_ipo_range_and_fed_bound(self):
        openai_question = "Will OpenAI's market cap be between $750B and $1T at market close on IPO day?"
        self.assertEqual(
            _unlikely_news_headline(openai_question),
            "OpenAI $750B-$1T IPO valuation",
        )
        self.assertEqual(_certainty_ticker_label(openai_question, 4), "OpenAI $750B-$1T IPO valuation")
        fed_question = "Will the upper bound of the target federal funds rate be >= 4.5% at the end of 2026?"
        self.assertTrue(_unlikely_news_headline(fed_question).endswith("Fed upper bound ≥ 4.5% at year-end 2026"))
        self.assertIn("Fed upper bound", _certainty_ticker_label(fed_question, 4))

    def test_special_copy_handles_office_exit_and_declarative_new_markets(self):
        office_question = "Lai Ching-te out as President of Taiwan by December 31, 2026?"
        self.assertEqual(
            _unlikely_news_headline(office_question),
            "Lai Ching-te leaving Taiwan's presidency by year-end",
        )
        self.assertIn("Lai Ching-te", _certainty_ticker_label(office_question, 4))
        self.assertEqual(
            _new_market_headline("Will there be two UK Prime Ministers by end of 2027?"),
            "Two UK Prime Ministers by end of 2027",
        )
        self.assertEqual(
            _new_market_headline("Will Bitcoin reach $66,000 July 13-19?"),
            "Bitcoin $66,000 target for July 13-19",
        )

    def test_prime_minister_special_copy_is_contextual_and_ticker_safe(self):
        question = "Will Avigdor Lieberman be the next Prime Minister of Israel?"
        self.assertEqual(
            _unlikely_news_headline(question),
            "Avigdor Lieberman as Israel's next prime minister",
        )
        ticker = _certainty_ticker_label(question, 4)
        self.assertEqual(ticker, "Avigdor Lieberman as Israel's next prime minister")
        self.assertLessEqual(len(ticker.split()), 15)

    def test_special_surfaces_reject_truncated_market_deadline(self):
        malformed = _item(
            probability=92,
            marketId="malformed-deadline",
            eventSlug="malformed-deadline",
            question="Will Anthropic be valued above $600B by December 31, 2?",
        )
        self.assertEqual(_select_certain_news([malformed]), [])
        self.assertEqual(_select_certain_ticker([malformed]), [])

    def test_certain_ticker_can_exclude_three_displayed_cards(self):
        rows = [
            _item(
                marketId=f"certain-{index}",
                eventSlug=f"certain-{index}",
                probability=90 + index,
            )
            for index in range(5)
        ]
        excluded = {"certain-0", "certain-1", "certain-2"}
        selected = _select_certain_ticker(rows, excluded=excluded)
        self.assertEqual(
            {row["marketId"] for row in selected},
            {"certain-3", "certain-4"},
        )

    def test_special_surface_card_uses_complete_consensus_phrase(self):
        item = _special_surface_item({
            "market_id": "polymarket:lai-office-exit",
            "question": "Lai Ching-te out as President of Taiwan by December 31, 2026?",
            "probability": 4,
            "volume_24h": 100_000,
            "liquidity": 10_000,
            "source": "polymarket",
            "source_url": "https://polymarket.com/event/lai-office-exit",
            "market_end_date": "2026-12-31T00:00:00Z",
            "active": 1,
            "closed": 0,
            "archived": 0,
            "accepting_orders": 1,
        }, None, "certain_news")

        self.assertIn("Lai Ching-te", item["cardHeadline"])
        self.assertNotRegex(item["cardHeadline"].lower(), r"likely|long shot|strongly favored")

    def test_new_market_copy_normalizes_geopolitical_questions(self):
        self.assertEqual(
            _new_market_headline("Will Iran announce withdrawal from MOU negotiations by July 17?"),
            "Iran withdrawal from MOU negotiations by July 17",
        )
        self.assertEqual(
            _new_market_headline("Will Russia capture Oleksiievo-Druzhkivka by September 30, 2026?"),
            "Russia capture of Oleksiievo-Druzhkivka by September 30, 2026",
        )
        self.assertEqual(
            _new_market_headline("Will Iran target Ukraine by August 31, 2026?"),
            "Iran to target Ukraine by August 31, 2026",
        )

    def test_new_market_copy_uses_event_level_asset_context(self):
        self.assertEqual(
            _new_market_headline(
                "Will WTI Crude Oil (WTI) hit (HIGH) $90 in July?",
                event_title="What will WTI Crude Oil (WTI) hit in July 2026?",
            ),
            "WTI Crude Oil price levels in July 2026",
        )

    def test_special_copy_keeps_generic_events_grammatical(self):
        self.assertEqual(
            _new_market_headline("Will The Odyssey be the #1 searched movie on Google this year?"),
            "The Odyssey to be the #1 searched movie on Google this year",
        )
        self.assertEqual(
            _new_market_headline("Will Super Typhoon Dolphin hit Japan?"),
            "Super Typhoon Dolphin to hit Japan",
        )
        self.assertEqual(
            _certain_news_headline("Will WTI Crude Oil (WTI) hit (LOW) $85 in August?"),
            "WTI Crude Oil to fall to $85 in August",
        )

    def test_special_market_probability_label_does_not_leak_float_precision(self):
        from pmn.publish.frontend import _market_to_frontend_item

        item = _market_to_frontend_item(
            {"market_id": "polymarket:test", "question": "Test market", "probability": 59.62499999999999},
        )
        self.assertEqual(item["signalLine"], "59.6% implied probability")

    def test_new_markets_reject_league_slug_games(self):
        # V19 evidence: "New York Mets vs. Philadelphia Phillies" reached NEW /
        # UNPRICED MARKETS because word-keyword sports lists never match the
        # hyphenated league slug and "vs." defeats the plain " vs " keyword.
        game = _item(
            marketId="mlb-game",
            eventSlug="mlb-nym-phi-2026-07-16",
            slug="mlb-nym-phi-2026-07-16",
            marketSlug="mlb-nym-phi-2026-07-16",
            question="New York Mets vs. Philadelphia Phillies",
            headline="New York Mets vs. Philadelphia Phillies",
            probability=89,
            category="WORLD",
        )
        self.assertEqual(_select_new_markets([game]), [])
        self.assertEqual(_select_certain_news([game]), [])
        self.assertEqual(_select_certain_ticker([game]), [])

    def test_window_sections_exclude_lead_identity(self):
        from pmn.publish.frontend import _public_market_identity

        lead = _item(marketId="lead", eventSlug="lead-event", slug="lead", liquidityRaw=900_000)
        other = _item(marketId="other", eventSlug="other-event", slug="other", liquidityRaw=500_000)
        selected = _section_top_items(
            [lead, other],
            "24h",
            None,
            exclude_identities={_public_market_identity(lead)},
        )
        self.assertEqual([row["marketId"] for row in selected], ["other"])

    def test_bounded_label_never_ends_on_dangling_connective(self):
        from pmn.publish.frontend import _bounded_surface_label

        label = _bounded_surface_label(
            "Naftali Bennett remains a long shot to win the election",
            max_words=7,
            max_chars=52,
        )
        self.assertEqual(label, "Naftali Bennett remains a long shot")

    def test_crypto_questions_infer_crypto_category(self):
        self.assertEqual(
            _infer_category("Will the price of Ethereum be above $1,900 on July 17?", "WORLD"),
            "CRYPTO",
        )
        self.assertEqual(_infer_category("Bitcoin above $66,000 this week?", ""), "CRYPTO")
