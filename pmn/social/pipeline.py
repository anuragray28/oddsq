"""Active PMN website-story -> Telegram social pipeline.

This module is the production path for social distribution:

    website-qualified story evidence -> platform copy -> QA/repair -> scheduler -> Telegram send

QA is not an editorial filter. Stories that already qualified for the website are
queued unless the package is technically broken, unsafe, an exact duplicate, or
below the explicit Telegram broadcast movement floor.
Telegram receives plain text only; all JSON/metadata remains in social_posts.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from . import platform_copy, quality_gate
from .migrations import run_migrations
from .scheduler import SocialScheduler, compute_social_priority_score
from .telegram_bridge import TelegramBridge
from .source import source_label
from ..publish.market_filters import editorial_exclusion_reason, is_public_current_market
from ..storage.db import utc_now, json_dumps

PUBLISHED_STORY_STATUSES = (
    "published",
    "published_active",
    "published_developing",
    "published_cooling",
    "published_emerging",
    "published_reframed",
)
DEFAULT_TELEGRAM_CHANNEL_ID = "-1004374024587"
DEFAULT_MIN_GAP_SECONDS = 300
DEFAULT_TELEGRAM_MAX_ATTEMPTS = 5
DEFAULT_TELEGRAM_RETRY_BASE_SECONDS = 300
MAX_TELEGRAM_RETRY_SECONDS = 3600
DEFAULT_TELEGRAM_MIN_ABS_DELTA_POINTS = 15.0
DEFAULT_TELEGRAM_SENDING_TIMEOUT_SECONDS = 600
DEFAULT_TELEGRAM_MARKET_COOLDOWN_HOURS = 24.0
DEFAULT_TELEGRAM_EVENT_OUTCOME_COOLDOWN_HOURS = 24.0
DEFAULT_TELEGRAM_DEDUPE_HISTORY_DAYS = 7
DEFAULT_TELEGRAM_DEDUPE_HISTORY_MAX_ROWS = 2_000


def run_social_telegram_cycle(
    conn: sqlite3.Connection,
    config: dict[str, Any] | None = None,
    *,
    bridge: Any | None = None,
) -> dict[str, Any]:
    """Run the active social path against the current VPS DB connection.

    Live Telegram sending is gated by ``social_telegram_live`` or
    ``PMN_SOCIAL_TELEGRAM_LIVE=1``. Queue/schedule work always remains safe to
    run; it never sends controlled test posts by itself.
    """
    config = config or {}
    _ensure_connection_schema(conn, config)

    queued = queue_website_stories_for_telegram(conn, config=config)
    scheduled = schedule_queued_telegram_posts(conn, config=config)

    live_enabled = _bool_config(config, "social_telegram_live", "PMN_SOCIAL_TELEGRAM_LIVE", default=False)
    sent = {"sent": 0, "failed": 0, "skipped": "live send disabled"}
    if live_enabled:
        sent = send_due_telegram_posts(
            conn,
            config=config,
            bridge=bridge,
            now=datetime.now(timezone.utc),
            min_gap_seconds=int(config.get("social_min_gap_seconds", DEFAULT_MIN_GAP_SECONDS)),
            bot_token=config.get("telegram_bot_token") or os.environ.get("PMN_TELEGRAM_BOT_TOKEN", ""),
            chat_id=config.get("telegram_channel_id") or os.environ.get("PMN_TELEGRAM_CHANNEL_ID", DEFAULT_TELEGRAM_CHANNEL_ID),
            dry_run=False,
        )

    return {
        "active_code_path": "pmn.orchestrator.jobs.job_publish_social_queue -> pmn.social.pipeline.run_social_telegram_cycle -> evidence -> platform_copy -> quality_gate -> scheduler -> telegram_bridge",
        **queued,
        "scheduled": scheduled.get("scheduled", 0),
        "send": sent,
    }


def queue_website_stories_for_telegram(
    conn: sqlite3.Connection,
    config: dict[str, Any] | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Queue materially moving website stories into the Telegram ledger.

    Website qualification remains the editorial source of truth. Telegram is a
    deliberately quieter distribution channel: only verified movements at or
    above its configured absolute percentage-point floor are broadcast.
    """
    config = config or {}
    _ensure_connection_schema(conn, config)
    now = now or datetime.now(timezone.utc)

    active_signal_ids = _active_edition_signal_ids(config)
    minimum_delta = _positive_float_config(
        config,
        "telegram_min_abs_delta_points",
        "PMN_TELEGRAM_MIN_ABS_DELTA_POINTS",
        DEFAULT_TELEGRAM_MIN_ABS_DELTA_POINTS,
    )
    market_cooldown_hours = _positive_float_config(
        config,
        "telegram_market_cooldown_hours",
        "PMN_TELEGRAM_MARKET_COOLDOWN_HOURS",
        DEFAULT_TELEGRAM_MARKET_COOLDOWN_HOURS,
    )
    event_cooldown_hours = _positive_float_config(
        config,
        "telegram_event_outcome_cooldown_hours",
        "PMN_TELEGRAM_EVENT_OUTCOME_COOLDOWN_HOURS",
        DEFAULT_TELEGRAM_EVENT_OUTCOME_COOLDOWN_HOURS,
    )
    history_days = _positive_int_config(
        config,
        "telegram_dedupe_history_days",
        "PMN_TELEGRAM_DEDUPE_HISTORY_DAYS",
        DEFAULT_TELEGRAM_DEDUPE_HISTORY_DAYS,
    )
    history_max_rows = _positive_int_config(
        config,
        "telegram_dedupe_history_max_rows",
        "PMN_TELEGRAM_DEDUPE_HISTORY_MAX_ROWS",
        DEFAULT_TELEGRAM_DEDUPE_HISTORY_MAX_ROWS,
    )
    superseded = _supersede_non_current_queued_posts(conn, active_signal_ids)
    withheld = _withhold_queued_below_broadcast_threshold(conn, minimum_delta)
    # The approved edition is the public source of truth.  Retained lifecycle
    # cards can be visible there before their database status reaches the
    # historical story query, which previously left real website stories out of
    # Telegram.  Manual/test callers retain the database fallback.
    rows = _current_edition_story_rows(config) if active_signal_ids is not None else []
    if not rows:
        rows = _load_website_qualified_story_rows(conn, active_signal_ids=active_signal_ids)
    result = {
        "website_qualified_stories": len(rows),
        "queued": 0,
        "duplicates": 0,
        "needs_repair": 0,
        "failed": 0,
        "superseded": superseded,
        "below_broadcast_threshold": 0,
        "withheld_below_broadcast_threshold": withheld,
        "low_value_speculative": 0,
        "editorial_filtered": 0,
        "editorial_filter_reasons": {},
        "cooldown_suppressed": 0,
    }

    recent_hashes = _recent_content_hashes(
        conn,
        now=now,
        history_days=history_days,
        max_rows=history_max_rows,
    )
    # Story IDs churn across lifecycle repairs, so identity-plus-movement is
    # authoritative. A changed probability pair remains a new update.
    already_seen_story_ids = _posted_or_queued_story_ids(
        conn,
        now=now,
        history_days=history_days,
        max_rows=history_max_rows,
    )
    (
        already_seen_market_identities,
        cooling_market_keys,
        cooling_event_outcome_keys,
    ) = _posted_or_queued_telegram_identities(
        conn,
        now=now,
        history_days=history_days,
        market_cooldown_hours=market_cooldown_hours,
        event_cooldown_hours=event_cooldown_hours,
        max_rows=history_max_rows,
    )

    for row in rows:
        story_id = str(row.get("story_id") or "")
        identity_repaired_from = _identity_repaired_from(row)
        seen_story_ids = {value for value in (story_id, identity_repaired_from) if value}
        if seen_story_ids & already_seen_story_ids or _has_posted_or_queued_story_id(
            conn,
            seen_story_ids,
        ):
            result["duplicates"] += 1
            continue

        try:
            exclusion_reason = editorial_exclusion_reason(row)
            if exclusion_reason:
                result["editorial_filtered"] += 1
                reasons = result["editorial_filter_reasons"]
                reasons[exclusion_reason] = int(reasons.get(exclusion_reason, 0)) + 1
                if exclusion_reason == "low_value_speculative_market":
                    result["low_value_speculative"] += 1
                continue
            evidence = build_evidence_from_story(row)
            if not _meets_telegram_broadcast_floor(evidence, minimum_delta):
                result["below_broadcast_threshold"] += 1
                continue
            identity_keys = _telegram_identity_keys(evidence)
            market_cooldown_key = _telegram_market_cooldown_key(evidence)
            event_outcome_key = _telegram_event_outcome_cooldown_key(evidence)
            if (
                market_cooldown_key and market_cooldown_key in cooling_market_keys
            ) or (
                event_outcome_key and event_outcome_key in cooling_event_outcome_keys
            ):
                result["duplicates"] += 1
                result["cooldown_suppressed"] += 1
                continue
            if identity_keys & already_seen_market_identities:
                result["duplicates"] += 1
                continue
            post_result = platform_copy.build_post_result(evidence)
            post_result = _sanitize_post_result(post_result)
            qa = quality_gate.run_quality_gate(
                evidence,
                post_result,
                recent_dedupe_keys=set(),
                recent_content_hashes=recent_hashes,
            )

            if qa["status"] == "needs_repair":
                repaired = _repair_post_result(evidence, post_result)
                repair_qa = quality_gate.run_quality_gate(
                    evidence,
                    repaired,
                    recent_dedupe_keys=set(),
                    recent_content_hashes=recent_hashes,
                )
                if repair_qa["status"] == "ready":
                    qa = repair_qa
                    qa.setdefault("hard_repairs", [])
                    qa.setdefault("soft_warnings", [])
                    qa["soft_warnings"] = list(qa.get("soft_warnings", [])) + [
                        "copy repaired before Telegram queue"
                    ]
                    post_result = repaired
                elif _only_headline_number_mismatch(repair_qa):
                    qa = dict(repair_qa)
                    qa["status"] = "ready"
                    qa["soft_warnings"] = list(qa.get("soft_warnings", [])) + [
                        "website headline is source of truth; evidence-number mismatch did not block Telegram queue"
                    ]
                    qa["hard_repairs"] = []
                    post_result = repaired
                else:
                    _upsert_social_post(conn, evidence, repaired, repair_qa, telegram_status="needs_repair")
                    result["needs_repair"] += 1
                    recent_hashes.add(evidence.get("content_hash", ""))
                    continue

            if qa["status"] == "duplicate_or_superseded":
                _upsert_social_post(conn, evidence, post_result, qa, telegram_status="duplicate_or_superseded")
                result["duplicates"] += 1
                continue

            _upsert_social_post(conn, evidence, post_result, qa, telegram_status="queued")
            recent_hashes.add(evidence.get("content_hash", ""))
            already_seen_story_ids.add(story_id)
            already_seen_market_identities.update(identity_keys)
            if market_cooldown_key:
                cooling_market_keys.add(market_cooldown_key)
            if event_outcome_key:
                cooling_event_outcome_keys.add(event_outcome_key)
            result["queued"] += 1
        except Exception as exc:
            result["failed"] += 1
            _record_social_error(conn, story_id=story_id, error=str(exc))

    conn.commit()
    return result


def schedule_queued_telegram_posts(
    conn: sqlite3.Connection,
    config: dict[str, Any] | None = None,
) -> dict[str, int]:
    """Schedule unscheduled queued posts with a hard minimum gap."""
    config = config or {}
    _ensure_connection_schema(conn, config)
    active_signal_ids = _active_edition_signal_ids(config)
    superseded = _supersede_non_current_queued_posts(conn, active_signal_ids)
    db_path = _db_path_for_connection(conn, config)
    min_gap = int(config.get("social_min_gap_seconds", DEFAULT_MIN_GAP_SECONDS))

    rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT post_id, social_score, created_at
            FROM social_posts
            WHERE telegram_status = 'queued'
              AND COALESCE(scheduled_telegram_at, '') = ''
            ORDER BY COALESCE(social_score, 0) DESC, created_at ASC
            """
        ).fetchall()
    ]
    if not rows:
        conn.commit()
        return {"scheduled": 0, "superseded": superseded}

    posts = [
        {
            "post_id": r["post_id"],
            "social_priority_score": r.get("social_score") or 0,
            "created_at": r.get("created_at") or "",
            "status": "queued",
        }
        for r in rows
    ]
    scheduler = SocialScheduler(min_gap_seconds=min_gap, db_path=db_path)
    scheduled = scheduler.schedule_posts(posts)
    for post in scheduled:
        conn.execute(
            "UPDATE social_posts SET scheduled_telegram_at = ? WHERE post_id = ?",
            (post["scheduled_send_at"], post["post_id"]),
        )
    conn.commit()
    return {"scheduled": len(scheduled), "superseded": superseded}


def send_due_telegram_posts(
    conn: sqlite3.Connection,
    *,
    config: dict[str, Any] | None = None,
    bridge: Any | None = None,
    now: datetime | None = None,
    min_gap_seconds: int = DEFAULT_MIN_GAP_SECONDS,
    bot_token: str | None = None,
    chat_id: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send at most one due Telegram post if the hard gap has elapsed."""
    config = config or {}
    _ensure_connection_schema(conn, config)
    active_signal_ids = _active_edition_signal_ids(config)
    would_supersede = 0
    if dry_run and active_signal_ids is not None:
        would_supersede = sum(
            1
            for queued in conn.execute(
                "SELECT signal_id FROM social_posts WHERE telegram_status = 'queued'"
            ).fetchall()
            if str(queued["signal_id"] or "") not in active_signal_ids
        )
    elif not dry_run:
        superseded = _supersede_non_current_queued_posts(conn, active_signal_ids)
        if superseded:
            conn.commit()
    now = now or datetime.now(timezone.utc)
    if not dry_run:
        _quarantine_stale_sending_posts(
            conn,
            now=now,
            timeout_seconds=_positive_int_config(
                config,
                "telegram_sending_timeout_seconds",
                "PMN_TELEGRAM_SENDING_TIMEOUT_SECONDS",
                DEFAULT_TELEGRAM_SENDING_TIMEOUT_SECONDS,
            ),
        )
    last_sent = _last_telegram_sent_at(conn)
    if last_sent and (now - last_sent).total_seconds() < min_gap_seconds:
        return {"sent": 0, "failed": 0, "skipped": "minimum spacing not elapsed"}

    rows = conn.execute(
        """
        SELECT post_id, signal_id, telegram_text,
               COALESCE(telegram_attempt_count, 0) AS telegram_attempt_count
        FROM social_posts
        WHERE telegram_status = 'queued'
          AND COALESCE(scheduled_telegram_at, '') != ''
          AND scheduled_telegram_at <= ?
        ORDER BY scheduled_telegram_at ASC, COALESCE(social_score, 0) DESC
        """,
        (_iso(now),),
    ).fetchall()
    row = next(
        (
            queued for queued in rows
            if active_signal_ids is None or str(queued["signal_id"] or "") in active_signal_ids
        ),
        None,
    )
    if not row:
        return {"sent": 0, "failed": 0, "skipped": "no due queued posts"}

    post_id = row["post_id"]
    text = row["telegram_text"]
    if dry_run:
        return {
            "sent": 0,
            "failed": 0,
            "dry_run": True,
            "post_id": post_id,
            "telegram_text": text,
            "would_supersede": would_supersede,
        }
    attempt = int(row["telegram_attempt_count"] or 0) + 1
    # Claim before the network call. The dispatcher is normally serialized by
    # systemd, but this also prevents a manual CLI invocation from double-send.
    claimed = conn.execute(
        """
        UPDATE social_posts
        SET telegram_status = 'telegram_sending',
            telegram_attempt_count = ?,
            telegram_last_attempt_at = ?,
            telegram_next_retry_at = ''
        WHERE post_id = ? AND telegram_status = 'queued'
        """,
        (attempt, _iso(now), post_id),
    ).rowcount
    if claimed != 1:
        conn.commit()
        return {"sent": 0, "failed": 0, "skipped": "post already claimed"}
    conn.commit()
    bridge = bridge or TelegramBridge(
        bot_token=bot_token or os.environ.get("PMN_TELEGRAM_BOT_TOKEN", ""),
        chat_id=chat_id or os.environ.get("PMN_TELEGRAM_CHANNEL_ID", DEFAULT_TELEGRAM_CHANNEL_ID),
        dry_run=dry_run,
    )
    try:
        result = bridge.send_post(post_id, text)
    except Exception as exc:
        # A caller failure after the claim has unknown remote delivery state.
        result = {
            "ok": False,
            "error": f"Telegram bridge raised {type(exc).__name__}",
            "retryable": False,
            "delivery_unknown": True,
        }
    if result.get("ok"):
        conn.execute(
            """
            UPDATE social_posts
            SET telegram_status = 'sent_to_telegram',
                telegram_message_id = ?,
                telegram_sent_at = ?,
                telegram_attempt_count = ?,
                telegram_last_attempt_at = ?,
                telegram_next_retry_at = '',
                platform_status_json = ?
            WHERE post_id = ?
            """,
            (
                str(result.get("telegram_message_id") or ""),
                _iso(now),
                attempt,
                _iso(now),
                json_dumps(result),
                post_id,
            ),
        )
        conn.commit()
        return {"sent": 1, "failed": 0, "post_id": post_id}

    max_attempts = _positive_int_config(
        config,
        "telegram_max_attempts",
        "PMN_TELEGRAM_MAX_ATTEMPTS",
        DEFAULT_TELEGRAM_MAX_ATTEMPTS,
    )
    retry_base = _positive_int_config(
        config,
        "telegram_retry_base_seconds",
        "PMN_TELEGRAM_RETRY_BASE_SECONDS",
        DEFAULT_TELEGRAM_RETRY_BASE_SECONDS,
    )
    delivery_unknown = bool(result.get("delivery_unknown", False))
    retryable = bool(result.get("retryable", True)) and not delivery_unknown
    retry_after = _positive_int(result.get("retry_after_seconds"))
    should_retry = retryable and attempt < max_attempts
    next_retry = ""
    status = "telegram_delivery_unknown" if delivery_unknown else "telegram_failed"
    if should_retry:
        delay = retry_after or min(retry_base * (2 ** max(0, attempt - 1)), MAX_TELEGRAM_RETRY_SECONDS)
        next_retry = _iso(now + timedelta(seconds=delay))
        status = "queued"

    conn.execute(
        """
        UPDATE social_posts
        SET telegram_status = ?,
            telegram_attempt_count = ?,
            telegram_last_attempt_at = ?,
            telegram_next_retry_at = ?,
            scheduled_telegram_at = ?,
            error_log = ?,
            platform_status_json = ?
        WHERE post_id = ?
        """,
        (
            status,
            attempt,
            _iso(now),
            next_retry,
            next_retry,
            str(result.get("error") or "unknown Telegram error"),
            json_dumps(result),
            post_id,
        ),
    )
    conn.commit()
    return {
        "sent": 0,
        "failed": 1,
        "post_id": post_id,
        "error": result.get("error"),
        "attempt": attempt,
        "retry_scheduled": should_retry,
        "next_retry_at": next_retry or None,
        "terminal": not should_retry,
        "delivery_unknown": delivery_unknown,
    }


def replay_failed_telegram_post(
    conn: sqlite3.Connection,
    post_id: str,
    *,
    config: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Requeue one current-edition terminal failure without bypassing QA."""
    config = config or {}
    _ensure_connection_schema(conn, config)
    active_signal_ids = _active_edition_signal_ids(config)
    row = conn.execute(
        """
        SELECT post_id, signal_id, telegram_status, qa_json
        FROM social_posts
        WHERE post_id = ?
        """,
        (post_id,),
    ).fetchone()
    if not row:
        return {"requeued": 0, "reason": "post_not_found"}
    if str(row["telegram_status"] or "") != "telegram_failed":
        return {"requeued": 0, "reason": "post_not_terminal_failure"}
    signal_id = str(row["signal_id"] or "").strip()
    if active_signal_ids is not None and signal_id not in active_signal_ids:
        return {"requeued": 0, "reason": "post_not_in_current_approved_edition"}
    qa = _loads_json(row["qa_json"])
    if str(qa.get("status") or "") != "ready":
        return {"requeued": 0, "reason": "post_qa_not_ready"}

    when = _iso(now or datetime.now(timezone.utc))
    conn.execute(
        """
        UPDATE social_posts
        SET telegram_status = 'queued',
            telegram_attempt_count = 0,
            telegram_last_attempt_at = '',
            telegram_next_retry_at = ?,
            scheduled_telegram_at = ?,
            error_log = ''
        WHERE post_id = ?
        """,
        (when, when, post_id),
    )
    conn.commit()
    return {"requeued": 1, "post_id": post_id, "scheduled_telegram_at": when}


def build_evidence_from_story(row: dict[str, Any]) -> dict[str, Any]:
    """Build compact social evidence from one website-qualified story row."""
    story_json = _loads_json(row.get("story_json"))
    story_id = str(row.get("story_id") or story_json.get("story_id") or "")
    signal_id = str(row.get("signal_id") or story_json.get("signal_id") or story_id)
    market_id = str(row.get("market_id") or story_json.get("market_id") or "")
    headline = str(row.get("headline") or story_json.get("headline") or row.get("question") or "Market update").strip()
    source_url = str(row.get("source_url") or story_json.get("source_url") or row.get("url") or "")
    current_probability = _coalesce(story_json.get("probability"), story_json.get("current_probability"), row.get("probability"))
    previous_probability = _coalesce(story_json.get("previous_probability"), row.get("previous_probability"))
    delta_points = _coalesce(story_json.get("delta_points"), row.get("delta_points"))
    volume = _coalesce(story_json.get("volume_24h"), story_json.get("volume"), row.get("volume_24h"), row.get("volume"))
    liquidity = _coalesce(story_json.get("liquidity"), row.get("liquidity"))
    category = str(story_json.get("category") or row.get("category") or "")
    source = source_label(
        story_json.get("source") or row.get("source") or row.get("market_source"),
        market_id=market_id,
        source_url=source_url,
    )

    packet = {
        "post_id": _post_id(story_id, signal_id),
        "signal_id": signal_id,
        "story_id": story_id,
        "topic": _topic_from_category(category),
        "family": _family_from_category(category),
        "surface": "website_story",
        "market": {
            "question": str(story_json.get("question") or row.get("question") or headline),
            "source": source,
            "source_url": source_url,
            "market_id": market_id,
            "event_id": str(story_json.get("event_id") or row.get("event_id") or ""),
            "slug": str(row.get("slug") or story_json.get("slug") or row.get("market_slug") or ""),
        },
        "movement": {
            "window": str(story_json.get("window") or row.get("window") or ""),
            "previous_probability": _to_float(previous_probability),
            "current_probability": _to_float(current_probability),
            "delta_points": _to_float(delta_points),
            "direction": "up" if (_to_float(delta_points) or 0) > 0 else "down" if (_to_float(delta_points) or 0) < 0 else "",
            "trigger": str(story_json.get("trigger_type") or row.get("trigger_type") or ""),
            "volume": _to_float(volume),
            "liquidity": _to_float(liquidity),
        },
        "context": {
            "story_url": str(row.get("story_url") or story_json.get("story_url") or ""),
            "homepage_headline": headline,
            "article_lede": str(row.get("subtitle") or story_json.get("subtitle") or story_json.get("lede") or ""),
            "source_articles": story_json.get("external_context") or story_json.get("source_articles") or [],
            "supported_probabilities": _supported_probabilities(story_json),
        },
        "safety": {"known_limitations": []},
        "built_at": utc_now(),
    }
    packet["content_hash"] = _hash_packet(packet)
    return packet


def _load_website_qualified_story_rows(
    conn: sqlite3.Connection,
    *,
    active_signal_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    placeholders = ",".join("?" for _ in PUBLISHED_STORY_STATUSES)
    rows = conn.execute(
        f"""
        SELECT st.*, m.*
        FROM stories st
        LEFT JOIN markets m ON m.market_id = st.market_id
        WHERE st.status IN ({placeholders})
        ORDER BY COALESCE(st.first_published_at, st.published_at, st.last_requalified_at, st.story_id) DESC
        """,
        PUBLISHED_STORY_STATUSES,
    ).fetchall()
    selected: list[dict[str, Any]] = []
    for raw_row in rows:
        row = dict(raw_row)
        signal_id = str(row.get("signal_id") or "").strip()
        if active_signal_ids is not None and signal_id not in active_signal_ids:
            continue
        if not is_public_current_market(row, allow_near_settled=True):
            continue
        selected.append(row)
    return selected


def _current_edition_path(config: dict[str, Any]) -> Path | None:
    raw = (
        config.get("social_current_edition_path")
        or os.environ.get("PMN_SOCIAL_CURRENT_EDITION_PATH")
    )
    return Path(str(raw)).expanduser() if raw else None


def _current_edition_story_rows(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Return distinct public movement cards from the approved homepage JSON.

    This intentionally excludes special market rails without signal IDs.  It
    preserves current-edition-only safety while allowing retained lifecycle
    cards to reach Telegram even when their historical database status differs.
    """
    path = _current_edition_path(config)
    if path is None:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(payload, dict):
        return []
    candidates: list[dict[str, Any]] = []
    lead = payload.get("lead")
    if isinstance(lead, dict):
        candidates.append(lead)
    for key in ("breaking", "trending", "signals"):
        value = payload.get(key) or []
        if isinstance(value, list):
            candidates.extend(row for row in value if isinstance(row, dict))
    windows = payload.get("windowSections") or {}
    if isinstance(windows, dict):
        for value in windows.values():
            if isinstance(value, list):
                candidates.extend(row for row in value if isinstance(row, dict))

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in candidates:
        signal_id = str(card.get("signalId") or card.get("signal_id") or "").strip()
        story_id = str(card.get("storyId") or card.get("story_id") or "").strip()
        if not signal_id or not story_id or signal_id in seen:
            continue
        seen.add(signal_id)
        # Normalize the public JSON to the existing evidence-builder contract.
        row = dict(card)
        row.update({
            "signal_id": signal_id,
            "story_id": story_id,
            "identity_repaired_from": card.get("identityRepairedFrom") or card.get("identity_repaired_from"),
            "market_id": card.get("marketId") or card.get("market_id"),
            "source_url": card.get("sourceUrl") or card.get("source_url") or card.get("url"),
            "previous_probability": card.get("previousProbability") or card.get("previous_probability"),
            "delta_points": card.get("deltaPoints") or card.get("delta_points"),
            "volume_24h": card.get("volumeRaw") or card.get("volume_24h"),
            "liquidity": card.get("liquidityRaw") or card.get("liquidity"),
            "event_id": card.get("eventId") or card.get("event_id"),
            "market_slug": card.get("marketSlug") or card.get("market_slug"),
            "trigger_type": card.get("triggerType") or card.get("trigger_type"),
        })
        rows.append(row)
    return rows


def _current_edition_required(config: dict[str, Any]) -> bool:
    return _bool_config(
        config,
        "social_require_current_edition",
        "PMN_SOCIAL_REQUIRE_CURRENT_EDITION",
        default=False,
    )


def _active_edition_signal_ids(config: dict[str, Any]) -> set[str] | None:
    """Return the exact current public edition's movement-signal inventory.

    ``None`` keeps backwards-compatible test/manual behaviour. In production,
    strict mode returns an empty set on any missing/malformed edition so no
    historical database row can leak into Telegram.
    """
    path = _current_edition_path(config)
    required = _current_edition_required(config)
    if path is None:
        return set() if required else None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set() if required else None
    if not isinstance(payload, dict):
        return set() if required else None

    rows: list[dict[str, Any]] = []
    lead = payload.get("lead")
    if isinstance(lead, dict):
        rows.append(lead)
    for key in ("breaking", "trending", "signals"):
        value = payload.get(key) or []
        if isinstance(value, list):
            rows.extend(row for row in value if isinstance(row, dict))
    windows = payload.get("windowSections") or {}
    if isinstance(windows, dict):
        for value in windows.values():
            if isinstance(value, list):
                rows.extend(row for row in value if isinstance(row, dict))
    return {
        str(row.get("signalId") or row.get("signal_id") or "").strip()
        for row in rows
        if str(row.get("signalId") or row.get("signal_id") or "").strip()
    }


def _supersede_non_current_queued_posts(
    conn: sqlite3.Connection,
    active_signal_ids: set[str] | None,
) -> int:
    if active_signal_ids is None:
        return 0
    rows = conn.execute(
        "SELECT post_id, signal_id FROM social_posts WHERE telegram_status = 'queued'"
    ).fetchall()
    stale = [
        str(row[0])
        for row in rows
        if not str(row[1] or "").strip() or str(row[1]).strip() not in active_signal_ids
    ]
    if not stale:
        return 0
    conn.executemany(
        """
        UPDATE social_posts
        SET telegram_status = 'superseded_by_current_edition',
            scheduled_telegram_at = '',
            error_log = 'not present in current approved website edition'
        WHERE post_id = ? AND telegram_status = 'queued'
        """,
        ((post_id,) for post_id in stale),
    )
    return len(stale)


def _upsert_social_post(
    conn: sqlite3.Connection,
    evidence: dict[str, Any],
    post_result: dict[str, Any],
    qa: dict[str, Any],
    *,
    telegram_status: str,
) -> None:
    now = utc_now()
    post_id = evidence["post_id"]
    telegram_text = post_result.get("telegram_text", "")
    status_json = {"telegram": telegram_status, "copy": "built", "qa": qa.get("status")}
    conn.execute(
        """
        INSERT INTO social_posts (
            post_id, signal_id, story_id, cluster_key, x_text, image_prompt,
            image_path, approval_status, created_at, posted_at, x_url, post_json,
            topic, platform_status_json, telegram_status, telegram_message_id,
            telegram_sent_at, telegram_text, scheduled_telegram_at, local_received_at,
            social_score, quality_score, priority_tier, dedupe_key, content_hash,
            expires_at, evidence_json, qa_json, error_log, telegram_market_key,
            telegram_event_outcome_key
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(post_id) DO UPDATE SET
            signal_id = excluded.signal_id,
            story_id = excluded.story_id,
            cluster_key = excluded.cluster_key,
            x_text = excluded.x_text,
            post_json = excluded.post_json,
            topic = excluded.topic,
            platform_status_json = excluded.platform_status_json,
            approval_status = CASE
                WHEN social_posts.telegram_status = 'sent_to_telegram' THEN social_posts.approval_status
                ELSE excluded.approval_status
            END,
            telegram_status = CASE
                WHEN social_posts.telegram_status = 'sent_to_telegram' THEN social_posts.telegram_status
                ELSE excluded.telegram_status
            END,
            telegram_text = excluded.telegram_text,
            social_score = excluded.social_score,
            quality_score = excluded.quality_score,
            priority_tier = excluded.priority_tier,
            dedupe_key = excluded.dedupe_key,
            content_hash = excluded.content_hash,
            evidence_json = excluded.evidence_json,
            qa_json = excluded.qa_json,
            error_log = excluded.error_log,
            telegram_market_key = excluded.telegram_market_key,
            telegram_event_outcome_key = excluded.telegram_event_outcome_key
        """,
        (
            post_id,
            evidence.get("signal_id"),
            evidence.get("story_id"),
            qa.get("dedupe_key") or evidence.get("story_id") or evidence.get("signal_id"),
            telegram_text,
            None,
            None,
            "approved" if telegram_status == "queued" else telegram_status,
            now,
            None,
            None,
            json_dumps({"telegram_text": telegram_text, "post_result": post_result}),
            evidence.get("topic"),
            json_dumps(status_json),
            telegram_status,
            "",
            "",
            telegram_text,
            "",
            "",
            compute_social_priority_score(evidence),
            float(qa.get("quality_score") or 0.0),
            _priority_tier(evidence),
            qa.get("dedupe_key") or evidence.get("story_id") or evidence.get("signal_id"),
            evidence.get("content_hash"),
            "",
            json_dumps(evidence),
            json_dumps(qa),
            "; ".join(qa.get("hard_repairs") or []),
            _telegram_market_cooldown_key(evidence),
            _telegram_event_outcome_cooldown_key(evidence),
        ),
    )


def _record_social_error(conn: sqlite3.Connection, *, story_id: str, error: str) -> None:
    if not story_id:
        return
    post_id = _post_id(story_id, story_id)
    now = utc_now()
    conn.execute(
        """
        INSERT INTO social_posts (post_id, story_id, approval_status, created_at, telegram_status, error_log)
        VALUES (?, ?, 'failed', ?, 'needs_repair', ?)
        ON CONFLICT(post_id) DO UPDATE SET telegram_status='needs_repair', error_log=excluded.error_log
        """,
        (post_id, story_id, now, error),
    )


def _only_headline_number_mismatch(qa: dict[str, Any]) -> bool:
    """Treat website-headline/evidence numeric drift as warning, not filtering.

    The website headline is the requested Telegram base. If that public headline
    has already qualified, the social layer should not suppress it merely because
    compact evidence fields are stale or rounded differently.
    """
    repairs = list(qa.get("hard_repairs") or [])
    return bool(repairs) and all(r == "numbers in copy do not match evidence packet" for r in repairs)


def _sanitize_post_result(post_result: dict[str, Any]) -> dict[str, Any]:
    result = dict(post_result)
    result["telegram_text"] = _sanitize_telegram_text(str(result.get("telegram_text") or ""))
    result["character_count"] = len(result["telegram_text"])
    result["within_x_limit"] = len(result["telegram_text"]) <= 280
    return result


def _repair_post_result(evidence: dict[str, Any], post_result: dict[str, Any]) -> dict[str, Any]:
    # Rebuild from the approved evidence packet instead of mutating arbitrary
    # text. This preserves the required probability, venue, and OddsQ URL.
    return _sanitize_post_result(platform_copy.build_post_result(evidence))


def _sanitize_telegram_text(text: str) -> str:
    text = "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())
    return text.strip()


def _meets_telegram_broadcast_floor(evidence: dict[str, Any], minimum_delta: float) -> bool:
    delta = _to_float((evidence.get("movement") or {}).get("delta_points"))
    return delta is not None and abs(delta) >= minimum_delta


def _withhold_queued_below_broadcast_threshold(conn: sqlite3.Connection, minimum_delta: float) -> int:
    """Prevent legacy sub-threshold queue rows from being sent after a policy change."""
    rows = conn.execute(
        "SELECT post_id, evidence_json FROM social_posts WHERE telegram_status = 'queued'"
    ).fetchall()
    withheld: list[tuple[str]] = []
    for row in rows:
        evidence = _loads_json(row["evidence_json"])
        if not _meets_telegram_broadcast_floor(evidence, minimum_delta):
            withheld.append((str(row["post_id"]),))
    if withheld:
        conn.executemany(
            """
            UPDATE social_posts
            SET telegram_status = 'withheld_below_broadcast_threshold',
                error_log = 'withheld: movement below Telegram broadcast threshold'
            WHERE post_id = ?
            """,
            withheld,
        )
    return len(withheld)


def _positive_int_config(config: dict[str, Any], key: str, env_key: str, default: int) -> int:
    return _positive_int(config.get(key) or os.environ.get(env_key)) or default


def _positive_float_config(config: dict[str, Any], key: str, env_key: str, default: float) -> float:
    value = config.get(key) if key in config else os.environ.get(env_key)
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _positive_int(value: Any) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _supported_probabilities(story_json: dict[str, Any]) -> list[float]:
    values: list[float] = []
    for key in ("probability", "current_probability", "previous_probability"):
        value = _to_float(story_json.get(key))
        if value is not None:
            values.append(value)
    related = story_json.get("relatedMarkets") or story_json.get("related_markets") or []
    if isinstance(related, list):
        for item in related:
            if not isinstance(item, dict):
                continue
            for key in ("probability", "current_probability", "previous_probability"):
                value = _to_float(item.get(key))
                if value is not None:
                    values.append(value)
    return sorted(set(values))


def _recent_content_hashes(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    history_days: int,
    max_rows: int,
) -> set[str]:
    cutoff = _iso(now - timedelta(days=max(1, history_days)))
    rows = conn.execute(
        """
        SELECT content_hash FROM social_posts
        WHERE content_hash IS NOT NULL AND content_hash != ''
          AND telegram_status IN ('queued', 'sent_to_telegram', 'completed')
          AND (
              telegram_status = 'queued'
              OR telegram_sent_at >= ?
              OR (COALESCE(telegram_sent_at, '') = '' AND created_at >= ?)
          )
        ORDER BY COALESCE(NULLIF(telegram_sent_at, ''), created_at) DESC
        LIMIT ?
        """,
        (cutoff, cutoff, max(1, max_rows)),
    ).fetchall()
    return {str(r[0]) for r in rows if r[0]}


def _posted_or_queued_story_ids(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    history_days: int,
    max_rows: int,
) -> set[str]:
    cutoff = _iso(now - timedelta(days=max(1, history_days)))
    rows = conn.execute(
        """
        SELECT story_id FROM social_posts
        WHERE story_id IS NOT NULL AND story_id != ''
          AND telegram_status IN (
              'queued', 'telegram_sending', 'sent_to_telegram', 'completed',
              'duplicate_or_superseded', 'telegram_delivery_unknown'
          )
          AND (
              telegram_status IN ('queued', 'telegram_sending', 'telegram_delivery_unknown')
              OR telegram_sent_at >= ?
              OR (COALESCE(telegram_sent_at, '') = '' AND created_at >= ?)
          )
        ORDER BY COALESCE(NULLIF(telegram_sent_at, ''), created_at) DESC
        LIMIT ?
        """,
        (cutoff, cutoff, max(1, max_rows)),
    ).fetchall()
    return {str(r[0]) for r in rows if r[0]}


def _has_posted_or_queued_story_id(conn: sqlite3.Connection, story_ids: set[str]) -> bool:
    """Use the indexed story ID for permanent exact replay protection."""
    ids = sorted({value for value in story_ids if value})
    if not ids:
        return False
    placeholders = ", ".join("?" for _ in ids)
    row = conn.execute(
        f"""
        SELECT 1 FROM social_posts
        WHERE story_id IN ({placeholders})
          AND telegram_status IN (
              'queued', 'telegram_sending', 'sent_to_telegram', 'completed',
              'duplicate_or_superseded', 'telegram_delivery_unknown'
          )
        LIMIT 1
        """,
        ids,
    ).fetchone()
    return row is not None


def _telegram_market_identities(evidence: dict[str, Any]) -> set[str]:
    """Return every stable identity present in the evidence packet.

    Lifecycle repair can retain a source URL while temporarily losing a market
    ID, or vice versa. Using every available alias makes those representations
    intersect instead of creating a new Telegram delivery identity.
    """
    market = evidence.get("market") if isinstance(evidence.get("market"), dict) else {}
    identities: set[str] = set()
    market_id = str(market.get("market_id") or "").strip().lower()
    if market_id:
        identities.add(f"market:{market_id}")
    slug = str(market.get("slug") or "").strip().lower()
    if slug:
        identities.add(f"slug:{slug}")
    question = re.sub(r"[^a-z0-9]+", " ", str(market.get("question") or "").lower()).strip()
    source_url = str(market.get("source_url") or "").strip().lower().split("?", 1)[0].rstrip("/")
    if source_url and question:
        # Event URLs can contain several contracts. Pairing the URL with the
        # contract question preserves a market across ID churn without
        # collapsing distinct markets that happen to share an event page.
        identities.add(f"url-question:{source_url}|{question}")
    elif source_url:
        identities.add(f"url:{source_url}")
    return identities


def _telegram_market_identity(evidence: dict[str, Any]) -> str:
    """Compatibility helper for callers that need one preferred identity."""
    return next(iter(sorted(_telegram_market_identities(evidence))), "")


def _telegram_market_cooldown_key(evidence: dict[str, Any]) -> str:
    return _telegram_market_identity(evidence)


def _telegram_event_outcome_cooldown_key(evidence: dict[str, Any]) -> str:
    """Identify one outcome inside an event without collapsing its siblings."""
    market = evidence.get("market") if isinstance(evidence.get("market"), dict) else {}
    event_id = str(market.get("event_id") or "").strip().lower()
    source_url = str(market.get("source_url") or "").strip().lower().split("?", 1)[0].rstrip("/")
    event_key = f"event:{event_id}" if event_id else f"url:{source_url}" if source_url else ""
    question = re.sub(r"[^a-z0-9]+", " ", str(market.get("question") or "").lower()).strip()
    if not event_key or not question:
        return ""
    import hashlib

    digest = hashlib.sha256(f"{event_key}|{question}".encode("utf-8")).hexdigest()[:24]
    return f"event-outcome:{digest}"


def _telegram_identity_keys(evidence: dict[str, Any]) -> set[str]:
    """Return stable equivalence keys that survive story-ID churn.

    A story ID is an edition artifact and is intentionally not used here.  The
    underlying event/market key is combined with the verified probability pair:
    an equivalent story row is suppressed, while a genuinely new movement for
    the same event remains eligible.
    """
    market = evidence.get("market") if isinstance(evidence.get("market"), dict) else {}
    movement = evidence.get("movement") if isinstance(evidence.get("movement"), dict) else {}
    previous = movement.get("previous_probability")
    current = movement.get("current_probability")
    try:
        movement_key = f"{float(previous):.3f}:{float(current):.3f}"
    except (TypeError, ValueError):
        movement_key = "unknown"
    keys: set[str] = set()
    for market_key in _telegram_market_identities(evidence):
        keys.add(f"{market_key}:movement:{movement_key}")
    return keys


def _posted_or_queued_telegram_identities(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    history_days: int,
    market_cooldown_hours: float,
    event_cooldown_hours: float,
    max_rows: int,
) -> tuple[set[str], set[str], set[str]]:
    history_cutoff = now - timedelta(days=max(1, history_days))
    market_cutoff = now - timedelta(hours=max(0.1, market_cooldown_hours))
    event_cutoff = now - timedelta(hours=max(0.1, event_cooldown_hours))
    earliest_cutoff = _iso(min(history_cutoff, market_cutoff, event_cutoff))
    rows = conn.execute(
        """
        SELECT evidence_json, telegram_market_key, telegram_event_outcome_key,
               telegram_status, telegram_sent_at, created_at
        FROM social_posts
        WHERE COALESCE(evidence_json, '') != ''
          AND telegram_status IN (
              'queued', 'telegram_sending', 'sent_to_telegram', 'completed',
              'duplicate_or_superseded', 'telegram_delivery_unknown'
          )
          AND (
              telegram_status IN ('queued', 'telegram_sending', 'telegram_delivery_unknown')
              OR telegram_sent_at >= ?
              OR (COALESCE(telegram_sent_at, '') = '' AND created_at >= ?)
          )
        ORDER BY COALESCE(NULLIF(telegram_sent_at, ''), created_at) DESC
        LIMIT ?
        """,
        (earliest_cutoff, earliest_cutoff, max(1, max_rows)),
    ).fetchall()
    identities: set[str] = set()
    market_keys: set[str] = set()
    event_outcome_keys: set[str] = set()
    for row in rows:
        evidence = _loads_json(row["evidence_json"])
        status = str(row["telegram_status"] or "")
        activity_at = _parse_iso(str(row["telegram_sent_at"] or row["created_at"] or ""))
        nonterminal = status in {"queued", "telegram_sending", "telegram_delivery_unknown"}
        if nonterminal or (activity_at is not None and activity_at >= history_cutoff):
            identities.update(_telegram_identity_keys(evidence))
        market_key = str(row["telegram_market_key"] or "") or _telegram_market_cooldown_key(evidence)
        if market_key and (nonterminal or (activity_at is not None and activity_at >= market_cutoff)):
            market_keys.add(market_key)
        event_key = str(row["telegram_event_outcome_key"] or "") or _telegram_event_outcome_cooldown_key(evidence)
        if event_key and (nonterminal or (activity_at is not None and activity_at >= event_cutoff)):
            event_outcome_keys.add(event_key)
    return identities, market_keys, event_outcome_keys


def _quarantine_stale_sending_posts(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    timeout_seconds: int,
) -> int:
    """Fail closed on interrupted sends whose Telegram delivery is unknown."""
    rows = conn.execute(
        """
        SELECT post_id, telegram_last_attempt_at
        FROM social_posts
        WHERE telegram_status = 'telegram_sending'
        """
    ).fetchall()
    stale: list[tuple[str]] = []
    for row in rows:
        attempted_at = _parse_iso(str(row["telegram_last_attempt_at"] or ""))
        if attempted_at is None or (now - attempted_at).total_seconds() >= timeout_seconds:
            stale.append((str(row["post_id"]),))
    if stale:
        conn.executemany(
            """
            UPDATE social_posts
            SET telegram_status = 'telegram_delivery_unknown',
                scheduled_telegram_at = '',
                telegram_next_retry_at = '',
                error_log = 'delivery state unknown after interrupted Telegram send; manual reconciliation required'
            WHERE post_id = ? AND telegram_status = 'telegram_sending'
            """,
            stale,
        )
        conn.commit()
    return len(stale)


def _identity_repaired_from(row: dict[str, Any]) -> str:
    """Return a legacy story ID carried through a window-identity repair."""
    direct = str(
        row.get("identity_repaired_from")
        or row.get("identityRepairedFrom")
        or ""
    ).strip()
    if direct:
        return direct
    story_json = _loads_json(row.get("story_json"))
    return str(
        story_json.get("identity_repaired_from")
        or story_json.get("identityRepairedFrom")
        or ""
    ).strip()


def _last_telegram_sent_at(conn: sqlite3.Connection) -> datetime | None:
    row = conn.execute(
        """
        SELECT MAX(telegram_sent_at) FROM social_posts
        WHERE telegram_status = 'sent_to_telegram'
          AND COALESCE(telegram_sent_at, '') != ''
        """
    ).fetchone()
    if not row or not row[0]:
        return None
    return _parse_iso(row[0])


def _ensure_connection_schema(conn: sqlite3.Connection, config: dict[str, Any]) -> None:
    db_path = _db_path_for_connection(conn, config)
    if db_path:
        run_migrations(db_path)
    # Existing open connections see newly added columns in SQLite, but this also
    # acts as a cheap assertion that the table exists.
    conn.execute("SELECT post_id FROM social_posts LIMIT 0")


def _db_path_for_connection(conn: sqlite3.Connection, config: dict[str, Any]) -> str:
    if config.get("db_path"):
        return str(config["db_path"])
    rows = conn.execute("PRAGMA database_list").fetchall()
    for row in rows:
        try:
            if row[1] == "main" and row[2]:
                return str(row[2])
        except Exception:
            continue
    return ""


def _post_id(story_id: str, signal_id: str) -> str:
    base = story_id or signal_id or "unknown"
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(base)).strip("_")[:180]
    return f"telegram_{safe}"


def _priority_tier(evidence: dict[str, Any]) -> str:
    score = compute_social_priority_score(evidence)
    if score >= 80:
        return "A"
    if score >= 50:
        return "B"
    return "C"


def _topic_from_category(category: str) -> str:
    c = category.lower()
    if any(x in c for x in ("world", "politic", "election", "government")):
        return "politics"
    if any(x in c for x in ("crypto", "finance", "econom", "business", "macro")):
        return "asset"
    if "sport" in c:
        return "sports"
    if "tech" in c or "ai" in c:
        return "tech"
    return "other"


def _family_from_category(category: str) -> str:
    topic = _topic_from_category(category)
    return {
        "politics": "politics",
        "asset": "markets",
        "sports": "sports",
        "tech": "technology",
    }.get(topic, "general")


def _bool_config(config: dict[str, Any], key: str, env: str, *, default: bool = False) -> bool:
    if key in config:
        return bool(config[key])
    raw = os.environ.get(env)
    if raw is None or raw == "":
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on", "y"}


def _loads_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(str(value))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _coalesce(*values: Any) -> Any:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _hash_packet(packet: dict[str, Any]) -> str:
    stable = dict(packet)
    stable.pop("built_at", None)
    canonical = json.dumps(stable, sort_keys=True, ensure_ascii=False, default=str)
    import hashlib

    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
