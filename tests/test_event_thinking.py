"""Tests for PMN's event-first thinking layer."""

from __future__ import annotations

import json
import sqlite3
import unittest
from unittest.mock import patch

from pmn.engine.event_thinking import (
    apply_event_decisions_to_signals,
    build_event_packets,
    heisenberg_market_shortlist,
    persist_event_cache,
    recently_checked_markets,
)
from pmn.orchestrator.jobs_gen2 import (
    _attach_event_thinking_context,
    _compact_event_working_payload,
    _load_persisted_event_rows,
    job_event_thinking_layer,
)
from pmn.publish.frontend import _frontend_item, _asset_predictions
from pmn.storage.db import execute_schema, connect


def _market(
    slug: str | None,
    question: str,
    *,
    branch: str = "",
    volume: float = 100_000,
    liquidity: float = 80_000,
    event_slug: str = "asset-event",
    event_title: str = "Asset event",
    price: float = 0.42,
) -> dict:
    return {
        "id": slug,
        "slug": slug,
        "question": question,
        "groupItemTitle": branch,
        "volume24hr": volume,
        "liquidity": liquidity,
        "lastTradePrice": price,
        "active": True,
        "closed": False,
        "archived": False,
        "oneWeekPriceChange": 0.12,
        "clobTokenIds": '["yes-token", "no-token"]',
        "events": [{
            "id": event_slug,
            "slug": event_slug,
            "title": event_title,
            "volume24hr": volume,
            "liquidity": liquidity,
        }],
    }


class EventThinkingTests(unittest.TestCase):
    def test_event_packets_attach_to_canonical_publisher_candidates(self):
        packets = build_event_packets({
            "events": [],
            "markets": [_market(
                "policy-pass",
                "Will the policy pass?",
                event_slug="policy-vote",
                event_title="Policy vote",
            )],
        }, min_activity=10_000)
        candidates = [{"market_id": packets[0].branches[0].market_id}]

        matched = _attach_event_thinking_context(candidates, packets)

        self.assertEqual(matched, 1)
        self.assertEqual(candidates[0]["event_thinking"]["event_slug"], "policy-vote")
        self.assertEqual(
            candidates[0]["event_thinking"]["branch_market_id"],
            packets[0].branches[0].market_id,
        )

    def test_job_reads_bounded_persisted_rows_from_both_venues(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        rows = [
            ("polymarket:pm-1", "Polymarket", "pm-1", "pm-1", "Will the policy pass?", "policy", "policy-vote", "Policy vote", 65.0, 150_000.0, 40_000.0, 150_000.0, 40_000.0),
            ("polymarket:pm-2", "Polymarket", "pm-2", "pm-2", "Will the policy fail?", "policy", "policy-vote", "Policy vote", 35.0, 100.0, 50.0, 100.0, 50.0),
            ("kalshi:kx-1", "Kalshi", "KX-1", "kx-1", "Will candidate A win?", "politics", "kalshi-election", "Kalshi election", 58.0, 900.0, 1_500.0, 900.0, 1_500.0),
        ]
        for market_id, source, source_id, slug, question, category, event_id, event_title, probability, volume, liquidity, activity, depth in rows:
            conn.execute(
                "INSERT INTO markets (market_id, source, source_market_id, slug, question, category, event_id, event_slug, event_title, first_seen_at, last_seen_at, status, active, closed, archived) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '2026-08-08T00:00:00Z', '2026-08-08T00:00:00Z', 'active', 1, 0, 0)",
                (market_id, source, source_id, slug, question, category, event_id, event_id, event_title),
            )
            conn.execute(
                "INSERT INTO market_current_state (market_id, source, probability, volume_24h, liquidity, activity_value, top_of_book_depth_dollars, observed_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, '2026-08-08T00:00:00Z')",
                (market_id, source, probability, volume, liquidity, activity, depth),
            )
        config = {
            "sources": ["polymarket", "kalshi"],
            "event_thinking_min_activity": 10_000,
            "event_thinking_kalshi_min_activity": 500,
            "event_thinking_row_limit": 20,
            "event_thinking_event_limit": 10,
            "event_thinking_time_budget_seconds": 2,
        }
        result = job_event_thinking_layer(config, conn=conn)
        branch_ids = {
            branch.market_id
            for packet in config["_event_thinking_runtime_packets"]
            for branch in packet.branches
        }

        self.assertEqual(result["data_source"], "persisted_current_market_state")
        self.assertEqual(result["sources"], {"polymarket": 2, "kalshi": 1})
        self.assertIn("polymarket:pm-2", branch_ids)
        self.assertIn("kalshi:kx-1", branch_ids)
        self.assertNotIn("polymarket:kx-1", branch_ids)
        self.assertLessEqual(result["event_working_markets"], 20)
        self.assertEqual(
            result["load"]["sources"]["polymarket"]["selection_mode"],
            "direct_volume_index",
        )
        self.assertEqual(
            result["load"]["sources"]["kalshi"]["selection_mode"],
            "direct_kalshi_activity_index",
        )

    def test_event_load_telemetry_distinguishes_empty_from_interrupted_source(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        kwargs = {
            "sources": ["polymarket"],
            "row_limit": 20,
            "event_limit": 10,
            "branch_limit": 4,
            "seed_scan_limit": 100,
            "time_budget_seconds": 2.0,
            "polymarket_min_activity": 10_000.0,
            "kalshi_min_activity": 500.0,
        }

        rows, telemetry = _load_persisted_event_rows(conn, **kwargs)
        self.assertEqual(rows["polymarket"], [])
        self.assertEqual(telemetry["sources"]["polymarket"]["status"], "complete_empty")
        self.assertTrue(telemetry["sources"]["polymarket"]["legitimate_zero"])
        self.assertFalse(telemetry["timed_out"])

        with patch(
            "pmn.orchestrator.jobs_gen2._event_seed_rows",
            side_effect=sqlite3.OperationalError("interrupted"),
        ):
            rows, telemetry = _load_persisted_event_rows(conn, **kwargs)
        self.assertEqual(rows["polymarket"], [])
        self.assertEqual(telemetry["sources"]["polymarket"]["status"], "timed_out_partial")
        self.assertFalse(telemetry["sources"]["polymarket"]["legitimate_zero"])
        self.assertEqual(telemetry["timed_out_sources"], ["polymarket"])

    def test_event_working_set_keeps_low_activity_sibling_of_eligible_market(self):
        high = _market(
            "toy-story-5",
            "Will Toy Story 5 be the top grossing film?",
            volume=100_000,
            liquidity=20_000,
            event_slug="top-grossing-film",
        )
        sibling = _market(
            "spider-man-brand-new-day",
            "Will Spider-Man Brand New Day be the top grossing film?",
            volume=100,
            liquidity=20,
            event_slug="top-grossing-film",
        )
        unrelated = _market(
            "thin-unrelated",
            "Will an unrelated thin market resolve yes?",
            volume=100,
            liquidity=20,
            event_slug="thin-unrelated-event",
        )
        compact, raw_count = _compact_event_working_payload(
            {"markets": [high, sibling, unrelated]},
            min_activity=10_000,
        )
        self.assertEqual(raw_count, 3)
        self.assertEqual(
            {row["slug"] for row in compact["markets"]},
            {"toy-story-5", "spider-man-brand-new-day"},
        )

    def test_raw_event_with_nested_markets_creates_packet_and_branch_label(self):
        payload = {
            "events": [{
                "id": "eth-outlook",
                "slug": "eth-outlook",
                "title": "Ethereum price outlook",
                "volume24hr": 250_000,
                "liquidity": 120_000,
                "markets": [
                    _market(
                        "eth-below-1500",
                        "Will Ethereum dip below $1,500 by December 31?",
                        branch="ETH below $1,500",
                        event_slug="eth-outlook",
                        event_title="Ethereum price outlook",
                    )
                ],
            }],
            "markets": [],
        }
        packets = build_event_packets(payload)
        self.assertEqual(len(packets), 1)
        self.assertEqual(packets[0].family, "asset_pricing")
        self.assertEqual(packets[0].route, "asset_rail")
        self.assertEqual(packets[0].branches[0].branch_label, "ETH below $1,500")

    def test_market_events_array_links_market_to_event(self):
        payload = {
            "events": [],
            "markets": [
                _market(
                    "btc-below-55000",
                    "Will Bitcoin dip below $55,000 by December 31?",
                    branch="BTC below $55K",
                    event_slug="bitcoin-outlook",
                    event_title="Bitcoin price outlook",
                )
            ],
        }
        packets = build_event_packets(payload)
        self.assertEqual(packets[0].event_slug, "bitcoin-outlook")
        self.assertEqual(packets[0].short_label, "BTC below $55,000")

    def test_no_slug_market_uses_snapshot_normalizer_market_id(self):
        market = _market(
            None,
            "Will Bitcoin reach $100,000 by December 31?",
            branch="BTC to $100K",
            event_slug="bitcoin-outlook",
            event_title="Bitcoin price outlook",
        )
        market["id"] = "12345"
        payload = {"events": [], "markets": [market]}
        packet = build_event_packets(payload)[0]
        self.assertEqual(packet.best_branch.market_id, "polymarket:poly-12345")

    def test_event_thinking_never_builds_heisenberg_shortlist_in_production(self):
        payload = {
            "events": [],
            "markets": [
                _market("btc-present", "Will Bitcoin reach $100,000?", branch="BTC to $100K", event_slug="btc-present", event_title="Bitcoin price outlook"),
                _market("eth-missing", "Will Ethereum reach $3,500?", branch="ETH to $3.5K", event_slug="eth-missing", event_title="Ethereum price outlook"),
            ],
        }
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        conn.execute(
            "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("polymarket:btc-present", "Polymarket", "btc-present", "btc-present", "Will Bitcoin reach $100,000?", "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
        )
        config = {"_source_payloads": {"polymarket": payload}, "heisenberg_event_budget": 50}
        result = job_event_thinking_layer(config, conn=conn)
        self.assertEqual(result["heisenberg_candidates"], 0)
        self.assertEqual(config["_event_thinking_markets"], [])

    def test_asset_price_targets_route_to_asset_rail_and_market_cap_to_finance(self):
        payload = {
            "events": [],
            "markets": [
                _market("eth-target", "Will ETH reach $3,500 by December 31?", branch="ETH $3.5K"),
                _market(
                    "nvda-market-cap",
                    "Will Nvidia be the largest company by market cap?",
                    branch="Nvidia",
                    event_slug="mega-cap-race",
                    event_title="Mega-cap race",
                ),
            ],
        }
        packets = {p.event_slug: p for p in build_event_packets(payload)}
        self.assertEqual(packets["asset-event"].route, "asset_rail")
        self.assertEqual(packets["mega-cap-race"].route, "finance_section")

    def test_low_volume_normal_candidate_does_not_get_heisenberg_call(self):
        payload = {
            "events": [],
            "markets": [
                _market(
                    "random-low",
                    "Will a small local market happen?",
                    branch="Small branch",
                    volume=1_000,
                    liquidity=1_000,
                    event_slug="small-local",
                    event_title="Small local market",
                )
            ],
        }
        packets = build_event_packets(payload)
        self.assertEqual(packets[0].route, "reject")
        self.assertEqual(heisenberg_market_shortlist(packets, budget=50), [])

    def test_heisenberg_budget_and_recent_cache_are_respected(self):
        payload = {
            "events": [],
            "markets": [
                _market(f"btc-target-{i}", f"Will Bitcoin reach ${60+i}K?", branch=f"BTC ${60+i}K", event_slug=f"btc-{i}", event_title="Bitcoin price outlook")
                for i in range(5)
            ],
        }
        packets = build_event_packets(payload)
        first = heisenberg_market_shortlist(packets, budget=3)
        self.assertEqual(len(first), 3)

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        persist_event_cache(conn, packets, heisenberg_market_ids={first[0]["market_id"]})
        recent = recently_checked_markets(conn)
        second = heisenberg_market_shortlist(packets, budget=5, recent_market_ids=recent)
        self.assertNotIn(first[0]["market_id"], {row["market_id"] for row in second})

    def test_model_output_contract_and_signal_enrichment(self):
        payload = {
            "events": [],
            "markets": [_market("oil-140", "Will Crude Oil hit $140 by end of June?", branch="Crude oil $140", event_slug="oil-risk", event_title="Oil price targets")],
        }
        packet = build_event_packets(payload)[0]
        output = packet.model_output()
        for key in ["publish", "route", "event_label", "short_label", "headline", "summary", "dedupe_key"]:
            self.assertIn(key, output)

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        conn.execute(
            "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("polymarket:oil-140", "Polymarket", "oil-140", "oil-140", "Will Crude Oil hit $140 by end of June?", "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-oil", "polymarket:oil-140", "major_repricing", 5, 2, 3, "7d", "2026-06-05T00:00:00Z", "{}"),
        )
        self.assertEqual(apply_event_decisions_to_signals(conn, [packet]), 1)
        row = conn.execute("SELECT decision_json FROM signals WHERE signal_id = 'sig-oil'").fetchone()
        self.assertIn("event_label", row["decision_json"])

    def test_multi_branch_event_uses_correct_branch_labels(self):
        """Branch A is strongest (higher activity), but branch B is the one that moved."""
        payload = {
            "events": [],
            "markets": [
                _market(
                    "sol-to-400",
                    "Will Solana hit $400 by end of year?",
                    branch="SOL to $400",
                    volume=500_000,
                    liquidity=400_000,
                    price=0.35,
                    event_slug="solana-price",
                    event_title="Solana price targets",
                ),
                _market(
                    "sol-dip-60",
                    "Will Solana dip below $60?",
                    branch="SOL below $60",
                    volume=50_000,
                    liquidity=40_000,
                    price=0.15,
                    event_slug="solana-price",
                    event_title="Solana price targets",
                ),
            ],
        }
        packets = build_event_packets(payload)
        self.assertEqual(len(packets), 1)
        packet = packets[0]
        # best_branch is SOL to $400 because of higher activity
        self.assertEqual(packet.best_branch.branch_label, "SOL to $400")

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        # Insert both markets and signals
        conn.execute(
            "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("polymarket:sol-to-400", "Polymarket", "sol-to-400", "sol-to-400", "Will Solana hit $400 by end of year?", "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
        )
        conn.execute(
            "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("polymarket:sol-dip-60", "Polymarket", "sol-dip-60", "sol-dip-60", "Will Solana dip below $60?", "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-sol-400", "polymarket:sol-to-400", "major_repricing", 35, 30, 5, "24h", "2026-06-05T00:00:00Z", "{}"),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-sol-60", "polymarket:sol-dip-60", "major_repricing", 15, 5, 10, "24h", "2026-06-05T00:00:00Z", "{}"),
        )
        apply_event_decisions_to_signals(conn, [packet])

        # Fetch decisions
        row_400 = conn.execute("SELECT decision_json FROM signals WHERE signal_id = 'sig-sol-400'").fetchone()
        row_60 = conn.execute("SELECT decision_json FROM signals WHERE signal_id = 'sig-sol-60'").fetchone()
        dec_400 = json.loads(row_400["decision_json"])
        dec_60 = json.loads(row_60["decision_json"])

        # Branch A signal should use branch A labels
        self.assertEqual(dec_400["branch_label"], "SOL to $400")
        self.assertEqual(dec_400["short_label"], "SOL to $400")
        self.assertIn("SOL to $400", dec_400["headline"])

        # Branch B signal must use branch B labels, not the strongest branch
        self.assertEqual(dec_60["branch_label"], "SOL below $60")
        self.assertEqual(dec_60["short_label"], "SOL below $60")
        self.assertIn("SOL below $60", dec_60["headline"])
        # It must NOT inherit the strongest branch's label
        self.assertNotEqual(dec_60["short_label"], "SOL to $400")
        self.assertNotIn("SOL to $400", dec_60["headline"])

    def test_signal_line_never_uses_strongest_branch_for_different_branch(self):
        """The frontend item for a non-strongest branch must not claim it is the strongest."""
        payload = {
            "events": [],
            "markets": [
                _market(
                    "sol-to-400",
                    "Will Solana hit $400 by end of year?",
                    branch="SOL to $400",
                    volume=500_000,
                    liquidity=400_000,
                    price=0.35,
                    event_slug="solana-price",
                    event_title="Solana price targets",
                ),
                _market(
                    "sol-dip-60",
                    "Will Solana dip below $60?",
                    branch="SOL below $60",
                    volume=50_000,
                    liquidity=40_000,
                    price=0.15,
                    event_slug="solana-price",
                    event_title="Solana price targets",
                ),
            ],
        }
        packet = build_event_packets(payload)[0]
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        conn.execute(
            "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("polymarket:sol-dip-60", "Polymarket", "sol-dip-60", "sol-dip-60", "Will Solana dip below $60?", "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json, volume_24h, liquidity) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-sol-60", "polymarket:sol-dip-60", "major_repricing", 15, 5, 10, "24h", "2026-06-05T00:00:00Z", "{}", 50_000, 40_000),
        )
        apply_event_decisions_to_signals(conn, [packet])
        row = conn.execute(
            "SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug "
            "FROM signals s LEFT JOIN markets m ON m.market_id = s.market_id "
            "WHERE s.signal_id = 'sig-sol-60'"
        ).fetchone()
        item = _frontend_item(dict(row))
        signal_line = item["signalLine"]
        self.assertNotIn("strongest", signal_line.lower())
        self.assertNotIn("SOL to $400", signal_line)
        # Should use the branch-specific signal line
        self.assertIn("15%", signal_line)
        self.assertIn("5%", signal_line)

    def test_asset_taxonomy_includes_doge_metals_and_energy(self):
        payload = {
            "events": [],
            "markets": [
                _market("doge-1", "Will Dogecoin hit $1 by December 31?", branch="DOGE to $1", event_slug="doge-targets", event_title="Dogecoin price targets"),
                _market("gold-3000", "Will Gold hit $3,000 by December 31?", branch="Gold $3,000", event_slug="gold-targets", event_title="Gold price targets"),
                _market("silver-50", "Will Silver hit $50 by December 31?", branch="Silver $50", event_slug="silver-targets", event_title="Silver price targets"),
                _market("natgas-5", "Will Natural Gas hit $5 by December 31?", branch="Natural gas $5", event_slug="natural-gas-targets", event_title="Natural gas price targets"),
            ],
        }
        packets = {p.event_slug: p for p in build_event_packets(payload)}
        for slug in ["doge-targets", "gold-targets", "silver-targets", "natural-gas-targets"]:
            with self.subTest(slug=slug):
                self.assertEqual(packets[slug].family, "asset_pricing")
                self.assertEqual(packets[slug].route, "asset_rail")

    def test_fed_and_ai_valuation_events_route_to_finance_section(self):
        payload = {
            "events": [],
            "markets": [
                _market("fed-no-cuts", "Will there be no Fed rate cuts in 2026?", branch="No cuts", event_slug="fed-path", event_title="Fed rate path 2026"),
                _market("openai-valuation", "Will OpenAI reach a $1T valuation before 2027?", branch="OpenAI $1T", event_slug="openai-valuation", event_title="OpenAI valuation targets"),
            ],
        }
        packets = {p.event_slug: p for p in build_event_packets(payload)}
        self.assertEqual(packets["fed-path"].family, "finance")
        self.assertEqual(packets["fed-path"].route, "finance_section")
        self.assertEqual(packets["openai-valuation"].family, "finance")
        self.assertEqual(packets["openai-valuation"].route, "finance_section")

    def test_asset_rail_rows_never_use_mismatched_target(self):
        """An asset-rail item for a dip branch must not show the upside target."""
        payload = {
            "events": [],
            "markets": [
                _market(
                    "sol-to-400",
                    "Will Solana hit $400 by end of year?",
                    branch="SOL to $400",
                    volume=500_000,
                    liquidity=400_000,
                    price=0.35,
                    event_slug="solana-price",
                    event_title="Solana price targets",
                ),
                _market(
                    "sol-dip-60",
                    "Will Solana dip below $60?",
                    branch="SOL below $60",
                    volume=50_000,
                    liquidity=40_000,
                    price=0.15,
                    event_slug="solana-price",
                    event_title="Solana price targets",
                ),
            ],
        }
        packet = build_event_packets(payload)[0]
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        for mid, q, slug in [
            ("polymarket:sol-to-400", "Will Solana hit $400 by end of year?", "sol-to-400"),
            ("polymarket:sol-dip-60", "Will Solana dip below $60?", "sol-dip-60"),
        ]:
            conn.execute(
                "INSERT INTO markets (market_id, source, source_market_id, slug, question, first_seen_at, last_seen_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (mid, "Polymarket", slug, slug, q, "2026-06-05T00:00:00Z", "2026-06-05T00:00:00Z", "active"),
            )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json, volume_24h, liquidity) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-sol-400", "polymarket:sol-to-400", "major_repricing", 35, 30, 5, "24h", "2026-06-05T00:00:00Z", "{}", 500_000, 400_000),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, previous_probability, delta_points, window, detected_at, decision_json, volume_24h, liquidity) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig-sol-60", "polymarket:sol-dip-60", "major_repricing", 15, 5, 10, "24h", "2026-06-05T00:00:00Z", "{}", 50_000, 40_000),
        )
        apply_event_decisions_to_signals(conn, [packet])

        rows = conn.execute(
            "SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug "
            "FROM signals s LEFT JOIN markets m ON m.market_id = s.market_id"
        ).fetchall()
        items = [_frontend_item(dict(r)) for r in rows]
        asset_rows = _asset_predictions(items)
        for row in asset_rows:
            label = row.get("shortLabel") or row.get("assetLabel") or ""
            # If the item references Solana, the target must match the signal
            if "SOL" in label:
                # The dip-to-$60 signal should never be labeled as $400
                if "below" in label.lower() or "dip" in label.lower():
                    self.assertNotIn("400", label)
                # The to-$400 signal should never be labeled as $60
                if "to" in label.lower() and "400" in label:
                    self.assertNotIn("60", label)

    def test_summary_never_contains_strongest_branch_language(self):
        """After the fix, summaries must not claim a branch is the 'strongest'."""
        from pmn.engine.event_thinking import _summary, EventBranch
        branch = EventBranch(
            market_id="polymarket:test",
            slug="test",
            question="Will X happen?",
            branch_label="Test branch",
            probability=42.0,
            volume=100_000,
            liquidity=80_000,
            current_price=0.42,
        )
        summary = _summary("asset_pricing", branch)
        self.assertNotIn("strongest", summary.lower())
        self.assertIn("Test branch", summary)

        summary2 = _summary("politics", branch)
        self.assertNotIn("strongest", summary2.lower())

    def test_db_connect_enables_wal_and_busy_timeout(self):
        """SQLite connections must use WAL and a non-zero busy timeout."""
        import tempfile
        import os
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = connect(path)
            try:
                journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(journal.lower(), "wal")
                timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
                self.assertGreaterEqual(timeout, 5000)
            finally:
                conn.close()
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
