"""Cross-process PMN lock with verifiable ownership and safe stale recovery."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_out_dir

_LOCK_FILENAME = "pmn.lock"


def _lock_path() -> Path:
    return get_out_dir() / _LOCK_FILENAME


def _boot_id() -> str | None:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _process_start_ticks(pid: int) -> str | None:
    try:
        # Field 22 of /proc/<pid>/stat is stable across PID reuse within a boot.
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        return fields[19] if len(fields) > 19 else None
    except (OSError, IndexError):
        return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_lock(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw:
        return None
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
        # A bare integer is valid JSON as well as the legacy lock format.
        if isinstance(value, int):
            return {"schema_version": 0, "pid": value}
        return None
    except json.JSONDecodeError:
        try:
            # Compatibility with the deployed PID-only lock format.
            return {"schema_version": 0, "pid": int(raw)}
        except ValueError:
            return None


def _owner_alive(owner: dict[str, Any] | None) -> bool:
    if not owner:
        return False
    try:
        pid = int(owner.get("pid") or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        # On Windows ``os.kill(pid, 0)`` calls TerminateProcess instead of the
        # Unix existence probe. Use a query-only process handle so local QA can
        # never kill the lock owner it is checking.
        import ctypes

        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(
            process_query_limited_information,
            False,
            pid,
        )
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    if int(owner.get("schema_version") or 0) < 1:
        return True
    expected_boot = str(owner.get("boot_id") or "")
    expected_start = str(owner.get("process_start_ticks") or "")
    return bool(
        expected_boot
        and expected_start
        and expected_boot == (_boot_id() or "")
        and expected_start == (_process_start_ticks(pid) or "")
    )


def _write_lock(fd: int, *, cycle_id: str | None = None, command: str = "production_cycle") -> None:
    owner = {
        "schema_version": 1,
        "pid": os.getpid(),
        "boot_id": _boot_id(),
        "process_start_ticks": _process_start_ticks(os.getpid()),
        "cycle_id": cycle_id,
        "command": command,
        "created_at": _utc_now(),
        "heartbeat_at": _utc_now(),
    }
    os.write(fd, json.dumps(owner, separators=(",", ":")).encode("utf-8"))
    os.fsync(fd)


def acquire_lock(*, wait_seconds: float = 0.0, poll_seconds: float = 2.0, cycle_id: str | None = None) -> bool:
    """Acquire the shared lock atomically without trusting lock age alone."""
    path = _lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            try:
                _write_lock(fd, cycle_id=cycle_id)
            finally:
                os.close(fd)
            return True
        except FileExistsError:
            owner = _read_lock(path)
            if not _owner_alive(owner):
                try:
                    # Recheck immediately before recovery to avoid racing a new owner.
                    if not _owner_alive(_read_lock(path)):
                        path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
        except OSError:
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(max(0.1, poll_seconds))


def heartbeat_lock() -> bool:
    """Refresh the lock heartbeat only when the current process owns it."""
    path = _lock_path()
    owner = _read_lock(path)
    if not owner or int(owner.get("pid") or 0) != os.getpid():
        return False
    owner["heartbeat_at"] = _utc_now()
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(owner, separators=(",", ":")), encoding="utf-8")
        os.replace(temporary, path)
        return True
    except OSError:
        temporary.unlink(missing_ok=True)
        return False


def release_lock() -> None:
    """Release the lock only when the current process is the recorded owner."""
    path = _lock_path()
    owner = _read_lock(path)
    try:
        if owner and int(owner.get("pid") or 0) == os.getpid():
            path.unlink(missing_ok=True)
    except OSError:
        pass
