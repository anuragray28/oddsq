"""Import historical JSON/JSONL/CSV into SQLite with dry-run + dedup.

Supports:
  - JSON array files
  - JSONL files (one JSON object per line)
  - CSV files with standard column mapping
"""

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

from ..storage.db import init_db, utc_now
from ..storage.snapshots import normalize_storage_record, write_market_snapshot


def detect_format(path: str | Path) -> str:
    """Detect file format from extension and content."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".csv":
        return "csv"
    if ext == ".jsonl":
        return "jsonl"
    # Peek at content for json array vs jsonl
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        first = f.read(10).strip()
    if first.startswith("["):
        return "json"
    return "jsonl"


def load_items(path: str | Path, fmt: str | None = None) -> list[dict[str, Any]]:
    """Load items from a file regardless of format."""
    p = Path(path)
    fmt = fmt or detect_format(p)

    if fmt == "csv":
        return _load_csv(p)
    if fmt == "jsonl":
        return _load_jsonl(p)
    return _load_json(p)


def _load_json(path: Path) -> list[dict[str, Any]]:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        # Heuristic: look for array values
        for v in data.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
        return [data]
    return []


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    items = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items


def _load_csv(path: Path) -> list[dict[str, Any]]:
    items = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for row in reader:
            items.append(dict(row))
    return items


def import_snapshots(
    db_path: str | Path | None,
    file_paths: list[str | Path],
    observed_at: str | None = None,
    dry_run: bool = False,
    skip_on_error: bool = True,
) -> dict[str, Any]:
    """Import historical snapshots from files into SQLite.

    Args:
        db_path: SQLite path. None = default.
        file_paths: List of file paths to import.
        observed_at: Override observed_at for all items. None = use item's updatedAt or now.
        dry_run: If True, do not write to DB.
        skip_on_error: If True, skip individual failing items.

    Returns:
        Dict with counts and errors.
    """
    conn = init_db(db_path) if not dry_run else None
    total_items = 0
    imported = 0
    skipped = 0
    errors: list[str] = []

    for fp in file_paths:
        items = load_items(fp)
        total_items += len(items)
        for it in items:
            try:
                obs = observed_at or it.get("updatedAt") or it.get("updated_at") or utc_now()
                if conn:
                    write_market_snapshot(conn, it, observed_at=obs)
                imported += 1
            except Exception as e:
                if skip_on_error:
                    skipped += 1
                    errors.append(f"{fp}: {e}")
                else:
                    raise

    if conn:
        conn.commit()
        conn.close()

    return {
        "total_items": total_items,
        "imported": imported,
        "skipped": skipped,
        "dry_run": dry_run,
        "errors": errors[:20],
    }
