"""Independent editorial adjudication for provider-authored OddsQ stories."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .prompt_registry import PromptContract, load_prompt_contract
from .schema import Story


SCORE_DIMENSIONS = (
    "event_importance",
    "movement_significance",
    "market_quality",
    "event_grouping",
    "numerical_accuracy",
    "factual_accuracy",
    "source_quality",
    "causal_discipline",
    "headline_quality",
    "summary_quality",
    "reader_value",
    "naturalness",
    "concision",
    "originality",
    "duplicate_safety",
    "venue_clarity",
    "freshness",
)


@dataclass(frozen=True)
class Judgment:
    signal_id: str
    decision: str
    accepted: bool
    reason: str
    critique: list[str]
    scores: dict[str, float]
    overall_score: float
    prompt_version: str


def build_editorial_judge_prompt(
    candidates: list[dict[str, Any]],
    *,
    final_adjudication: bool = False,
    recent_headlines: list[str] | None = None,
) -> str:
    contract = load_prompt_contract("editorial_judge")
    return json.dumps(
        {
            "task": "Final editorial adjudication" if final_adjudication else "Independent editorial critique",
            "prompt_contract": contract.for_prompt(),
            "independence_rule": (
                "You did not write these drafts. Challenge each draft. Evidence and deterministic validators "
                "outrank fluency. Never approve a weak item to fill a section."
            ),
            "score_semantics": "Every score is 0-10 and 10 is best. duplicate_safety=10 means no duplication risk.",
            "required_scores": list(SCORE_DIMENSIONS),
            "recent_published_headlines": list(recent_headlines or [])[:50],
            "decisions": ["accept", "rewrite", "reject"],
            "candidates": candidates,
            "output_schema": {
                "judgments": [
                    {
                        "signal_id": "exact input signal_id",
                        "decision": "accept|rewrite|reject",
                        "overall_score": "0-10",
                        "scores": {name: "0-10" for name in SCORE_DIMENSIONS},
                        "unsupported_claims": ["string"],
                        "critique": ["specific repair instruction"],
                    }
                ]
            },
        },
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def extract_json_value(raw: str) -> Any:
    text = str(raw or "").strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char not in "[{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("editorial judge output did not contain complete JSON")


def parse_judgments(raw: str) -> dict[str, dict[str, Any]]:
    payload = extract_json_value(raw)
    rows = payload.get("judgments") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("editorial judge response does not contain judgments")
    return {
        str(row.get("signal_id") or ""): row
        for row in rows
        if isinstance(row, dict) and str(row.get("signal_id") or "")
    }


def evaluate_judgment(row: dict[str, Any] | None, contract: PromptContract) -> Judgment:
    judge_contract = load_prompt_contract("editorial_judge")
    if not isinstance(row, dict):
        return Judgment("", "reject", False, "missing_judgment", [], {}, 0.0, judge_contract.version)
    signal_id = str(row.get("signal_id") or "")
    decision = str(row.get("decision") or "reject").strip().lower()
    critique = [str(item).strip() for item in (row.get("critique") or []) if str(item).strip()]
    unsupported = [str(item).strip() for item in (row.get("unsupported_claims") or []) if str(item).strip()]
    raw_scores = row.get("scores") if isinstance(row.get("scores"), dict) else {}
    scores: dict[str, float] = {}
    for name in SCORE_DIMENSIONS:
        try:
            score = float(raw_scores[name])
        except (KeyError, TypeError, ValueError):
            return Judgment(signal_id, decision, False, f"missing_or_invalid_score:{name}", critique, scores, 0.0, judge_contract.version)
        if not 0.0 <= score <= 10.0:
            return Judgment(signal_id, decision, False, f"score_out_of_range:{name}", critique, scores, 0.0, judge_contract.version)
        scores[name] = score
    try:
        overall = float(row.get("overall_score"))
    except (TypeError, ValueError):
        overall = sum(scores.values()) / len(scores)
    if unsupported:
        return Judgment(signal_id, decision, False, "unsupported_claim", critique + unsupported, scores, overall, judge_contract.version)
    if scores["factual_accuracy"] < 10.0:
        return Judgment(signal_id, decision, False, "factual_accuracy_below_10", critique, scores, overall, judge_contract.version)
    if scores["numerical_accuracy"] < 10.0:
        return Judgment(signal_id, decision, False, "numerical_accuracy_below_10", critique, scores, overall, judge_contract.version)
    if overall < contract.quality_threshold:
        return Judgment(signal_id, decision, False, "overall_score_below_threshold", critique, scores, overall, judge_contract.version)
    if decision != "accept":
        return Judgment(signal_id, decision, False, f"judge_decision:{decision}", critique, scores, overall, judge_contract.version)
    return Judgment(signal_id, decision, True, "accepted", critique, scores, overall, judge_contract.version)


def attach_judgment(story: Story, judgment: Judgment, *, final_adjudication: bool) -> Story:
    data = story.to_dict()
    data.update(
        {
            "editorial_judge_status": "accepted" if judgment.accepted else "rejected",
            "editorial_judge_prompt_version": judgment.prompt_version,
            "editorial_judge_score": round(judgment.overall_score, 4),
            "editorial_judge_scores": dict(judgment.scores),
            "editorial_judge_reason": judgment.reason,
            "editorial_judge_critique": list(judgment.critique),
            "editorial_final_adjudication": bool(final_adjudication),
        }
    )
    return Story(data)
