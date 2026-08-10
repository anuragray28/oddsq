"""Run bounded PMN retention only while the production publisher is idle."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import load_config
from pmn.orchestrator.retention import run_retention_if_due


def production_cycle_is_active(*, fail_closed: bool = False) -> bool:
    """Fail closed for every non-terminal systemd publisher state."""
    try:
        result = subprocess.run(
            ["systemctl", "show", "pmn-cycle.service", "--property=ActiveState", "--value"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        # The systemd unit has an ExecCondition too. Outside systemd, do not
        # block a deliberate operator dry run just because systemctl is absent.
        return fail_closed
    state = (result.stdout or "").strip().lower()
    if result.returncode != 0 or not state:
        return fail_closed
    return state in {"activating", "active", "reloading", "deactivating"}


def seconds_until_next_cycle(now: datetime | None = None) -> float:
    """Return conservative headroom to the next hourly wall-clock trigger."""
    observed = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    next_hour = observed.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return max(0.0, (next_hour - observed).total_seconds())


def cached_cycle_guard(cache_seconds: float = 1.0):
    """Avoid spawning systemctl for every SQLite progress callback."""
    last_checked = 0.0
    last_active = False

    def is_active() -> bool:
        nonlocal last_checked, last_active
        observed = time.monotonic()
        if observed - last_checked >= cache_seconds:
            last_active = production_cycle_is_active(fail_closed=True)
            last_checked = observed
        return last_active

    return is_active


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Report candidates without modifying storage")
    parser.add_argument(
        "--pre-cycle",
        action="store_true",
        help="Run one bounded catch-up pass before the production process starts",
    )
    args = parser.parse_args()
    if not args.pre_cycle and production_cycle_is_active():
        print(json.dumps({"status": "skipped", "reason": "production_cycle_active"}, sort_keys=True))
        return 0
    config = load_config()
    if args.pre_cycle:
        # This process is an ExecStartPre of pmn-cycle.service, so systemd
        # reports that unit as activating even though the memory-heavy cycle
        # has not started. The retention engine already owns a hard 45-second
        # deadline; do not let the unit's own state cancel this safe window.
        config["_retention_seconds_until_cycle"] = lambda: 180.0
    else:
        config["_retention_should_stop"] = cached_cycle_guard()
        config["_retention_seconds_until_cycle"] = seconds_until_next_cycle
    try:
        result = run_retention_if_due(config, dry_run=args.dry_run)
    except Exception as exc:
        if not args.pre_cycle:
            raise
        # Retention must never prevent a production cycle from launching.
        result = {
            "status": "deferred",
            "reason": "pre_cycle_retention_error",
            "error_type": type(exc).__name__,
        }
    print(json.dumps(result, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
