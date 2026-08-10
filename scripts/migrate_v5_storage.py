"""Apply and verify the additive OddsQ V5 SQLite hot-state schema."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.storage.db import init_db


REQUIRED_INDEXES = {
    "idx_market_current_observed",
    "idx_market_current_source",
    "idx_snapshots_market_observed",
    "idx_markets_event_id",
    "idx_markets_event_slug",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()

    database = args.database.resolve(strict=True)
    started = time.perf_counter()
    connection = init_db(database)
    try:
        table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='market_current_state'"
        ).fetchone()
        indexes = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            ).fetchall()
        }
        missing_indexes = sorted(REQUIRED_INDEXES - indexes)
        rows = int(connection.execute("SELECT COUNT(*) FROM market_current_state").fetchone()[0]) if table else 0
    finally:
        connection.close()

    report = {
        "status": "ok" if table and not missing_indexes else "fail",
        "database": str(database),
        "market_current_state": bool(table),
        "market_current_state_rows": rows,
        "missing_indexes": missing_indexes,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "destructive_changes": False,
    }
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
