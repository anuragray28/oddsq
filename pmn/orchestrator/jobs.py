"""Individual jobs: fetch, normalize, detect, curate, publish, cleanup, health.

Each job takes config plus an optional DB connection and returns a result dict.
Expected source failures are reported to the runner; hard process/DB failures propagate.
"""

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..collectors import polymarket, kalshi, galaxy, archive
from ..collectors.http import FetchError
from ..normalizers import polymarket as norm_poly, kalshi as norm_kalshi, galaxy as norm_galaxy
from ..signals.triggers import detect_and_upsert_signals
from ..curation.scoring import score_signals, rank_signals, diversify_by_cluster, update_signal_scores_in_db
from ..editorial.belief_shifts import select_belief_shift_candidates
from ..curation.policy import is_weird_or_low_quality
from ..publish.market_filters import is_noneditorial_public_market
from ..reporter.rule_based import build_story, build_social_draft
from ..reporter.validation import validate_story, validate_social_draft
from ..publish.frontend import publish_data_json, publish_frontend_v2
from ..publish.api_static import (
    publish_signals_api,
    publish_health_api,
    publish_intel_feed,
    publish_live_moves_api,
)
from ..publish.social_queue import queue_social_draft, persist_social_draft
from ..social.pipeline import run_social_telegram_cycle
from ..storage.db import connect, init_db, utc_now, json_dumps
from ..storage.snapshots import (
    fetch_current_market_rows,
    mark_stale_markets_for_source,
    normalize_storage_record,
    record_source_failure,
    record_source_success,
    write_market_snapshot,
)
from .config import load_config, get_db_path, get_out_dir
from ..editorial.movement_policy import is_public_movement
from ..newsroom.lifecycle import apply_story_clocks


_NORMALIZATION_SKIP_SAMPLE_LIMIT = 20
_NORMALIZATION_SKIP_WARNING_RATIO = 0.01
_NORMALIZATION_SKIP_FAILURE_RATIO = 0.10
_NORMALIZATION_SKIP_FAILURE_MIN_ATTEMPTS = 100


class _SourceIngestRejected(Exception):
    def __init__(self, reason_code: str, detail: str) -> None:
        super().__init__(detail)
        self.reason_code = reason_code


def _required_source_names(config: dict[str, Any]) -> set[str]:
    configured = {
        str(source).strip().lower()
        for source in config.get("sources", ["polymarket"])
        if str(source).strip()
    }
    required = config.get("required_sources")
    if required is None:
        required = configured if config.get("require_all_configured_sources", True) else {"polymarket"}
    return {
        str(source).strip().lower()
        for source in required
        if str(source).strip()
    }


def _bounded_config_number(
    config: dict[str, Any],
    key: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(config.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _normalization_identity(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    for key in ("market_id", "source_market_id", "id", "ticker", "slug", "marketId"):
        if value.get(key) not in (None, ""):
            return str(value[key])[:160]
    return None


def _normalization_quality(
    *,
    source: str,
    attempted: int,
    stored: int,
    skipped: int,
    ignored: int,
    samples: list[dict[str, Any]],
    warning_ratio: float,
    failure_ratio: float,
    failure_min_attempts: int,
    sample_limit: int,
) -> dict[str, Any]:
    denominator = stored + skipped
    skip_ratio = (skipped / denominator) if denominator else 0.0
    warning = bool(skipped and skip_ratio >= warning_ratio)
    collapse = bool(
        denominator >= failure_min_attempts
        and skipped
        and skip_ratio >= failure_ratio
    )
    return {
        "source": source,
        "attempted": attempted,
        "stored": stored,
        "skipped": skipped,
        "ignored": ignored,
        "skip_ratio": round(skip_ratio, 6),
        "warning": warning,
        "collapse": collapse,
        "warning_threshold": warning_ratio,
        "failure_threshold": failure_ratio,
        "failure_min_attempts": failure_min_attempts,
        "sample_limit": sample_limit,
        "samples": samples,
    }


def _public_story_signal(sig: dict[str, Any]) -> bool:
    """Public newsroom stories require material movement or liquid first reads."""
    return is_public_movement(sig)


def job_fetch_sources(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Stage source work without retaining a full raw market universe in RAM."""
    config = config or load_config()
    sources = config.get("sources", ["polymarket", "kalshi", "galaxy"])
    payloads = config.setdefault("_source_payloads", {})
    results = {}

    for src in sources:
        try:
            if src == "polymarket":
                # The complete Gamma traversal is consumed in normalize so
                # each compact page can be persisted and released immediately.
                # Fetching it here would retain 47k+ raw markets until the next
                # stage and exhaust the production VPS.
                config["_polymarket_stream_pending"] = {
                    "max_pages": int(config.get("max_pages_per_source", 750)),
                }
                results[src] = {"status": "ok", "count": 1, "streaming": True}
                continue
            elif src == "kalshi":
                # Defer the 70k+ Kalshi payload until Polymarket's stream has
                # normalized and released. Holding both source universes in
                # RAM would breach the 2 GB production-memory budget.
                config["_kalshi_fetch_pending"] = True
                results[src] = {"status": "ok", "count": 1, "streaming": True}
                continue
            elif src == "galaxy":
                payload = galaxy.collect_all()
            else:
                continue
            payloads[src] = payload
            if config.get("archive_raw", False):
                archive.archive_payload(src, "all", payload)
            results[src] = {"status": "ok", "count": _count_payload(payload)}
        except FetchError as e:
            if config.get("archive_raw", False):
                archive.archive_error(src, "all", str(e))
            results[src] = {
                "status": "error",
                "reason_code": f"http_{e.status_code}" if e.status_code else "fetch_error",
                "error": str(e)[:200],
            }

    return results


def job_normalize_and_store(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Normalize raw payloads and write to SQLite."""
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    sources = config.get("sources", ["polymarket", "kalshi", "galaxy"])
    total = 0
    skipped = 0
    source_counts = {}
    source_errors: dict[str, str] = {}
    source_diagnostics: dict[str, dict[str, Any]] = {}
    observation_time = str(config.setdefault("_cycle_observed_at", utc_now()))
    history_min_volume = float(config.get("snapshot_history_min_volume_24h", 10_000))
    store_raw_json = bool(config.get("store_raw_json", False))
    kalshi_history_min_depth = float(config.get("kalshi_min_book_depth_dollars", 1_000))
    kalshi_history_min_contracts = float(config.get("kalshi_min_contract_volume_24h", 500))
    skip_sample_limit = int(_bounded_config_number(
        config, "normalization_skip_sample_limit", _NORMALIZATION_SKIP_SAMPLE_LIMIT, 1, 50
    ))
    skip_warning_ratio = _bounded_config_number(
        config, "normalization_skip_warning_ratio", _NORMALIZATION_SKIP_WARNING_RATIO, 0.0, 1.0
    )
    skip_failure_ratio = max(skip_warning_ratio, _bounded_config_number(
        config, "normalization_skip_failure_ratio", _NORMALIZATION_SKIP_FAILURE_RATIO, 0.0, 1.0
    ))
    skip_failure_min_attempts = int(_bounded_config_number(
        config,
        "normalization_skip_failure_min_attempts",
        _NORMALIZATION_SKIP_FAILURE_MIN_ATTEMPTS,
        1,
        1_000_000,
    ))
    required_sources = _required_source_names(config)

    for source_index, src in enumerate(sources):
        # A source can fail after writing a partial page stream. Keep that
        # failed source out of the committed state while preserving successful
        # sibling sources and the last known-good public release.
        market_stream = None
        source_attempted = 0
        source_skipped = 0
        source_ignored = 0
        skip_samples: list[dict[str, Any]] = []
        quality: dict[str, Any] | None = None

        def record_skip(value: Any, reason: str, exc: Exception | None = None) -> None:
            nonlocal skipped, source_skipped
            skipped += 1
            source_skipped += 1
            if len(skip_samples) >= skip_sample_limit:
                return
            sample: dict[str, Any] = {
                "source": src,
                "market_id": _normalization_identity(value),
                "reason": reason,
            }
            if exc is not None:
                sample["error_type"] = type(exc).__name__
                sample["error"] = str(exc)[:200]
            skip_samples.append(sample)

        savepoint = f"source_ingest_{source_index}"
        conn.execute(f"SAVEPOINT {savepoint}")
        try:
            if src == "polymarket" and config.get("_polymarket_stream_pending"):
                stream_config = config["_polymarket_stream_pending"]
                records = None
                payload = None
                market_stream = polymarket.stream_markets(
                    max_pages=int(stream_config.get("max_pages", 750)),
                )
                source_complete = False
                market_pages = 0
                source_raw_count = 0
                source_duplicate_count = 0
            elif src == "polymarket":
                payload = config.get("_source_payloads", {}).get(src) or polymarket.collect_all(
                    max_pages=int(config.get("max_pages_per_source", 750)),
                    include_events=bool(config.get("polymarket_fetch_events", False)),
                )
                records = norm_poly.normalize_polymarket_payload(payload)
            elif src == "kalshi":
                payload = config.get("_source_payloads", {}).get(src) or kalshi.collect_all()
                records = norm_kalshi.iter_normalized_kalshi_payload(payload)
            elif src == "galaxy":
                payload = config.get("_source_payloads", {}).get(src) or galaxy.collect_all()
                records = norm_galaxy.normalize_galaxy_payload(payload)
            else:
                continue

            count = 0
            seen_market_ids: set[str] = set()
            raw_record_pages = market_stream if market_stream is not None else (records,)
            for raw_page in raw_record_pages:
                if raw_page is None:
                    continue
                if market_stream is not None:
                    page_records: list[tuple[Any, Any]] = []
                    for raw in raw_page:
                        source_attempted += 1
                        try:
                            rec = norm_poly.normalize_polymarket_market(raw)
                        except (TypeError, ValueError, KeyError) as exc:
                            record_skip(raw, "normalizer_exception", exc)
                            continue
                        if rec is None:
                            record_skip(raw, "normalizer_returned_none")
                            continue
                        page_records.append((rec, raw))
                else:
                    page_records = []
                    for rec in raw_page:
                        source_attempted += 1
                        if rec is None:
                            record_skip(rec, "normalizer_returned_none")
                            continue
                        page_records.append((rec, rec))
                for rec, diagnostic_value in page_records:
                    if rec is None:
                        continue
                    try:
                        if rec.get("kind") == "research_note":
                            # Skip Galaxy research notes for snapshot storage
                            source_ignored += 1
                            continue
                        stored_record = normalize_storage_record(
                            rec,
                            store_raw_json=store_raw_json,
                        )
                        volume_24h = float(stored_record.get("volume_24h") or 0.0)
                        if src == "kalshi":
                            # Kalshi reports activity in contracts, not USD.
                            # Preserve history only for the bounded candidate
                            # pool; every other row still gets current state.
                            store_history = (
                                float(rec.get("top_of_book_depth_dollars") or 0.0) >= kalshi_history_min_depth
                                and float(rec.get("volume_24h_contracts") or 0.0) >= kalshi_history_min_contracts
                            )
                        else:
                            store_history = volume_24h >= history_min_volume
                        write_market_snapshot(
                            conn,
                            stored_record,
                            observed_at=observation_time,
                            store_raw_json=store_raw_json,
                            store_history=store_history,
                            normalized_record=True,
                        )
                        if stored_record.get("market_id"):
                            seen_market_ids.add(str(stored_record["market_id"]))
                        count += 1
                    except (TypeError, ValueError, KeyError) as exc:
                        record_skip(diagnostic_value, "storage_normalization_exception", exc)
            if market_stream is not None:
                source_complete = bool(market_stream.meta.get("complete"))
                market_pages = int(market_stream.meta.get("market_pages") or 0)
                source_raw_count = int(market_stream.meta.get("market_raw_count") or 0)
                source_duplicate_count = int(market_stream.meta.get("market_duplicate_count") or 0)
            quality = _normalization_quality(
                source=src,
                attempted=source_attempted,
                stored=count,
                skipped=source_skipped,
                ignored=source_ignored,
                samples=skip_samples,
                warning_ratio=skip_warning_ratio,
                failure_ratio=skip_failure_ratio,
                failure_min_attempts=skip_failure_min_attempts,
                sample_limit=skip_sample_limit,
            )
            source_diagnostics.setdefault(src, {})["normalization"] = quality
            if quality["collapse"]:
                raise _SourceIngestRejected(
                    "normalization_collapse",
                    f"source={src}:stored={count}:skipped={source_skipped}:"
                    f"skip_ratio={quality['skip_ratio']}:threshold={skip_failure_ratio}",
                )

            stale_result = None
            if market_stream is None:
                source_complete = bool((payload.get("_meta") or {}).get("complete")) if isinstance(payload, dict) else False
            if src in required_sources and src in {"polymarket", "kalshi"}:
                if source_complete is not True:
                    raise _SourceIngestRejected(
                        "incomplete_traversal",
                        f"{src} traversal did not reach a complete terminal page",
                    )
                if count <= 0:
                    raise _SourceIngestRejected(
                        "zero_complete_rows",
                        f"{src} traversal completed without any stored market rows",
                    )
            if src in {"polymarket", "kalshi"} and seen_market_ids and source_complete:
                stale_result = mark_stale_markets_for_source(
                    conn,
                    "Polymarket" if src == "polymarket" else "Kalshi",
                    seen_market_ids=seen_market_ids,
                    grace_hours=float(config.get("source_stale_grace_hours", 24)),
                )
            record_source_success(conn, src, count)
            source_counts[src] = count
            if src in {"polymarket", "kalshi"}:
                source_counts[f"{src}_complete"] = source_complete
            if src == "polymarket":
                source_counts["polymarket_complete"] = source_complete
                source_counts["polymarket_pages"] = (
                    market_pages if market_stream is not None
                    else int((payload.get("_meta") or {}).get("market_pages") or 0)
                )
                if market_stream is not None:
                    source_counts["polymarket_raw_rows"] = source_raw_count
                    source_counts["polymarket_duplicate_rows"] = source_duplicate_count
                    source_counts["polymarket_request_latency_seconds"] = dict(
                        market_stream.meta.get("request_latency_seconds") or {}
                    )
                    source_diagnostics[src] = {
                        **dict(market_stream.meta),
                        "normalization": quality,
                    }
            if stale_result:
                source_counts[f"{src}_stale_markets"] = stale_result["stale_markets"]
            total += count
            if src == "kalshi":
                # The shadow lifecycle re-reads compact normalized SQLite rows;
                # retaining a 70k-market collector payload after storage would
                # needlessly compete with the 2 GB production memory budget.
                config.get("_source_payloads", {}).pop(src, None)
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        except (FetchError, _SourceIngestRejected) as e:
            conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            record_source_failure(conn, src, str(e))
            source_counts[src] = 0
            if src in {"polymarket", "kalshi"}:
                source_counts[f"{src}_complete"] = False
            source_errors[src] = str(e)[:500]
            if quality is None:
                quality = _normalization_quality(
                    source=src,
                    attempted=source_attempted,
                    stored=0,
                    skipped=source_skipped,
                    ignored=source_ignored,
                    samples=skip_samples,
                    warning_ratio=skip_warning_ratio,
                    failure_ratio=skip_failure_ratio,
                    failure_min_attempts=skip_failure_min_attempts,
                    sample_limit=skip_sample_limit,
                )
            stored_before_rollback = int(quality.get("stored") or 0)
            quality = {
                **quality,
                "stored": 0,
                "stored_before_rollback": stored_before_rollback,
                "rolled_back": True,
            }
            stream_meta = getattr(market_stream, "meta", None)
            reason_code = (
                e.reason_code
                if isinstance(e, _SourceIngestRejected)
                else (f"http_{e.status_code}" if e.status_code else "fetch_error")
            )
            source_diagnostics[src] = {
                **(dict(stream_meta) if isinstance(stream_meta, dict) else source_diagnostics.get(src, {})),
                "complete": False,
                "reason_code": reason_code,
                "error_type": type(e).__name__,
                "error": str(e)[:500],
                "normalization": quality,
            }
        except Exception:
            # Database, memory, assertion, and programming failures are never
            # source availability. Roll back this source and preserve the hard
            # exception so the caller cannot misclassify corruption as outage.
            conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            if close_conn:
                conn.close()
            raise

    if close_conn:
        conn.commit()
        conn.close()

    return {
        "total": total,
        "skipped": skipped,
        "source_counts": source_counts,
        "source_errors": source_errors,
        "source_diagnostics": source_diagnostics,
    }


def job_detect_signals(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Run delta engine and upsert signals."""
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    try:
        delta_count, new_vol_count = detect_and_upsert_signals(conn)
        if close_conn:
            conn.commit()
        return {"delta_signals": delta_count, "new_volume_signals": new_vol_count}
    finally:
        if close_conn:
            conn.close()


def job_curate_signals(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Score, rank, and diversify signals. Persist scores to DB."""
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    try:
        conn.execute("UPDATE signals SET status = 'candidate' WHERE status = 'curated'")
        scored = score_signals(conn, status="candidate")
        ranked = rank_signals(scored, top_n=50)
        update_signal_scores_in_db(conn, ranked)
        buckets = diversify_by_cluster(ranked)

        # Promote lead/hot/sharp signals to 'curated'
        for sig in buckets["lead"] + buckets["hot"] + buckets["sharp"]:
            conn.execute(
                "UPDATE signals SET status = 'curated' WHERE signal_id = ?",
                (sig["signal_id"],),
            )

        if close_conn:
            conn.commit()
        return {
            "scored": len(scored),
            "lead": len(buckets["lead"]),
            "hot": len(buckets["hot"]),
            "sharp": len(buckets["sharp"]),
            "browse": len(buckets["browse"]),
        }
    finally:
        if close_conn:
            conn.close()


def job_publish_frontend(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Build data.json, frontend v2 payload, and story pages from curated signals."""
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    try:
        # Fetch curated signals with market info
        rows = conn.execute(
            "SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug "
            "FROM signals s LEFT JOIN markets m ON m.market_id = s.market_id "
            "WHERE s.status = 'curated' ORDER BY s.editorial_score DESC LIMIT 100"
        ).fetchall()

        stories = []
        for row in rows:
            sig = dict(row)
            if not _public_story_signal(sig):
                continue
            if (
                is_weird_or_low_quality(sig.get("question"), sig.get("category"))
                or is_noneditorial_public_market(sig)
            ):
                continue
            story = build_story(sig)
            v = validate_story(story)
            if v["valid"]:
                stories.append(story.to_dict())

        health_rows = [dict(r) for r in conn.execute("SELECT * FROM source_health").fetchall()]

        # Fetch ALL latest market snapshots for browse mode + category desks
        all_markets: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
        market_rows = fetch_current_market_rows(conn)
        for mr in market_rows:
            mdict = dict(mr)
            # Separate snapshot fields from market fields
            snap = {
                "probability": mdict.pop("probability", None),
                "volume_24h": mdict.pop("volume_24h", None),
                "liquidity": mdict.pop("liquidity", None),
                "observed_at": mdict.pop("observed_at", None),
            }
            all_markets.append((mdict, snap))

        # Publish data.json (legacy)
        publish_root = get_out_dir(config)
        data_path = publish_data_json(
            stories,
            out_path=publish_root / "data.json",
            source_health=health_rows,
        )

        # Publish frontend v2 (includes all markets for browse)
        frontend_v2_path = publish_frontend_v2(
            stories,
            out_dir=publish_root / "frontend" / "v2",
            source_health=health_rows,
            all_markets=all_markets,
        )

        # Persist stories to DB
        for st in stories:
            now = utc_now()
            st = apply_story_clocks(st, st, None, generated_copy=True, now_text=now)
            conn.execute(
                "INSERT INTO stories (story_id, signal_id, market_id, slug, headline, subtitle, body, "
                "story_url, source_url, published_at, first_published_at, last_refreshed_at, "
                "last_requalified_at, last_rewritten_at, expires_at, next_review_at, status, story_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(story_id) DO UPDATE SET "
                "headline=excluded.headline, subtitle=excluded.subtitle, body=excluded.body, "
                "story_url=excluded.story_url, source_url=excluded.source_url, "
                "published_at=COALESCE(stories.published_at, excluded.published_at), "
                "first_published_at=COALESCE(stories.first_published_at, excluded.first_published_at, stories.published_at), "
                "last_refreshed_at=excluded.last_refreshed_at, "
                "last_requalified_at=COALESCE(excluded.last_requalified_at, stories.last_requalified_at), "
                "last_rewritten_at=COALESCE(excluded.last_rewritten_at, stories.last_rewritten_at), "
                "expires_at=excluded.expires_at, next_review_at=excluded.next_review_at, "
                "status=excluded.status, story_json=excluded.story_json",
                (
                    st["story_id"], st["signal_id"], st["market_id"], st.get("slug"),
                    st["headline"], st["subtitle"], st["body"],
                    None,  # OddsQ no longer publishes story pages
                    st.get("source_url"), st.get("published_at"), st.get("first_published_at"),
                    st.get("last_refreshed_at"), st.get("last_requalified_at"),
                    st.get("last_rewritten_at"), st.get("expires_at"), st.get("next_review_at"),
                    "published", json_dumps(st),
                ),
            )

        if close_conn:
            conn.commit()
        return {
            "data_json": str(data_path),
            "frontend_v2": str(frontend_v2_path),
            "story_pages": len(story_paths),
            "stories_persisted": len(stories),
            "markets_in_frontend": len(all_markets),
        }
    finally:
        if close_conn:
            conn.close()


def job_publish_static_api(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Write static API JSON files."""
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    try:
        api_out = Path(os.environ["PMN_API_OUT_DIR"]) if os.environ.get("PMN_API_OUT_DIR") else get_out_dir(config) / "api" / "v1"
        canonical_paths = {
            "signals_api": api_out / "signals.json",
            "health_api": api_out / "health.json",
            "intel_feed": api_out / "intel-feed.json",
            "live_moves_api": api_out / "live-moves.json",
        }
        if os.environ.get("PMN_API_OUT_DIR") and all(path.is_file() for path in canonical_paths.values()):
            # The frontend publisher has already built these five files from
            # one AI-approved story/signal inventory. Re-querying the live DB
            # here can select a slightly newer evidence row and create a
            # split-brain candidate where story facts no longer match its
            # exact signal. Preserve the staged edition as the sole public
            # source of truth; standalone API runs still regenerate normally.
            return {
                **{key: str(path) for key, path in canonical_paths.items()},
                "preserved_existing_candidate": True,
            }

        signals = [dict(r) for r in conn.execute(
            "SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug "
            "FROM signals s LEFT JOIN markets m ON m.market_id = s.market_id "
            "WHERE s.status IN ('candidate', 'curated') "
            "ORDER BY COALESCE(s.editorial_score, 0) DESC, s.detected_at DESC LIMIT 1000"
        ).fetchall()]
        belief_shift_signals = select_belief_shift_candidates(
            conn,
            assign_public=False,
            allow_near_settled=True,
            allowed_source_keys={
                "polymarket",
                *( {"kalshi"} if config.get("kalshi_public_enabled", False)
                   and "kalshi" in {str(source).lower() for source in config.get("sources", [])} else set() ),
            },
        )
        signals_api_rows = belief_shift_signals
        live_signals = belief_shift_signals
        stories = [dict(r) for r in conn.execute(
            "SELECT st.*, m.source AS source, m.url AS source_url, m.slug AS market_slug "
            "FROM stories st LEFT JOIN markets m ON m.market_id = st.market_id "
            "WHERE st.status IN ('published', 'published_active', 'published_developing') "
            "ORDER BY COALESCE(st.first_published_at, st.published_at) DESC LIMIT 200"
        ).fetchall()]
        health = [dict(r) for r in conn.execute("SELECT * FROM source_health").fetchall()]

        p1 = publish_signals_api(signals_api_rows, out_dir=api_out, allow_near_settled=True)
        p3 = publish_health_api(health, out_dir=api_out)
        p4 = publish_intel_feed(signals_api_rows, out_dir=api_out)
        p5 = publish_live_moves_api(
            live_signals,
            out_dir=api_out,
            assign_public=False,
            allow_near_settled=True,
        )

        return {
            "signals_api": str(p1),
            "health_api": str(p3),
            "intel_feed": str(p4),
            "live_moves_api": str(p5),
        }
    finally:
        if close_conn:
            conn.close()


def job_publish_social_queue(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Run the active Telegram social path from website-qualified stories.

    This replaces the older curated-signal/social-draft flow. The website story
    table is the source of truth: if a story qualified for the website, social QA
    may repair or dedupe the package, but it does not apply another editorial
    filter.
    """
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    try:
        result = run_social_telegram_cycle(conn, config)
        if close_conn:
            conn.commit()
        return result
    finally:
        if close_conn:
            conn.close()


def job_health_snapshot(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Capture a health snapshot."""
    config = config or load_config()
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))

    try:
        health_sources = {_canonical_source_key(r["source"]) for r in conn.execute("SELECT source FROM source_health").fetchall()}
        counts = {}
        for row in conn.execute("SELECT source, COUNT(*) AS c FROM market_snapshots GROUP BY source").fetchall():
            key = _canonical_source_key(row["source"])
            counts[key] = counts.get(key, 0) + int(row["c"] or 0)
            health_sources.add(key)
        sources = sorted(health_sources)
        for src in sources:
            counts.setdefault(src, 0)

        health = {
            "sources": sources,
            "snapshot_counts": counts,
            "generated_at": utc_now(),
        }
        out_dir = get_out_dir(config)
        out_dir.mkdir(parents=True, exist_ok=True)
        import json
        (out_dir / "health.json").write_text(json.dumps(health, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
        return health
    finally:
        if close_conn:
            conn.close()


def _count_payload(payload: Any) -> int:
    if isinstance(payload, dict):
        total = 0
        for v in payload.values():
            if isinstance(v, list):
                total += len(v)
        return total or 1
    if isinstance(payload, list):
        return len(payload)
    return 1


def _canonical_source_key(source: Any) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return raw.strip() or "unknown"
