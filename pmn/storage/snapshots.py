"""PMN market snapshot persistence.

Write normalized market records into SQLite without breaking the existing
static-site pipeline.
"""

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import json_dumps, make_id, utc_now


def parse_money(text: str | int | float | None) -> float:
    """Convert human money strings into float dollars.

    Examples:
        parse_money("$542K")   -> 542000.0
        parse_money("$1.2M")   -> 1200000.0
        parse_money("$2B")     -> 2000000000.0
        parse_money("$0")      -> 0.0
        parse_money(542000)    -> 542000.0
        parse_money(None)      -> 0.0
    """
    if isinstance(text, (int, float)):
        return float(text)
    if not text:
        return 0.0
    s = str(text).strip().replace(",", "").replace("$", "").lower()
    if s == "" or s == "n/a":
        return 0.0
    m = re.match(r"^([0-9]*\.?[0-9]+)\s*([kmb]?)\s*$", s)
    if not m:
        return 0.0
    val = float(m.group(1))
    mult = {"k": 1e3, "m": 1e6, "b": 1e9, "": 1}.get(m.group(2), 1)
    return val * mult


def _slugify_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _stable_hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first_money(item: dict[str, Any], *keys: str) -> float:
    for key in keys:
        value = item.get(key)
        if value is None or value == "":
            continue
        parsed = parse_money(value)
        if parsed > 0:
            return parsed
    return 0.0


def normalize_storage_record(
    item: dict[str, Any],
    *,
    store_raw_json: bool = True,
) -> dict[str, Any]:
    """Map a current PMN item (as produced by generate_real_pmn_data.py) into storage fields.

    Current item keys supported:
        source, slug, question, headline, category, url,
        probability, volume24h, liquidity, updatedAt
    """
    source = str(item.get("source") or "Unknown")
    source_key = _slugify_key(source) or "unknown"
    slug = str(item.get("slug") or "")
    slug_key = _slugify_key(slug)
    if slug_key:
        market_id = f"{source_key}:{slug_key}"
    else:
        stable_seed = json_dumps(
            {
                "source": source,
                "url": item.get("url"),
                "question": item.get("question"),
                "headline": item.get("headline"),
                "raw": item.get("raw"),
            }
        )
        market_id = f"{source_key}:noslug-{_stable_hash(stable_seed)}"
    # source_market_id: strip common prefixes for readability, fallback to slug
    source_market_id = slug
    if source_market_id.startswith("poly-"):
        source_market_id = source_market_id[5:]
    elif source_market_id.startswith("kalshi-"):
        source_market_id = source_market_id[7:]

    return {
        "market_id": market_id,
        "source": source,
        "source_market_id": item.get("source_market_id") or item.get("sourceMarketId") or source_market_id or None,
        "slug": slug or None,
        "question": str(item.get("question") or "").strip() or None,
        "category": str(item.get("category") or "").strip() or None,
        "url": str(item.get("source_url") or item.get("sourceUrl") or item.get("url") or "").strip() or None,
        "probability": _safe_float(item.get("probability")),
        "volume_24h": _first_money(item, "volume24h", "volume24hr", "volume24hrClob", "volume_24h", "volumeNum", "volume"),
        "liquidity": _first_money(item, "liquidity", "liquidityNum", "liquidityClob"),
        # Keep compact source-specific activity metadata in current state even
        # when raw collector payloads are intentionally discarded.
        "activity_value": _safe_float(item.get("activity_value") or item.get("activityValue") or item.get("volume_24h_contracts")),
        "activity_unit": _text(item.get("activity_unit") or item.get("activityUnit") or item.get("volume_24h_unit")),
        "top_of_book_depth_dollars": _safe_float(item.get("top_of_book_depth_dollars") or item.get("topOfBookDepthDollars")),
        "liquidity_method": _text(item.get("liquidity_method") or item.get("liquidityMethod")),
        "updated_at": str(item.get("updatedAt") or item.get("updated_at")) if (item.get("updatedAt") or item.get("updated_at")) else None,
        # Production does not retain raw venue payloads. Avoid serializing the
        # same 200k+ dictionaries merely to discard them before SQLite write.
        "raw_json": json_dumps(item.get("raw", item)) if store_raw_json else None,
        "event_id": _text(item.get("event_id") or item.get("eventId")),
        "event_slug": _text(item.get("event_slug") or item.get("eventSlug")),
        "event_title": _text(item.get("event_title") or item.get("eventTitle")),
        "condition_id": _text(item.get("condition_id") or item.get("conditionId")),
        "question_id": _text(item.get("question_id") or item.get("questionId") or item.get("questionID")),
        "yes_token_id": _text(item.get("yes_token_id") or item.get("yesTokenId")),
        "no_token_id": _text(item.get("no_token_id") or item.get("noTokenId")),
        "clob_token_ids_json": _json_list(item.get("clob_token_ids") or item.get("clobTokenIds")),
        "related_market_ids_json": _json_list(item.get("related_market_ids") or item.get("relatedMarketIds")),
        "canonical_event_url": _text(item.get("canonical_event_url") or item.get("canonicalEventUrl")),
        "canonical_market_url": _text(item.get("canonical_market_url") or item.get("canonicalMarketUrl")),
        # Normalizers may already have canonical lifecycle names; retain them
        # before falling back to the provider's raw API spellings.
        "market_created_at": _text(_raw_value(item, "market_created_at", "createdAt", "created_at")),
        "market_start_date": _text(_raw_value(item, "market_start_date", "startDate", "start_date")),
        "market_end_date": _text(_raw_value(item, "market_end_date", "endDate", "end_date")),
        "active": _bool_int(_raw_value(item, "active")),
        "closed": _bool_int(_raw_value(item, "closed")),
        "archived": _bool_int(_raw_value(item, "archived")),
        "accepting_orders": _bool_int(_raw_value(item, "acceptingOrders", "accepting_orders")),
        "source_one_week_price_change": _safe_float(_raw_value(item, "oneWeekPriceChange", "one_week_price_change")),
        "source_one_month_price_change": _safe_float(_raw_value(item, "oneMonthPriceChange", "one_month_price_change")),
        "source_one_hour_price_change": _safe_float(_raw_value(item, "oneHourPriceChange", "one_hour_price_change")),
        "source_one_day_price_change": _safe_float(_raw_value(item, "oneDayPriceChange", "one_day_price_change")),
        "source_volume_1wk": _safe_float(_raw_value(item, "volume1wk", "volume_1wk")),
        "source_volume_1mo": _safe_float(_raw_value(item, "volume1mo", "volume_1mo")),
    }


def _text(value: Any) -> str | None:
    if value in (None, "", [], {}):
        return None
    return str(value).strip() or None


def _json_list(value: Any) -> str | None:
    if value in (None, "", [], {}):
        return None
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                value = parsed
            else:
                value = [part.strip() for part in value.split(",") if part.strip()]
        except Exception:
            value = [part.strip() for part in value.split(",") if part.strip()]
    if not isinstance(value, list):
        value = [value]
    return json_dumps([str(v) for v in value if v not in (None, "")])


def _raw_value(item: dict[str, Any], *keys: str) -> Any:
    """Return a value from normalized item or its embedded raw payload."""
    raw = item.get("raw")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = {}
    if not isinstance(raw, dict):
        raw = {}
    for key in keys:
        if item.get(key) not in (None, ""):
            return item.get(key)
        if raw.get(key) not in (None, ""):
            return raw.get(key)
    return None


def _bool_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y"}:
        return 1
    if text in {"0", "false", "no", "n"}:
        return 0
    return None


def upsert_market(conn: sqlite3.Connection, record: dict[str, Any], seen_at: str | None = None) -> None:
    """Insert a market or update last_seen_at if it already exists."""
    now = seen_at or utc_now()
    conn.execute(
        """
        INSERT INTO markets (
            market_id, source, source_market_id, slug, question,
            category, url, first_seen_at, last_seen_at, status, raw_json,
            event_id, event_slug, event_title, condition_id, question_id,
            yes_token_id, no_token_id, clob_token_ids_json, related_market_ids_json,
            canonical_event_url, canonical_market_url, market_created_at,
            market_start_date, market_end_date, active, closed, archived,
            accepting_orders, source_one_week_price_change,
            source_one_month_price_change, source_one_hour_price_change,
            source_one_day_price_change, source_volume_1wk, source_volume_1mo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market_id) DO UPDATE SET
            last_seen_at = excluded.last_seen_at,
            status = COALESCE(NULLIF(excluded.status, ''), markets.status),
            source_market_id = COALESCE(excluded.source_market_id, markets.source_market_id),
            raw_json = excluded.raw_json,
            question = COALESCE(excluded.question, markets.question),
            category = COALESCE(excluded.category, markets.category),
            url = COALESCE(excluded.url, markets.url),
            event_id = COALESCE(excluded.event_id, markets.event_id),
            event_slug = COALESCE(excluded.event_slug, markets.event_slug),
            event_title = COALESCE(excluded.event_title, markets.event_title),
            condition_id = COALESCE(excluded.condition_id, markets.condition_id),
            question_id = COALESCE(excluded.question_id, markets.question_id),
            yes_token_id = COALESCE(excluded.yes_token_id, markets.yes_token_id),
            no_token_id = COALESCE(excluded.no_token_id, markets.no_token_id),
            clob_token_ids_json = COALESCE(excluded.clob_token_ids_json, markets.clob_token_ids_json),
            related_market_ids_json = COALESCE(excluded.related_market_ids_json, markets.related_market_ids_json),
            canonical_event_url = COALESCE(excluded.canonical_event_url, markets.canonical_event_url),
            canonical_market_url = COALESCE(excluded.canonical_market_url, markets.canonical_market_url),
            market_created_at = COALESCE(excluded.market_created_at, markets.market_created_at),
            market_start_date = COALESCE(excluded.market_start_date, markets.market_start_date),
            market_end_date = COALESCE(excluded.market_end_date, markets.market_end_date),
            active = COALESCE(excluded.active, markets.active),
            closed = COALESCE(excluded.closed, markets.closed),
            archived = COALESCE(excluded.archived, markets.archived),
            accepting_orders = COALESCE(excluded.accepting_orders, markets.accepting_orders),
            source_one_week_price_change = COALESCE(excluded.source_one_week_price_change, markets.source_one_week_price_change),
            source_one_month_price_change = COALESCE(excluded.source_one_month_price_change, markets.source_one_month_price_change),
            source_one_hour_price_change = COALESCE(excluded.source_one_hour_price_change, markets.source_one_hour_price_change),
            source_one_day_price_change = COALESCE(excluded.source_one_day_price_change, markets.source_one_day_price_change),
            source_volume_1wk = COALESCE(excluded.source_volume_1wk, markets.source_volume_1wk),
            source_volume_1mo = COALESCE(excluded.source_volume_1mo, markets.source_volume_1mo)
        """,
        (
            record["market_id"],
            record["source"],
            record.get("source_market_id"),
            record.get("slug"),
            record.get("question"),
            record.get("category"),
            record.get("url"),
            now,
            now,
            "active",
            record.get("raw_json", "{}"),
            record.get("event_id"),
            record.get("event_slug"),
            record.get("event_title"),
            record.get("condition_id"),
            record.get("question_id"),
            record.get("yes_token_id"),
            record.get("no_token_id"),
            record.get("clob_token_ids_json"),
            record.get("related_market_ids_json"),
            record.get("canonical_event_url"),
            record.get("canonical_market_url"),
            record.get("market_created_at"),
            record.get("market_start_date"),
            record.get("market_end_date"),
            record.get("active"),
            record.get("closed"),
            record.get("archived"),
            record.get("accepting_orders"),
            record.get("source_one_week_price_change"),
            record.get("source_one_month_price_change"),
            record.get("source_one_hour_price_change"),
            record.get("source_one_day_price_change"),
            record.get("source_volume_1wk"),
            record.get("source_volume_1mo"),
        ),
    )
    _upsert_identity_tables(conn, record, now)


def _upsert_identity_tables(conn: sqlite3.Connection, record: dict[str, Any], now: str) -> None:
    event_id = record.get("event_id")
    if event_id:
        conn.execute(
            """
            INSERT INTO events (
                event_id, source, source_event_id, event_slug, title, category, url,
                first_seen_at, last_seen_at, status, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
            ON CONFLICT(event_id) DO UPDATE SET
                last_seen_at = excluded.last_seen_at,
                event_slug = COALESCE(excluded.event_slug, events.event_slug),
                title = COALESCE(excluded.title, events.title),
                category = COALESCE(excluded.category, events.category),
                url = COALESCE(excluded.url, events.url),
                raw_json = COALESCE(excluded.raw_json, events.raw_json)
            """,
            (
                event_id,
                record.get("source") or "Polymarket",
                event_id,
                record.get("event_slug"),
                record.get("event_title"),
                record.get("category"),
                record.get("canonical_event_url"),
                now,
                now,
                record.get("raw_json"),
            ),
        )
        conn.execute(
            """
            INSERT INTO event_markets (event_id, market_id, source, relationship_type, first_seen_at, last_seen_at)
            VALUES (?, ?, ?, 'child', ?, ?)
            ON CONFLICT(event_id, market_id) DO UPDATE SET
                last_seen_at = excluded.last_seen_at,
                relationship_type = excluded.relationship_type
            """,
            (event_id, record["market_id"], record.get("source") or "Polymarket", now, now),
        )
    if any(record.get(k) for k in ("condition_id", "question_id", "yes_token_id", "no_token_id", "clob_token_ids_json")):
        conn.execute(
            """
            INSERT INTO market_tokens (
                market_id, condition_id, question_id, yes_token_id, no_token_id,
                clob_token_ids_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(market_id) DO UPDATE SET
                condition_id = COALESCE(excluded.condition_id, market_tokens.condition_id),
                question_id = COALESCE(excluded.question_id, market_tokens.question_id),
                yes_token_id = COALESCE(excluded.yes_token_id, market_tokens.yes_token_id),
                no_token_id = COALESCE(excluded.no_token_id, market_tokens.no_token_id),
                clob_token_ids_json = COALESCE(excluded.clob_token_ids_json, market_tokens.clob_token_ids_json),
                updated_at = excluded.updated_at
            """,
            (
                record["market_id"],
                record.get("condition_id"),
                record.get("question_id"),
                record.get("yes_token_id"),
                record.get("no_token_id"),
                record.get("clob_token_ids_json"),
                now,
            ),
        )


def insert_snapshot(
    conn: sqlite3.Connection,
    record: dict[str, Any],
    observed_at: str | None = None,
    store_raw_json: bool = True,
) -> None:
    """Insert or replace a single market snapshot row.

    A retry for the same market and observed timestamp should be idempotent,
    not a collector crash.
    """
    obs = observed_at or utc_now()
    snapshot_id = make_id("snap", record["market_id"], obs)
    raw = record.get("raw_json", "{}") if store_raw_json else None
    conn.execute(
        """
        INSERT INTO market_snapshots (
            snapshot_id, market_id, source, probability,
            volume_24h, liquidity, updated_at, observed_at, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(snapshot_id) DO UPDATE SET
            source = excluded.source,
            probability = excluded.probability,
            volume_24h = excluded.volume_24h,
            liquidity = excluded.liquidity,
            updated_at = excluded.updated_at,
            observed_at = excluded.observed_at,
            raw_json = excluded.raw_json
        """,
        (
            snapshot_id,
            record["market_id"],
            record["source"],
            record.get("probability"),
            record.get("volume_24h"),
            record.get("liquidity"),
            record.get("updated_at"),
            obs,
            raw,
        ),
    )
    upsert_current_market_state(conn, record, observed_at=obs, store_raw_json=store_raw_json)


def upsert_current_market_state(
    conn: sqlite3.Connection,
    record: dict[str, Any],
    *,
    observed_at: str,
    store_raw_json: bool = False,
) -> None:
    """Persist the latest known state without scanning snapshot history.

    A delayed or retried collector cannot replace a newer observation.
    """
    raw = record.get("raw_json", "{}") if store_raw_json else None
    try:
        conn.execute(
            """
            INSERT INTO market_current_state (
                market_id, source, probability, volume_24h, liquidity,
                activity_value, activity_unit, top_of_book_depth_dollars, liquidity_method,
                updated_at, observed_at, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(market_id) DO UPDATE SET
                source = excluded.source,
                probability = excluded.probability,
                volume_24h = excluded.volume_24h,
                liquidity = excluded.liquidity,
                activity_value = excluded.activity_value,
                activity_unit = excluded.activity_unit,
                top_of_book_depth_dollars = excluded.top_of_book_depth_dollars,
                liquidity_method = excluded.liquidity_method,
                updated_at = excluded.updated_at,
                observed_at = excluded.observed_at,
                raw_json = excluded.raw_json
            WHERE excluded.observed_at >= market_current_state.observed_at
            """,
            (
                record["market_id"],
                record["source"],
                record.get("probability"),
                record.get("volume_24h"),
                record.get("liquidity"),
                record.get("activity_value"),
                record.get("activity_unit"),
                record.get("top_of_book_depth_dollars"),
                record.get("liquidity_method"),
                record.get("updated_at"),
                observed_at,
                raw,
            ),
        )
    except sqlite3.OperationalError as exc:
        # A few isolated tests intentionally construct only the legacy table.
        # Production initializes schema.sql before ingest.
        if "no such table: market_current_state" not in str(exc).lower():
            raise


def write_market_snapshot(
    conn: sqlite3.Connection,
    item: dict[str, Any],
    observed_at: str | None = None,
    store_raw_json: bool = True,
    store_history: bool = True,
    normalized_record: bool = False,
) -> None:
    """Upsert market and insert snapshot in one transaction-safe call.

    This is the main public API for persisting a market observation.
    """
    record = (
        dict(item)
        if normalized_record
        else normalize_storage_record(item, store_raw_json=store_raw_json)
    )
    if not store_raw_json:
        record["raw_json"] = None
    obs = observed_at or utc_now()
    upsert_market(conn, record, seen_at=obs)
    if store_history:
        insert_snapshot(conn, record, observed_at=obs, store_raw_json=store_raw_json)
    else:
        upsert_current_market_state(conn, record, observed_at=obs, store_raw_json=store_raw_json)


_CURRENT_MARKET_COLUMNS = """
    m.market_id, m.source, m.source_market_id, m.slug, m.question, m.category,
    m.url, m.first_seen_at, m.last_seen_at, m.status, m.event_id, m.event_slug,
    m.event_title, m.condition_id, m.question_id, m.yes_token_id, m.no_token_id,
    m.clob_token_ids_json, m.related_market_ids_json, m.canonical_event_url,
    m.canonical_market_url, m.market_created_at, m.market_start_date,
    m.market_end_date, m.active, m.closed, m.archived, m.accepting_orders,
    m.source_one_week_price_change, m.source_one_month_price_change,
    m.source_volume_1wk, m.source_volume_1mo, m.source_one_hour_price_change,
    m.source_one_day_price_change
"""


# The special homepage rails only use this normalized metadata.  Keeping this
# projection separate lets their full-universe scan avoid SQLite rows carrying
# historical raw API blobs.
_FRONTEND_RAIL_MARKET_COLUMNS = """
    m.market_id, m.source, m.slug, m.question, m.category, m.url,
    m.first_seen_at, m.status, m.event_id, m.event_slug, m.event_title,
    m.market_created_at, m.market_end_date, m.active, m.closed, m.archived,
    m.accepting_orders
"""


_FRONTEND_RAIL_INDEXES = {
    "idx_market_current_frontend_values": """
        CREATE INDEX IF NOT EXISTS idx_market_current_frontend_values
        ON market_current_state(volume_24h, liquidity, probability, market_id, observed_at)
        WHERE volume_24h >= 5000 AND liquidity >= 500
          AND probability > 0 AND probability < 99
    """,
}


def ensure_frontend_rail_indexes(conn: sqlite3.Connection) -> set[str]:
    """Create the compact partial indexes used by the special-rail query.

    This is an additive, idempotent migration for existing production databases.
    It deliberately uses the same coarse predicates as the query below; exact
    editorial eligibility remains in Python.
    """
    existing = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name IN (?)",
            tuple(_FRONTEND_RAIL_INDEXES),
        ).fetchall()
    }
    for name, statement in _FRONTEND_RAIL_INDEXES.items():
        if name not in existing:
            conn.execute(statement)
            existing.add(name)
    return existing


def iter_current_market_rows(conn: sqlite3.Connection):
    """Iterate current active market rows without materializing raw API blobs.

    The archive fallback is for pre-migration databases and small isolated
    tests only. Normal production ingest populates ``market_current_state``.

    ``raw_json`` is preserved in the database for audit and rollback, but an
    all-market UI read must not load tens of thousands of multi-KB API blobs
    into the 1 GB VPS process. Public rail selection only needs markets that
    are currently active, open and non-archived; reading stale rows here made
    the frontend publisher repeatedly scan historical inventory on the small
    VPS. All public surfaces use the normalized columns selected below.
    """
    table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_current_state'"
    ).fetchone()
    if table is not None:
        has_rows = conn.execute("SELECT 1 FROM market_current_state LIMIT 1").fetchone()
        if has_rows is not None:
            return conn.execute(
                f"""
                SELECT {_CURRENT_MARKET_COLUMNS}, current.probability, current.volume_24h,
                       current.liquidity, current.observed_at
                FROM markets m
                INNER JOIN market_current_state current
                    ON current.market_id = m.market_id
                WHERE m.active = 1 AND m.closed = 0 AND m.archived = 0
                """
            )
    return conn.execute(
        f"""
        SELECT {_CURRENT_MARKET_COLUMNS}, s.probability, s.volume_24h, s.liquidity, s.observed_at
        FROM markets m
        INNER JOIN (
            SELECT market_id, MAX(observed_at) AS max_obs
            FROM market_snapshots
            GROUP BY market_id
        ) latest ON latest.market_id = m.market_id
        LEFT JOIN market_snapshots s
          ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
        WHERE m.active = 1 AND m.closed = 0 AND m.archived = 0
        """
    )


def iter_frontend_rail_market_rows(conn: sqlite3.Connection):
    """Return the compact current row projection used by special public rails.

    SQLite applies only the shared coarse activity floor for Certain News, New
    Markets, and Asset Price Odds. Exact category, deadline, freshness, and
    editorial rules remain in the Python selectors, so this is a safe superset
    rather than a second eligibility policy.
    """
    table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_current_state'"
    ).fetchone()
    if table is not None:
        has_rows = conn.execute("SELECT 1 FROM market_current_state LIMIT 1").fetchone()
        if has_rows is not None:
            try:
                indexes = ensure_frontend_rail_indexes(conn)
            except sqlite3.DatabaseError:
                # Indexes are an optimization, never a publication dependency.
                # A read-only connection or brief concurrent schema lock must
                # still be able to use the safe coarse SQL prefilter.
                indexes = {
                    str(row[0])
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='index' AND name IN (?)",
                        tuple(_FRONTEND_RAIL_INDEXES),
                    ).fetchall()
                }
            markets_table = "markets AS m"
            current_table = "market_current_state AS current"
            if "idx_market_current_frontend_values" in indexes:
                current_table += " INDEXED BY idx_market_current_frontend_values"
            return conn.execute(
                f"""
                SELECT {_FRONTEND_RAIL_MARKET_COLUMNS}, current.probability,
                       current.volume_24h, current.liquidity, current.observed_at
                FROM {markets_table}
                INNER JOIN {current_table}
                    ON current.market_id = m.market_id
                WHERE m.active = 1 AND m.closed = 0 AND m.archived = 0
                  AND m.source IN ('Polymarket', 'polymarket')
                  AND current.volume_24h >= 5000
                  AND current.liquidity >= 500
                  AND current.probability > 0
                  AND current.probability < 99
                """
            )
    return iter_current_market_rows(conn)


def fetch_current_market_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return current market rows for legacy callers that need a list."""
    return list(iter_current_market_rows(conn))


def fetch_current_market_rows_for_ids(
    conn: sqlite3.Connection,
    market_ids: set[str],
) -> list[sqlite3.Row]:
    """Return current rows for a small public inventory without a table scan.

    Publication only needs fresh facts for the handful of visible or retained
    stories. The full-universe iterator remains available for rails that must
    evaluate every market, but it must not be copied into a second Python list.
    """
    ids = sorted({str(market_id).strip() for market_id in market_ids if str(market_id).strip()})
    if not ids:
        return []
    placeholders = ", ".join("?" for _ in ids)
    table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_current_state'"
    ).fetchone()
    if table is not None and conn.execute("SELECT 1 FROM market_current_state LIMIT 1").fetchone() is not None:
        return conn.execute(
            f"""
            SELECT {_CURRENT_MARKET_COLUMNS}, current.probability, current.volume_24h,
                   current.liquidity, current.observed_at
            FROM markets m
            INNER JOIN market_current_state current ON current.market_id = m.market_id
            WHERE m.market_id IN ({placeholders})
            """,
            ids,
        ).fetchall()
    return conn.execute(
        f"""
        SELECT {_CURRENT_MARKET_COLUMNS}, s.probability, s.volume_24h, s.liquidity, s.observed_at
        FROM markets m
        INNER JOIN (
            SELECT market_id, MAX(observed_at) AS max_obs
            FROM market_snapshots
            GROUP BY market_id
        ) latest ON latest.market_id = m.market_id
        LEFT JOIN market_snapshots s
          ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
        WHERE m.market_id IN ({placeholders})
        """,
        ids,
    ).fetchall()


def _parse_iso(value: str | None) -> datetime | None:
    if value is None:
        return None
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


def mark_stale_markets_for_source(
    conn: sqlite3.Connection,
    source: str,
    *,
    seen_market_ids: set[str],
    seen_at: str | None = None,
    grace_hours: float = 24.0,
) -> dict[str, Any]:
    """Deactivate source markets absent from a successful recent full-enough pull.

    PMN keeps historical markets for audit/story history, but markets missing
    from a fresh successful source pull must not remain in the active scan
    denominator forever. A grace window avoids deactivating markets because of a
    single partial/short fetch.
    """
    seen_at_text = seen_at or utc_now()
    seen_dt = _parse_iso(seen_at_text) or datetime.now(timezone.utc)
    cutoff = seen_dt - timedelta(hours=float(grace_hours))
    source_key = str(source or "").strip().lower()
    known_sources = {
        "polymarket": "Polymarket",
        "kalshi": "Kalshi",
        "galaxy": "Galaxy",
    }
    source_value = known_sources.get(source_key)
    if source_value:
        # The canonical source label has an index. Avoid a lower()/LIKE scan of
        # the wide market table after every complete venue pull.
        candidates = conn.execute(
            """
            SELECT market_id, last_seen_at
            FROM markets
            WHERE source = ?
              AND COALESCE(active, 1) != 0
              AND COALESCE(closed, 0) = 0
              AND COALESCE(archived, 0) = 0
            """,
            (source_value,),
        ).fetchall()
    else:
        candidates = conn.execute(
            """
            SELECT market_id, last_seen_at
            FROM markets
            WHERE lower(source) LIKE ?
              AND COALESCE(active, 1) != 0
              AND COALESCE(closed, 0) = 0
              AND COALESCE(archived, 0) = 0
            """,
            (f"%{source_key}%",),
        ).fetchall()
    stale_ids: list[str] = []
    for row in candidates:
        market_id = str(row["market_id"])
        if market_id in seen_market_ids:
            continue
        last_seen = _parse_iso(row["last_seen_at"])
        if last_seen is None or last_seen <= cutoff:
            stale_ids.append(market_id)
    for market_id in stale_ids:
        conn.execute(
            """
            UPDATE markets
            SET status='stale', active=0, accepting_orders=0, last_seen_at=last_seen_at
            WHERE market_id = ?
            """,
            (market_id,),
        )
    return {
        "source": source,
        "seen_markets": len(seen_market_ids),
        "stale_markets": len(stale_ids),
        "grace_hours": float(grace_hours),
    }


def _source_health_key(source: str) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return _slugify_key(str(source or "unknown")) or "unknown"


def record_source_success(
    conn: sqlite3.Connection,
    source: str,
    count: int = 0,
) -> None:
    """Record that a source fetch succeeded."""
    now = utc_now()
    source = _source_health_key(source)
    conn.execute(
        """
        INSERT INTO source_health (source, last_success_at, last_failure_at, last_error, last_count, status)
        VALUES (?, ?, NULL, NULL, ?, 'healthy')
        ON CONFLICT(source) DO UPDATE SET
            last_success_at = excluded.last_success_at,
            last_count = excluded.last_count,
            status = 'healthy',
            last_error = NULL
        """,
        (source, now, count),
    )


def record_source_failure(
    conn: sqlite3.Connection,
    source: str,
    error: str,
) -> None:
    """Record that a source fetch failed."""
    now = utc_now()
    source = _source_health_key(source)
    conn.execute(
        """
        INSERT INTO source_health (source, last_success_at, last_failure_at, last_error, last_count, status)
        VALUES (?, NULL, ?, ?, 0, 'unhealthy')
        ON CONFLICT(source) DO UPDATE SET
            last_failure_at = excluded.last_failure_at,
            last_error = excluded.last_error,
            status = 'unhealthy'
        """,
        (source, now, str(error)[:2000]),
    )
