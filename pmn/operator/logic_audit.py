from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

GENERIC_COPY_MARKERS = (
    "reprices on prediction markets",
    "draws fresh prediction-market interest",
    "shifts on prediction-market repricing",
    "pmn is flagging",
    "the price is a live read on crowd expectations",
)


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _surface_items(home: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(home.get("lead"), dict):
        rows.append(home["lead"])
    for key in ("breaking", "trending", "assetPredictions", "signals"):
        for row in home.get(key) or []:
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _story_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        rows = payload.get("stories") or payload.get("items") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def _item_key(item: dict[str, Any]) -> str:
    return str(
        item.get("surfaceDedupeKey")
        or item.get("clusterKey")
        or item.get("cluster_key")
        or item.get("eventSlug")
        or item.get("event_slug")
        or item.get("marketId")
        or item.get("market_id")
        or ""
    )


def _text(row: dict[str, Any]) -> str:
    return " ".join(str(row.get(k) or "") for k in ("headline", "subtitle", "body", "lede", "why_it_matters", "question")).lower()


def build_logic_audit_baseline(out_dir: str | Path) -> dict[str, Any]:
    """Build a compact read-only baseline for PMN logic-audit remediation.

    This intentionally measures the audit's failure modes, not just uptime:
    duplicate surface keys, generic copy, missing grounding, and telemetry flags.
    """
    base = Path(out_dir)
    home = _load_json(base / "frontend" / "v2" / "home.json", {})
    stories_payload = _load_json(base / "api" / "v1" / "stories.json", {})
    public_qa = _load_json(base / "operator" / "public_qa_latest.json", {})
    latest_cycle = _load_json(base / "jobs" / "latest_cycle.json", {})

    surface_counts = {
        "breaking": len(home.get("breaking") or []) if isinstance(home, dict) else 0,
        "trending": len(home.get("trending") or []) if isinstance(home, dict) else 0,
        "assetPredictions": len(home.get("assetPredictions") or []) if isinstance(home, dict) else 0,
        "signals": len(home.get("signals") or []) if isinstance(home, dict) else 0,
    }
    items = _surface_items(home if isinstance(home, dict) else {})
    keys = Counter(key for key in (_item_key(item) for item in items) if key)
    duplicate_keys = {key: count for key, count in keys.items() if count > 1}
    story_rows = _story_rows(stories_payload)
    generic_story_rows = sum(1 for row in story_rows if any(marker in _text(row) for marker in GENERIC_COPY_MARKERS))
    missing_story_source_urls = sum(1 for row in story_rows if not str(row.get("source_url") or row.get("sourceUrl") or "").startswith("https://polymarket.com/"))
    public_generic_items = sum(1 for item in items if any(marker in _text(item) for marker in GENERIC_COPY_MARKERS))

    results = latest_cycle.get("results") if isinstance(latest_cycle, dict) else {}
    publish = results.get("publish_frontend") if isinstance(results, dict) else {}
    token_roi = results.get("token_roi") if isinstance(results, dict) else {}
    curate = results.get("curate") if isinstance(results, dict) else {}

    return {
        "surface_counts": surface_counts,
        "duplicate_keys": duplicate_keys,
        "public_generic_items": public_generic_items,
        "stories_checked": len(story_rows),
        "generic_story_rows": generic_story_rows,
        "missing_story_source_urls": missing_story_source_urls,
        "public_qa_score": public_qa.get("score") if isinstance(public_qa, dict) else None,
        "public_qa_safe_to_publish": public_qa.get("safe_to_publish") if isinstance(public_qa, dict) else None,
        "writer_mode": publish.get("writer_mode") if isinstance(publish, dict) else None,
        "story_generations": (publish.get("budget") or {}).get("story_generations") if isinstance(publish, dict) and isinstance(publish.get("budget"), dict) else None,
        "story_rewrites": (publish.get("budget") or {}).get("story_rewrites") if isinstance(publish, dict) and isinstance(publish.get("budget"), dict) else None,
        "token_roi_calls": token_roi.get("calls") if isinstance(token_roi, dict) else None,
        "ranker_used": curate.get("ranker_used") if isinstance(curate, dict) else None,
    }


def write_logic_audit_baseline(out_dir: str | Path) -> Path:
    base = Path(out_dir)
    report = build_logic_audit_baseline(base)
    dest = base / "operator"
    dest.mkdir(parents=True, exist_ok=True)
    from datetime import datetime, timezone

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = dest / f"logic_audit_baseline_{stamp}.json"
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    path.write_text(text, encoding="utf-8")
    (dest / "logic_audit_baseline_latest.json").write_text(text, encoding="utf-8")
    return path
