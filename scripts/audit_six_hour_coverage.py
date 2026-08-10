#!/usr/bin/env python3
"""Audit complete six-hour CLOB coverage without mutating the production DB."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.market_intel.lifecycle import run_market_intel_lifecycle
from pmn.orchestrator.config import get_db_path, load_config


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="SQLite database; defaults to active PMN config")
    parser.add_argument("--out-dir", type=Path, required=True, help="Diagnostic output root")
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=0,
        help="Positive diagnostic cap; zero evaluates every prefiltered candidate",
    )
    parser.add_argument("--concurrency", type=int, default=4)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config()
    db_path = (args.db or Path(get_db_path(config))).resolve()
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        with (
            patch("pmn.market_intel.lifecycle._insert_ledger"),
            patch("pmn.market_intel.lifecycle._upsert_scan_state"),
        ):
            report = run_market_intel_lifecycle(
                connection,
                six_hour_max_candidates=args.max_candidates or None,
                six_hour_concurrency=max(1, args.concurrency),
                out_dir=args.out_dir,
            )
    finally:
        connection.close()

    summary = {
        "database": str(db_path),
        "read_only": True,
        "total_active_markets": report.get("total_active_markets"),
        "six_hour": report.get("six_hour"),
        "six_hour_window": (report.get("windows") or {}).get("6h"),
        "heisenberg_requests": report.get("heisenberg_requests"),
        "report_path": report.get("path"),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    selection_complete = bool((report.get("six_hour") or {}).get("selection_complete"))
    return 0 if selection_complete and report.get("heisenberg_requests") == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
