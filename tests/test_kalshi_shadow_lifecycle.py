from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pmn.market_intel.kalshi_lifecycle import run_kalshi_market_intel_lifecycle
from pmn.cross_venue.runtime_guard import refresh_kalshi_overlap_guard
from pmn.editorial.belief_shifts import select_belief_shift_candidates
from pmn.storage.db import execute_schema
from pmn.storage.snapshots import normalize_storage_record


def _conn_with_market(*, contracts: float = 800.0, snapshot_depth: float = 2_000.0) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    execute_schema(conn)
    opened = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat().replace("+00:00", "Z")
    raw = {
        "ticker": "KXTEST-YES",
        "volume_24h_fp": contracts,
        "_oddsq_kalshi": {"top_of_book_depth_dollars": snapshot_depth},
    }
    conn.execute(
        """
            INSERT INTO markets (
                market_id, source, source_market_id, question, status, raw_json,
                first_seen_at, last_seen_at, market_created_at, market_start_date,
                active, closed, archived
            ) VALUES (?, 'Kalshi', 'KXTEST-YES', 'Will test pass?', 'active', ?, ?, ?, ?, ?, 1, 0, 0)
            """,
        ("Kalshi:KXTEST-YES", json.dumps(raw), opened, opened, opened, opened),
    )
    conn.execute(
        """
        INSERT INTO market_current_state (
            market_id, source, probability, volume_24h, liquidity, observed_at
        ) VALUES (?, 'Kalshi', 55.0, 0, ?, ?)
        """,
        ("Kalshi:KXTEST-YES", snapshot_depth, opened),
    )
    closes = (datetime.now(timezone.utc) + timedelta(days=45)).isoformat().replace("+00:00", "Z")
    conn.execute(
        """
        UPDATE markets
        SET event_id='kalshi:KXTEST', event_slug='kxtest', event_title='Kalshi test event',
            url='https://kalshi.com/markets/KXTEST', canonical_market_url='https://kalshi.com/markets/KXTEST',
            market_end_date=?
        WHERE market_id='Kalshi:KXTEST-YES'
        """,
        (closes,),
    )
    conn.execute(
        """
        UPDATE market_current_state
        SET activity_value=?, activity_unit='contracts_24h',
            top_of_book_depth_dollars=?, liquidity_method='top_of_book_bid_notional'
        WHERE market_id='Kalshi:KXTEST-YES'
        """,
        (contracts, snapshot_depth),
    )
    return conn


def test_shadow_lifecycle_preserves_contract_and_book_depth_units_without_public_candidate():
    conn = _conn_with_market()

    def orderbooks(tickers: list[str]):
        assert tickers == ["KXTEST-YES"]
        return {"KXTEST-YES": {"orderbook_fp": {
            "yes_dollars": [[0.55, 2_000]],
            "no_dollars": [[0.45, 1_000]],
        }}}

    def evidence(probabilities, *, observation_ts, window):
        return {
            ticker: SimpleNamespace(
                current_probability=value,
                baseline_probability=value - 0.2,
                delta_points=20.0,
                actual_baseline_ts=observation_ts - 60,
            )
            for ticker, value in probabilities.items()
        }, {}

    report = run_kalshi_market_intel_lifecycle(
        conn,
        min_book_depth_dollars=1_000,
        min_contract_volume_24h=500,
        orderbook_fetcher=orderbooks,
        evidence_builder=evidence,
    )
    rows = conn.execute(
        """
        SELECT window, provider, evidence_provider, activity_value, activity_unit,
               liquidity, liquidity_unit, volume_source, is_public_candidate, public_reason
        FROM market_window_state WHERE market_id='Kalshi:KXTEST-YES' ORDER BY window
        """
    ).fetchall()
    assert len(rows) == 5
    assert report["full_depth_candidates"] == 1
    assert all(row["provider"] == "local_cache" for row in rows)
    assert all(row["evidence_provider"] == "kalshi_batch_candles" for row in rows)
    assert all(row["activity_value"] == 800.0 and row["activity_unit"] == "contracts_24h" for row in rows)
    assert all(row["liquidity"] == 1_550.0 and row["liquidity_unit"] == "resting_bid_dollars" for row in rows)
    assert all(row["volume_source"] == "kalshi_contracts" for row in rows)
    assert all(row["is_public_candidate"] == 0 and row["public_reason"] == "kalshi_shadow_only" for row in rows)


def test_legacy_or_missing_snapshot_depth_cannot_enter_kalshi_candidate_pool():
    conn = _conn_with_market(snapshot_depth=0.0)

    report = run_kalshi_market_intel_lifecycle(
        conn,
        orderbook_fetcher=lambda _: (_ for _ in ()).throw(AssertionError("must not fetch")),
    )
    assert report["prefilter_candidates"] == 0
    assert report["orderbook_requests"] == 0
    assert conn.execute("SELECT COUNT(*) FROM market_window_state").fetchone()[0] == 0


def test_missing_candle_reason_uses_compatible_skip_code_and_keeps_exact_audit_reason():
    conn = _conn_with_market()

    report = run_kalshi_market_intel_lifecycle(
        conn,
        orderbook_fetcher=lambda _: {"KXTEST-YES": {"orderbook_fp": {
            "yes_dollars": [[0.55, 2_000]], "no_dollars": [[0.45, 1_000]],
        }}},
        evidence_builder=lambda probabilities, **_: ({}, {ticker: "no valid candle baseline" for ticker in probabilities}),
    )
    row = conn.execute(
        "SELECT skip_reason, rejection_json FROM market_window_state WHERE market_id='Kalshi:KXTEST-YES' LIMIT 1"
    ).fetchone()
    assert report["windows"]["1h"]["rejected"] == 1
    assert row["skip_reason"] == "provider_error"
    assert "no valid candle baseline" in row["rejection_json"]


def test_kalshi_frontend_metrics_show_depth_only():
    root = Path(__file__).resolve().parents[1]
    app = (root / "assets" / "app.js").read_text(encoding="utf-8")
    window = (root / "assets" / "window.js").read_text(encoding="utf-8")
    assert "label: 'Depth'" in app
    assert "24H contracts" not in app
    assert "meta: `Depth ${depthLabel}`" in app
    assert "Depth ${money(depth)}" in window
    assert "24H ${contracts} contracts" not in window


def test_kalshi_article_badge_keeps_the_shared_square_dimensions():
    styles = (Path(__file__).resolve().parents[1] / "assets" / "styles.css").read_text(encoding="utf-8")
    assert ".poly-btn {\n  display: grid;\n  width: 35px;\n  height: 35px;" in styles
    kalshi_block = styles.split(".poly-btn.source-kalshi {", 1)[1].split("}", 1)[0]
    assert "width:" not in kalshi_block
    assert "height:" not in kalshi_block
    assert ".poly-btn.source-kalshi img {\n  width: 27px;\n  height: 27px;" in styles


def test_normalized_kalshi_lifecycle_dates_survive_compact_storage_mapping():
    record = normalize_storage_record({
        "source": "Kalshi",
        "source_market_id": "KXDATE",
        "slug": "kalshi-kxdate",
        "question": "Will the date survive?",
        "market_created_at": "2026-01-01T00:00:00Z",
        "market_start_date": "2026-01-02T00:00:00Z",
        "market_end_date": "2026-02-01T00:00:00Z",
    })
    assert record["market_created_at"] == "2026-01-01T00:00:00Z"
    assert record["market_start_date"] == "2026-01-02T00:00:00Z"
    assert record["market_end_date"] == "2026-02-01T00:00:00Z"


def _verified_evidence(probabilities, *, observation_ts, window):
    return {
        ticker: SimpleNamespace(
            current_probability=value,
            baseline_probability=value - 0.20,
            delta_points=20.0,
            actual_baseline_ts=observation_ts - 60,
        )
        for ticker, value in probabilities.items()
    }, {}


def _verified_orderbooks(tickers: list[str]):
    return {
        ticker: {
            "orderbook_fp": {
                "yes_dollars": [[0.55, 2_000]],
                "no_dollars": [[0.45, 1_000]],
            }
        }
        for ticker in tickers
    }


def test_public_kalshi_candidate_uses_percentage_points_and_source_bound_selector_contract():
    conn = _conn_with_market()
    report = run_kalshi_market_intel_lifecycle(
        conn,
        public_candidate_enabled=True,
        orderbook_fetcher=_verified_orderbooks,
        evidence_builder=_verified_evidence,
    )
    assert report["mode"] == "public_candidate"
    state = conn.execute(
        """
        SELECT current_probability, previous_probability, delta_points, is_public_candidate, public_reason
        FROM market_window_state WHERE market_id='Kalshi:KXTEST-YES' AND window='1h'
        """
    ).fetchone()
    assert tuple(state) == (55.0, 35.0, 20.0, 1, "passed")
    ledger = conn.execute(
        """
        SELECT run_type, current_probability, previous_probability, volume_24h, liquidity, raw_json
        FROM market_window_scan_ledger WHERE market_id='Kalshi:KXTEST-YES' AND window='1h'
        """
    ).fetchone()
    assert tuple(ledger[:5]) == ("kalshi_public", 55.0, 35.0, 0.0, 1550.0)
    raw = json.loads(ledger[5])
    assert raw["activity_value"] == 800.0
    assert raw["activity_unit"] == "contracts_24h"
    assert raw["source_public_contract"] == "kalshi_public_v1"

    guard = refresh_kalshi_overlap_guard(conn)
    assert guard["status"] == "ok"
    assert guard["blocked_market_ids"] == []
    assert select_belief_shift_candidates(conn, assign_public=False) == []
    candidates = select_belief_shift_candidates(
        conn,
        allowed_source_keys={"kalshi"},
        assign_public=False,
    )
    assert len(candidates) == 5
    assert {item["window"] for item in candidates} == {"1h", "6h", "24h", "7d", "30d"}
    sample = next(item for item in candidates if item["window"] == "1h")
    assert sample["sourceKey"] == "kalshi"
    assert sample["current_probability"] == 55.0
    assert sample["previous_probability"] == 35.0
    assert sample["sourceUrl"] == "https://kalshi.com/markets/KXTEST"
    assert sample["activityUnit"] == "contracts_24h"
    assert sample["liquidityUnit"] == "resting_bid_dollars"
    from pmn.publish.frontend import _frontend_item, _is_public_homepage_item
    with patch.dict(os.environ, {"PMN_PUBLIC_SOURCE_KEYS": "polymarket,kalshi"}):
        public_item = _frontend_item(sample)
        assert public_item["evidenceProvider"] == "kalshi_batch_candles"
        assert public_item["sourcePublicContract"] == "kalshi_public_v1"
        assert _is_public_homepage_item(public_item)


def test_kalshi_source_evidence_survives_story_materialization_and_refresh():
    from pmn.newsroom.lifecycle import LifecycleDecision, refresh_story_from_signal
    from pmn.orchestrator.jobs_gen2 import _materialize_approved_story
    from pmn.reporter.schema import Story

    signal = {
        "signal_id": "kalshi-signal",
        "market_id": "Kalshi:KXTEST-YES",
        "source": "Kalshi",
        "url": "https://kalshi.com/markets/KXTEST",
        "slug": "kxtest",
        "question": "Will test pass?",
        "current_probability": 55.0,
        "previous_probability": 35.0,
        "delta_points": 20.0,
        "window": "1h",
        "activity_value": 800.0,
        "activity_unit": "contracts_24h",
        "top_of_book_depth_dollars": 1_550.0,
        "liquidity_unit": "resting_bid_dollars",
        "evidence_provider": "kalshi_batch_candles",
        "source_public_contract": "kalshi_public_v1",
        "qualification_reason": "passed",
        "gate_version": "kalshi_public_v1",
    }
    decision = LifecycleDecision(
        action="publish_new",
        lifecycle_status="published_active",
        should_generate_copy=True,
        homepage_eligible=True,
        existing_story=None,
        story_id="story-kalshi-1h",
        reason_codes=["qualified"],
    )
    approved = Story({
        "story_id": "story-kalshi-1h",
        "headline": "Kalshi test contract reprices higher",
        "cardHeadline": "Kalshi test contract reprices higher",
        "tickerLabel": "Kalshi Test Contract Reprices Higher",
        "subtitle": "Provider-approved copy.",
        "body": "Provider-approved copy.",
        "writer_tier": "provider",
        "editorial_judge_status": "accepted",
    })
    materialized = _materialize_approved_story(approved, signal, decision)
    refreshed = refresh_story_from_signal(materialized, signal, decision)
    for row in (materialized, refreshed):
        assert row["activity_unit"] == "contracts_24h"
        assert row["liquidity_unit"] == "resting_bid_dollars"
        assert row["evidence_provider"] == "kalshi_batch_candles"
        assert row["source_public_contract"] == "kalshi_public_v1"


def test_mixed_venue_rank_normalizes_each_source_before_comparison():
    from pmn.publish.frontend import _freshness_volume_rank, _top_story_strength_passes

    observed = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    polymarket = {
        "source": "Polymarket",
        "marketId": "polymarket:rank",
        "relevantVolume": 20_000,
        "liquidityRaw": 1_000,
        "evidenceObservedAt": observed,
    }
    kalshi = {
        "source": "Kalshi",
        "marketId": "kalshi:rank",
        "activityValue": 1_500,
        "bookDepthRaw": 2_500,
        "evidenceObservedAt": observed,
        "deltaPoints": 20,
    }
    # Raw 20,000 USD and 1,500 contracts must not be compared as the same
    # unit. The higher relative strength belongs to the well-supported K row.
    assert _freshness_volume_rank([polymarket, kalshi])[0]["marketId"] == "kalshi:rank"
    assert _top_story_strength_passes(kalshi)


def test_verified_top_story_inventory_can_fill_hero_and_its_native_window():
    from pmn.publish.frontend import build_frontend_v2

    now = datetime.now(timezone.utc)
    lead = {
        "signal_id": "top-inventory",
        "market_id": "polymarket:top-inventory",
        "source": "Polymarket",
        "slug": "top-inventory",
        "question": "Will the Israel-Iran ceasefire hold through September 1?",
        "headline": "Ceasefire odds repriced lower after a material daily move",
        "current_probability": 48.0,
        "previous_probability": 76.0,
        "probability": 48.0,
        "delta_points": -28.0,
        "window": "24h",
        "volume_24h": 500_000.0,
        "relevant_volume": 500_000.0,
        "liquidity": 75_000.0,
        "evidence_observed_at": now.isoformat().replace("+00:00", "Z"),
        "market_end_date": (now + timedelta(days=31)).isoformat().replace("+00:00", "Z"),
        "active": 1,
        "closed": 0,
        "archived": 0,
        "accepting_orders": 1,
        "qualificationReason": "lifecycle_ledger_qualified",
        "gateVersion": "polymarket_lifecycle_ledger_v1",
    }
    payload = build_frontend_v2([], allocated={
        "hero": [], "homepage": [], "live_moves": [], "window_inventory": [],
        "top_story_inventory": [lead], "brief": [], "asset_rail": [],
        "finance_section": [], "browse": [], "api": [],
    })
    assert payload["lead"]["marketId"] == "polymarket:top-inventory"
    assert any(row["marketId"] == "polymarket:top-inventory" for row in payload["windowSections"]["24h"])


def test_checked_window_evidence_can_hydrate_without_compact_current_state():
    from pmn.orchestrator.jobs_gen2 import _has_verified_current_window_evidence

    row = {
        "coverage_status": "checked",
        "window": "24h",
        "current_probability": 48.0,
        "previous_probability": 76.0,
        "delta_points": -28.0,
        "active": 1,
        "closed": 0,
        "archived": 0,
        "accepting_orders": 1,
    }
    assert _has_verified_current_window_evidence(row)
    assert not _has_verified_current_window_evidence({**row, "coverage_status": "unavailable"})
    assert not _has_verified_current_window_evidence({**row, "closed": 1})


def test_unresolved_cross_venue_candidate_withholds_kalshi_from_public_selector():
    conn = _conn_with_market()
    run_kalshi_market_intel_lifecycle(
        conn,
        public_candidate_enabled=True,
        orderbook_fetcher=_verified_orderbooks,
        evidence_builder=_verified_evidence,
    )
    deadline = conn.execute(
        "SELECT market_end_date FROM markets WHERE market_id='Kalshi:KXTEST-YES'"
    ).fetchone()[0]
    conn.execute(
        """
        INSERT INTO markets (
            market_id, source, source_market_id, question, category, market_end_date,
            first_seen_at, last_seen_at, status, active, closed, archived
        ) VALUES (?, 'Polymarket', 'PMTEST', 'Will test pass?', 'POLITICS', ?, ?, ?, 'active', 1, 0, 0)
        """,
        (
            "Polymarket:PMTEST",
            deadline,
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        ),
    )
    conn.execute(
        """
        INSERT INTO market_current_state (
            market_id, source, probability, volume_24h, liquidity, observed_at
        ) VALUES (?, 'Polymarket', 55.0, 100000, 15000, ?)
        """,
        ("Polymarket:PMTEST", datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")),
    )
    guard = refresh_kalshi_overlap_guard(conn)
    assert guard["status"] == "ok"
    assert guard["mapping_candidates"] == 1
    assert guard["blocked_market_ids"] == ["Kalshi:KXTEST-YES"]
    assert select_belief_shift_candidates(
        conn,
        allowed_source_keys={"kalshi"},
        assign_public=False,
    ) == []
