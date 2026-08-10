"""Run a safe, scheduled SQLite maintenance window between production cycles.

The normal hourly cycle owns publication.  This controller consumes one timer
slot after a configured number of terminal cycles, drains bounded retention
work while MySQL is caught up, vacuums SQLite in place, and verifies integrity.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sqlite3
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pmn.operator.cycle_telemetry import sqlite_storage_snapshot
from pmn.orchestrator.config import get_db_path, get_out_dir, load_config
from pmn.orchestrator.retention import _write_retention_state, run_retention


CYCLES_PER_WINDOW = 15
WINDOW_SECONDS = 50 * 60
VACUUM_RESERVE_SECONDS = 15 * 60
PASS_SECONDS = 45
LOCK_PATH = ROOT / ".pmn-maintenance-window.lock"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _operator_paths(config: dict[str, Any]) -> tuple[Path, Path, Path]:
    operator = get_out_dir(config) / "operator"
    return (
        operator / "maintenance_window_state.json",
        operator / "maintenance_window_latest.json",
        operator / "production_cycle_history.jsonl",
    )


def _terminal_cycles(history_path: Path) -> list[dict[str, Any]]:
    """Return one terminal telemetry record per cycle, in history order."""
    ordered_ids: list[str] = []
    terminal_by_id: dict[str, dict[str, Any]] = {}
    try:
        lines = history_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue
        identifier = str(record.get("cycle_id") or "").strip()
        ended_at = record.get("ended_at")
        duration = record.get("duration_seconds")
        if not identifier or not ended_at or not isinstance(duration, (int, float)):
            continue
        if identifier not in terminal_by_id:
            ordered_ids.append(identifier)
        terminal_by_id[identifier] = record
    return [terminal_by_id[identifier] for identifier in ordered_ids]


def _sync_cycle_count(state: dict[str, Any], terminal: list[dict[str, Any]]) -> tuple[dict[str, Any], int]:
    """Advance only from a known checkpoint; rotated history never recounts."""
    if not terminal:
        return state, 0
    checkpoint = str(state.get("last_terminal_cycle_id") or "").strip()
    identifiers: list[str] = []
    seen: set[str] = set()
    for row in terminal:
        identifier = str(row.get("cycle_id") or "").strip()
        if identifier and identifier not in seen:
            identifiers.append(identifier)
            seen.add(identifier)
    if not identifiers:
        return state, 0
    if not checkpoint:
        return {**state, "last_terminal_cycle_id": identifiers[-1]}, 0
    try:
        position = identifiers.index(checkpoint)
    except ValueError:
        # History rotation should not turn an unknown old checkpoint into a
        # burst of maintenance windows. Start a new trustworthy baseline.
        return {
            **state,
            "last_terminal_cycle_id": identifiers[-1],
            "history_checkpoint_reset_at": utc_now(),
        }, 0
    new_count = max(0, len(identifiers) - position - 1)
    return {
        **state,
        "last_terminal_cycle_id": identifiers[-1],
        "completed_cycles_since_maintenance": int(
            state.get("completed_cycles_since_maintenance") or 0
        ) + new_count,
    }, new_count


def _production_process_active() -> bool:
    """The gate itself activates pmn-cycle.service, so inspect processes only."""
    current_pid = str(os.getpid())
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or proc.name == current_pid:
            continue
        try:
            command = (proc / "cmdline").read_bytes().decode("utf-8", "replace")
        except OSError:
            continue
        if "scripts/production_cycle.py" in command:
            return True
    return False


@contextmanager
def _maintenance_lock() -> Iterator[bool]:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _brief_result(result: dict[str, Any], selected_task: str) -> dict[str, Any]:
    selected = result.get(selected_task) if isinstance(result.get(selected_task), dict) else {}
    return {
        "task": selected_task,
        "deleted_rows": int(selected.get("deleted_rows") or 0),
        "compacted_rows": int(selected.get("compacted_rows") or 0),
        "status": selected.get("status") or "ok",
        "reason": selected.get("reason"),
        "backlog_remaining": bool(selected.get("backlog_remaining") or selected.get("limit_reached")),
        "snapshot_deleted_rows": int(((result.get("snapshots") or {}).get("deleted_rows") or 0)),
    }


def _write_retention_window_state(
    config: dict[str, Any],
    previous: dict[str, Any],
    *,
    result: dict[str, Any],
    rotation: int,
    priority_turn: bool,
    backlog_tasks: set[str],
) -> None:
    configured_path = config.get("retention_state_path")
    path = Path(str(configured_path)) if configured_path else get_out_dir(config) / "operator" / "retention_state.json"
    control = result.get("retention_control") or {}
    completed = utc_now()
    payload = {
        "completed_at": completed,
        "next_rotation_index": int(control.get("next_rotation_index") or rotation),
        "next_priority_turn": bool(control.get("next_priority_turn", priority_turn)),
        "maintenance_backlog": bool(backlog_tasks),
        "backlog_tasks": sorted(backlog_tasks),
        "next_backlog_due_at": completed if backlog_tasks else None,
        "consecutive_deferrals": 0,
        "total_deferrals": int(previous.get("total_deferrals") or 0),
        "first_deferred_at": None,
        "last_deferred_at": previous.get("last_deferred_at"),
        "last_deferred_reason": None,
        "consecutive_process_failures": 0,
        "total_process_failures": int(previous.get("total_process_failures") or 0),
        "last_process_failure": previous.get("last_process_failure"),
        "last_success_age_hours": 0.0,
        "last_success_age_observed_at": completed,
        "results": result,
    }
    _write_retention_state(path, payload)


def _drain_retention(config: dict[str, Any], deadline: float) -> dict[str, Any]:
    """Reuse the proven bounded cleanup pass until it is drained or time expires."""
    retention_path = Path(str(config.get("retention_state_path") or get_out_dir(config) / "operator" / "retention_state.json"))
    previous = _read_json(retention_path)
    rotation = int(previous.get("next_rotation_index") or 0)
    priority_turn = bool(previous.get("next_priority_turn", False))
    backlog_tasks = {str(name) for name in (previous.get("backlog_tasks") or []) if name}
    observed_tasks: set[str] = set()
    passes: list[dict[str, Any]] = []
    last_result: dict[str, Any] = {}
    blocked_reason: str | None = None
    task_count = 14

    while time.monotonic() < deadline:
        pass_config = dict(config)
        pass_config.update({
            "retention_max_seconds_total": PASS_SECONDS,
            "_retention_rotation_index": rotation,
            "_retention_known_backlog": sorted(backlog_tasks),
            "_retention_priority_turn": priority_turn,
        })
        result = run_retention(pass_config, dry_run=False)
        last_result = result
        skipped = result.get("sqlite_prune") or {}
        if skipped.get("status") == "skipped":
            blocked_reason = str(skipped.get("reason") or "sqlite_prune_skipped")
            break
        control = result.get("retention_control") or {}
        selected_task = str(control.get("selected_task") or "")
        if not selected_task:
            blocked_reason = "retention_control_missing"
            break
        observed_tasks.add(selected_task)
        passes.append(_brief_result(result, selected_task))
        rotation = int(control.get("next_rotation_index") or rotation)
        priority_turn = bool(control.get("next_priority_turn", False))
        backlog_tasks = {str(name) for name in (control.get("backlog_tasks") or []) if name}
        task_count = max(1, int(control.get("task_count") or task_count))
        if len(observed_tasks) >= task_count and not backlog_tasks:
            break

    # An archive gate failure means no SQLite pruning was authorized. Preserve
    # the last truthful retention state instead of recording a false success.
    if last_result and not blocked_reason:
        _write_retention_window_state(
            config,
            previous,
            result=last_result,
            rotation=rotation,
            priority_turn=priority_turn,
            backlog_tasks=backlog_tasks,
        )
    return {
        "passes": passes,
        "passes_run": len(passes),
        "observed_tasks": sorted(observed_tasks),
        "backlog_tasks": sorted(backlog_tasks),
        "drained": bool(last_result) and not backlog_tasks and len(observed_tasks) >= task_count,
        "blocked_reason": blocked_reason,
        "last_storage_metrics": last_result.get("storage_metrics") if last_result else None,
    }


def _vacuum_database(config: dict[str, Any], deadline: float) -> dict[str, Any]:
    """Compact in place so concurrent dispatcher writes are locked, not lost."""
    db_path = Path(get_db_path(config)).resolve()
    before = sqlite_storage_snapshot(
        db_path,
        storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
    )
    if not db_path.is_file():
        return {"status": "skipped", "reason": "database_missing", "before": before}
    free_bytes = os.statvfs(db_path.parent).f_bavail * os.statvfs(db_path.parent).f_frsize
    required_free = int(before.get("db_bytes") or 0) * 2 + 512 * 1024 * 1024
    if free_bytes < required_free:
        return {
            "status": "skipped",
            "reason": "insufficient_compaction_disk_headroom",
            "before": before,
            "free_bytes": free_bytes,
            "required_free_bytes": required_free,
        }
    connection = sqlite3.connect(str(db_path), timeout=300, isolation_level=None)
    started = time.monotonic()
    try:
        connection.execute("PRAGMA busy_timeout = 300000")
        checkpoint = tuple(connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() or ())
        connection.set_progress_handler(lambda: 1 if time.monotonic() >= deadline else 0, 20_000)
        connection.execute("VACUUM")
        connection.execute("PRAGMA optimize")
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            return {
                "status": "failed",
                "reason": "integrity_check_failed",
                "integrity": integrity,
                "checkpoint": checkpoint,
                "before": before,
            }
        return {
            "status": "completed",
            "checkpoint": checkpoint,
            "integrity": integrity,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "before": before,
            "after": sqlite_storage_snapshot(
                db_path,
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            ),
        }
    except sqlite3.Error as exc:
        reason = "maintenance_window_deadline" if "interrupted" in str(exc).lower() else type(exc).__name__
        return {
            "status": "deferred",
            "reason": reason,
            "before": before,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    finally:
        connection.set_progress_handler(None, 0)
        connection.close()


def _run_maintenance(config: dict[str, Any], state: dict[str, Any], *, force: bool) -> dict[str, Any]:
    if _production_process_active():
        return {"status": "deferred", "reason": "production_cycle_process_active"}
    started_at = utc_now()
    started = time.monotonic()
    cleanup_deadline = started + max(60, WINDOW_SECONDS - VACUUM_RESERVE_SECONDS)
    retention = _drain_retention(config, cleanup_deadline)
    vacuum_deadline = started + WINDOW_SECONDS
    if retention.get("blocked_reason"):
        vacuum = {"status": "skipped", "reason": "retention_not_archive_safe"}
    else:
        vacuum = _vacuum_database(config, vacuum_deadline)
    status = "completed" if vacuum.get("status") == "completed" else "deferred"
    return {
        "status": status,
        "forced": force,
        "started_at": started_at,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "retention": retention,
        "vacuum": vacuum,
    }


def _baseline_after_maintenance(state: dict[str, Any], terminal: list[dict[str, Any]], report: dict[str, Any]) -> dict[str, Any]:
    latest = str(terminal[-1].get("cycle_id") or "") if terminal else str(state.get("last_terminal_cycle_id") or "")
    return {
        **state,
        "schema_version": 1,
        "cycles_per_window": CYCLES_PER_WINDOW,
        "completed_cycles_since_maintenance": 0,
        "last_terminal_cycle_id": latest,
        "immediate_due": False,
        "last_maintenance_finished_at": utc_now(),
        "last_maintenance_status": report.get("status"),
        "last_maintenance_report": report,
    }


def _gate(config: dict[str, Any]) -> int:
    state_path, latest_path, history_path = _operator_paths(config)
    with _maintenance_lock() as locked:
        if not locked:
            _atomic_json(latest_path, {"status": "deferred", "reason": "maintenance_lock_held", "observed_at": utc_now()})
            return 1
        state = _read_json(state_path)
        terminal = _terminal_cycles(history_path)
        state, newly_counted = _sync_cycle_count(state, terminal)
        due = bool(state.get("immediate_due")) or int(state.get("completed_cycles_since_maintenance") or 0) >= CYCLES_PER_WINDOW
        if not due:
            state.update({"schema_version": 1, "cycles_per_window": CYCLES_PER_WINDOW, "last_gate_at": utc_now()})
            _atomic_json(state_path, state)
            _atomic_json(latest_path, {"status": "not_due", "newly_counted": newly_counted, **state})
            return 0
        report = _run_maintenance(config, state, force=bool(state.get("immediate_due")))
        state = _baseline_after_maintenance(state, terminal, report)
        _atomic_json(state_path, state)
        _atomic_json(latest_path, {"newly_counted": newly_counted, **state})
        # Exit one intentionally consumes the scheduled cycle slot. systemd
        # treats an ExecCondition exit in 1..254 as skipped, not a crash.
        return 1


def _request_now(config: dict[str, Any]) -> int:
    state_path, latest_path, _history_path = _operator_paths(config)
    state = _read_json(state_path)
    state.update({
        "schema_version": 1,
        "cycles_per_window": CYCLES_PER_WINDOW,
        "immediate_due": True,
        "maintenance_requested_at": utc_now(),
    })
    _atomic_json(state_path, state)
    _atomic_json(latest_path, {"status": "requested", **state})
    print(json.dumps({"status": "requested", "state_path": str(state_path)}))
    return 0


def _run_now(config: dict[str, Any]) -> int:
    state_path, latest_path, history_path = _operator_paths(config)
    with _maintenance_lock() as locked:
        if not locked:
            print(json.dumps({"status": "deferred", "reason": "maintenance_lock_held"}))
            return 2
        state = _read_json(state_path)
        terminal = _terminal_cycles(history_path)
        report = _run_maintenance(config, state, force=True)
        state = _baseline_after_maintenance(state, terminal, report)
        _atomic_json(state_path, state)
        _atomic_json(latest_path, state)
        print(json.dumps(report, sort_keys=True, default=str))
        return 0 if report.get("status") == "completed" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--gate", action="store_true", help="Consume this scheduled slot when maintenance is due")
    group.add_argument("--request-now", action="store_true", help="Make the next maintenance invocation immediate")
    group.add_argument("--run-now", action="store_true", help="Run a maintenance window; production must be idle")
    group.add_argument("--status", action="store_true", help="Print state without changing it")
    args = parser.parse_args()
    config = load_config()
    if args.gate:
        return _gate(config)
    if args.request_now:
        return _request_now(config)
    if args.run_now:
        return _run_now(config)
    state_path, latest_path, history_path = _operator_paths(config)
    print(json.dumps({
        "state": _read_json(state_path),
        "latest": _read_json(latest_path),
        "terminal_cycles_available": len(_terminal_cycles(history_path)),
    }, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
