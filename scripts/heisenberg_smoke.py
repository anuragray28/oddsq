#!/usr/bin/env python3
"""Safe Heisenberg availability smoke test for PMN.

Prints token presence as booleans only. It never prints token values and it does
not query the full market catalog. Use before enabling long-window publishing in
systemd.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pmn.history.provider import HeisenbergHistoryProvider
from pmn.storage.db import connect


def main() -> int:
    db_path = os.environ.get("PMN_DB_PATH") or "pmn-live.db"
    token_present = bool(os.environ.get("HEISENBERG_API_TOKEN"))
    key_present = bool(os.environ.get("HEISENBERG_API_KEY"))
    print(f"heisenberg_api_token_present={token_present}")
    print(f"heisenberg_api_key_present={key_present}")
    try:
        conn = connect(db_path)
    except sqlite3.Error as exc:
        print(f"db_open_error={type(exc).__name__}: {exc}")
        return 2
    try:
        provider = HeisenbergHistoryProvider()
        available = bool(provider.is_available())
        print(f"heisenberg_external_available={available}")
        if not available:
            print("result=unavailable")
            return 1
        row = conn.execute(
            """
            SELECT m.market_id, m.source
            FROM markets m
            WHERE lower(m.source) LIKE '%poly%' AND m.status = 'active'
            ORDER BY m.last_seen_at DESC
            LIMIT 1
            """
        ).fetchone()
        if not row:
            print("result=available_no_polymarket_market_to_probe")
            return 0
        move = provider.get_window_move(str(row["market_id"]), str(row["source"]), "3d")
        print(f"probe_market_id={row['market_id']}")
        print(f"probe_returned_move={bool(move and not move.get('unavailable'))}")
        print("result=ok")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
