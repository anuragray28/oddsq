"""Stage accepted Kimi copy from the rejected July 13 transaction safely.

The rejected edition itself is never promoted. Each output is paired with its
original compact evidence packet, checked against the current market identity
and lifecycle, then stored as a recovery candidate. A later fresh cycle may
reuse it only when the new evidence fingerprint matches and the observation is
newer than the original generation timestamp.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.publish.market_filters import is_public_current_market
from pmn.reporter.hermes_engine import HermesWriter, _extract_json_value
from pmn.storage.db import connect


RECOVERY_SESSIONS = (
    "20260713_043138_e203ce",
    "20260713_043356_ba1030",
    "20260713_043620_4c4208",
    "20260713_043858_be6ab2",
)
EXPECTED_RAW_OUTPUTS = 77
EXPECTED_ACCEPTED_OUTPUTS = 71
EXPECTED_REJECTED_OUTPUTS = 6
SOURCE_CYCLE_ID = "rejected_20260713T041806Z"


def _iso(timestamp: Any) -> str:
    return datetime.fromtimestamp(float(timestamp), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _market_row(conn: sqlite3.Connection, market_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM markets WHERE market_id = ?",
        (market_id,),
    ).fetchone()
    return dict(row) if row else {}


def _full_packet(candidate: dict[str, Any], current_market: dict[str, Any]) -> dict[str, Any]:
    compact = dict(candidate.get("packet") or {})
    market = dict(compact.get("market") or {})
    event = dict(compact.get("event") or {})
    movement = dict(compact.get("movement") or {})

    identity_map = {
        "id": "market_id",
        "source": "source",
        "question": "question",
        "url": "canonical_market_url",
        "category": "category",
        "slug": "slug",
        "condition_id": "condition_id",
        "question_id": "question_id",
        "yes_token_id": "yes_token_id",
        "no_token_id": "no_token_id",
        "market_end_date": "market_end_date",
        "active": "active",
        "closed": "closed",
        "archived": "archived",
        "accepting_orders": "accepting_orders",
    }
    for packet_key, db_key in identity_map.items():
        if market.get(packet_key) in (None, ""):
            market[packet_key] = current_market.get(db_key)
    if market.get("url") in (None, ""):
        market["url"] = current_market.get("url")

    event.setdefault("id", candidate.get("event_id") or current_market.get("event_id"))
    event.setdefault("slug", candidate.get("event_slug") or current_market.get("event_slug"))
    event.setdefault("title", current_market.get("event_title"))
    event.setdefault("branch_market_id", market.get("id"))
    event.setdefault("branch_question", market.get("question"))

    signal_id = str(candidate.get("signal_id") or "")
    signal = {
        "signal_id": signal_id,
        "market_id": market.get("id"),
        "source": market.get("source") or "Polymarket",
        "question": market.get("question"),
        "url": market.get("url"),
        "source_url": market.get("url"),
        "category": market.get("category"),
        "slug": market.get("slug"),
        "condition_id": market.get("condition_id"),
        "question_id": market.get("question_id"),
        "yes_token_id": market.get("yes_token_id"),
        "no_token_id": market.get("no_token_id"),
        "event_id": event.get("id"),
        "event_slug": event.get("slug"),
        "event_title": event.get("title"),
        "window": movement.get("window"),
        "dominant_window": movement.get("window"),
        "current_probability": movement.get("current_probability"),
        "previous_probability": movement.get("previous_probability"),
        "delta_points": movement.get("delta_points"),
        "volume_window": movement.get("volume_window"),
        "relevant_volume": movement.get("volume_window"),
        "volume_24h": movement.get("volume_24h"),
        "liquidity": movement.get("liquidity"),
        "provider": movement.get("provider"),
        "history_provider": movement.get("provider"),
        "evidence_observed_at": movement.get("evidence_observed_at"),
        "observed_at": movement.get("evidence_observed_at"),
        "market_end_date": market.get("market_end_date"),
        "active": market.get("active"),
        "closed": market.get("closed"),
        "archived": market.get("archived"),
        "accepting_orders": market.get("accepting_orders"),
        "acceptingOrders": market.get("accepting_orders"),
        "status": current_market.get("status"),
        "raw_json": current_market.get("raw_json"),
        "trigger_type": "belief_shift",
        "section_assignment": movement.get("window"),
    }
    compact.update({
        "market": market,
        "event": event,
        "movement": movement,
        "probability": {
            "current": movement.get("current_probability"),
            "previous_24h": movement.get("previous_probability"),
            "delta_24h": movement.get("delta_points"),
        },
        "attention": {
            "volume_24h": movement.get("volume_24h"),
            "liquidity": movement.get("liquidity"),
        },
        "_raw_signal": signal,
    })
    return compact


def recover(state_db: Path, pmn_db: Path, report_path: Path) -> dict[str, Any]:
    state = sqlite3.connect(state_db)
    state.row_factory = sqlite3.Row
    pmn = connect(pmn_db)
    writer = HermesWriter(ai_log_conn=pmn, cycle_id=SOURCE_CYCLE_ID)
    report: dict[str, Any] = {
        "source_cycle_id": SOURCE_CYCLE_ID,
        "sessions": [],
        "expected_raw_outputs": EXPECTED_RAW_OUTPUTS,
        "expected_accepted_outputs": EXPECTED_ACCEPTED_OUTPUTS,
        "expected_rejected_outputs": EXPECTED_REJECTED_OUTPUTS,
        "extracted_outputs": 0,
        "quality_accepted": 0,
        "staged_recovery_candidates": 0,
        "invalidated_current_lifecycle": 0,
        "invalidated_identity": 0,
        "quality_rejected": 0,
        "reasons": {},
    }

    def reject(reason: str) -> None:
        report["reasons"][reason] = int(report["reasons"].get(reason) or 0) + 1

    try:
        for session_id in RECOVERY_SESSIONS:
            session = state.execute(
                "SELECT model, model_config, billing_provider FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            messages = state.execute(
                "SELECT role, content, timestamp FROM messages "
                "WHERE session_id = ? AND active = 1 ORDER BY id",
                (session_id,),
            ).fetchall()
            if not session or len(messages) < 2:
                raise RuntimeError(f"recovery session incomplete: {session_id}")
            model_config = json.loads(session["model_config"] or "{}")
            effort = ((model_config.get("reasoning_config") or {}).get("effort"))
            if (
                str(session["billing_provider"] or "") != "kimi-coding"
                or str(session["model"] or "") != "kimi-k2.7-code"
                or str(effort or "") != "medium"
            ):
                raise RuntimeError(f"unexpected provider identity in recovery session: {session_id}")

            user = next((row for row in messages if row["role"] == "user"), None)
            assistant = next((row for row in reversed(messages) if row["role"] == "assistant"), None)
            if user is None or assistant is None:
                raise RuntimeError(f"missing prompt or response: {session_id}")
            prompt = _extract_json_value(str(user["content"] or ""))
            response = _extract_json_value(str(assistant["content"] or ""))
            candidates = prompt.get("candidates") if isinstance(prompt, dict) else None
            outputs = response.get("stories") if isinstance(response, dict) else response
            if not isinstance(candidates, list) or not isinstance(outputs, list):
                raise RuntimeError(f"invalid recovery payload: {session_id}")
            by_signal = {
                str(candidate.get("signal_id") or ""): candidate
                for candidate in candidates
                if isinstance(candidate, dict)
            }
            session_report = {
                "session_id": session_id,
                "candidates": len(candidates),
                "outputs": len(outputs),
                "staged": 0,
            }
            for output in outputs:
                if not isinstance(output, dict):
                    reject("output_not_object")
                    report["quality_rejected"] += 1
                    continue
                report["extracted_outputs"] += 1
                signal_id = str(output.get("signal_id") or "")
                candidate = by_signal.get(signal_id)
                if candidate is None:
                    reject("candidate_not_found")
                    report["quality_rejected"] += 1
                    continue
                market_id = str(candidate.get("market_id") or "")
                current_market = _market_row(pmn, market_id)
                packet = _full_packet(candidate, current_market)
                signal = dict(packet.get("_raw_signal") or {})

                # Reproduce the original editorial acceptance boundary before
                # applying today's identity and lifecycle invalidations. The
                # preserved sessions contain 77 model rows: 71 accepted and 6
                # rejected by the strict quality gate.
                story = writer._parse_llm_response(json.dumps(output), packet)
                passed, quality_reason = (
                    writer._passes_editorial_gate(story, packet)
                    if story is not None
                    else (False, "parse_failed")
                )
                if not passed:
                    report["quality_rejected"] += 1
                    reject(f"quality:{quality_reason}")
                    continue
                report["quality_accepted"] += 1

                if not signal.get("condition_id") or not signal.get("yes_token_id"):
                    report["invalidated_identity"] += 1
                    reject("condition_or_yes_token_missing")
                    continue
                if not is_public_current_market(
                    signal,
                    allow_near_settled=True,
                    safety_buffer_minutes=60,
                ):
                    report["invalidated_current_lifecycle"] += 1
                    reject("market_not_current")
                    continue
                accepted, reason = writer.import_recovered_output(
                    packet,
                    output,
                    provider="kimi-coding",
                    model="kimi-k2.7-code",
                    generated_at=_iso(assistant["timestamp"]),
                    source_cycle_id=SOURCE_CYCLE_ID,
                )
                if not accepted:
                    raise RuntimeError(f"validated recovery output changed quality status: {reason}")
                report["staged_recovery_candidates"] += 1
                session_report["staged"] += 1
            report["sessions"].append(session_report)

        if report["extracted_outputs"] != EXPECTED_RAW_OUTPUTS:
            raise RuntimeError(
                f"expected {EXPECTED_RAW_OUTPUTS} raw outputs, extracted {report['extracted_outputs']}"
            )
        if report["quality_accepted"] != EXPECTED_ACCEPTED_OUTPUTS:
            raise RuntimeError(
                f"expected {EXPECTED_ACCEPTED_OUTPUTS} quality-accepted outputs, "
                f"found {report['quality_accepted']}"
            )
        if report["quality_rejected"] != EXPECTED_REJECTED_OUTPUTS:
            raise RuntimeError(
                f"expected {EXPECTED_REJECTED_OUTPUTS} quality-rejected outputs, "
                f"found {report['quality_rejected']}"
            )
        pmn.commit()
    except Exception:
        pmn.rollback()
        raise
    finally:
        state.close()
        pmn.close()

    report["generated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-db", type=Path, default=Path.home() / ".hermes" / "state.db")
    parser.add_argument("--pmn-db", type=Path, default=ROOT / "pmn-live.db")
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "out" / "operator" / "recovered_kimi_cache_latest.json",
    )
    args = parser.parse_args()
    result = recover(args.state_db, args.pmn_db, args.report)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
