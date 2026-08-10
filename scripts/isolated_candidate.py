#!/usr/bin/env python3
"""Build and validate one provider-backed candidate without publication."""

from __future__ import annotations

import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import load_config
from pmn.orchestrator.locks import acquire_lock, release_lock
from pmn.orchestrator.runner import run_once
from pmn.publish.releases import current_release, finalize_candidate, prepare_candidate
from scripts.production_cycle import editorial_coverage_passed, staged_output_environment


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def candidate_id() -> str:
    return "isolated_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def write_record(record: dict[str, Any]) -> None:
    operator = ROOT / "out" / "operator"
    operator.mkdir(parents=True, exist_ok=True)
    (operator / "isolated_candidate_latest.json").write_text(
        json.dumps(record, ensure_ascii=False, default=str, indent=2),
        encoding="utf-8",
    )
    with (operator / "isolated_candidate_history.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def main() -> int:
    identifier = candidate_id()
    started = utc()
    start = time.perf_counter()
    if not acquire_lock(wait_seconds=0):
        write_record({
            "candidate_id": identifier,
            "started_at": started,
            "status": "skipped",
            "failure_reason": "cycle_lock_held",
            "publication": "not_attempted",
            "telegram": "not_attempted",
            "heisenberg_requests": 0,
        })
        return 75

    out_root = ROOT / "out"
    candidate: Path | None = None
    previous_release: Path | None = None
    results: dict[str, Any] = {}
    try:
        previous_release = current_release(out_root)
        if previous_release is None:
            raise RuntimeError("isolated_candidate_requires_existing_current_release")
        candidate = prepare_candidate(out_root, identifier)
        with staged_output_environment(candidate):
            config = load_config()
            config["out_dir"] = str(candidate)
            config["cycle_id"] = identifier
            config["_cycle_id"] = identifier
            config["publish_social"] = False
            config["social_telegram_live"] = False
            config["heisenberg_enabled"] = False
            config["heisenberg_long_history_enabled"] = False
            results = run_once(config)

            qa = results.get("public_qa") or {}
            if qa.get("safe_to_publish") != "yes" or qa.get("status") != "pass":
                raise RuntimeError("public_qa_rejected:" + json.dumps(qa.get("risks") or []))
            heisenberg = results.get("detect_heisenberg_long") or {}
            heisenberg_requests = int(heisenberg.get("heisenberg_requests") or 0)
            if heisenberg_requests != 0:
                raise RuntimeError("heisenberg_request_detected")
            writer_ok, writer_reason = editorial_coverage_passed(results)
            if not writer_ok:
                raise RuntimeError(writer_reason)

            operator = candidate / "operator"
            operator.mkdir(parents=True, exist_ok=True)
            (operator / "isolated_candidate_results.json").write_text(
                json.dumps(results, ensure_ascii=False, default=str, indent=2),
                encoding="utf-8",
            )
            manifest = finalize_candidate(
                candidate,
                identifier,
                metadata={
                    "mode": "isolated_candidate_no_promotion",
                    "qa_status": qa.get("status"),
                    "safe_to_publish": qa.get("safe_to_publish"),
                    "heisenberg_requests": 0,
                    "timing": results.get("_timing"),
                    "fetch": results.get("fetch"),
                },
            )

        current_after = current_release(out_root)
        if current_after != previous_release:
            raise RuntimeError("public_pointer_changed_during_isolated_candidate")
        publish = results.get("publish_frontend") or {}
        record = {
            "candidate_id": identifier,
            "started_at": started,
            "ended_at": utc(),
            "duration_seconds": round(time.perf_counter() - start, 3),
            "status": "validated_candidate",
            "publication": "not_attempted",
            "telegram": "not_attempted",
            "candidate": str(candidate),
            "retained_edition": str(previous_release),
            "manifest_status": manifest.get("status"),
            "heisenberg_requests": 0,
            "qa": results.get("public_qa"),
            "fetch": results.get("fetch"),
            "timing": results.get("_timing"),
            "publish": {
                "status": publish.get("status"),
                "writer_mode": publish.get("writer_mode"),
                "batch_write": publish.get("batch_write"),
                "stories_persisted": publish.get("stories_persisted"),
                "story_pages": publish.get("story_pages"),
            },
        }
        write_record(record)
        return 0
    except Exception as exc:
        try:
            retained = current_release(out_root) or previous_release
        except Exception:
            retained = previous_release
        write_record({
            "candidate_id": identifier,
            "started_at": started,
            "ended_at": utc(),
            "duration_seconds": round(time.perf_counter() - start, 3),
            "status": "failed",
            "publication": "retained_last_known_good",
            "telegram": "not_attempted",
            "failure_reason": str(exc),
            "candidate": str(candidate) if candidate else None,
            "retained_edition": str(retained) if retained else None,
            "heisenberg_requests": int(
                ((results.get("detect_heisenberg_long") or {}).get("heisenberg_requests") or 0)
            ),
            "traceback": traceback.format_exc(limit=8),
        })
        return 1
    finally:
        release_lock()


if __name__ == "__main__":
    raise SystemExit(main())
