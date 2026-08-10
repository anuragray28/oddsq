"""Atomic audit ledger for cards removed between public editions."""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..publish.market_filters import effective_deadline_at, is_closed_or_inactive


RULE_VERSION = "public_removal_v1"
LEDGER_RELATIVE_PATH = Path("operator/public_removal_decisions.json")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _identity(item: dict[str, Any]) -> str:
    for key in ("marketId", "market_id", "storyId", "story_id", "signalId", "signal_id"):
        value = str(item.get(key) or "").strip()
        if value:
            return value
    return ""


def _event_identity(item: dict[str, Any]) -> str:
    for key in ("eventId", "event_id", "eventSlug", "event_slug", "clusterKey", "cluster_key"):
        value = str(item.get(key) or "").strip().lower()
        if value:
            return value
    return ""


def _public_items(value: Any, output: dict[str, dict[str, Any]]) -> None:
    if isinstance(value, dict):
        identity = _identity(value)
        if identity and (
            value.get("headline")
            or value.get("question")
            or value.get("sourceContract")
        ):
            output.setdefault(identity, value)
        for child in value.values():
            _public_items(child, output)
    elif isinstance(value, list):
        for child in value:
            _public_items(child, output)


def _load_items(release: Path | None) -> dict[str, dict[str, Any]]:
    if release is None:
        return {}
    path = release / "frontend" / "v2" / "home.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        return {}
    items: dict[str, dict[str, Any]] = {}
    _public_items(payload, items)
    return items


def _parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _reason(
    item: dict[str, Any],
    *,
    current_items: dict[str, dict[str, Any]],
    current_events: set[str],
    related_ids: set[str],
    now: datetime,
) -> str:
    deadline = effective_deadline_at(item)
    if deadline is not None and deadline <= now:
        return "hard_deadline_reached"
    expires_at = _parse_dt(item.get("expiresAt") or item.get("expires_at"))
    if expires_at is not None and expires_at <= now:
        return "story_lifecycle_expired"
    if is_closed_or_inactive(item):
        return "source_closed_or_inactive"
    identity = _identity(item)
    if identity in related_ids:
        return "same_event_related_market"
    event_identity = _event_identity(item)
    if event_identity and event_identity in current_events:
        return "same_event_representative_replaced"
    return "inventory_reallocated"


def build_public_removal_report(
    previous_release: Path | None,
    candidate_release: Path,
    *,
    cycle_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compare immutable editions and write one reconciled removal ledger."""
    now = (now or _utc_now()).astimezone(timezone.utc)
    previous_items = _load_items(previous_release)
    current_items = _load_items(candidate_release)
    current_events = {_event_identity(item) for item in current_items.values() if _event_identity(item)}
    related_ids: set[str] = set()
    for item in current_items.values():
        for related in item.get("relatedMarkets") or item.get("related_markets") or []:
            if isinstance(related, dict):
                related_id = _identity(related)
            else:
                related_id = str(related or "").strip()
            if related_id:
                related_ids.add(related_id)

    removed_ids = sorted(set(previous_items) - set(current_items))
    decisions = [
        {
            "public_identity": identity,
            "reason_code": _reason(
                previous_items[identity],
                current_items=current_items,
                current_events=current_events,
                related_ids=related_ids,
                now=now,
            ),
            "rule_version": RULE_VERSION,
        }
        for identity in removed_ids
    ]
    if len(decisions) != len(removed_ids):
        raise RuntimeError("public_removal_ledger_reconciliation_failed")
    reasons = Counter(row["reason_code"] for row in decisions)
    report = {
        "schema_version": 1,
        "rule_version": RULE_VERSION,
        "cycle_id": str(cycle_id),
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "previous_public_items": len(previous_items),
        "current_public_items": len(current_items),
        "removed_count": len(removed_ids),
        "ledger_count": len(decisions),
        "reconciled": len(decisions) == len(removed_ids),
        "reason_counts": dict(sorted(reasons.items())),
        "decisions": decisions,
    }
    destination = candidate_release / LEDGER_RELATIVE_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(destination)
    if os.name != "nt":
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    return report


def validate_public_removal_artifact(
    candidate_release: Path,
    *,
    cycle_id: str,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    """Require the reconciled ledger inside the exact tree being promoted."""
    destination = candidate_release / LEDGER_RELATIVE_PATH
    try:
        report = json.loads(destination.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("public_removal_ledger_missing_or_invalid") from exc
    if str(report.get("cycle_id") or "") != str(cycle_id):
        raise RuntimeError("public_removal_ledger_cycle_mismatch")
    decisions = report.get("decisions")
    if (
        report.get("reconciled") is not True
        or not isinstance(decisions, list)
        or int(report.get("removed_count") or 0) != len(decisions)
        or int(report.get("ledger_count") or 0) != len(decisions)
    ):
        raise RuntimeError("public_removal_ledger_reconciliation_failed")
    manifest_files = {
        str(item.get("path") or "")
        for item in ((manifest.get("validation") or {}).get("files") or [])
        if isinstance(item, dict)
    }
    if LEDGER_RELATIVE_PATH.as_posix() not in manifest_files:
        raise RuntimeError("public_removal_ledger_not_in_release_manifest")
    return report
