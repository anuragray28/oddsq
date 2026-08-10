"""Persist abnormal retention process exits without touching production data."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import get_out_dir, load_config


def record_exit(
    *,
    service_result: str,
    exit_code: str,
    exit_status: str,
    config: dict | None = None,
) -> dict:
    result = str(service_result or "unknown").strip().lower()
    if result in {"success", "exec-condition"}:
        return {"status": "ignored", "service_result": result}

    config = config or load_config()
    configured_path = config.get("retention_state_path")
    state_path = (
        Path(str(configured_path))
        if configured_path
        else get_out_dir(config) / "operator" / "retention_state.json"
    )
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        state = {}
    if not isinstance(state, dict):
        state = {}

    observed_at = datetime.now(timezone.utc).isoformat()
    state.update({
        "consecutive_process_failures": int(state.get("consecutive_process_failures") or 0) + 1,
        "total_process_failures": int(state.get("total_process_failures") or 0) + 1,
        "last_process_failure": {
            "observed_at": observed_at,
            "service_result": result,
            "exit_code": str(exit_code or ""),
            "exit_status": str(exit_status or ""),
        },
        "last_deferred_at": observed_at,
        "last_deferred_reason": f"retention_process_{result}",
    })
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(state, indent=2))
        handle.flush()
        os.fsync(handle.fileno())
    tmp_path.replace(state_path)
    return {"status": "recorded", "service_result": result, "state_path": str(state_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service-result", default="unknown")
    parser.add_argument("--exit-code", default="")
    parser.add_argument("--exit-status", default="")
    args = parser.parse_args()
    print(json.dumps(record_exit(
        service_result=args.service_result,
        exit_code=args.exit_code,
        exit_status=args.exit_status,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
