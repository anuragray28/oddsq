"""Dataset helpers: load, filter, split training examples.
"""

import json
from pathlib import Path
from typing import Any


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Load a JSONL file into a list of dicts."""
    items = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items


def filter_by_split(examples: list[dict[str, Any]], split: str) -> list[dict[str, Any]]:
    return [ex for ex in examples if ex.get("split") == split]


def filter_by_task(examples: list[dict[str, Any]], task: str) -> list[dict[str, Any]]:
    return [ex for ex in examples if ex.get("task") == task]


def filter_by_seriousness(examples: list[dict[str, Any]], seriousness: str) -> list[dict[str, Any]]:
    return [ex for ex in examples if ex.get("target", {}).get("seriousness") == seriousness]


def stats(examples: list[dict[str, Any]]) -> dict[str, Any]:
    """Return basic stats for a list of examples."""
    splits: dict[str, int] = {}
    tasks: dict[str, int] = {}
    seriousness: dict[str, int] = {}
    for ex in examples:
        s = ex.get("split", "unknown")
        splits[s] = splits.get(s, 0) + 1
        t = ex.get("task", "unknown")
        tasks[t] = tasks.get(t, 0) + 1
        ser = ex.get("target", {}).get("seriousness", "unknown")
        seriousness[ser] = seriousness.get(ser, 0) + 1
    return {
        "total": len(examples),
        "splits": splits,
        "tasks": tasks,
        "seriousness": seriousness,
    }
