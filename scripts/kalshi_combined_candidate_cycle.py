"""Run one non-promoting Polymarket + Kalshi production candidate.

This is deliberately not part of the hourly service.  It clones the current
SQLite hot store, shares the normal PMN lock, writes only below a candidate
directory, and never changes ``out/current``.  A passing candidate proves that
Kalshi can traverse the existing production path without weakening the
Polymarket edition; it is not a publication command.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import get_db_path, load_config
from pmn.orchestrator.locks import acquire_lock, release_lock
from pmn.orchestrator.runner import run_once
from pmn.publish.atomic import write_json_atomic
from pmn.publish.releases import current_release, finalize_candidate, prepare_candidate, prune_candidates
from scripts.production_cycle import cycle_id, stage_public_shell, staged_output_environment, utc


def _clone_sqlite(source: Path, destination: Path) -> None:
    """Use SQLite's online backup API so a WAL-backed source stays consistent."""
    if not source.is_file():
        raise RuntimeError(f"live_database_missing:{source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as origin, sqlite3.connect(destination) as clone:
        origin.backup(clone, pages=1_000, sleep=0.05)


@contextmanager
def _validation_environment(candidate: Path, database: Path) -> Iterator[None]:
    """Keep mutable output, DB, and MySQL archive isolated from production."""
    overrides = {
        "PMN_DB_PATH": str(database),
        "PMN_MYSQL_ARCHIVE_ENABLED": "0",
    }
    previous = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    try:
        with staged_output_environment(candidate, public_source_keys={"polymarket", "kalshi"}):
            yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _candidate_source_summary(candidate: Path) -> dict[str, Any]:
    """Read the candidate's rendered source inventory, not an intermediate DB."""
    home = candidate / "frontend" / "v2" / "home.json"
    payload = json.loads(home.read_text(encoding="utf-8"))
    cards: list[dict[str, Any]] = []
    if isinstance(payload.get("lead"), dict):
        cards.append(payload["lead"])
    for rows in (payload.get("windowSections") or {}).values():
        if isinstance(rows, list):
            cards.extend(row for row in rows if isinstance(row, dict))
    sources: dict[str, int] = {}
    kalshi_contract_errors: list[str] = []
    for card in cards:
        key = str(card.get("sourceKey") or "unknown").lower()
        sources[key] = sources.get(key, 0) + 1
        if key != "kalshi":
            continue
        for field, expected in (
            ("activityUnit", "contracts_24h"),
            ("liquidityUnit", "resting_bid_dollars"),
            ("evidenceProvider", "kalshi_batch_candles"),
            ("sourcePublicContract", "kalshi_public_v1"),
        ):
            if card.get(field) != expected:
                kalshi_contract_errors.append(
                    f"{card.get('marketId') or 'unknown'}:{field}={card.get(field)!r}"
                )
    return {
        "rendered_cards": len(cards),
        "source_card_counts": sources,
        "kalshi_contract_errors": kalshi_contract_errors,
    }


def _required_kalshi_result(results: dict[str, Any]) -> dict[str, Any]:
    lifecycle = results.get("market_intel_lifecycle") or {}
    kalshi = lifecycle.get("kalshi_shadow") or {}
    guard = lifecycle.get("kalshi_overlap_guard") or {}
    if not kalshi.get("enabled") or kalshi.get("mode") != "public_candidate":
        raise RuntimeError("kalshi_public_lifecycle_not_enabled")
    if str(guard.get("status") or "") != "ok":
        raise RuntimeError("kalshi_overlap_guard_failed")
    windows = kalshi.get("windows") or {}
    verified = sum(int((row or {}).get("verified") or 0) for row in windows.values())
    if verified <= 0:
        raise RuntimeError("kalshi_no_verified_window_evidence")
    return {
        "mode": kalshi.get("mode"),
        "prefilter_candidates": kalshi.get("prefilter_candidates"),
        "full_depth_candidates": kalshi.get("full_depth_candidates"),
        "orderbook_requests": kalshi.get("orderbook_requests"),
        "verified_windows": verified,
        "windows": windows,
        "overlap_guard": guard,
    }


def main() -> int:
    identifier = f"kalshi-validation-{cycle_id()}"
    started_at = utc()
    started = time.perf_counter()
    out_root = ROOT / "out"
    report_path = out_root / "operator" / "kalshi_combined_candidate_latest.json"
    candidate: Path | None = None
    validation_db: Path | None = None
    before_release: Path | None = None
    results: dict[str, Any] = {}
    record: dict[str, Any] = {
        "schema_version": 1,
        "validation_id": identifier,
        "started_at": started_at,
        "status": "started",
        "publication": "never_attempted",
        "heisenberg_requests": 0,
    }
    if not acquire_lock(wait_seconds=0, cycle_id=identifier):
        record.update({"status": "skipped", "failure_reason": "production_cycle_lock_held", "ended_at": utc()})
        write_json_atomic(report_path, record)
        return 75
    try:
        before_release = current_release(out_root)
        if before_release is None:
            raise RuntimeError("current_release_missing")
        base_config = load_config()
        source_database = Path(get_db_path(base_config))
        validation_db = out_root / "validation-db" / f"{identifier}.db"
        _clone_sqlite(source_database, validation_db)
        candidate = prepare_candidate(out_root, identifier)
        stage_public_shell(candidate)
        config = dict(base_config)
        config.update({
            "db_path": str(validation_db),
            "out_dir": str(candidate),
            "cycle_id": identifier,
            "_cycle_id": identifier,
            "_edition_id": identifier,
            "sources": ["polymarket", "kalshi"],
            "required_sources": ["polymarket", "kalshi"],
            "kalshi_shadow_enabled": True,
            "kalshi_public_enabled": True,
            "publish_social": False,
            "social_telegram_live": False,
            "heisenberg_enabled": False,
            "heisenberg_long_history_enabled": False,
        })
        with _validation_environment(candidate, validation_db):
            results = run_once(config)
            qa = results.get("public_qa") or {}
            if qa.get("status") != "pass" or qa.get("safe_to_publish") != "yes":
                raise RuntimeError("candidate_public_qa_failed")
            if int((results.get("detect_heisenberg_long") or {}).get("heisenberg_requests") or 0) != 0:
                raise RuntimeError("heisenberg_request_detected")
            kalshi = _required_kalshi_result(results)
            rendered = _candidate_source_summary(candidate)
            if int(rendered["source_card_counts"].get("kalshi") or 0) <= 0:
                raise RuntimeError("kalshi_no_rendered_public_card")
            if rendered["kalshi_contract_errors"]:
                raise RuntimeError("kalshi_rendered_contract_invalid")
            manifest = finalize_candidate(
                candidate,
                identifier,
                metadata={
                    "validation_only": True,
                    "source_keys": ["polymarket", "kalshi"],
                    "qa": qa,
                    "kalshi": kalshi,
                    "rendered": rendered,
                    "timing": results.get("_timing"),
                    "heisenberg_requests": 0,
                },
            )
        after_release = current_release(out_root)
        if after_release != before_release:
            raise RuntimeError("validation_changed_current_release")
        record.update({
            "status": "pass",
            "ended_at": utc(),
            "candidate": str(candidate),
            "candidate_manifest": manifest,
            "retained_live_release": str(before_release),
            "qa": results.get("public_qa"),
            "kalshi": kalshi,
            "rendered": rendered,
            "timing": results.get("_timing"),
            "heisenberg_requests": 0,
        })
        # A passing run contains complete candidate evidence and needs no DB
        # duplicate. Failed validation databases stay available for diagnosis.
        validation_db.unlink(missing_ok=True)
        validation_db = None
        return 0
    except Exception as exc:
        record.update({
            "status": "fail",
            "ended_at": utc(),
            "failure_reason": f"{type(exc).__name__}:{exc}",
            "candidate": str(candidate) if candidate else None,
            "validation_db": str(validation_db) if validation_db else None,
            "retained_live_release": str(before_release) if before_release else None,
            "timing": results.get("_timing"),
            "heisenberg_requests": int((results.get("detect_heisenberg_long") or {}).get("heisenberg_requests") or 0),
            "traceback": traceback.format_exc(limit=12),
        })
        return 1
    finally:
        retain_validation_db = os.environ.get("PMN_RETAIN_VALIDATION_DB", "0").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        if validation_db is not None and validation_db.exists() and not retain_validation_db:
            try:
                validation_db.unlink(missing_ok=True)
                Path(f"{validation_db}-wal").unlink(missing_ok=True)
                Path(f"{validation_db}-shm").unlink(missing_ok=True)
                record["validation_db"] = None
                record["validation_db_retained"] = False
            except OSError as exc:
                record["validation_db_cleanup_error"] = f"{type(exc).__name__}:{exc}"
        elif validation_db is not None:
            record["validation_db_retained"] = retain_validation_db
        try:
            preserve = (candidate,) if candidate is not None and candidate.exists() else ()
            prune_candidates(out_root, retain=3, preserve=preserve)
        except OSError as exc:
            record["candidate_cleanup_error"] = f"{type(exc).__name__}:{exc}"
        record["duration_seconds"] = round(time.perf_counter() - started, 3)
        write_json_atomic(report_path, record)
        release_lock()


if __name__ == "__main__":
    raise SystemExit(main())
