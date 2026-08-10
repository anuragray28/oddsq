"""Inspect, bootstrap, and roll back OddsQ immutable public editions."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.publish.releases import bootstrap_legacy_release, current_release, rollback_release


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _release_rows(out_root: Path) -> list[dict[str, object]]:
    current = current_release(out_root)
    releases_root = out_root / "releases"
    rows: list[dict[str, object]] = []
    if not releases_root.exists():
        return rows
    for release in sorted(releases_root.iterdir(), reverse=True):
        if not release.is_dir() or release.is_symlink():
            continue
        manifest_path = release / "MANIFEST.json"
        manifest = {}
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = {"status": "invalid_manifest"}
        rows.append({
            "edition_id": release.name,
            "current": bool(current and release.resolve() == current.resolve()),
            "status": manifest.get("status"),
            "created_at": manifest.get("created_at"),
            "published_at": manifest.get("published_at"),
            "path": str(release),
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "bootstrap", "rollback"))
    parser.add_argument("edition_id", nargs="?")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()

    repo_root = args.root.resolve()
    out_root = repo_root / "out"
    if args.command == "bootstrap":
        identifier = args.edition_id or f"bootstrap_{_stamp()}"
        release = bootstrap_legacy_release(repo_root, out_root, identifier)
        print(json.dumps({"status": "ok", "current_release": str(release)}, indent=2))
        return 0
    if args.command == "rollback":
        if not args.edition_id:
            parser.error("rollback requires an edition_id")
        restored, previous = rollback_release(out_root, args.edition_id)
        print(json.dumps({
            "status": "ok",
            "current_release": str(restored),
            "replaced_release": str(previous) if previous else None,
        }, indent=2))
        return 0

    print(json.dumps({
        "current_release": str(current_release(out_root) or ""),
        "releases": _release_rows(out_root),
        "candidates": sorted(
            path.name for path in (out_root / "candidates").iterdir() if path.is_dir()
        ) if (out_root / "candidates").exists() else [],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
