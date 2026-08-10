"""Per-loop Hermes/AI memory ledgers for PMN runtime stages.

These files are not model memory. They are small, durable Markdown ledgers that
let the next cycle/operator see what each stage did, what failed, and what the
quality gate learned. They satisfy the owner requirement that AI-used loops keep
an MD trail and read it before the next pass.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..orchestrator.config import get_out_dir

_STAGE_META = {
    "stage_03_motion_direction": "Stage 3 — movement detection / motion direction",
    "stage_04_heisenberg_evidence": "Stage 4 — Heisenberg long-window evidence",
    "stage_05_event_packets": "Stage 5 — event grouping and story candidates",
    "stage_06_scoring_routing": "Stage 6 — scoring, ranking, routing, surface placement",
    "stage_07_08_context_writing": "Stages 7–8 — research context before headline/story writing",
    "stage_09_public_qa": "Stage 9 — public QA and quality gate",
    "stage_10_publish_autonomy": "Stage 10 — publish/autonomy decision",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _docs_dir(config: dict[str, Any] | None = None) -> Path:
    # Keep ledgers in the repo docs tree, even when PMN_OUT_DIR points to out/.
    base = Path(__file__).resolve().parent.parent.parent
    return base / "docs" / "pmn_loop_memory"


def _path(stage_key: str, config: dict[str, Any] | None = None) -> Path:
    return _docs_dir(config) / f"{stage_key}.md"


def read_loop_memory(stage_key: str, config: dict[str, Any] | None = None) -> str:
    path = _path(stage_key, config)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def update_loop_memory(
    stage_key: str,
    result: dict[str, Any] | None = None,
    *,
    config: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    """Append a compact cycle note to the stage ledger and return metadata."""
    title = _STAGE_META.get(stage_key, stage_key.replace("_", " ").title())
    path = _path(stage_key, config)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = read_loop_memory(stage_key, config)
    result = result or {}
    notes = notes or []
    header = ""
    if not previous.strip():
        header = (
            f"# {title}\n\n"
            "Purpose: keep the PMN/Hermes loop state explicit between cycles. "
            "Each entry records what the loop saw, what it changed or refused, "
            "and what the next cycle must remember.\n\n"
        )
    compact = json.dumps(result, ensure_ascii=False, default=str, indent=2)
    if len(compact) > 1800:
        compact = compact[:1800] + "\n... truncated ..."
    note_text = "\n".join(f"- {note}" for note in notes) if notes else "- none"
    entry = (
        f"\n## Cycle note — {_now()}\n\n"
        f"### Operator notes\n{note_text}\n\n"
        f"### Structured result\n```json\n{compact}\n```\n"
    )
    path.write_text(header + previous + entry, encoding="utf-8")
    return {"stage": stage_key, "path": str(path), "bytes": path.stat().st_size}


def write_cycle_loop_memories(results: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write/update all Hermes-relevant loop ledgers after a cycle."""
    mappings = {
        "stage_03_motion_direction": ("detect", ["Python found movement; Hermes/rules use this as the first editorial angle source."]),
        "stage_04_heisenberg_evidence": ("detect_heisenberg_long", ["Long-window evidence is evidence quality, not writing copy."]),
        "stage_05_event_packets": ("event_thinking", ["Markets should be read inside events when event metadata exists."]),
        "stage_06_scoring_routing": ("engine", ["Routing is an editorial decision; Python candidates should not own placement alone."]),
        "stage_07_08_context_writing": ("publish_frontend", ["Research/article context must be built before final headline/body selection."]),
        "stage_09_public_qa": ("public_qa", ["Public QA owns final pass/fail and must stay stricter than the publisher."]),
        "stage_10_publish_autonomy": ("daily_operator_report", ["Publishing should expose whether AI/Hermes or deterministic fallback owned the decision."]),
    }
    written: dict[str, Any] = {}
    for stage, (result_key, notes) in mappings.items():
        try:
            written[stage] = update_loop_memory(stage, results.get(result_key) or {}, config=config, notes=notes)
        except Exception as exc:  # never fail a production cycle for docs
            written[stage] = {"stage": stage, "error": str(exc)}
    return written
