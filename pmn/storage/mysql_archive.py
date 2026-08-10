"""Optional managed-MySQL archive for PMN's SQLite hot store.

The hourly PMN cycle remains SQLite-backed for predictable low-latency writes.
This module copies durable evidence into Lightsail MySQL before retention removes
old SQLite rows.  It is deliberately opt-in: an unset or incomplete MySQL
environment leaves production behaviour unchanged.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MySQLArchiveConfig:
    host: str
    port: int
    user: str
    password: str
    database: str
    batch_size: int = 2_000


def _enabled() -> bool:
    return os.environ.get("PMN_MYSQL_ARCHIVE_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def load_mysql_archive_config() -> MySQLArchiveConfig | None:
    """Return archive credentials only when explicitly enabled and complete."""
    if not _enabled():
        return None
    required = {
        "host": os.environ.get("PMN_MYSQL_HOST", "").strip(),
        "user": os.environ.get("PMN_MYSQL_USER", "").strip(),
        "password": os.environ.get("PMN_MYSQL_PASSWORD", ""),
        "database": os.environ.get("PMN_MYSQL_DATABASE", "oddsq").strip(),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(f"MySQL archive enabled but missing: {', '.join(missing)}")
    try:
        port = int(os.environ.get("PMN_MYSQL_PORT", "3306"))
        batch_size = max(100, min(int(os.environ.get("PMN_MYSQL_ARCHIVE_BATCH_SIZE", "2000")), 10_000))
    except ValueError as exc:
        raise RuntimeError("MySQL archive port and batch size must be integers") from exc
    return MySQLArchiveConfig(port=port, batch_size=batch_size, **required)


def _connect(config: MySQLArchiveConfig, *, include_database: bool = True):
    try:
        import pymysql
    except ImportError as exc:  # pragma: no cover - production dependency check
        raise RuntimeError("PyMySQL is required when PMN MySQL archive is enabled") from exc
    kwargs: dict[str, Any] = {
        "host": config.host,
        "port": config.port,
        "user": config.user,
        "password": config.password,
        "charset": "utf8mb4",
        "autocommit": False,
        "connect_timeout": 10,
        "read_timeout": 30,
        "write_timeout": 30,
    }
    if include_database:
        kwargs["database"] = config.database
    return pymysql.connect(**kwargs)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS archive_state (
    state_key VARCHAR(128) PRIMARY KEY,
    state_value VARCHAR(255) NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS market_snapshots (
    snapshot_id VARCHAR(191) PRIMARY KEY,
    market_id VARCHAR(191) NOT NULL,
    source VARCHAR(64) NOT NULL,
    probability DOUBLE NULL,
    volume_24h DOUBLE NULL,
    liquidity DOUBLE NULL,
    updated_at VARCHAR(64) NULL,
    observed_at VARCHAR(64) NOT NULL,
    KEY idx_market_observed (market_id, observed_at),
    KEY idx_observed_at (observed_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hourly_rollups (
    rollup_id VARCHAR(191) PRIMARY KEY,
    market_id VARCHAR(191) NOT NULL,
    source VARCHAR(64) NOT NULL,
    hour VARCHAR(32) NOT NULL,
    avg_probability DOUBLE NULL,
    max_volume DOUBLE NULL,
    max_liquidity DOUBLE NULL,
    sample_count INT NOT NULL DEFAULT 0,
    KEY idx_market_hour (market_id, hour)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS daily_rollups (
    rollup_id VARCHAR(191) PRIMARY KEY,
    market_id VARCHAR(191) NOT NULL,
    source VARCHAR(64) NOT NULL,
    day VARCHAR(16) NOT NULL,
    avg_probability DOUBLE NULL,
    max_volume DOUBLE NULL,
    max_liquidity DOUBLE NULL,
    sample_count INT NOT NULL DEFAULT 0,
    KEY idx_market_day (market_id, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS movement_evidence (
    evidence_id VARCHAR(191) PRIMARY KEY,
    market_id VARCHAR(191) NOT NULL,
    event_id VARCHAR(191) NULL,
    window_name VARCHAR(16) NOT NULL,
    current_probability DOUBLE NULL,
    previous_probability DOUBLE NULL,
    delta_points DOUBLE NULL,
    volume_24h DOUBLE NULL,
    volume_window DOUBLE NULL,
    liquidity DOUBLE NULL,
    provider VARCHAR(64) NULL,
    coverage_ratio DOUBLE NULL,
    checked_at VARCHAR(64) NOT NULL,
    KEY idx_market_window_checked (market_id, window_name, checked_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS stories (
    story_id VARCHAR(191) PRIMARY KEY,
    signal_id VARCHAR(191) NULL,
    market_id VARCHAR(191) NOT NULL,
    slug VARCHAR(255) NULL,
    headline TEXT NULL,
    source_url TEXT NULL,
    first_published_at VARCHAR(64) NULL,
    last_refreshed_at VARCHAR(64) NULL,
    expires_at VARCHAR(64) NULL,
    status VARCHAR(64) NULL,
    KEY idx_market_story (market_id),
    KEY idx_story_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""


def initialize_mysql_archive(config: MySQLArchiveConfig) -> None:
    """Create the dedicated PMN database and idempotent archive tables."""
    admin = _connect(config, include_database=False)
    try:
        with admin.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{config.database.replace('`', '')}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        admin.commit()
    finally:
        admin.close()
    conn = _connect(config)
    try:
        with conn.cursor() as cursor:
            for statement in (part.strip() for part in _SCHEMA.split(";") if part.strip()):
                cursor.execute(statement)
        conn.commit()
    finally:
        conn.close()


def _archive_rows(conn, statement: str, rows: list[tuple[Any, ...]]) -> int:
    if not rows:
        return 0
    with conn.cursor() as cursor:
        cursor.executemany(statement, rows)
    return len(rows)


def _cursor(conn, key: str) -> tuple[str, str]:
    with conn.cursor() as cursor:
        cursor.execute("SELECT state_value FROM archive_state WHERE state_key = %s", (key,))
        row = cursor.fetchone()
    if not row:
        return "", ""
    value = str(row[0])
    return tuple(value.split("\x1f", 1)) if "\x1f" in value else (value, "")


def _set_cursor(conn, key: str, value: str, row_id: str) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO archive_state (state_key, state_value) VALUES (%s, %s) "
            "ON DUPLICATE KEY UPDATE state_value = VALUES(state_value)",
            (key, f"{value}\x1f{row_id}"),
        )


def _sqlite_rows(
    sqlite_conn: sqlite3.Connection,
    query: str,
    cursor: tuple[str, str],
    batch_size: int,
) -> list[sqlite3.Row]:
    return sqlite_conn.execute(query, (cursor[0], cursor[0], cursor[1], batch_size)).fetchall()


def _advance_cursor(conn, key: str, rows: list[sqlite3.Row], column: str, id_column: str) -> None:
    if rows:
        latest = max((str(row[column] or ""), str(row[id_column] or "")) for row in rows)
        _set_cursor(conn, key, *latest)


def sync_sqlite_archive(sqlite_conn: sqlite3.Connection) -> dict[str, Any]:
    """Copy bounded durable evidence to MySQL and return a non-throwing status."""
    try:
        config = load_mysql_archive_config()
    except Exception as exc:
        return {"status": "degraded", "enabled": True, "error": str(exc)}
    if config is None:
        return {"status": "disabled", "enabled": False}

    try:
        initialize_mysql_archive(config)
        mysql_conn = _connect(config)
        try:
            snapshot_cursor = _cursor(mysql_conn, "market_snapshots")
            hourly_cursor = _cursor(mysql_conn, "hourly_rollups")
            daily_cursor = _cursor(mysql_conn, "daily_rollups")
            evidence_cursor = _cursor(mysql_conn, "movement_evidence")
            story_cursor = _cursor(mysql_conn, "stories")
            snapshots = _sqlite_rows(
                sqlite_conn,
                "SELECT snapshot_id, market_id, source, probability, volume_24h, liquidity, updated_at, observed_at "
                "FROM market_snapshots WHERE COALESCE(volume_24h, 0) >= 10000 "
                "AND COALESCE(liquidity, 0) >= MAX(1000.0, COALESCE(volume_24h, 0) * 0.10) "
                "AND (observed_at > ? OR (observed_at = ? AND snapshot_id > ?)) "
                "ORDER BY observed_at ASC, snapshot_id ASC LIMIT ?",
                snapshot_cursor,
                config.batch_size,
            )
            hourly = _sqlite_rows(
                sqlite_conn,
                "SELECT rollup_id, market_id, source, hour, avg_probability, max_volume, max_liquidity, sample_count "
                "FROM hourly_rollup WHERE COALESCE(max_volume, 0) >= 10000 "
                "AND COALESCE(max_liquidity, 0) >= MAX(1000.0, COALESCE(max_volume, 0) * 0.10) "
                "AND (hour > ? OR (hour = ? AND rollup_id > ?)) "
                "ORDER BY hour ASC, rollup_id ASC LIMIT ?",
                hourly_cursor,
                config.batch_size,
            )
            daily = _sqlite_rows(
                sqlite_conn,
                "SELECT rollup_id, market_id, source, day, avg_probability, max_volume, max_liquidity, sample_count "
                "FROM daily_rollup WHERE (day > ? OR (day = ? AND rollup_id > ?)) "
                "ORDER BY day ASC, rollup_id ASC LIMIT ?",
                daily_cursor,
                config.batch_size,
            )
            evidence = _sqlite_rows(
                sqlite_conn,
                "SELECT evidence_id, market_id, event_id, window, current_probability, previous_probability, delta_points, "
                "volume_24h, volume_window, liquidity, provider, coverage_ratio, checked_at "
                "FROM movement_evidence WHERE (checked_at > ? OR (checked_at = ? AND evidence_id > ?)) "
                "ORDER BY checked_at ASC, evidence_id ASC LIMIT ?",
                evidence_cursor,
                config.batch_size,
            )
            stories = _sqlite_rows(
                sqlite_conn,
                "SELECT story_id, signal_id, market_id, slug, headline, source_url, first_published_at, last_refreshed_at, expires_at, status, "
                "COALESCE(last_refreshed_at, first_published_at, published_at, '') AS archive_updated_at "
                "FROM stories WHERE (COALESCE(last_refreshed_at, first_published_at, published_at, '') > ? OR "
                "(COALESCE(last_refreshed_at, first_published_at, published_at, '') = ? AND story_id > ?)) "
                "ORDER BY archive_updated_at ASC, story_id ASC LIMIT ?",
                story_cursor,
                config.batch_size,
            )

            copied = {
                "snapshots": _archive_rows(mysql_conn, "INSERT IGNORE INTO market_snapshots VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", [tuple(row) for row in snapshots]),
                "hourly_rollups": _archive_rows(mysql_conn, "INSERT INTO hourly_rollups VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE avg_probability=VALUES(avg_probability), max_volume=VALUES(max_volume), max_liquidity=VALUES(max_liquidity), sample_count=VALUES(sample_count)", [tuple(row) for row in hourly]),
                "daily_rollups": _archive_rows(mysql_conn, "INSERT INTO daily_rollups VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE avg_probability=VALUES(avg_probability), max_volume=VALUES(max_volume), max_liquidity=VALUES(max_liquidity), sample_count=VALUES(sample_count)", [tuple(row) for row in daily]),
                "movement_evidence": _archive_rows(mysql_conn, "INSERT IGNORE INTO movement_evidence VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", [tuple(row) for row in evidence]),
                "stories": _archive_rows(mysql_conn, "INSERT INTO stories (story_id, signal_id, market_id, slug, headline, source_url, first_published_at, last_refreshed_at, expires_at, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE headline=VALUES(headline), source_url=VALUES(source_url), last_refreshed_at=VALUES(last_refreshed_at), expires_at=VALUES(expires_at), status=VALUES(status)", [tuple(row)[:10] for row in stories]),
            }
            _advance_cursor(mysql_conn, "market_snapshots", snapshots, "observed_at", "snapshot_id")
            _advance_cursor(mysql_conn, "hourly_rollups", hourly, "hour", "rollup_id")
            _advance_cursor(mysql_conn, "daily_rollups", daily, "day", "rollup_id")
            _advance_cursor(mysql_conn, "movement_evidence", evidence, "checked_at", "evidence_id")
            _advance_cursor(mysql_conn, "stories", stories, "archive_updated_at", "story_id")
            mysql_conn.commit()
            caught_up = all(
                len(rows) < config.batch_size
                for rows in (snapshots, hourly, daily, evidence, stories)
            )
            return {
                "status": "ok",
                "enabled": True,
                "copied": copied,
                "caught_up": caught_up,
                "batch_size": config.batch_size,
            }
        finally:
            mysql_conn.close()
    except Exception as exc:
        return {"status": "degraded", "enabled": True, "error": str(exc)}


def sync_sqlite_archive_until_caught_up(
    sqlite_conn: sqlite3.Connection,
    *,
    max_batches: int | None = None,
) -> dict[str, Any]:
    """Drain bounded archive batches without allowing silent lag.

    Snapshot and hourly archives retain the owner money-eligible working set;
    daily rollups and published movement evidence remain the durable long-term
    record. The batch ceiling protects cycle latency on the small VPS.
    """
    limit = max_batches
    if limit is None:
        try:
            limit = int(os.environ.get("PMN_MYSQL_ARCHIVE_MAX_BATCHES", "30"))
        except ValueError:
            limit = 30
    limit = max(1, min(int(limit), 100))

    totals: dict[str, int] = {}
    for batch_number in range(1, limit + 1):
        result = sync_sqlite_archive(sqlite_conn)
        if not result.get("enabled"):
            return result
        if result.get("status") != "ok":
            result["batches_completed"] = batch_number - 1
            result["copied"] = totals
            return result
        for key, value in (result.get("copied") or {}).items():
            totals[key] = totals.get(key, 0) + int(value or 0)
        if result.get("caught_up"):
            return {
                "status": "ok",
                "enabled": True,
                "caught_up": True,
                "batches_completed": batch_number,
                "copied": totals,
            }

    return {
        "status": "partial",
        "enabled": True,
        "caught_up": False,
        "batches_completed": limit,
        "copied": totals,
        "warning": "MySQL archive batch ceiling reached; SQLite pruning remains blocked",
    }
