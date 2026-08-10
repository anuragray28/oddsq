"""Create a simple PMN local backup."""

from __future__ import annotations

import argparse
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def backup(dest: str | Path | None = None, include_raw: bool = False) -> Path:
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    out = Path(dest) if dest else ROOT / "out" / "backups" / f"pmn_backup_{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    for rel in ["pmn.db", "data.json"]:
        src = ROOT / rel
        if src.exists():
            shutil.copy2(src, out / rel)
    for rel in ["stories", "out/api", "out/social", "out/dashboard"]:
        src = ROOT / rel
        if src.exists():
            shutil.copytree(src, out / rel.replace("/", "_"), dirs_exist_ok=True)
    if include_raw and (ROOT / "out" / "raw").exists():
        shutil.copytree(ROOT / "out" / "raw", out / "out_raw", dirs_exist_ok=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Backup PMN local state.")
    parser.add_argument("--dest")
    parser.add_argument("--include-raw", action="store_true")
    args = parser.parse_args()
    print(backup(args.dest, args.include_raw))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
