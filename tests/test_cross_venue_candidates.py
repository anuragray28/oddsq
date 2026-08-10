from __future__ import annotations

import sqlite3
import subprocess
import sys
from unittest.mock import patch
from pathlib import Path

import pytest

from pmn.collectors.kalshi import KALSHI_API_BASE, fetch_event, fetch_market
from pmn.collectors.polymarket import GAMMA_MARKETS_URL, fetch_market_by_id
from pmn.cross_venue.candidates import hydrate_exact_provider_details, select_mapping_candidates
from pmn.cross_venue.storage import upsert_mapping_candidate
from pmn.storage.db import execute_schema

REPO_ROOT = Path(__file__).resolve().parent.parent


def _market(source, identity, title, *, category="POLITICS", close="2028-11-07T00:00:00Z", **extra):
    row = {
        "source": source,
        "source_market_id": identity,
        "market_id": f"{source.lower()}:{identity.lower()}",
        "question": title,
        "category": category,
        "market_end_date": close,
        "active": True,
        "closed": False,
        "archived": False,
    }
    row.update(extra)
    return row


def test_bounded_candidate_retrieval_is_unclassified_and_non_public():
    poly = [_market("Polymarket", "101", "Will Donald Trump win the 2028 presidential election?")]
    kalshi = [_market("Kalshi", "KXTRUMP-28", "Will Donald Trump win the 2028 presidential election?")]
    candidates = select_mapping_candidates(poly, kalshi)
    assert len(candidates) == 1
    assert candidates[0]["retrieval_only"] is True
    assert candidates[0]["public_eligible"] is False
    assert candidates[0]["relationship_class"] is None


def test_candidate_retrieval_rejects_same_venue_closed_and_distant_deadline():
    base = _market("Polymarket", "101", "Will Donald Trump win the 2028 presidential election?")
    rows = [
        _market("Polymarket", "102", base["question"]),
        _market("Kalshi", "CLOSED", base["question"], closed=True),
        _market("Kalshi", "DISTANT", base["question"], close="2029-11-07T00:00:00Z"),
    ]
    assert select_mapping_candidates([base], rows) == []


def test_candidate_retrieval_is_globally_and_per_market_bounded():
    left = [_market("Polymarket", str(i), f"Will candidate alpha win election district {i}?") for i in range(3)]
    right = [_market("Kalshi", f"KX-{i}-{j}", f"Will candidate alpha win election district {i}?") for i in range(3) for j in range(4)]
    candidates = select_mapping_candidates(left, right, max_candidates_per_market=2, max_candidates_total=4)
    assert len(candidates) == 4


def test_common_token_posting_lists_are_bounded_before_pair_scoring():
    left = [_market("Polymarket", "L", "Will election candidate alpha win?")]
    right = [
        _market("Kalshi", f"R-{index}", f"Will election candidate {index} win?")
        for index in range(50)
    ]
    candidates = select_mapping_candidates(
        left,
        right,
        max_postings_per_token=10,
        max_pairs_evaluated_per_market=5,
    )
    assert candidates == []


def test_activity_ranked_source_pool_bounds_low_value_mapping_work():
    left = [_market("Polymarket", "L", "Will candidate alpha win?", volume_24h=100)]
    right = [
        _market("Kalshi", f"R-{index}", "Will candidate alpha win?", volume_24h_contracts=index)
        for index in range(1, 6)
    ]
    candidates = select_mapping_candidates(
        left,
        right,
        max_records_per_source=2,
        max_candidates_per_market=5,
    )
    assert {row["right"]["source_market_id"] for row in candidates} == {"R-5", "R-4"}


def test_string_false_active_flag_is_not_treated_as_active():
    left = [_market("Polymarket", "L", "Will candidate alpha win?", active="false")]
    right = [_market("Kalshi", "R", "Will candidate alpha win?")]
    assert select_mapping_candidates(left, right) == []


def test_candidate_order_is_deterministic():
    left = [_market("Polymarket", "101", "Will candidate alpha win the election?")]
    right = [
        _market("Kalshi", "B", "Will candidate alpha win the election?"),
        _market("Kalshi", "A", "Will candidate alpha win the election?"),
    ]
    first = select_mapping_candidates(left, right)
    second = select_mapping_candidates(left, list(reversed(right)))
    assert [row["pair_key"] for row in first] == [row["pair_key"] for row in second]


@patch("pmn.collectors.kalshi.fetch_json")
def test_kalshi_exact_detail_endpoints_are_encoded(fetch_json):
    fetch_json.side_effect = [
        {"market": {"ticker": "KX TEST"}},
        {"event": {"event_ticker": "KX EVENT"}},
    ]
    fetch_market("KX TEST")
    fetch_event("KX EVENT")
    assert fetch_json.call_args_list[0].args[0] == f"{KALSHI_API_BASE}/markets/KX%20TEST"
    assert fetch_json.call_args_list[1].args[0].startswith(f"{KALSHI_API_BASE}/events/KX%20EVENT?")


@patch("pmn.collectors.polymarket.fetch_json")
def test_polymarket_exact_detail_identity_is_verified(fetch_json):
    fetch_json.return_value = {"id": "123", "question": "Question"}
    assert fetch_market_by_id("123")["id"] == "123"
    assert fetch_json.call_args.args[0] == f"{GAMMA_MARKETS_URL}/123"
    fetch_json.return_value = {"id": "wrong"}
    with pytest.raises(Exception, match="malformed identity"):
        fetch_market_by_id("123")


def test_exact_detail_hydration_fetches_rules_but_stays_unclassified():
    candidate = select_mapping_candidates(
        [_market("Polymarket", "123", "Will Donald Trump win the 2028 presidential election?")],
        [_market("Kalshi", "KXTRUMP", "Will Donald Trump win the 2028 presidential election?", source_event_id="KXEVENT")],
    )[0]
    hydrated = hydrate_exact_provider_details(
        candidate,
        polymarket_fetcher=lambda _: {
            "id": "123", "question": candidate["left"]["title"],
            "description": "Resolves from certified results.",
            "resolutionSource": "Official results", "endDate": "2028-11-07T00:00:00Z",
            "outcomes": '["Yes", "No"]', "conditionId": "condition",
        },
        kalshi_market_fetcher=lambda _: {"market": {
            "ticker": "KXTRUMP", "event_ticker": "KXEVENT",
            "title": candidate["right"]["title"], "rules_primary": "Certified result",
            "rules_secondary": "Official election authority", "close_time": "2028-11-07T00:00:00Z",
        }},
        kalshi_event_fetcher=lambda _: {"event": {
            "event_ticker": "KXEVENT", "settlement_sources": [{"name": "Official results"}],
        }},
    )
    assert hydrated["details"]["left"]["rules_complete"] is True
    assert hydrated["details"]["right"]["rules_complete"] is True
    assert hydrated["relationship_class"] is None
    assert hydrated["public_eligible"] is False


def test_candidate_persistence_is_audited_and_cannot_self_approve():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    execute_schema(conn)
    candidate = select_mapping_candidates(
        [_market("Polymarket", "123", "Will Donald Trump win the 2028 presidential election?")],
        [_market("Kalshi", "KXTRUMP", "Will Donald Trump win the 2028 presidential election?")],
    )[0]
    candidate_id = upsert_mapping_candidate(conn, candidate, actor="test")
    row = conn.execute("SELECT * FROM cross_venue_mapping_candidates WHERE candidate_id=?", (candidate_id,)).fetchone()
    assert row["status"] == "candidate"
    assert conn.execute("SELECT COUNT(*) FROM cross_venue_mapping_audit").fetchone()[0] == 1
    with pytest.raises(ValueError, match="requires canonical mapping"):
        upsert_mapping_candidate(conn, candidate, status="approved")


def test_classified_object_cannot_enter_candidate_table():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    execute_schema(conn)
    with pytest.raises(ValueError, match="unclassified"):
        upsert_mapping_candidate(conn, {"retrieval_only": True, "relationship_class": "exact_equivalent"})


def test_shadow_probe_bootstraps_repo_imports_outside_working_directory(tmp_path):
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "cross_venue_shadow_probe.py"), "--check"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert '"imports": "ok"' in result.stdout
