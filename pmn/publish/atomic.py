"""Atomic file writes: temp + rename to avoid half-written files."""

import os
import tempfile
from pathlib import Path
from typing import Any


def write_atomic(path: str | Path, content: str | bytes, mode: str = "w", file_mode: int = 0o644) -> None:
    """Write content to a temp file, make it web-readable, then rename atomically.

    tempfile.mkstemp intentionally creates files as 0600.  PMN publishes a static
    website, so artifacts must be readable by the web server even if a cycle is
    run manually as root or under a restrictive umask.  Set the mode on the temp
    file before os.replace() so the path is never published as 0600.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = ".tmp"
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=suffix)
    closed = False
    try:
        if mode == "wb":
            if not isinstance(content, bytes):
                raise TypeError("binary writes require bytes content")
            os.write(fd, content)
        else:
            if isinstance(content, bytes):
                os.write(fd, content)
            else:
                os.write(fd, content.encode("utf-8"))
        if hasattr(os, "fchmod"):
            os.fchmod(fd, file_mode)
        os.close(fd)
        closed = True
        os.replace(tmp, path)
        if not hasattr(os, "fchmod"):
            os.chmod(path, file_mode)
    except Exception:
        if not closed:
            os.close(fd)
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json_atomic(path: str | Path, data: Any) -> None:
    """Serialize data to JSON and write atomically."""
    import json
    content = json.dumps(data, ensure_ascii=False, default=str, indent=2)
    write_atomic(path, content)


def write_json_atomic_with_backup(path: str | Path, data: Any, *, backup_suffix: str = ".previous.json") -> None:
    """Atomically write JSON and keep a backup of the previous file, if any.

    Preserves the last-known-good edition so a failed future cycle can be rolled
    back without a broken public payload.
    """
    path = Path(path)
    if path.exists():
        backup_path = path.with_suffix(backup_suffix) if backup_suffix.startswith(".") else path.parent / (path.name + backup_suffix)
        try:
            write_atomic(backup_path, path.read_text(encoding="utf-8"))
        except Exception:
            # Do not block the publish because backup failed.
            pass
    write_json_atomic(path, data)
