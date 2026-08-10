from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ..orchestrator.config import get_out_dir
from ..storage.db import json_dumps, make_id, utc_now


def summarize_token_roi(decisions: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [dict(row) for row in decisions]
    total_tokens = 0
    lifts: list[float] = []
    accepted = 0
    by_stage: dict[str, dict[str, Any]] = {}
    for row in rows:
        stage = str(row.get("stage") or row.get("call_type") or "unknown")
        tokens = int(float(row.get("tokens_estimated") or 0))
        total_tokens += tokens
        before = _num(row.get("before_score"))
        after = _num(row.get("after_score"))
        lift = (after - before) if before is not None and after is not None else 0.0
        if before is not None and after is not None:
            lifts.append(lift)
        accepted_flag = bool(row.get("accepted") or row.get("published"))
        if accepted_flag:
            accepted += 1
        bucket = by_stage.setdefault(stage, {"calls": 0, "tokens_estimated": 0, "accepted": 0, "score_lift": 0.0})
        bucket["calls"] += 1
        bucket["tokens_estimated"] += tokens
        bucket["accepted"] += int(accepted_flag)
        bucket["score_lift"] += lift
    for bucket in by_stage.values():
        calls = max(1, int(bucket["calls"]))
        bucket["average_score_lift"] = round(float(bucket["score_lift"]) / calls, 3)
        bucket["score_lift"] = round(float(bucket["score_lift"]), 3)
    return {
        "calls": len(rows),
        "total_tokens_estimated": total_tokens,
        "accepted_decisions": accepted,
        "average_score_lift": round(sum(lifts) / len(lifts), 3) if lifts else 0.0,
        "by_stage": by_stage,
        "lessons": _lessons(rows, by_stage),
    }


def summarize_token_roi_from_db(
    conn,
    limit: int = 500,
    *,
    cycle_id: str | None = None,
) -> dict[str, Any]:
    """Summarize one cycle unless an explicit all-cycle query is requested.

    Token spend and editorial lift are meaningful only when they share the
    same cycle boundary. The optional form remains available for operator
    history tools, while production always supplies ``cycle_id``.
    """
    params: list[Any] = []
    where = ""
    if cycle_id is not None:
        where = "WHERE cycle_id = ? "
        params.append(str(cycle_id))
    params.append(max(1, int(limit)))
    rows = conn.execute(
        "SELECT stage, tokens_estimated, before_score, after_score, accepted, action, reason, decision_json "
        f"FROM ai_decision_log {where}ORDER BY created_at DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    summary = summarize_token_roi([dict(row) for row in rows])
    summary["cycle_id"] = str(cycle_id) if cycle_id is not None else None
    summary["scope"] = "cycle" if cycle_id is not None else "latest_rows"
    return summary


def record_ai_decision(
    conn,
    *,
    stage: str,
    packet_id: str | None = None,
    action: str | None = None,
    before_score: float | None = None,
    after_score: float | None = None,
    tokens_estimated: int | None = None,
    accepted: bool | None = None,
    reason: str | None = None,
    cycle_id: str | None = None,
    decision: dict[str, Any] | None = None,
) -> str:
    decision_id = make_id("ai", stage, packet_id or utc_now())
    conn.execute(
        "INSERT OR REPLACE INTO ai_decision_log "
        "(decision_id, cycle_id, stage, packet_id, action, before_score, after_score, tokens_estimated, accepted, reason, created_at, decision_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            decision_id,
            cycle_id,
            stage,
            packet_id,
            action,
            before_score,
            after_score,
            tokens_estimated,
            1 if accepted else 0 if accepted is not None else None,
            reason,
            utc_now(),
            json_dumps(decision or {}),
        ),
    )
    return decision_id


def write_token_roi_report(summary: dict[str, Any], out_dir: str | Path | None = None) -> Path:
    base = Path(out_dir) if out_dir is not None else get_out_dir()
    dest = base / "operator" / "token_roi_latest.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return dest


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _lessons(rows: list[dict[str, Any]], by_stage: dict[str, dict[str, Any]]) -> list[str]:
    lessons: list[str] = []
    if not rows:
        return ["No AI/Hermes decisions were logged; deterministic fallback or Hermes-disabled mode was used."]
    for stage, bucket in sorted(by_stage.items()):
        calls = int(bucket.get("calls") or 0)
        avg = float(bucket.get("average_score_lift") or 0.0)
        tokens = int(bucket.get("tokens_estimated") or 0)
        if calls and avg >= 1.0:
            lessons.append(f"{stage}: useful AI lift ({avg:+.2f} avg score for ~{tokens} tokens).")
        elif calls and avg <= 0.2:
            lessons.append(f"{stage}: low measured lift; consider deterministic handling unless this protected a public QA edge case.")
    return lessons or ["Token ROI had logged calls but no clear stage-level lesson yet."]
