"""PMN SQLite connection and schema helpers."""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def repo_root() -> Path:
    """Return the repository root (directory containing pmn/ package)."""
    # This file lives in pmn/storage/; two parents up is repo root.
    return Path(__file__).resolve().parent.parent.parent


def default_db_path() -> Path:
    """Return the default SQLite DB path, overridable via PMN_DB_PATH env var."""
    env = os.environ.get("PMN_DB_PATH", "")
    if env:
        return Path(env).resolve()
    return repo_root() / "pmn.db"


def utc_now() -> str:
    """Return current UTC time as ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def json_dumps(value: Any) -> str:
    """Serialize value to JSON string; falls back to string repr for non-serializable objects."""
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        return json.dumps({"__error": "serialization_failed", "repr": repr(value)})


def make_id(prefix: str, *parts: str) -> str:
    """Create a deterministic, readable ID.

    Examples:
        make_id("sig", "2026-06-02", "poly", "abc") -> "sig_2026-06-02_poly_abc"
        make_id("snap", "poly-foo", "20260602T120000Z") -> "snap_poly-foo_20260602T120000Z"
    """
    safe = "_".join(str(p).strip().replace(" ", "_").replace(":", "-") for p in parts if p is not None)
    return f"{prefix}_{safe}" if safe else prefix


def _pragma_int(name: str, default: int) -> int:
    """Read an integer PRAGMA tuning value from the environment."""
    raw = os.environ.get(name, "")
    if not raw:
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with VPS-safe defaults.

    - Enables foreign keys.
    - Enables WAL mode for read concurrency.
    - Sets a generous busy timeout so writers wait rather than fail immediately.
    - Bounds the WAL so it cannot grow without limit between retention runs.
    - Keeps page cache and temp storage small enough for a 1-2GB RAM VPS.
    - Returns rows as sqlite3.Row for dict-like access.
    - Parses TEXT datetimes automatically is left to callers.
    """
    path = Path(db_path) if db_path else default_db_path()
    conn = sqlite3.connect(str(path), detect_types=sqlite3.PARSE_DECLTYPES, timeout=30.0)
    conn.execute(f"PRAGMA busy_timeout = {_pragma_int('PMN_SQLITE_BUSY_TIMEOUT_MS', 30000)}")
    try:
        conn.execute("PRAGMA foreign_keys = ON")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute(f"PRAGMA wal_autocheckpoint = {_pragma_int('PMN_SQLITE_WAL_AUTOCHECKPOINT', 512)}")
        conn.execute(
            f"PRAGMA journal_size_limit = {_pragma_int('PMN_SQLITE_JOURNAL_SIZE_LIMIT_BYTES', 67108864)}"
        )
        conn.execute(f"PRAGMA cache_size = -{abs(_pragma_int('PMN_SQLITE_CACHE_KIB', 8000))}")
        conn.execute("PRAGMA temp_store = FILE")
        conn.execute("PRAGMA auto_vacuum = INCREMENTAL")
    except sqlite3.OperationalError:
        pass
    conn.row_factory = sqlite3.Row
    return conn


def execute_schema(conn: sqlite3.Connection) -> None:
    """Execute schema.sql and Gen 1 extensions against the open connection. Idempotent."""
    # Older live databases can have the ledger table without this additive
    # column. Add it before schema.sql creates an index that references it.
    existing_tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "market_window_scan_ledger" in existing_tables:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(market_window_scan_ledger)")}
        if "run_type" not in columns:
            conn.execute("ALTER TABLE market_window_scan_ledger ADD COLUMN run_type TEXT NOT NULL DEFAULT 'lifecycle'")
    schema_path = Path(__file__).with_name("schema.sql")
    sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(sql)
    _ensure_columns(conn)
    _migrate_eight_hour_window_state(conn)
    # Apply Gen 1 feedback/logging schema safely
    gen1_path = Path(__file__).with_name("schema_gen1.sql")
    if gen1_path.exists():
        gen1_sql = gen1_path.read_text(encoding="utf-8")
        conn.executescript(gen1_sql)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """Apply safe additive migrations for existing local SQLite DBs."""
    desired = {
        "markets": {
            "event_id": "TEXT",
            "event_slug": "TEXT",
            "event_title": "TEXT",
            "condition_id": "TEXT",
            "question_id": "TEXT",
            "yes_token_id": "TEXT",
            "no_token_id": "TEXT",
            "clob_token_ids_json": "TEXT",
            "related_market_ids_json": "TEXT",
            "canonical_event_url": "TEXT",
            "canonical_market_url": "TEXT",
            "market_created_at": "TEXT",
            "market_start_date": "TEXT",
            "market_end_date": "TEXT",
            "active": "INTEGER",
            "closed": "INTEGER",
            "archived": "INTEGER",
            "accepting_orders": "INTEGER",
            "source_one_week_price_change": "REAL",
            "source_one_month_price_change": "REAL",
            "source_one_hour_price_change": "REAL",
            "source_one_day_price_change": "REAL",
            "source_volume_1wk": "REAL",
            "source_volume_1mo": "REAL",
        },
        "signals": {
            "severity": "TEXT",
            "confidence": "REAL",
            "reason_codes": "TEXT",
        },
        "social_posts": {
            "cluster_key": "TEXT",
            "created_at": "TEXT",
        },
        "stories": {
            "first_published_at": "TEXT",
            "last_refreshed_at": "TEXT",
            "last_requalified_at": "TEXT",
            "last_rewritten_at": "TEXT",
            "expires_at": "TEXT",
            "next_review_at": "TEXT",
        },
        "market_window_state": {
            "volume_window": "REAL",
            "volume_24h": "REAL",
            "liquidity": "REAL",
            "relevant_volume": "REAL",
            "volume_source": "TEXT",
            "evidence_observed_at": "TEXT",
            "baseline_observed_at": "TEXT",
            "gate_version": "TEXT",
            "rejection_json": "TEXT",
        },
        "market_window_scan_ledger": {
            "run_type": "TEXT NOT NULL DEFAULT 'lifecycle'",
            "first_checked_at": "TEXT",
        },
        "market_current_state": {
            "activity_value": "REAL",
            "activity_unit": "TEXT",
            "top_of_book_depth_dollars": "REAL",
            "liquidity_method": "TEXT",
        },
    }
    for table, columns in desired.items():
        existing = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for name, definition in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_markets_event_id ON markets(event_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_markets_condition_id ON markets(condition_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_social_signal ON social_posts(signal_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_social_cluster ON social_posts(cluster_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_stories_first_published ON stories(first_published_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_stories_last_requalified ON stories(last_requalified_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_stories_next_review ON stories(next_review_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_stories_signal ON stories(signal_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_window_state_checked ON market_window_state(window, checked_at, is_public_candidate)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_market_window_scan_run ON market_window_scan_ledger(run_type, checked_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_event_thinking_last_seen ON event_thinking_cache(last_seen_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_queue_terminal_finished ON market_scan_queue(status, finished_at)")
    # Public rails and event thinking start from compact activity-ranked
    # subsets. Avoid duplicating the million-row markets index: both queries
    # join back through the existing market_id primary key.
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_market_current_frontend_values
        ON market_current_state(volume_24h, liquidity, probability, market_id, observed_at)
        WHERE volume_24h >= 5000 AND liquidity >= 500
          AND probability > 0 AND probability < 99
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_market_current_event_seed_kalshi
        ON market_current_state(
            MAX(
                COALESCE(activity_value, volume_24h, 0),
                COALESCE(top_of_book_depth_dollars, liquidity, 0)
            ) DESC,
            market_id
        )
        WHERE source IN ('Kalshi', 'kalshi')
          AND MAX(
              COALESCE(activity_value, volume_24h, 0),
              COALESCE(top_of_book_depth_dollars, liquidity, 0)
          ) >= 500
        """
    )


def _migrate_eight_hour_window_state(conn: sqlite3.Connection) -> None:
    """Safely rebuild the constrained cache table for the active 6h contract.

    Old 8h rows remain in the renamed backup table for rollback. The cache is
    derived data, so it is intentionally not copied into the new 6h table.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'market_window_state'"
    ).fetchone()
    sql = str(row[0] or "") if row else ""
    if not sql or "'8h'" not in sql or "'6h'" in sql:
        return
    backup = "market_window_state_pre_6h"
    # A previous migration backup is sufficient. Do not overwrite it.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (backup,)).fetchone():
        return
    conn.execute("ALTER TABLE market_window_state RENAME TO market_window_state_pre_6h")
    conn.execute("DROP INDEX IF EXISTS idx_market_window_state_window")
    schema_path = Path(__file__).with_name("schema.sql")
    conn.executescript(schema_path.read_text(encoding="utf-8"))
    conn.execute("ALTER TABLE market_scan_state ADD COLUMN last_checked_6h_at TEXT") if "last_checked_6h_at" not in {r["name"] for r in conn.execute("PRAGMA table_info(market_scan_state)")} else None


def init_db(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Initialize the database: connect, create tables if missing, return connection.

    Safe to call multiple times.
    """
    conn = connect(db_path)
    execute_schema(conn)
    return conn
