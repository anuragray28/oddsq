"""Build a compact SQLite replacement without touching the source database."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--destination", required=True)
    args = parser.parse_args()
    source = Path(args.source).resolve()
    destination = Path(args.destination).resolve()
    if not source.is_file():
        raise SystemExit("source_database_missing")
    if destination.exists():
        raise SystemExit("destination_already_exists")
    if source.parent != destination.parent:
        raise SystemExit("destination_must_share_source_filesystem")
    # VACUUM INTO writes a separate complete database. The source remains intact.
    conn = sqlite3.connect(str(source))
    try:
        quoted = str(destination).replace("'", "''")
        conn.execute(f"VACUUM INTO '{quoted}'")
    finally:
        conn.close()
    verify = sqlite3.connect(f"file:{destination}?mode=ro", uri=True)
    try:
        result = verify.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise SystemExit(f"compact_integrity_failed:{result}")
        print(f"compact_ok bytes={destination.stat().st_size}")
    finally:
        verify.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
