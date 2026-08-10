"""PMN environment and backend health checks."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pmn.storage.db import default_db_path, init_db


def check() -> dict:
    checks: list[dict] = []
    warnings: list[str] = []
    errors: list[str] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "status": "ok" if ok else "error", "detail": detail})
        if not ok:
            errors.append(f"{name}: {detail}")

    add("python", sys.version_info >= (3, 11), sys.version.split()[0])

    db_path = default_db_path()
    try:
        conn = init_db(db_path)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        required = {"markets", "market_snapshots", "signals", "stories", "social_posts", "source_health"}
        add("sqlite", required.issubset(tables), f"{db_path}")
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in sorted(required)
        }
        conn.close()
    except Exception as exc:
        counts = {}
        add("sqlite", False, str(exc))

    for rel in ["data.json", "stories", "out"]:
        p = ROOT / rel
        add(rel, p.exists(), str(p))

    optional = {
        "static_api": ROOT / "out" / "api" / "v1" / "signals.json",
        "dashboard": ROOT / "out" / "dashboard" / "state.json",
        "health": ROOT / "out" / "health.json",
    }
    for name, path in optional.items():
        if not path.exists():
            warnings.append(f"{name} not generated yet: {path}")
        checks.append({"name": name, "status": "ok" if path.exists() else "warning", "detail": str(path)})

    status = "ok" if not errors else "error"
    if warnings and status == "ok":
        status = "warning"
    return {"status": status, "checks": checks, "counts": counts, "warnings": warnings, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description="Check PMN local backend readiness.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    args = parser.parse_args()
    result = check()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"PMN doctor: {result['status']}")
        for item in result["checks"]:
            print(f"- {item['name']}: {item['status']} {item.get('detail', '')}")
        for warning in result["warnings"]:
            print(f"warning: {warning}")
        for error in result["errors"]:
            print(f"error: {error}")
    return 0 if result["status"] in {"ok", "warning"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
