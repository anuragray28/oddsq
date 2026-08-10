"""Durable, redacted operational records for production cycles."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_STORAGE_BUDGET_BYTES = 6 * 1024 * 1024 * 1024


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _fsync_directory(path: Path) -> None:
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): "[redacted]" if any(token in str(key).lower() for token in ("token", "secret", "password", "api_key", "authorization")) else _redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _file_bytes(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def _kib_fields(path: Path, wanted: set[str]) -> dict[str, int]:
    values: dict[str, int] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    for line in lines:
        key, separator, remainder = line.partition(":")
        if not separator or key not in wanted:
            continue
        try:
            values[key] = int(remainder.strip().split()[0]) * 1024
        except (IndexError, TypeError, ValueError):
            continue
    return values


def process_memory_snapshot() -> dict[str, Any]:
    """Read current and high-water RSS without adding a monitoring dependency."""
    fields = _kib_fields(Path("/proc/self/status"), {"VmRSS", "VmHWM"})
    current = fields.get("VmRSS")
    peak = fields.get("VmHWM")
    if peak is None:
        try:
            import resource

            max_rss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            peak = max_rss if sys.platform == "darwin" else max_rss * 1024
        except (ImportError, OSError, ValueError):
            pass
    return {
        "current_rss_bytes": current,
        "peak_rss_bytes": peak,
        "source": "proc_status" if fields else ("resource" if peak is not None else "unavailable"),
    }


def _system_memory_snapshot() -> dict[str, Any]:
    fields = _kib_fields(
        Path("/proc/meminfo"),
        {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"},
    )
    swap_total = fields.get("SwapTotal")
    swap_free = fields.get("SwapFree")
    return {
        "memory_total_bytes": fields.get("MemTotal"),
        "memory_available_bytes": fields.get("MemAvailable"),
        "swap_total_bytes": swap_total,
        "swap_free_bytes": swap_free,
        "swap_used_bytes": (
            max(0, swap_total - swap_free)
            if swap_total is not None and swap_free is not None
            else None
        ),
        "source": "proc_meminfo" if fields else "unavailable",
    }


def sqlite_storage_snapshot(
    db_path: str | Path,
    *,
    storage_budget_bytes: int = DEFAULT_STORAGE_BUDGET_BYTES,
) -> dict[str, Any]:
    """Collect file and reusable-page metrics through a read-only connection."""
    path = Path(db_path)
    wal_path = Path(str(path) + "-wal")
    shm_path = Path(str(path) + "-shm")
    db_bytes = _file_bytes(path)
    wal_bytes = _file_bytes(wal_path)
    result: dict[str, Any] = {
        "db_bytes": db_bytes,
        "wal_bytes": wal_bytes,
        "shm_bytes": _file_bytes(shm_path),
        "page_count": None,
        "freelist_count": None,
        "page_size": None,
        "reusable_bytes": None,
        "reusable_ratio": None,
        "storage_budget_bytes": int(storage_budget_bytes),
        "storage_budget_ratio": (
            round((db_bytes + wal_bytes) / int(storage_budget_bytes), 4)
            if storage_budget_bytes
            else None
        ),
        "storage_budget_status": (
            "warn"
            if storage_budget_bytes and db_bytes + wal_bytes >= int(storage_budget_bytes) * 0.85
            else "ok"
        ),
    }
    if not path.exists():
        result["status"] = "missing"
        return result
    connection = None
    try:
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=0.25)
        page_count = int(connection.execute("PRAGMA page_count").fetchone()[0])
        freelist_count = int(connection.execute("PRAGMA freelist_count").fetchone()[0])
        page_size = int(connection.execute("PRAGMA page_size").fetchone()[0])
        result.update({
            "status": "ok",
            "page_count": page_count,
            "freelist_count": freelist_count,
            "page_size": page_size,
            "reusable_bytes": freelist_count * page_size,
            "reusable_ratio": round(freelist_count / page_count, 6) if page_count else 0.0,
        })
    except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
        result.update({"status": "unavailable", "error_type": type(exc).__name__})
    finally:
        if connection is not None:
            connection.close()
    return result


def _disk_snapshot(path: Path) -> dict[str, Any]:
    try:
        usage = shutil.disk_usage(path)
        return {
            "status": "ok",
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
            "used_ratio": round(usage.used / usage.total, 4) if usage.total else None,
        }
    except OSError as exc:
        return {"status": "unavailable", "error_type": type(exc).__name__}


def _storage_growth_snapshot(
    current: dict[str, Any],
    starting_snapshot: dict[str, Any] | None,
    *,
    duration_seconds: float | None,
) -> dict[str, Any]:
    """Project short-term SQLite growth from one completed cycle.

    This is telemetry only. It never triggers deletion or compaction, and a
    missing start sample remains an honest unavailable result.
    """
    previous = ((starting_snapshot or {}).get("sqlite") or {})
    if not previous or duration_seconds is None or duration_seconds <= 0:
        return {
            "growth_bytes": None,
            "projected_24h_bytes": None,
            "projected_days_to_budget": None,
            "growth_status": "unavailable",
        }
    current_bytes = int(current.get("db_bytes") or 0) + int(current.get("wal_bytes") or 0)
    previous_bytes = int(previous.get("db_bytes") or 0) + int(previous.get("wal_bytes") or 0)
    growth_bytes = current_bytes - previous_bytes
    projected_24h = int(round(growth_bytes * 86400.0 / float(duration_seconds)))
    budget = int(current.get("storage_budget_bytes") or 0)
    remaining = max(0, budget - current_bytes)
    days_to_budget = (
        round(remaining / projected_24h, 2)
        if projected_24h > 0 and budget > 0
        else None
    )
    status = "warn" if (
        projected_24h >= 256 * 1024 * 1024
        or (days_to_budget is not None and days_to_budget < 14)
    ) else "ok"
    return {
        "growth_bytes": growth_bytes,
        "projected_24h_bytes": projected_24h,
        "projected_days_to_budget": days_to_budget,
        "growth_status": status,
    }


def _parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _retention_snapshot(
    outcome: dict[str, Any] | None,
    state_path: str | Path | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    outcome = outcome or {}
    state: dict[str, Any] = {}
    if state_path:
        try:
            loaded = json.loads(Path(state_path).read_text(encoding="utf-8"))
            state = loaded if isinstance(loaded, dict) else {}
        except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
            pass
    completed_at = outcome.get("completed_at") or state.get("completed_at")
    completed_dt = _parse_utc_datetime(completed_at)
    stored_age = (
        outcome.get("last_success_age_hours")
        if outcome.get("last_success_age_hours") is not None
        else state.get("last_success_age_hours")
    )
    last_success_age = stored_age
    if completed_dt is not None:
        observed_at = now or datetime.now(timezone.utc)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        else:
            observed_at = observed_at.astimezone(timezone.utc)
        last_success_age = round(
            max(0.0, (observed_at - completed_dt).total_seconds()) / 3600,
            3,
        )
    return {
        "status": outcome.get("status"),
        "reason": outcome.get("reason"),
        "next_due_at": outcome.get("next_due_at"),
        "completed_at": completed_at,
        "consecutive_deferrals": int(
            outcome.get("consecutive_deferrals") or state.get("consecutive_deferrals") or 0
        ),
        "total_deferrals": int(outcome.get("total_deferrals") or state.get("total_deferrals") or 0),
        "first_deferred_at": outcome.get("first_deferred_at") or state.get("first_deferred_at"),
        "last_deferred_at": state.get("last_deferred_at"),
        "last_success_age_hours": last_success_age,
    }


def collect_resource_snapshot(
    *,
    db_path: str | Path,
    out_dir: str | Path,
    storage_budget_bytes: int = DEFAULT_STORAGE_BUDGET_BYTES,
    cycle_interval_seconds: float | None = None,
    cycle_duration_seconds: float | None = None,
    starting_snapshot: dict[str, Any] | None = None,
    retention_outcome: dict[str, Any] | None = None,
    retention_state_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return cheap, fail-open VPS telemetry for one cycle boundary."""
    try:
        system = _system_memory_snapshot()
        start_swap = ((starting_snapshot or {}).get("system") or {}).get("swap_used_bytes")
        current_swap = system.get("swap_used_bytes")
        duration = float(cycle_duration_seconds) if cycle_duration_seconds is not None else None
        interval = float(cycle_interval_seconds) if cycle_interval_seconds is not None else None
        sqlite = sqlite_storage_snapshot(
            db_path,
            storage_budget_bytes=storage_budget_bytes,
        )
        sqlite.update(_storage_growth_snapshot(
            sqlite,
            starting_snapshot,
            duration_seconds=duration,
        ))
        return {
            "status": "ok",
            "captured_at": utc_now(),
            "process": process_memory_snapshot(),
            "system": {
                **system,
                "swap_delta_bytes": (
                    current_swap - start_swap
                    if current_swap is not None and start_swap is not None
                    else None
                ),
            },
            "sqlite": sqlite,
            "disk": {
                "root": _disk_snapshot(Path("/")),
                "out": _disk_snapshot(Path(out_dir)),
            },
            "cycle": {
                "interval_seconds": interval,
                "duration_seconds": duration,
                "headroom_seconds": (
                    round(interval - duration, 3)
                    if interval is not None and duration is not None
                    else None
                ),
                "over_interval": bool(duration > interval)
                if interval is not None and duration is not None
                else None,
            },
            "retention": _retention_snapshot(retention_outcome, retention_state_path),
        }
    except Exception as exc:
        return {"status": "unavailable", "error_type": type(exc).__name__, "captured_at": utc_now()}


class CycleTelemetry:
    """Maintains an atomic latest record and an fsynced append-only history."""

    def __init__(self, operator_dir: str | Path) -> None:
        self.operator_dir = Path(operator_dir)
        self.operator_dir.mkdir(parents=True, exist_ok=True)
        self.latest_path = self.operator_dir / "production_cycle_latest.json"
        self.history_path = self.operator_dir / "production_cycle_history.jsonl"

    def _write_latest(self, record: dict[str, Any]) -> None:
        temporary = self.latest_path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(_redact(record), handle, ensure_ascii=False, default=str, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, self.latest_path)
        _fsync_directory(self.operator_dir)

    def _append_history(self, record: dict[str, Any]) -> None:
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(_redact(record), ensure_ascii=False, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def record(self, record: dict[str, Any], *, append: bool = True) -> dict[str, Any]:
        result = dict(record)
        result["updated_at"] = utc_now()
        self._write_latest(result)
        if append:
            self._append_history(result)
        return result

    def start(self, record: dict[str, Any]) -> dict[str, Any]:
        payload = {**record, "status": "running", "ended_at": None}
        return self.record(payload)

    def heartbeat(self, record: dict[str, Any], stage: str) -> dict[str, Any]:
        payload = {**record, "status": "running", "stage": stage}
        return self.record(payload)

    def finish(self, record: dict[str, Any], *, status: str = "published") -> dict[str, Any]:
        return self.record({**record, "status": status, "ended_at": utc_now()})
