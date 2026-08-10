from __future__ import annotations

import json

from pmn.reporter.editorial_judge import SCORE_DIMENSIONS
from pmn.reporter.hermes_engine import HermesWriter, _hermes_batch_story_prompt
from pmn.reporter.prompt_registry import (
    PROMPT_SECTIONS,
    contract_for_packet,
    validate_prompt_registry,
)


def _packet(signal_id: str = "signal-1", section: str | None = None) -> dict:
    signal = {
        "signal_id": signal_id,
        "market_id": f"polymarket:{signal_id}",
        "slug": signal_id,
        "question": "Will Senate control change after the election?",
        "current_probability": 60,
        "previous_probability": 50,
        "delta_points": 10,
        "window": "1h",
        "volume_window": 100000,
        "volume_24h": 100000,
        "liquidity": 10000,
        "source": "Polymarket",
        "category": "POLITICS",
        "route": "live_move",
    }
    if section:
        signal["editorial_section"] = section
    return {
        "_raw_signal": signal,
        "market": {"id": signal["market_id"], "question": signal["question"]},
        "event": {
            "id": "event-senate",
            "slug": "event-senate",
            "title": "Senate control",
            "branch_market_id": signal["market_id"],
            "branch_question": signal["question"],
            "related_branches": [],
        },
        "probability": {"current": 60, "previous_24h": 50, "delta_24h": 10},
        "attention": {"volume_24h": 100000, "liquidity": 10000},
        "signal": {"trigger_type": "major_repricing"},
        "cluster": {},
        "writing_constraints": {},
    }


def _draft(signal_id: str, headline: str = "Senate control expectations strengthen in the one-hour market window") -> dict:
    return {
        "signal_id": signal_id,
        "headline": headline,
        "cardHeadline": "Senate control expectations strengthen after repricing",
        "tickerLabel": "Senate Control Expectations Strengthen",
        "subtitle": "The contract moved from 50% to 60% over 1h on $100K in volume.",
        "body": "The 10-point move leaves the market at 60%, with $10K in liquidity. Market-implied probability is not certainty.",
        "caveat": "Market-implied probability is not certainty.",
    }


def _judgment(signal_id: str, *, decision: str = "accept", overall: float = 9.2, critique=None) -> dict:
    return {
        "signal_id": signal_id,
        "decision": decision,
        "overall_score": overall,
        "scores": {name: 10 for name in SCORE_DIMENSIONS},
        "unsupported_claims": [],
        "critique": list(critique or []),
    }


def test_all_v5_prompt_contracts_load_and_are_versioned():
    versions = validate_prompt_registry()
    assert set(versions) == set(PROMPT_SECTIONS)
    assert all(version.startswith("oddsq-v5-") for version in versions.values())


def test_batch_prompt_embeds_exact_section_contract_and_version():
    packet = _packet(section="top_story")
    payload = json.loads(_hermes_batch_story_prompt([packet]))
    contract = contract_for_packet(packet)
    assert payload["prompt_contract"]["section"] == "top_story"
    assert payload["prompt_contract"]["version"] == contract.version
    assert payload["prompt_contract"]["quality_threshold"] == 9.0


def test_batch_prompt_requires_grammatically_complete_headlines():
    payload = json.loads(_hermes_batch_story_prompt([_packet()]))
    assert any(
        "Hamas agrees to disarm" in instruction
        for instruction in payload["instructions"]
    )


def test_writer_never_mixes_section_contracts_in_one_provider_request():
    calls = []

    def writer_client(prompt: str) -> str:
        payload = json.loads(prompt)
        calls.append(payload["prompt_contract"]["section"])
        return json.dumps({"stories": [_draft(row["signal_id"]) for row in payload["candidates"]]})

    writer = HermesWriter(llm_client=writer_client)
    report = writer.prepare_batch([
        _packet("top", "top_story"),
        _packet("window", "window_story"),
    ])

    assert report["accepted"] == 2
    assert calls == ["top_story", "window_story"]
    assert report["prompt_versions"]["top_story"].startswith("oddsq-v5-top-story")


def test_independent_judge_acceptance_is_stored_with_story():
    writer_calls = []
    judge_calls = []

    def writer_client(prompt: str) -> str:
        writer_calls.append(prompt)
        payload = json.loads(prompt)
        return json.dumps({"stories": [_draft(row["signal_id"]) for row in payload["candidates"]]})

    def judge_client(prompt: str) -> str:
        judge_calls.append(prompt)
        payload = json.loads(prompt)
        return json.dumps({
            "judgments": [_judgment(row["signal_id"]) for row in payload["candidates"]]
        })

    packet = _packet()
    writer = HermesWriter(llm_client=writer_client, judge_client=judge_client)
    report = writer.prepare_batch([packet])
    story = writer.write(packet)

    assert len(writer_calls) == 1
    assert len(judge_calls) == 1
    assert report["editorial_judge"]["required"] is True
    assert report["editorial_judge"]["accepted"] == 1
    assert story["editorial_judge_status"] == "accepted"
    assert story["editorial_judge_score"] == 9.2
    assert story["editorial_prompt_version"].startswith("oddsq-v5-window-story")


def test_judge_can_request_one_rewrite_then_final_adjudication():
    writer_calls = []
    judge_calls = []

    def writer_client(prompt: str) -> str:
        payload = json.loads(prompt)
        writer_calls.append(payload)
        repaired = bool(payload["candidates"][0].get("existing_draft"))
        headline = (
            "Senate control race tightens as the one-hour market reprices"
            if repaired else
            "Senate control expectations strengthen in the one-hour market window"
        )
        return json.dumps({"stories": [_draft(payload["candidates"][0]["signal_id"], headline)]})

    def judge_client(prompt: str) -> str:
        payload = json.loads(prompt)
        judge_calls.append(payload)
        signal_id = payload["candidates"][0]["signal_id"]
        if len(judge_calls) == 1:
            return json.dumps({"judgments": [
                _judgment(signal_id, decision="rewrite", overall=8.2, critique=["Name the electoral contest more directly."])
            ]})
        return json.dumps({"judgments": [_judgment(signal_id, overall=9.4)]})

    packet = _packet()
    writer = HermesWriter(llm_client=writer_client, judge_client=judge_client)
    report = writer.prepare_batch([packet])
    story = writer.write(packet)

    assert len(writer_calls) == 2
    assert len(judge_calls) == 2
    assert report["editorial_judge"]["rewrite_requested"] == 1
    assert report["editorial_judge"]["final_accepted"] == 1
    assert story["editorial_rewrite_count"] == 1
    assert story["editorial_final_adjudication"] is True
    assert "race tightens" in story["headline"]


def test_fixable_threshold_rejection_gets_one_rewrite_and_fresh_judgment():
    writer_calls = []
    judge_calls = []

    def writer_client(prompt: str) -> str:
        payload = json.loads(prompt)
        writer_calls.append(payload)
        repaired = bool(payload["candidates"][0].get("existing_draft"))
        headline = (
            "Senate control race tightens as the one-hour market reprices"
            if repaired else
            "Senate control expectations strengthen in the one-hour market window"
        )
        return json.dumps({"stories": [_draft(payload["candidates"][0]["signal_id"], headline)]})

    def judge_client(prompt: str) -> str:
        payload = json.loads(prompt)
        judge_calls.append(payload)
        signal_id = payload["candidates"][0]["signal_id"]
        if len(judge_calls) == 1:
            return json.dumps({"judgments": [
                _judgment(
                    signal_id,
                    decision="reject",
                    overall=8.2,
                    critique=["Make the event angle more useful and specific."],
                )
            ]})
        return json.dumps({"judgments": [_judgment(signal_id, overall=9.3)]})

    packet = _packet()
    writer = HermesWriter(llm_client=writer_client, judge_client=judge_client)
    report = writer.prepare_batch([packet])
    story = writer.write(packet)

    assert len(writer_calls) == 2
    assert len(judge_calls) == 2
    assert report["editorial_judge"]["rewrite_promoted_from_reject"] == 1
    assert report["editorial_judge"]["final_accepted"] == 1
    assert report["editorial_judge"]["rejected"] == 0
    assert story["editorial_rewrite_count"] == 1
    assert story["editorial_final_adjudication"] is True


def test_judge_rejection_fails_closed_to_non_public_deterministic_provenance():
    def writer_client(prompt: str) -> str:
        payload = json.loads(prompt)
        return json.dumps({"stories": [_draft(row["signal_id"]) for row in payload["candidates"]]})

    def judge_client(prompt: str) -> str:
        payload = json.loads(prompt)
        return json.dumps({"judgments": [
            _judgment(row["signal_id"], decision="reject", critique=["The draft adds too little reader value."])
            for row in payload["candidates"]
        ]})

    packet = _packet()
    writer = HermesWriter(llm_client=writer_client, judge_client=judge_client)
    report = writer.prepare_batch([packet])
    story = writer.write(packet)

    assert report["editorial_judge"]["rejected"] == 1
    assert report["editorial_judge"]["rejection_reasons"]
    assert report["deterministic_raw"] == 1
    assert story["writer_tier"] == "deterministic_raw"
    assert "editorial_judge" in story["fallback_reason"]
    assert writer.prepared_public_story(packet) is None
