from __future__ import annotations

import json
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from pmn.operator.public_qa import evaluate_home_payload
from pmn.publish.frontend import (
    _quarantine_item_scoped_qa_rows,
    build_frontend_v2,
)
from pmn.reporter.editorial_judge import SCORE_DIMENSIONS
from pmn.reporter.hermes_engine import HermesWriter
from pmn.reporter.schema import Story
from scripts import production_cycle


def _signal(slug: str, *, window: str = "24h", **overrides) -> dict:
    row = {
        "signal_id": f"sig-{slug}",
        "story_id": f"story-{slug}",
        "market_id": f"polymarket:{slug}",
        "slug": slug,
        "headline": f"Congressional technology bill odds rise for {slug}",
        "question": "Will Congress pass the technology bill before 2027?",
        "current_probability": 72,
        "probability": 72,
        "previous_probability": 52,
        "delta_points": 20,
        "window": window,
        "volume_24h": 250_000,
        "liquidity": 200_000,
        "source": "Polymarket",
        "source_url": f"https://polymarket.com/event/{slug}",
        "event_id": f"event-{slug}",
        "category": "POLITICS",
        "trigger_type": "major_repricing",
        "editorial_score": 90,
    }
    row.update(overrides)
    return row


def _packet(signal_id: str) -> dict:
    market_id = f"polymarket:{signal_id}"
    signal = _signal(signal_id, window="1h", signal_id=signal_id, market_id=market_id)
    return {
        "_raw_signal": signal,
        "market": {"id": market_id, "question": signal["question"]},
        "event": {"id": f"event-{signal_id}", "slug": f"event-{signal_id}"},
        "probability": {"current": 72, "previous_1h": 52, "delta_1h": 20},
        "attention": {"volume_24h": 250_000, "liquidity": 200_000},
        "signal": {"trigger_type": "major_repricing"},
        "cluster": {},
        "writing_constraints": {},
    }


def _story(signal_id: str) -> Story:
    return Story({
        "signal_id": signal_id,
        "market_id": f"polymarket:{signal_id}",
        "headline": f"Technology bill odds rise for {signal_id}",
        "cardHeadline": f"Technology bill odds rise for {signal_id}",
        "tickerLabel": "Technology bill odds rise",
        "subtitle": "Odds rose from 52% to 72% in the one-hour window.",
        "caveat": "Market pricing is not certainty.",
    })


def test_lead_and_canonical_gate_failures_have_stable_item_refs() -> None:
    lead = build_frontend_v2([_signal("bad-lead")])["lead"]
    assert lead is not None
    lead["previousProbability"] = None
    lead["previous_probability"] = None
    lead["deltaPoints"] = 1
    lead["delta_points"] = 1
    gate_row = build_frontend_v2([_signal("gate-row")])["windowSections"]["24h"][0]
    for key in (
        "volumeRaw", "volume24h", "volume_24h", "volumeWindow",
        "volumeWindowRaw", "liquidity", "liquidityRaw",
    ):
        gate_row[key] = 1
    payload = {
        "lead": lead,
        "breaking": [gate_row],
        "trending": [],
        "signals": [],
        "windowSections": {"1h": [], "6h": [], "24h": [gate_row], "7d": [], "30d": []},
        "assetPredictions": [],
        "assetCoverage": {"qualifyingAssetCandidates": 0},
    }

    report = evaluate_home_payload(payload)
    refs = report["diagnostics"]["quarantinable_items"]
    reasons = {ref["reason"] for ref in refs}

    assert "lead_credible_evidence_missing" in reasons
    assert "canonical_evidence_gate_failed" in reasons
    assert all(ref["item_ref"].startswith("public_qa_v1|") for ref in refs)


def test_quarantine_removes_bad_lead_and_reselects_valid_contract() -> None:
    payload = build_frontend_v2([_signal("bad"), _signal("replacement")])
    repaired, omissions = _quarantine_item_scoped_qa_rows(payload, [{
        "ref_version": 1,
        "item_ref": "public_qa_v1|lead|24h|polymarket:bad|lead_credible_evidence_missing",
        "surface": "lead",
        "market_key": "polymarket:bad",
        "item_key": "polymarket:bad",
        "window": "24h",
        "scope": "market_window",
        "reason": "lead_credible_evidence_missing",
    }])

    assert omissions
    assert repaired["lead"] is not None
    assert repaired["lead"]["marketId"] == "polymarket:replacement"
    public_rows = [
        repaired.get("lead"),
        *repaired.get("breaking", []),
        *repaired.get("trending", []),
        *repaired.get("signals", []),
        *(row for rows in repaired.get("windowSections", {}).values() for row in rows),
    ]
    assert all(
        not row or row.get("marketId") != "polymarket:bad"
        for row in public_rows
    )


def test_quarantined_only_lead_becomes_cleanly_absent() -> None:
    payload = build_frontend_v2([_signal("only-bad")])
    repaired, omissions = _quarantine_item_scoped_qa_rows(payload, [{
        "item_ref": "public_qa_v1|lead|24h|polymarket:only-bad|lead_credible_evidence_missing",
        "surface": "lead",
        "market_key": "polymarket:only-bad",
        "item_key": "polymarket:only-bad",
        "window": "24h",
        "scope": "market_window",
        "reason": "lead_credible_evidence_missing",
    }])

    assert omissions
    assert repaired["lead"] is None
    assert not any(repaired["windowSections"].values())


def test_post_quarantine_optional_asset_underpopulation_is_warning_only() -> None:
    now = datetime.now(timezone.utc)
    asset = {
        "marketId": "polymarket:gold-target",
        "slug": "gold-target",
        "headline": "Gold trades above the September target",
        "question": "Will gold trade above $3,000 by September 30, 2026?",
        "source": "Polymarket",
        "sourceUrl": "https://polymarket.com/event/gold-target",
        "probability": 55,
        "window": "24h",
        "active": True,
        "closed": False,
        "archived": False,
        "status": "active",
        "endDate": (now + timedelta(days=30)).isoformat(),
        "asset": "Gold",
        "assetMonth": "September 2026",
        "spotPrice": 2_900,
        "spotObservedAt": now.isoformat(),
        "rangeDirection": "up",
    }
    report = evaluate_home_payload({
        "lead": None,
        "breaking": [],
        "trending": [],
        "signals": [],
        "windowSections": {"1h": [], "6h": [], "24h": [], "7d": [], "30d": []},
        "assetPredictions": [asset],
        "assetCoverage": {"qualifyingAssetCandidates": 4},
        "_quarantineDiagnostics": {
            "qaItemsOmitted": 1,
            "qaItemOmissions": [{
                "surface": "payload.assetPredictions",
                "reason": "asset_spot_stale",
                "market_key": "polymarket:stale-asset",
            }],
        },
    })

    assert report["safe_to_publish"] == "yes", report["risks"]
    assert report["surface_scores"]["asset_rail"] == 9.0
    assert any("underpopulated after invalid optional rows" in warning for warning in report["warnings"])


def test_invalid_asset_reference_removes_the_market_not_only_one_surface() -> None:
    now = datetime.now(timezone.utc)
    asset = {
        "marketId": "polymarket:stale-gold-target",
        "slug": "stale-gold-target",
        "headline": "Gold trades above the September target",
        "question": "Will gold trade above $3,000 by September 30, 2026?",
        "source": "Polymarket",
        "sourceUrl": "https://polymarket.com/event/stale-gold-target",
        "probability": 55,
        "window": "24h",
        "active": True,
        "closed": False,
        "archived": False,
        "status": "active",
        "endDate": (now + timedelta(days=30)).isoformat(),
        "asset": "Gold",
        "assetMonth": "September 2026",
        "spotPrice": 2_900,
        "spotObservedAt": (now - timedelta(hours=31)).isoformat(),
        "rangeDirection": "up",
    }
    report = evaluate_home_payload({
        "lead": None,
        "breaking": [],
        "trending": [],
        "signals": [],
        "windowSections": {"1h": [], "6h": [], "24h": [], "7d": [], "30d": []},
        "assetPredictions": [asset],
        "assetCoverage": {"qualifyingAssetCandidates": 1},
    })

    stale_ref = next(
        ref
        for ref in report["diagnostics"]["quarantinable_items"]
        if ref["reason"] == "asset_spot_stale"
    )
    assert stale_ref["scope"] == "market_window"


def test_editorial_timeout_can_publish_no_new_copy_when_every_draft_is_omitted() -> None:
    ok, reason = production_cycle.editorial_coverage_passed({
        "publish_frontend": {
            "batch_write": {
                "requested": 2,
                "covered": 2,
                "provenance_counts": {"deterministic_raw": 2},
                "public_omitted": 2,
                "public_provider_backed": 0,
                "public_deterministic_raw": 0,
                "editorial_judge": {
                    "required": True,
                    "prompt_version": "judge-v1",
                    "accepted": 0,
                    "rejected": 2,
                    "timeout_candidates": 2,
                },
            },
            "provider_stories_published": 3,
            "reused_provider_stories_published": 3,
            "deterministic_stories_published": 0,
        }
    })

    assert ok is True
    assert reason == "passed_no_new_approved_editorial_copy"


def test_judge_timeout_isolated_to_its_chunk_and_later_chunk_continues() -> None:
    calls = 0

    def judge_client(prompt: str) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise subprocess.TimeoutExpired("judge", 120)
        signal_id = json.loads(prompt)["candidates"][0]["signal_id"]
        return json.dumps({"judgments": [{
            "signal_id": signal_id,
            "decision": "accept",
            "overall_score": 10,
            "scores": {name: 10 for name in SCORE_DIMENSIONS},
            "unsupported_claims": [],
            "critique": [],
        }]})

    writer = HermesWriter(
        judge_client=judge_client,
        editorial_judge_enabled=True,
        batch_max_candidates=1,
    )
    packets = {key: _packet(key) for key in ("s1", "s2")}
    writer._batch_stories = {key: _story(key) for key in packets}

    judgments, requests, errors, failures = writer._judge_round(
        ["s1", "s2"], packets, final_adjudication=False
    )

    assert requests == 2
    assert errors == 1
    assert judgments["s1"].reason == "editorial_judge_bounded_timeout"
    assert judgments["s2"].accepted is True
    assert failures == {
        "failed_chunks": 1,
        "failed_candidates": 1,
        "timeout_chunks": 1,
        "timeout_candidates": 1,
    }


def test_required_source_exception_completes_degraded_without_promotion() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        previous = root / "out" / "releases" / "previous"
        previous.mkdir(parents=True)
        candidate_holder: dict[str, Path] = {}

        def prepare(out_root: Path, identifier: str) -> Path:
            candidate = Path(out_root) / "candidates" / identifier
            candidate.mkdir(parents=True)
            candidate_holder["path"] = candidate
            return candidate

        exc = production_cycle.RequiredSourceUnavailable(
            stage="normalize",
            source="polymarket",
            reason_code="incomplete_traversal",
            detail="keyset traversal stopped before completion",
            partial_results={
                "fetch": {"status": "degraded"},
                "normalize": {"source_diagnostics": {"polymarket": {"complete": False}}},
                "_timing": {"fetch": 12.5},
            },
        )
        telemetry = Mock()
        with (
            patch.object(production_cycle, "ROOT", root),
            patch.object(production_cycle, "acquire_lock", return_value=True),
            patch.object(production_cycle, "release_lock"),
            patch.object(production_cycle, "load_config", return_value={"sources": ["polymarket"]}),
            patch.object(production_cycle, "current_release", return_value=previous),
            patch.object(production_cycle, "prepare_candidate", side_effect=prepare),
            patch.object(production_cycle, "stage_public_shell"),
            patch.object(production_cycle, "run_once", side_effect=exc),
            patch.object(production_cycle, "CycleTelemetry", return_value=telemetry),
            patch.object(production_cycle, "cycle_resource_snapshot", return_value={"status": "ok"}),
            patch.object(production_cycle, "save_cycle_result", return_value=root / "out" / "jobs" / "latest_cycle.json") as save_result,
            patch.object(production_cycle, "prune_candidates"),
            patch.object(production_cycle, "prune_validation_databases"),
            patch.object(production_cycle, "finalize_candidate") as finalize,
            patch.object(production_cycle, "promote_candidate") as promote,
            patch.object(production_cycle, "job_publish_social_queue") as telegram,
        ):
            exit_code = production_cycle.main()

        assert exit_code == 0
        assert not candidate_holder["path"].exists()
        finalize.assert_not_called()
        promote.assert_not_called()
        telegram.assert_not_called()
        save_result.assert_called_once()
        record = telemetry.finish.call_args.args[0]
        assert telemetry.finish.call_args.kwargs == {"status": "completed_degraded"}
        assert record["status"] == "completed_degraded"
        assert record["publication"] == "retained_last_known_good"
        assert record["promotion"] == "not_attempted"
        assert record["degraded_reason"] == "required_source_unavailable"
        assert record["failure_reason"] is None
        assert record["source"] == "polymarket"
        assert record["stage"] == "normalize"
        assert record["candidate_discarded"] is True
        assert record["telegram"] == {"status": "not_attempted"}


def test_structural_exception_remains_failed_and_non_promoting() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        previous = root / "out" / "releases" / "previous"
        previous.mkdir(parents=True)

        def prepare(out_root: Path, identifier: str) -> Path:
            candidate = Path(out_root) / "candidates" / identifier
            candidate.mkdir(parents=True)
            return candidate

        telemetry = Mock()
        with (
            patch.object(production_cycle, "ROOT", root),
            patch.object(production_cycle, "acquire_lock", return_value=True),
            patch.object(production_cycle, "release_lock"),
            patch.object(production_cycle, "load_config", return_value={"sources": ["polymarket"]}),
            patch.object(production_cycle, "current_release", return_value=previous),
            patch.object(production_cycle, "prepare_candidate", side_effect=prepare),
            patch.object(production_cycle, "stage_public_shell"),
            patch.object(production_cycle, "run_once", side_effect=RuntimeError("qa_schema_corrupt")),
            patch.object(production_cycle, "CycleTelemetry", return_value=telemetry),
            patch.object(production_cycle, "cycle_resource_snapshot", return_value={"status": "ok"}),
            patch.object(production_cycle, "save_cycle_result") as save_result,
            patch.object(production_cycle, "prune_candidates"),
            patch.object(production_cycle, "prune_validation_databases"),
            patch.object(production_cycle, "finalize_candidate") as finalize,
            patch.object(production_cycle, "promote_candidate") as promote,
        ):
            exit_code = production_cycle.main()

        assert exit_code == 1
        finalize.assert_not_called()
        promote.assert_not_called()
        save_result.assert_not_called()
        record = telemetry.finish.call_args.args[0]
        assert telemetry.finish.call_args.kwargs == {"status": "failed"}
        assert record["status"] == "failed"
        assert record["publication"] == "retained_last_known_good"
        assert record["failure_reason"] == "qa_schema_corrupt"
