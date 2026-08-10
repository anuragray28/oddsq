"""Exclusive public assignment for PMN Biggest Belief Shifts.

The evidence layer may contain several qualifying rows for the same market across
1h/6h/24h/7d/30d. Public PMN surfaces should show one primary row and carry the
suppressed windows as context instead of duplicating the same contract in every
window column.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .windows import OFFICIAL_WINDOWS, WINDOWS


def public_cluster_key(item: dict[str, Any]) -> str:
    """Return the identity used for public dedupe.

    Prefer market-level identity so materially different event branches do not
    collapse into one row just because they share an event. Fall back to event
    identity only when a market id is unavailable.
    """
    for key in ("market_id", "marketId"):
        value = item.get(key)
        if value:
            return f"market:{str(value).strip().lower()}"
    for key in ("event_id", "eventId", "event_slug", "eventSlug"):
        value = item.get(key)
        if value:
            return f"event:{str(value).strip().lower()}"
    for key in ("source_url", "sourceUrl", "url", "slug"):
        value = item.get(key)
        if value:
            return f"source:{str(value).strip().lower()}"
    return f"headline:{str(item.get('headline') or '').strip().lower()}"


def assign_public_belief_shifts(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return one public display row per market/event cluster.

    The chosen row keeps its movement facts and gains:
    - primary_display_window / primaryDisplayWindow
    - also_qualified_windows / alsoQualifiedWindows
    - suppressed_duplicate_windows / suppressedDuplicateWindows
    - public_assignment_score / publicAssignmentScore
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        window = _window(candidate)
        if window not in WINDOWS:
            continue
        grouped.setdefault(public_cluster_key(candidate), []).append(dict(candidate))

    assigned: list[dict[str, Any]] = []
    for rows in grouped.values():
        rows.sort(key=_assignment_score, reverse=True)
        selected = dict(rows[0])
        primary_window = _window(selected)
        windows = sorted({_window(row) for row in rows if _window(row) in WINDOWS}, key=_window_order)
        suppressed = [window for window in windows if window != primary_window]
        selected["window"] = primary_window
        selected["dominant_window"] = primary_window
        selected["primary_display_window"] = primary_window
        selected["primaryDisplayWindow"] = primary_window
        selected["also_qualified_windows"] = windows
        selected["alsoQualifiedWindows"] = windows
        selected["suppressed_duplicate_windows"] = suppressed
        selected["suppressedDuplicateWindows"] = suppressed
        selected["public_assignment_score"] = round(_assignment_score(selected), 3)
        selected["publicAssignmentScore"] = selected["public_assignment_score"]
        assigned.append(selected)

    assigned.sort(key=lambda row: (float(row.get("public_assignment_score") or 0.0), _rank_tiebreak(row)), reverse=True)
    return assigned


def _assignment_score(item: dict[str, Any]) -> float:
    window = _window(item)
    contract = WINDOWS.get(window)
    if not contract:
        return 0.0
    delta = abs(_float(item.get("delta_points", item.get("deltaPoints"))))
    ratio = delta / contract.public_delta if contract.public_delta else 0.0
    editorial = _float(item.get("editorial_score", item.get("editorialScore")))
    confidence = _confidence_points(item)
    recency = _recency_points(item)
    return ratio * 100.0 + editorial + confidence + contract.freshness_bonus + recency


def _confidence_points(item: dict[str, Any]) -> float:
    if item.get("coverage_confidence") is not None:
        return _float(item.get("coverage_confidence")) * 100.0
    provider = str(item.get("provider") or item.get("history_provider") or "").lower()
    if provider == "heisenberg":
        return 100.0
    if provider == "polymarket_cached_fields":
        return 80.0
    if provider in {"local", "local_cache", "hybrid"}:
        return 60.0
    return 40.0


def _recency_points(item: dict[str, Any]) -> float:
    observed = _parse_dt(item.get("detected_at") or item.get("updated_at") or item.get("observed_at"))
    if not observed:
        return 0.0
    hours = max(0.0, (datetime.now(timezone.utc) - observed).total_seconds() / 3600.0)
    if hours <= 2:
        return 20.0
    if hours <= 8:
        return 10.0
    if hours <= 24:
        return 5.0
    return 0.0


def _rank_tiebreak(item: dict[str, Any]) -> float:
    return abs(_float(item.get("delta_points", item.get("deltaPoints"))))


def _window(item: dict[str, Any]) -> str:
    return str(item.get("primary_display_window") or item.get("window") or item.get("dominant_window") or "").lower()


def _window_order(window: str) -> int:
    try:
        return OFFICIAL_WINDOWS.index(window)
    except ValueError:
        return len(OFFICIAL_WINDOWS)


def _float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
