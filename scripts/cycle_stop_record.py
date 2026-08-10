"""Record an externally stopped cycle when Python cannot run its exception path."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.operator.cycle_telemetry import CycleTelemetry, utc_now


def main() -> int:
    latest = ROOT / "out" / "operator" / "production_cycle_latest.json"
    if not latest.is_file():
        return 0
    try:
        record = json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return 0
    if record.get("status") != "running":
        return 0
    CycleTelemetry(latest.parent).finish({
        **record,
        "status": "aborted",
        "publication": "retained_last_known_good",
        "failure_type": "systemd_stop",
        "failure_reason": os.environ.get("SERVICE_RESULT", "service_stopped"),
        "ended_at": utc_now(),
    }, status="aborted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
