"""Run a read-only SQLite integrity check without exposing database content."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--full", action="store_true", help="Run integrity_check instead of quick_check")
    parser.add_argument("--smoke", action="store_true", help="Open read-only and verify schema/table access")
    args = parser.parse_args()

    path = args.database.resolve(strict=True)
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        if args.smoke:
            tables = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            required = {"markets", "market_snapshots", "signals", "stories"}
            missing = sorted(required - tables)
            if missing:
                print(json.dumps({"status": "fail", "missing_tables": missing}))
                return 1
            counts = {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in sorted(required)
            }
            print(json.dumps({"status": "ok", "tables": len(tables), "counts": counts}))
            return 0
        pragma = "integrity_check" if args.full else "quick_check"
        rows = [str(row[0]) for row in connection.execute(f"PRAGMA {pragma}").fetchall()]
    finally:
        connection.close()
    if rows != ["ok"]:
        print("\n".join(rows))
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
