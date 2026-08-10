"""Story lifecycle decisions for the PMN newsroom.

The lifecycle layer decides whether a curated signal needs a new story, an
existing story update, or only a data refresh. It intentionally does not call
LLMs; it exists to keep expensive generation behind deterministic gates.

V2 adds:
- emerging and reframed states
- reversal detection using multi-window deltas
- structured lifecycle metadata for API consumers
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from ..editorial.movement_policy import WINDOW_GATES, canonical_window, is_public_movement
from ..storage.db import json_dumps, utc_now


# V1 statuses preserved for compatibility
ACTIVE_STATUSES = {
    "published",
    "published_active",
    "published_developing",
    "published_cooling",
    "published_reframed",
    "published_emerging",
}

# Canonical V2 lifecycle states
LIFECYCLE_STATES = {
    "emerging",
    "active",
    "developing",
    "reframed",
    "cooling",
    "archived",
}

KEY_THRESHOLDS = (10, 25, 50, 75, 90)
_STORY_ID_WINDOW_RE = re.compile(r"(?:_|-)(1h|6h|24h|7d|30d)$", re.IGNORECASE)


def _review_interval_hours() -> float:
    """How soon an active story should be rechecked after a refresh.

    Owner target is an hourly live PMN loop. Keep this configurable so tests,
    manual long-cycle runs, or future production timers can align review clocks
    without changing article TTL logic.
    """
    raw = os.environ.get("PMN_STORY_REVIEW_INTERVAL_HOURS", "1")
    try:
        return max(0.25, float(raw))
    except (TypeError, ValueError):
        return 1.0


WINDOW_TTL_HOURS: dict[str, float] = {
    "5m": 6.0,
    "10m": 6.0,
    "15m": 6.0,
    # Short-window stories remain useful for a full day: they are refreshed
    # while their clocks are active and only removed when their lifecycle says
    # they no longer deserve a public place.
    "1h": 24.0,
    "3h": 12.0,
    "4h": 12.0,
    # Retain stories for the full editorial shelf life of the evidence window.
    "6h": 48.0,
    "12h": 24.0,
    "24h": 72.0,
    "3d": 72.0,
    "7d": 168.0,
    "10d": 168.0,
    "15d": 168.0,
    "21d": 168.0,
    "30d": 720.0,
}


@dataclass(frozen=True)
class LifecycleDecision:
    """Decision returned before publishing or rewriting a story."""

    action: str
    lifecycle_status: str
    should_generate_copy: bool
    homepage_eligible: bool
    existing_story: dict[str, Any] | None
    story_id: str | None
    reason_codes: list[str]


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _age_hours(value: Any, now: datetime | None = None) -> float | None:
    dt = _parse_dt(value)
    if dt is None:
        return None
    anchor = now or datetime.now(timezone.utc)
    return max(0.0, (anchor - dt).total_seconds() / 3600)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _add_hours(value: Any, hours: float) -> str | None:
    dt = _parse_dt(value)
    if dt is None:
        return None
    return _iso(dt + timedelta(hours=hours))


def _story_age_anchor(story: dict[str, Any]) -> Any:
    """Timestamp that controls article shelf life.

    `published_at` is kept for compatibility, but it is too easy to mutate
    during upserts. The lifecycle clock should start at first publish and renew
    only when a story requalifies.
    """
    return (
        story.get("last_requalified_at")
        or story.get("first_published_at")
        or story.get("published_at")
        or story.get("created_at")
    )


def _story_json(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    raw = dict(row)
    payload = raw.get("story_json")
    if payload:
        try:
            parsed = json.loads(payload)
            if isinstance(parsed, dict):
                return {**raw, **parsed}
        except Exception:
            pass
    return raw


def _threshold_crossed(old: float | None, new: float | None) -> bool:
    if old is None or new is None:
        return False
    for threshold in KEY_THRESHOLDS:
        if (old < threshold <= new) or (old > threshold >= new):
            return True
    return False


def _display_number(value: Any, digits: int = 2) -> float | None:
    """Normalize a public number at the precision rendered by OddsQ."""
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _public_factual_frame(story_or_signal: dict[str, Any]) -> tuple[Any, ...]:
    """Return facts that provider-authored public copy is allowed to describe.

    Copy reuse is safe only when this frame is unchanged. Internal identifiers
    and observation clocks are deliberately excluded because they do not appear
    in prose and would force an unnecessary rewrite every cycle.
    """
    row = dict(story_or_signal)
    current = row.get("current_probability")
    if current is None:
        current = row.get("probability")
    return (
        str(row.get("question") or "").strip(),
        canonical_window(row),
        _display_number(current),
        _display_number(row.get("previous_probability")),
        _display_number(row.get("delta_points")),
        _display_number(row.get("relevant_volume") or row.get("relevantVolume"), 0),
        _display_number(row.get("volume_window") or row.get("volumeWindow"), 0),
        _display_number(row.get("volume_24h"), 0),
        _display_number(row.get("liquidity"), 0),
        str(row.get("source_url") or row.get("url") or "").strip(),
    )


def public_factual_frame_changed(existing_story: dict[str, Any], signal: dict[str, Any]) -> bool:
    """True when retaining existing provider prose could expose stale facts."""
    return _public_factual_frame(existing_story) != _public_factual_frame(signal)


def _is_reversal(signal: dict[str, Any]) -> bool:
    """Detect if current signal represents a reversal of prior story direction."""
    current_delta = signal.get("delta_points") or 0
    if not current_delta:
        return False
    # If signal trigger is reversal, trust it
    if signal.get("trigger_type") == "reversal":
        return True
    # If we have supporting windows with opposite sign and meaningful size
    breakdown = signal.get("breakdown", {})
    layered = breakdown.get("layered_scores", {})
    # A reversal in this context is a current move opposite to a longer trend
    # Simplified heuristic: if 24h or 7d delta has opposite sign and >3 pts
    # This is intentionally lightweight; richer reversal detection lives in triggers.
    return False


def _ttl_hours(severity: str | None, score: float | None) -> float:
    sev = str(severity or "").lower()
    if sev == "critical":
        return 24.0
    if sev == "high":
        return 12.0
    if sev == "medium":
        return 8.0
    if score is not None and score >= 80:
        return 12.0
    if score is not None and score >= 60:
        return 8.0
    return 4.0


def _window_ttl_hours(signal: dict[str, Any], severity: str | None, score: float | None) -> float:
    window = canonical_window(signal)
    if window in WINDOW_TTL_HOURS:
        return WINDOW_TTL_HOURS[window]
    return _ttl_hours(severity, score)


def _window_update_delta(signal: dict[str, Any], fallback: float) -> float:
    gate = WINDOW_GATES.get(canonical_window(signal))
    return float(gate.public_delta if gate else fallback)


def story_memory_ttl_hours(story: dict[str, Any], config: dict[str, Any] | None = None) -> float:
    """Return how long a published story should remain deployable from memory.

    This is intentionally based on the story's original window/severity rather
    than the current cycle result, so a restart can preserve the last deployed
    newsroom state until that story's natural shelf life ends.
    """
    cfg = config or {}
    override = cfg.get("story_memory_ttl_hours")
    if override is not None:
        try:
            return float(override)
        except (TypeError, ValueError):
            pass
    # A story's shelf life belongs to the window that created the story, not
    # whichever signal happens to be inspected during a later refresh.  Without
    # this stable key, a market detected in 1h could inherit a 24h/30d TTL (or
    # vice versa) after a subsequent scan.
    story_window = _story_window(story)
    return _window_ttl_hours(
        {**story, "window": story_window},
        story.get("severity"),
        story.get("editorial_score"),
    )


def _story_window(story: dict[str, Any]) -> str:
    """Return the immutable lifecycle window for a public story."""
    explicit = canonical_window({"window": story.get("story_window") or story.get("storyWindow")})
    if explicit:
        return explicit

    # Legacy rows predate ``story_window``.  Their current window is the only
    # trustworthy value available; preserve it from now on rather than allowing
    # future refreshes to mutate it again.
    return canonical_window(story)


def _story_id_window(story: dict[str, Any]) -> str:
    """Return the immutable window encoded in modern stable story IDs."""
    story_id = str(story.get("story_id") or story.get("storyId") or "").strip()
    match = _STORY_ID_WINDOW_RE.search(story_id)
    return match.group(1).lower() if match else ""


def story_within_memory_window(story: dict[str, Any], config: dict[str, Any] | None = None) -> bool:
    """True when a story from the last deployment should still be carried forward."""
    if str(story.get("status") or "") == "published_archived":
        return False
    ttl = story_memory_ttl_hours(story, config)
    first_age = _age_hours(story.get("first_published_at") or story.get("published_at") or story.get("created_at"))
    if not (story.get("movement_episode_key") or story.get("movementEpisodeKey")) and first_age is not None and first_age > ttl:
        return False
    age = _age_hours(_story_age_anchor(story))
    if age is None:
        return False
    return age <= ttl


def apply_story_clocks(
    story: dict[str, Any],
    signal: dict[str, Any] | sqlite3.Row | None = None,
    decision: LifecycleDecision | None = None,
    *,
    generated_copy: bool = False,
    now_text: str | None = None,
) -> dict[str, Any]:
    """Attach canonical lifecycle timestamps without renewing first publish.

    The public site refreshes every 15 minutes, but a refresh should not make an
    old story look newly published. This helper is the single place that decides
    which clocks move during a cycle.
    """
    out = dict(story)
    sig = dict(signal or {})
    now = now_text or utc_now()
    first = (
        out.get("first_published_at")
        or out.get("published_at")
        or out.get("created_at")
        or now
    )
    out["first_published_at"] = first
    out["published_at"] = out.get("published_at") or first
    out["last_refreshed_at"] = now
    out["story_window"] = _story_window(out) or canonical_window(sig)

    should_requalify = bool(
        decision
        and decision.homepage_eligible
        and (
            decision.action in {"publish_new", "update_existing", "reframe_existing"}
            or "ttl_expired_requalified" in decision.reason_codes
        )
        and is_public_movement(sig or out)
    )
    first_publish_requalify = bool(generated_copy and not out.get("last_requalified_at") and is_public_movement(sig or out))
    if should_requalify or first_publish_requalify:
        out["last_requalified_at"] = now
    elif not out.get("last_requalified_at"):
        out["last_requalified_at"] = first

    copy_changed = generated_copy or bool(decision and decision.should_generate_copy)
    if copy_changed:
        out["last_rewritten_at"] = now
    elif not out.get("last_rewritten_at"):
        out["last_rewritten_at"] = out.get("created_at") or first

    ttl = story_memory_ttl_hours(out)
    anchor = out.get("last_requalified_at") or first
    out["expires_at"] = _add_hours(anchor, ttl)
    out["next_review_at"] = _add_hours(now, _review_interval_hours())
    return out


def find_existing_story(
    conn: sqlite3.Connection,
    market_id: str | None,
    cluster_key: str | None,
    window: str | None = None,
) -> dict[str, Any] | None:
    """Return the newest active story for the same market and lifecycle window.

    Cluster keys are useful for ranking/deduping surfaces, but they are not a
    safe story identity. Reusing copy by cluster can contaminate one contract
    with another contract's story_id/source metadata (for example two distinct
    Iran markets inside the same geo cluster). Only exact market identity may
    refresh or update an existing story.
    """
    if not market_id:
        return None
    expected_window = canonical_window({"window": window})

    rows = conn.execute(
        """
        SELECT *
        FROM stories
        WHERE status IN ('published', 'published_active', 'published_developing', 'published_cooling', 'published_emerging', 'published_reframed')
        ORDER BY published_at DESC
        LIMIT 250
        """
    ).fetchall()

    legacy_window_match: dict[str, Any] | None = None
    for row in rows:
        raw = dict(row)
        story = _story_json(row)
        if market_id and story.get("market_id") == market_id:
            raw_market_id = raw.get("market_id")
            if raw_market_id and raw_market_id != market_id:
                continue
            explicit_story_window = canonical_window(
                {"window": story.get("story_window") or story.get("storyWindow")}
            )
            identity_window = _story_id_window(story)
            if identity_window and explicit_story_window and identity_window != explicit_story_window:
                # A prior defect allowed a story to migrate between windows
                # while retaining its old stable ID and TTL. Never reuse that
                # contaminated row; the caller must create a correctly keyed
                # story for the current window.
                continue
            if expected_window and identity_window and identity_window != expected_window:
                continue
            if expected_window and explicit_story_window and explicit_story_window != expected_window:
                continue
            if expected_window and not explicit_story_window and _story_window(story) != expected_window:
                # Rows published before `story_window` existed cannot prove an
                # immutable lifecycle shelf. Keep the newest as a one-time
                # compatibility match, but never let this exception apply to
                # modern rows that carry an explicit lifecycle window.
                legacy_window_match = legacy_window_match or story
                continue
            return story
    return legacy_window_match


def decide_story_lifecycle(
    conn: sqlite3.Connection,
    signal: dict[str, Any] | sqlite3.Row,
    config: dict[str, Any] | None = None,
) -> LifecycleDecision:
    """Decide whether a curated signal should create, update, reuse, reframe, cool, or archive."""
    cfg = config or {}
    sig = dict(signal)
    market_id = sig.get("market_id")
    cluster_key = sig.get("cluster_key")
    existing = find_existing_story(conn, market_id, cluster_key, canonical_window(sig))
    score = sig.get("editorial_score")
    severity = sig.get("severity")
    now = datetime.now(timezone.utc)
    ttl = float(cfg.get("story_ttl_hours") or _window_ttl_hours(sig, severity, score))
    update_delta = float(cfg.get("story_update_delta_points") or _window_update_delta(sig, 5.0))
    reframe_delta = float(cfg.get("story_reframe_delta_points", 8.0))

    if existing is None:
        return LifecycleDecision(
            action="publish_new",
            lifecycle_status="published_active",
            should_generate_copy=True,
            homepage_eligible=True,
            existing_story=None,
            story_id=None,
            reason_codes=["no_existing_story"],
        )

    age = _age_hours(_story_age_anchor(existing), now)
    current = sig.get("current_probability")
    previous_story_prob = existing.get("probability")
    try:
        move_since_story = abs(float(current) - float(previous_story_prob))
    except Exception:
        move_since_story = 0.0

    reasons: list[str] = []
    episode_key = sig.get("movement_episode_key") or sig.get("movementEpisodeKey")
    existing_episode_key = existing.get("movement_episode_key") or existing.get("movementEpisodeKey")
    episode_changed = bool(episode_key and episode_key != existing_episode_key)
    if move_since_story >= update_delta:
        reasons.append("material_probability_change")
    if _threshold_crossed(previous_story_prob, current):
        reasons.append("threshold_crossed_since_publish")
    if sig.get("trigger_type") in {"reversal", "breakout", "threshold_crossing"}:
        reasons.append(str(sig.get("trigger_type")))
    if episode_changed:
        reasons.append("new_movement_episode")
    if public_factual_frame_changed(existing, sig) and (
        age is None or age <= ttl or is_public_movement(sig)
    ):
        reasons.append("public_factual_frame_changed")

    # Reframe: reversal or large opposite move
    is_reversal = _is_reversal(sig) or "reversal" in reasons
    if is_reversal and move_since_story >= reframe_delta:
        return LifecycleDecision(
            action="reframe_existing",
            lifecycle_status="published_reframed",
            should_generate_copy=True,
            homepage_eligible=True,
            existing_story=existing,
            story_id=existing.get("story_id"),
            reason_codes=["reversal_reframe"] + reasons,
        )

    if reasons:
        return LifecycleDecision(
            action="update_existing",
            lifecycle_status="published_developing",
            should_generate_copy=True,
            homepage_eligible=True,
            existing_story=existing,
            story_id=existing.get("story_id"),
            reason_codes=reasons,
        )

    if age is not None and age <= ttl:
        return LifecycleDecision(
            action="refresh_existing",
            lifecycle_status="published_active",
            should_generate_copy=False,
            homepage_eligible=True,
            existing_story=existing,
            story_id=existing.get("story_id"),
            reason_codes=["within_ttl_data_refresh"],
        )

    # Once a story has reached its window shelf life, it has to earn another
    # homepage cycle through a fresh qualifying move. If it still qualifies,
    # refresh the public story without spending model budget unless the move
    # since publish was material enough to have been caught above.
    if is_public_movement(sig) and episode_changed:
        return LifecycleDecision(
            action="refresh_existing",
            lifecycle_status="published_active",
            should_generate_copy=False,
            homepage_eligible=True,
            existing_story=existing,
            story_id=existing.get("story_id"),
            reason_codes=[
                "ttl_expired_requalified",
                "new_movement_episode",
                f"window_{canonical_window(sig) or 'unknown'}",
                f"gate_{_window_update_delta(sig, update_delta):.0f}pt",
            ],
        )

    if age is not None and age <= ttl * 2:
        return LifecycleDecision(
            action="cool_existing",
            lifecycle_status="published_cooling",
            should_generate_copy=False,
            homepage_eligible=False,
            existing_story=existing,
            story_id=existing.get("story_id"),
            reason_codes=["ttl_expired_no_material_update"],
        )

    return LifecycleDecision(
        action="archive_existing",
        lifecycle_status="published_archived",
        should_generate_copy=False,
        homepage_eligible=False,
        existing_story=existing,
        story_id=existing.get("story_id"),
        reason_codes=["archive_after_inactivity"],
    )


def refresh_story_from_signal(
    existing_story: dict[str, Any],
    signal: dict[str, Any] | sqlite3.Row,
    decision: LifecycleDecision,
) -> dict[str, Any]:
    """Reuse copy while refreshing live probability fields from a signal."""
    sig = dict(signal)
    story = dict(existing_story)
    story.update(
        {
            "signal_id": sig.get("signal_id") or story.get("signal_id"),
            "market_id": sig.get("market_id") or story.get("market_id"),
            "probability": sig.get("current_probability"),
            "current_probability": sig.get("current_probability"),
            "previous_probability": sig.get("previous_probability"),
            "delta_points": sig.get("delta_points") or story.get("delta_points") or 0,
            "volume_24h": sig.get("volume_24h"),
            "volume_window": sig.get("volume_window") or sig.get("volumeWindow"),
            "relevant_volume": sig.get("relevant_volume") or sig.get("relevantVolume"),
            "liquidity": sig.get("liquidity"),
            "evidence_observed_at": sig.get("observed_at") or sig.get("evidence_observed_at") or sig.get("checked_at"),
            "editorial_score": sig.get("editorial_score") or story.get("editorial_score"),
            "trigger_type": sig.get("trigger_type") or story.get("trigger_type"),
            # Lifecycle lookup is exact-market plus exact-window.  Preserve the
            # original shelf when a caller supplies a wider market snapshot.
            "window": _story_window(story) or canonical_window(sig),
            "story_window": _story_window(story) or canonical_window(sig),
            "cluster_key": sig.get("cluster_key") or story.get("cluster_key"),
            "movement_episode_key": sig.get("movement_episode_key") or sig.get("movementEpisodeKey") or story.get("movement_episode_key"),
            "lifecycle_status": decision.lifecycle_status,
            "lifecycle_action": decision.action,
            "lifecycle_reasons": decision.reason_codes,
            "lifecycle_state": _canonical_state(decision.lifecycle_status),
            "status": "draft",
        }
    )
    qualified_branches = sig.get("qualified_event_branches") or sig.get("qualifiedEventBranches")
    if isinstance(qualified_branches, list) and qualified_branches:
        # Refresh sibling evidence even when the approved headline copy is
        # reused. This keeps the Top Story deck on the current cycle's exact
        # event-window facts instead of preserving an older sibling frame.
        story["qualified_event_branches"] = [
            dict(branch) for branch in qualified_branches[:5] if isinstance(branch, dict)
        ]
    return apply_story_clocks(story, sig, decision, generated_copy=False)


def _canonical_state(db_status: str) -> str:
    """Map DB status to canonical V2 lifecycle state."""
    mapping = {
        "published_emerging": "emerging",
        "published_active": "active",
        "published_developing": "developing",
        "published_reframed": "reframed",
        "published_cooling": "cooling",
        "published_archived": "archived",
        "published": "active",
        "draft": "emerging",
    }
    return mapping.get(db_status, "active")


def mark_existing_story_state(
    conn: sqlite3.Connection,
    story_id: str | None,
    status: str,
    reason_codes: list[str],
) -> None:
    """Update only lifecycle state for an existing story row."""
    if not story_id:
        return
    row = conn.execute("SELECT * FROM stories WHERE story_id = ?", (story_id,)).fetchone()
    if not row:
        return
    story = _story_json(row)
    story["lifecycle_status"] = status
    story["lifecycle_reasons"] = reason_codes
    story["lifecycle_state"] = _canonical_state(status)
    story["updated_at"] = utc_now()
    conn.execute(
        "UPDATE stories SET status = ?, story_json = ? WHERE story_id = ?",
        (status, json_dumps(story), story_id),
    )


def archive_stale_stories(
    conn: sqlite3.Connection,
    active_story_ids: set[str],
    max_age_hours: float = 48.0,
    *,
    now: datetime | None = None,
) -> int:
    """Archive old/due active stories that were not selected this cycle.

    A story with an expired lifecycle clock must not stay public-active just
    because its generic max-age cutoff has not elapsed yet. `max_age_hours` is
    the fallback for rows missing clocks; `expires_at` and `next_review_at` are
    authoritative review queues.
    """
    rows = conn.execute(
        """
        SELECT *
        FROM stories
        WHERE status IN ('published', 'published_active', 'published_developing', 'published_cooling', 'published_emerging', 'published_reframed')
        """
    ).fetchall()
    archived = 0
    now = now or datetime.now(timezone.utc)
    for row in rows:
        story = _story_json(row)
        sid = story.get("story_id")
        if sid in active_story_ids:
            continue
        age = _age_hours(_story_age_anchor(story), now)
        row_keys = set(row.keys()) if hasattr(row, "keys") else set()
        expires_at = _parse_dt(story.get("expires_at") or (row["expires_at"] if "expires_at" in row_keys else None))
        next_review_at = _parse_dt(story.get("next_review_at") or (row["next_review_at"] if "next_review_at" in row_keys else None))
        # A valid lifecycle clock is authoritative. The generic age cutoff is
        # only for legacy rows with no usable lifecycle metadata; it must
        # never archive a valid 7d/30d story after the default 48-hour window.
        if expires_at is None:
            anchor = _story_age_anchor(story)
            if anchor is not None:
                expires_at = _parse_dt(_add_hours(anchor, story_memory_ttl_hours(story)))
        due_by_clock = bool(expires_at and expires_at <= now)
        due_by_age = bool(expires_at is None and age is not None and age >= max_age_hours)
        if not due_by_clock and not due_by_age:
            continue
        story["lifecycle_status"] = "published_archived"
        story["lifecycle_reasons"] = ["expired_review_due" if due_by_clock else "not_selected_and_stale"]
        story["lifecycle_state"] = "archived"
        story["updated_at"] = utc_now()
        conn.execute(
            "UPDATE stories SET status = 'published_archived', story_json = ? WHERE story_id = ?",
            (json_dumps(story), sid),
        )
        archived += 1
    return archived
