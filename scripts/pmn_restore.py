"""Restore a PMN backup folder."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def restore(src: str | Path, yes: bool = False) -> None:
    if not yes:
        raise SystemExit("Refusing restore without --yes")
    src_path = Path(src)
    if not src_path.exists():
        raise SystemExit(f"Backup not found: {src_path}")
    safety = ROOT / "out" / "pre_restore_backup"
    safety.mkdir(parents=True, exist_ok=True)
    for rel in ["pmn.db", "data.json"]:
        current = ROOT / rel
        if current.exists():
            shutil.copy2(current, safety / rel)
        backup_file = src_path / rel
        if backup_file.exists():
            shutil.copy2(backup_file, current)
    mappings = {"stories": "stories", "out_api": "out/api", "out_social": "out/social", "out_dashboard": "out/dashboard"}
    for backup_name, target_rel in mappings.items():
        backup_dir = src_path / backup_name
        if backup_dir.exists():
            shutil.copytree(backup_dir, ROOT / target_rel, dirs_exist_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore PMN local state.")
    parser.add_argument("backup")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    restore(args.backup, args.yes)
    print("restore complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
