"""Low-cost PMN runtime heartbeat for the always-on VPS.

This intentionally makes no collector, Heisenberg, or LLM calls. It only checks
whether the existing hourly publisher and its reports are still fresh enough to
serve a trustworthy public product.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..orchestrator.config import get_out_dir, load_config
from ..orchestrator.config import get_db_path
from ..publish.atomic import write_json_atomic
from ..storage.db import init_db
from .operations_tracker import write_operations_status


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        raw = str(value).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(raw)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _artifact_check(path: Path, max_age_seconds: int, now: datetime) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "status": "missing"}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {"path": str(path), "status": "invalid"}
    timestamp = _parse_timestamp(payload.get("generatedAt") or payload.get("generated_at") or payload.get("checked_at"))
    if not timestamp:
        timestamp = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    age = max(0, int((now - timestamp).total_seconds()))
    return {
        "path": str(path),
        "status": "healthy" if age <= max_age_seconds else "stale",
        "age_seconds": age,
        "timestamp": timestamp.isoformat(),
    }


def _systemd_active(unit: str) -> str:
    try:
        result = subprocess.run(
            ["systemctl", "is-active", unit],
            check=False,
            capture_output=True,
            text=True,
            timeout=8,
        )
        return result.stdout.strip() or "inactive"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def build_heartbeat(out_dir: Path, now: datetime | None = None, timer_status: str | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    checks = {
        "frontend": _artifact_check(out_dir / "frontend" / "v2" / "home.json", 2 * 3600, now),
        "component_health": _artifact_check(out_dir / "operator" / "component_health_latest.json", 2 * 3600, now),
        "coverage": _artifact_check(out_dir / "operator" / "window_coverage_latest.json", 26 * 3600, now),
        "cycle_timer": {"status": timer_status or _systemd_active("pmn-cycle.timer")},
    }
    allowed = {"frontend": {"healthy"}, "component_health": {"healthy"}, "coverage": {"healthy", "missing"}, "cycle_timer": {"active", "unknown"}}
    degraded = [name for name, check in checks.items() if check.get("status") not in allowed[name]]
    # Coverage is optional on a clean deployment but other artifacts are not.
    required_bad = [name for name in ("frontend", "component_health", "cycle_timer") if checks[name].get("status") not in {"healthy", "active", "unknown"}]
    return {
        "checkedAt": now.isoformat().replace("+00:00", "Z"),
        "status": "degraded" if required_bad else "healthy",
        "checks": checks,
        "risks": required_bad,
        "degradedChecks": degraded,
    }


def main() -> int:
    config = load_config()
    out_dir = get_out_dir(config)
    report = build_heartbeat(out_dir)
    write_json_atomic(out_dir / "operator" / "heartbeat_latest.json", report)
    conn = init_db(get_db_path(config))
    try:
        write_operations_status(conn, out_dir)
    finally:
        conn.close()
    print(json.dumps(report, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
