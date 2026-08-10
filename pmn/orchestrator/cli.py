"""CLI: run-once, run-forever, health, retention-dry-run.

Preferred entry point:
    python -m pmn.orchestrator.cli run-forever
"""

import argparse
import sys
from typing import Any

from .config import load_config
from .jobs import job_health_snapshot
from .runner import run_once, run_forever
from .retention import run_retention
from .state import load_latest_cycle, save_cycle_result
from .locks import acquire_lock, release_lock
from ..operator.public_qa import run_public_qa
from ..operator.daily_report import write_daily_operator_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pmn-orchestrator", description="PMN backend orchestrator")
    sub = parser.add_subparsers(dest="command")

    p_once = sub.add_parser("run-once", help="Run a single cycle")
    p_once.add_argument("--db", dest="db_path", default=None, help="SQLite DB path")

    p_forever = sub.add_parser("run-forever", help="Run cycles continuously")
    p_forever.add_argument("--db", dest="db_path", default=None, help="SQLite DB path")
    p_forever.add_argument("--interval", type=int, default=None, help="Cycle interval in seconds")

    p_ingest = sub.add_parser(
        "heisenberg-ingest",
        help="Run the background Heisenberg candle ingestion/variation worker once",
    )
    p_ingest.add_argument("--db", dest="db_path", default=None, help="SQLite DB path")
    p_ingest.add_argument("--enqueue", action="store_true", help="Enqueue due per-token candle/compute jobs")
    p_ingest.add_argument("--run-due", action="store_true", help="Run due queue jobs")
    p_ingest.add_argument("--compute", action="store_true", help="Run local compute_variations directly")
    p_ingest.add_argument("--artifacts", action="store_true", help="Write precomputed coverage/live-move artifacts")
    p_ingest.add_argument("--limit", type=int, default=100, help="Max due queue jobs to run")

    sub.add_parser("health", help="Print current health snapshot")
    sub.add_parser("latest", help="Print latest cycle result")
    sub.add_parser("public-qa", help="Run deterministic public homepage QA gate")
    sub.add_parser("frontend-contract", help="Validate static frontend/API artifact contract without running a cycle")
    sub.add_parser("operator-report", help="Write a daily operator report from latest cycle/public QA")

    p_ret = sub.add_parser("retention-dry-run", help="Show what retention would delete")
    p_ret.add_argument("--apply", action="store_true", help="Actually delete (use with caution)")

    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1

    config = load_config()
    if getattr(args, "db_path", None):
        config["db_path"] = args.db_path
    if getattr(args, "interval", None):
        config["cycle_interval_seconds"] = args.interval

    if args.command == "run-once":
        import json
        if not acquire_lock(wait_seconds=900, poll_seconds=5):
            print(json.dumps({"status": "retry_required", "reason": "pmn_lock_wait_timeout"}, ensure_ascii=False, indent=2))
            return 75
        try:
            results = run_once(config)
            save_cycle_result(results)
            print(json.dumps(results, ensure_ascii=False, default=str, indent=2))
        finally:
            release_lock()
        return 0

    if args.command == "run-forever":
        run_forever(config)
        return 0

    if args.command == "heisenberg-ingest":
        import json
        from .config import get_db_path, get_out_dir
        from ..market_intel.heisenberg_ingestion import (
            compute_variations,
            enqueue_due_jobs,
            run_due_jobs,
            write_precomputed_artifacts,
        )
        from ..storage.db import connect, execute_schema

        if not acquire_lock():
            print(json.dumps({"status": "skipped", "reason": "another_pmn_job_is_running"}, ensure_ascii=False, indent=2))
            return 0
        conn = connect(get_db_path(config))
        execute_schema(conn)
        run_all = not (args.enqueue or args.run_due or args.compute or args.artifacts)
        result: dict[str, Any] = {}
        try:
            if run_all or args.enqueue:
                result["enqueue"] = enqueue_due_jobs(conn)
            if run_all or args.run_due:
                result["run_due"] = run_due_jobs(conn, limit=args.limit, out_dir=get_out_dir(config))
            if args.compute:
                result["compute"] = compute_variations(conn)
            if run_all or args.artifacts:
                result["artifacts"] = write_precomputed_artifacts(conn, out_dir=get_out_dir(config))
            conn.commit()
        finally:
            conn.close()
            release_lock()
        print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
        return 0

    if args.command == "health":
        h = job_health_snapshot(config)
        import json
        print(json.dumps(h, ensure_ascii=False, default=str, indent=2))
        return 0

    if args.command == "latest":
        cycle = load_latest_cycle()
        import json
        print(json.dumps(cycle, ensure_ascii=False, default=str, indent=2) if cycle else "No cycle found.")
        return 0

    if args.command == "public-qa":
        qa = run_public_qa()
        import json
        print(json.dumps(qa, ensure_ascii=False, default=str, indent=2))
        return 0

    if args.command == "frontend-contract":
        from ..publish.frontend_contract import validate_frontend_contract
        report = validate_frontend_contract()
        import json
        print(json.dumps(report, ensure_ascii=False, default=str, indent=2))
        return 0 if report.get("status") == "pass" else 1

    if args.command == "operator-report":
        written = write_daily_operator_report()
        import json
        print(json.dumps({k: str(v) for k, v in written.items()}, ensure_ascii=False, indent=2))
        return 0

    if args.command == "retention-dry-run":
        dry_run = not args.apply
        results = run_retention(config, dry_run=dry_run)
        import json
        print(json.dumps(results, ensure_ascii=False, default=str, indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
