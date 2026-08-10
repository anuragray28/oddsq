"""Candidate-edition staging and atomic release promotion.

The hourly pipeline may update the database while it works, but public files
must remain immutable until the complete candidate passes QA.  Every generated
web artifact therefore lives under one release directory and nginx follows a
single ``out/current`` symlink.  Replacing that symlink is the publication
transaction.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .atomic import write_json_atomic


REQUIRED_PUBLIC_PATHS = (
    Path("frontend/v2/home.json"),
    Path("frontend/v2/signals.json"),
    Path("frontend/v2/live-moves.json"),
    Path("api/v1/signals.json"),
    Path("api/v1/live-moves.json"),
    Path("api/v1/health.json"),
    Path("data.json"),
)


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_edition_id(value: str) -> str:
    clean = "".join(ch for ch in str(value) if ch.isalnum() or ch in {"-", "_"})
    if not clean or clean != str(value):
        raise ValueError("edition_id must contain only letters, digits, '-' and '_'")
    return clean


def prepare_candidate(out_root: str | Path, edition_id: str) -> Path:
    """Create an empty candidate directory without touching ``current``."""
    root = Path(out_root)
    identifier = _safe_edition_id(edition_id)
    candidate = root / "candidates" / identifier
    if candidate.exists() or candidate.is_symlink():
        raise FileExistsError(f"candidate already exists: {candidate}")
    candidate.mkdir(parents=True, mode=0o755)
    return candidate


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_candidate(
    candidate: str | Path,
    *,
    required_paths: Iterable[Path] = REQUIRED_PUBLIC_PATHS,
) -> dict[str, Any]:
    """Validate required files and every JSON payload in a candidate."""
    root = Path(candidate)
    if not root.is_dir() or root.is_symlink():
        raise RuntimeError(f"candidate is not a real directory: {root}")

    missing = [str(relative) for relative in required_paths if not (root / relative).is_file()]
    if missing:
        raise RuntimeError(f"candidate_missing_required_files:{','.join(missing)}")

    files: list[dict[str, Any]] = []
    json_files = 0
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        if path.is_symlink():
            raise RuntimeError(f"candidate_contains_symlink:{path.relative_to(root)}")
        relative = path.relative_to(root)
        if path.suffix.lower() == ".json":
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise RuntimeError(f"candidate_invalid_json:{relative}:{exc}") from exc
            json_files += 1
        files.append({
            "path": relative.as_posix(),
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
        })

    if not files:
        raise RuntimeError("candidate_has_no_files")
    return {
        "file_count": len(files),
        "json_file_count": json_files,
        "total_bytes": sum(int(item["bytes"]) for item in files),
        "files": files,
    }


def finalize_candidate(
    candidate: str | Path,
    edition_id: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write a content manifest after the candidate passes structural checks."""
    root = Path(candidate)
    identifier = _safe_edition_id(edition_id)
    validation = validate_candidate(root)
    manifest = {
        "edition_id": identifier,
        "created_at": _utc(),
        "status": "validated_candidate",
        "validation": validation,
        "metadata": metadata or {},
    }
    write_json_atomic(root / "MANIFEST.json", manifest)
    return manifest


def current_release(out_root: str | Path) -> Path | None:
    """Return the resolved current release, or ``None`` before migration."""
    root = Path(out_root)
    pointer = root / "current"
    if not pointer.is_symlink():
        return None
    resolved = pointer.resolve(strict=False)
    releases = (root / "releases").resolve(strict=False)
    try:
        resolved.relative_to(releases)
    except ValueError as exc:
        raise RuntimeError(f"current_pointer_escapes_release_root:{resolved}") from exc
    return resolved


def _fsync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def set_current_release(out_root: str | Path, release: str | Path) -> Path | None:
    """Atomically point ``out/current`` at one validated release directory."""
    root = Path(out_root)
    releases_root = root / "releases"
    release_path = Path(release).resolve(strict=True)
    releases_resolved = releases_root.resolve(strict=True)
    try:
        release_path.relative_to(releases_resolved)
    except ValueError as exc:
        raise RuntimeError(f"release_outside_release_root:{release_path}") from exc

    previous = current_release(root)
    pointer = root / "current"
    if pointer.exists() and not pointer.is_symlink() and os.name != "nt":
        raise RuntimeError(f"current_pointer_is_not_symlink:{pointer}")

    temporary = root / f".current-{uuid.uuid4().hex}"
    relative_target = Path("releases") / release_path.name
    try:
        try:
            temporary.symlink_to(relative_target, target_is_directory=True)
            os.replace(temporary, pointer)
        except OSError:
            if os.name == "nt":
                if pointer.exists():
                    if pointer.is_dir():
                        shutil.rmtree(pointer)
                    else:
                        pointer.unlink()
                shutil.copytree(release_path, pointer, dirs_exist_ok=True)
            else:
                raise
        _fsync_directory(root)
    finally:
        if temporary.exists() or temporary.is_symlink():
            temporary.unlink(missing_ok=True)
    return previous


def promote_candidate(
    out_root: str | Path,
    candidate: str | Path,
    edition_id: str,
    *,
    retain: int = 4,
) -> tuple[Path, Path | None]:
    """Move a validated candidate into releases and atomically publish it."""
    root = Path(out_root)
    identifier = _safe_edition_id(edition_id)
    candidate_path = Path(candidate)
    expected_candidate = root / "candidates" / identifier
    if candidate_path.resolve(strict=True) != expected_candidate.resolve(strict=True):
        raise RuntimeError("candidate_path_does_not_match_edition")
    if not (candidate_path / "MANIFEST.json").is_file():
        raise RuntimeError("candidate_manifest_missing")

    # Revalidate immediately before the rename so QA cannot approve one tree
    # and promote a subsequently damaged tree.
    validate_candidate(candidate_path)
    release = root / "releases" / identifier
    release.parent.mkdir(parents=True, exist_ok=True)
    if release.exists() or release.is_symlink():
        raise FileExistsError(f"release already exists: {release}")
    os.replace(candidate_path, release)
    _fsync_directory(release.parent)

    previous = set_current_release(root, release)
    manifest_path = release / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["status"] = "published"
    manifest["published_at"] = _utc()
    manifest["previous_release"] = str(previous) if previous else None
    write_json_atomic(manifest_path, manifest)
    prune_releases(root, retain=retain)
    return release, previous


def prune_releases(out_root: str | Path, *, retain: int = 4) -> list[Path]:
    """Bound old immutable releases while always preserving ``current``."""
    root = Path(out_root)
    current = current_release(root)
    releases_root = root / "releases"
    releases = sorted(
        (path for path in releases_root.iterdir() if path.is_dir() and not path.is_symlink()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ) if releases_root.exists() else []
    keep = {path.resolve(strict=False) for path in releases[: max(1, retain)]}
    if current:
        keep.add(current.resolve(strict=False))
    removed: list[Path] = []
    for release in releases:
        if release.resolve(strict=False) not in keep:
            shutil.rmtree(release)
            removed.append(release)
    return removed


def prune_candidates(out_root: str | Path, *, retain: int = 4, preserve: Iterable[Any] | None = None) -> list[Path]:
    """Prune old candidate build directories while preserving active candidate."""
    root = Path(out_root)
    candidates_root = root / "candidates"
    if not candidates_root.exists():
        return []
    preserve_set = set()
    if preserve:
        for item in preserve:
            if item:
                preserve_set.add(Path(item).resolve(strict=False))
    candidates = sorted(
        (path for path in candidates_root.iterdir() if path.is_dir()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    # Preserved candidates are safety-critical and consume retention slots
    # before ordinary newest-first retention is applied.
    keep: set[Path] = {
        cand.resolve(strict=False)
        for cand in candidates
        if cand.resolve(strict=False) in preserve_set
    }
    for cand in candidates:
        if len(keep) >= max(1, retain):
            break
        keep.add(cand.resolve(strict=False))
    removed: list[Path] = []
    for cand in candidates:
        if cand.resolve(strict=False) not in keep:
            shutil.rmtree(cand, ignore_errors=True)
            removed.append(cand)
    return removed


def prune_validation_databases(out_root: str | Path, *, retain: int = 4, max_age_hours: float | None = None) -> list[Path]:
    """Prune temporary validation databases older than max_age_hours or retain count."""
    root = Path(out_root)
    operator_root = root / "operator"
    validation_roots = [operator_root / "validation-db", root / "validation-db"]
    if operator_root.exists():
        validation_roots.append(operator_root)
    if not any(path.exists() for path in validation_roots):
        return []
    now = time.time()
    val_db_set = {
        path.resolve(strict=False)
        for validation_root in validation_roots
        if validation_root.exists()
        for path in validation_root.glob("*.db")
        if path.is_file()
    }
    val_dbs = sorted(
        (Path(path) for path in val_db_set),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    removed: list[Path] = []
    for idx, db in enumerate(val_dbs):
        mtime = db.stat().st_mtime
        age_hours = (now - mtime) / 3600.0
        should_remove = False
        if idx >= max(1, retain):
            should_remove = True
        if max_age_hours is not None and age_hours > max_age_hours:
            should_remove = True
        if should_remove:
            try:
                db.unlink(missing_ok=True)
                removed.append(db)
            except Exception:
                pass
    return removed


def rollback_release(out_root: str | Path, edition_id: str) -> tuple[Path, Path | None]:
    """Atomically restore a retained immutable release."""
    root = Path(out_root)
    target = root / "releases" / _safe_edition_id(edition_id)
    if not (target / "MANIFEST.json").is_file():
        raise RuntimeError(f"rollback_release_not_valid:{target}")
    previous = set_current_release(root, target)
    return target, previous


def bootstrap_legacy_release(repo_root: str | Path, out_root: str | Path, edition_id: str) -> Path:
    """Capture pre-migration live files and establish the first current pointer."""
    root = Path(repo_root)
    out = Path(out_root)
    existing = current_release(out)
    if existing:
        return existing
    identifier = _safe_edition_id(edition_id)
    release = out / "releases" / identifier
    if release.exists():
        raise FileExistsError(f"bootstrap release already exists: {release}")
    release.mkdir(parents=True, mode=0o755)

    sources = (
        (out / "frontend" / "v2", release / "frontend" / "v2"),
        (out / "api" / "v1", release / "api" / "v1"),
        (out / "data.json", release / "data.json"),
        (out / "social" / "cards", release / "social" / "cards"),
        (root / "stories", release / "stories"),
    )
    for source, destination in sources:
        if not source.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, destination, dirs_exist_ok=True)
        else:
            shutil.copy2(source, destination)

    files = [path for path in release.rglob("*") if path.is_file()]
    manifest = {
        "edition_id": identifier,
        "created_at": _utc(),
        "status": "bootstrap_last_known_good",
        "file_count": len(files),
        "note": "Captured before switching nginx to the atomic release pointer.",
    }
    write_json_atomic(release / "MANIFEST.json", manifest)
    set_current_release(out, release)
    return release
