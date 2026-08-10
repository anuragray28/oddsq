"""Fail-fast checks executed by systemd before an OddsQ production cycle."""

from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def fail(reason: str) -> int:
    print(f"preflight_failed:{reason}")
    return 1


def main() -> int:
    if shutil.disk_usage(ROOT).free < 8 * 1024**3:
        return fail("insufficient_disk_free_bytes")
    lock = ROOT / "out" / "pmn.lock"
    if lock.exists():
        from pmn.orchestrator.locks import _owner_alive, _read_lock
        if _owner_alive(_read_lock(lock)):
            return fail("production_lock_held")
    db = ROOT / "pmn-live.db"
    if not db.is_file():
        return fail("database_missing")
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        # `quick_check` walks the complete database. Running it before every
        # hourly cycle pages a multi-gigabyte SQLite file through the 2 GiB
        # VPS, which can stall the production path. Compaction/maintenance
        # performs the full integrity check; the hourly gate only verifies
        # that the schema and core public data are readable.
        conn.execute("PRAGMA query_only = ON")
        conn.execute("PRAGMA schema_version").fetchone()
        conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone()
        conn.execute("SELECT 1 FROM stories LIMIT 1").fetchone()
        conn.close()
    except Exception as exc:
        return fail(f"database_unreadable:{type(exc).__name__}")
    current = ROOT / "out" / "current"
    if not current.is_symlink() or not current.resolve().is_dir():
        return fail("current_release_missing")
    for relative in ("frontend/v2/home.json", "api/v1/signals.json", "data.json"):
        if not (current.resolve() / relative).is_file():
            return fail(f"current_release_missing:{relative}")
    for name in ("pmn.orchestrator.jobs_gen2", "pmn.orchestrator.runner", "pmn.publish.frontend"):
        importlib.import_module(name)
    if os.environ.get("PMN_HEISENBERG_ENABLED", "false").lower() in {"1", "true", "yes"}:
        return fail("heisenberg_must_remain_disabled")
    if os.environ.get("PMN_PUBLISH_SOCIAL", "0").lower() in {"1", "true", "yes"}:
        return fail("social_publishing_must_remain_disabled")
    if not os.environ.get("GOOGLE_API_KEY") and not os.environ.get("GEMINI_API_KEY"):
        return fail("gemini_credential_missing")
    print("preflight_ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
