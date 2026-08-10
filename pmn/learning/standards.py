from __future__ import annotations

from pathlib import Path
from typing import Any

REQUIRED_STANDARD_SECTIONS = (
    "Purpose",
    "Inputs",
    "Outputs",
    "Required fields",
    "Forbidden outputs",
    "Quality score rubric",
    "Fallback behavior",
    "When to call Hermes",
    "When not to call Hermes",
    "Owner feedback incorporated",
    "Tests that protect the standard",
    "Examples of good output",
    "Examples of bad output",
)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def standards_dir(root: str | Path | None = None) -> Path:
    base = Path(root) if root is not None else repo_root()
    return base / "docs" / "standards"


def list_standard_files(root: str | Path | None = None) -> list[Path]:
    path = standards_dir(root)
    if not path.exists():
        return []
    return sorted(path.glob("*.md"))


def validate_standard_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    missing = [section for section in REQUIRED_STANDARD_SECTIONS if section not in text]
    return {
        "path": str(p),
        "exists": p.exists(),
        "status": "pass" if p.exists() and not missing else "fail",
        "missing_sections": missing,
    }


def validate_all_standards(root: str | Path | None = None, expected_count: int = 16) -> dict[str, Any]:
    files = list_standard_files(root)
    reports = [validate_standard_file(path) for path in files]
    missing_count = max(0, expected_count - len(files))
    failed = [r for r in reports if r["status"] != "pass"]
    return {
        "status": "pass" if not failed and missing_count == 0 else "fail",
        "standards_dir": str(standards_dir(root)),
        "files_found": len(files),
        "expected_count": expected_count,
        "missing_file_count": missing_count,
        "failed_files": failed,
    }
