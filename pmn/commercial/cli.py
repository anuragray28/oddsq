"""Commercial API CLI.

Commands:
    python -m pmn.commercial.cli create-key --name "demo" --tier pro
    python -m pmn.commercial.cli revoke-key <key_id>
    python -m pmn.commercial.cli list-keys
    python -m pmn.commercial.cli usage --key-id key_...
    python -m pmn.commercial.cli usage-summary --days 7
"""

import argparse
import json
import sys
from typing import Any

from ..storage.db import connect, default_db_path
from .auth import create_key, revoke_key, list_keys
from .usage import usage_summary, usage_by_key


def _get_conn():
    return connect(default_db_path())


def cmd_create_key(args) -> int:
    conn = _get_conn()
    try:
        key_id, raw_key = create_key(conn, name=args.name, tier=args.tier)
        conn.commit()
        print(f"Key ID: {key_id}")
        print(f"Raw key: {raw_key}")
        print("Store the raw key now. It will not be shown again.")
        return 0
    finally:
        conn.close()


def cmd_revoke_key(args) -> int:
    conn = _get_conn()
    try:
        ok = revoke_key(conn, args.key_id)
        conn.commit()
        print(f"Revoked {args.key_id}" if ok else f"Key not found: {args.key_id}")
        return 0 if ok else 1
    finally:
        conn.close()


def cmd_list_keys(args) -> int:
    conn = _get_conn()
    try:
        keys = list_keys(conn)
        for k in keys:
            print(f"{k['key_id']} | {k['name']} | {k['tier']} | {k['status']} | {k['created_at']}")
        return 0
    finally:
        conn.close()


def cmd_usage(args) -> int:
    conn = _get_conn()
    try:
        rows = usage_by_key(conn, args.key_id, days=args.days)
        for r in rows:
            print(f"{r['requested_at']} | {r['endpoint']} | {r['status_code']} | {r['latency_ms']}ms")
        return 0
    finally:
        conn.close()


def cmd_usage_summary(args) -> int:
    conn = _get_conn()
    try:
        rows = usage_summary(conn, days=args.days)
        print(json.dumps(rows, ensure_ascii=False, default=str, indent=2))
        return 0
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pmn-commercial", description="PMN commercial API CLI")
    sub = parser.add_subparsers(dest="command")

    p_create = sub.add_parser("create-key", help="Create a new API key")
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--tier", default="free", choices=["free", "pro", "enterprise", "internal"])

    p_revoke = sub.add_parser("revoke-key", help="Revoke an API key")
    p_revoke.add_argument("key_id")

    sub.add_parser("list-keys", help="List API keys")

    p_usage = sub.add_parser("usage", help="Show usage for a key")
    p_usage.add_argument("--key-id", required=True)
    p_usage.add_argument("--days", type=int, default=7)

    p_sum = sub.add_parser("usage-summary", help="Show usage summary")
    p_sum.add_argument("--days", type=int, default=7)

    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1

    cmds = {
        "create-key": cmd_create_key,
        "revoke-key": cmd_revoke_key,
        "list-keys": cmd_list_keys,
        "usage": cmd_usage,
        "usage-summary": cmd_usage_summary,
    }
    return cmds[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
