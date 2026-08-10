"""Raw payload archive.

Write raw collector outputs to timestamped files for audit and replay.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..publish.atomic import write_atomic


def _archive_dir() -> Path:
    env = os.environ.get("PMN_ARCHIVE_DIR", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "raw"


def archive_payload(source: str, kind: str, payload: Any, fetched_at: str | None = None) -> Path:
    """Write a raw payload to the archive.

    Path pattern: out/raw/<source>/<YYYY-MM-DD>/<HHMMSS>_<kind>.json
    """
    now = fetched_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    dt = now[:10]  # YYYY-MM-DD
    ts = now[11:19].replace(":", "")  # HHMMSS

    dest = _archive_dir() / source / dt
    dest.mkdir(parents=True, exist_ok=True)

    meta = {
        "source": source,
        "kind": kind,
        "fetched_at": now,
        "count": _count_payload(payload),
        "error": None,
    }
    envelope = {"meta": meta, "payload": payload}

    path = dest / f"{ts}_{kind}.json"
    write_atomic(path, json.dumps(envelope, ensure_ascii=False, default=str, indent=2))
    return path


def archive_error(source: str, kind: str, error: str, fetched_at: str | None = None) -> Path:
    """Write an error envelope to the archive."""
    now = fetched_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    dt = now[:10]
    ts = now[11:19].replace(":", "")

    dest = _archive_dir() / source / dt
    dest.mkdir(parents=True, exist_ok=True)

    envelope = {
        "meta": {
            "source": source,
            "kind": kind,
            "fetched_at": now,
            "count": 0,
            "error": str(error)[:500],
        },
        "payload": None,
    }
    path = dest / f"{ts}_{kind}_error.json"
    write_atomic(path, json.dumps(envelope, ensure_ascii=False, default=str, indent=2))
    return path


def _count_payload(payload: Any) -> int:
    if isinstance(payload, dict):
        total = 0
        for v in payload.values():
            if isinstance(v, list):
                total += len(v)
        return total or 1
    if isinstance(payload, list):
        return len(payload)
    return 1
