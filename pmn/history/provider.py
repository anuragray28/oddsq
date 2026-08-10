"""History provider interface for long-window backfill.

LocalHistoryProvider uses the existing SQLite snapshots.
HeisenbergHistoryProvider delegates to the Heisenberg API client.
"""

from __future__ import annotations

import json
import os
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any

from .heisenberg import HeisenbergClient, HeisenbergConfig, FakeHeisenbergTransport


WINDOW_OFFSETS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "3h": timedelta(hours=3),
    "4h": timedelta(hours=4),
    "6h": timedelta(hours=6),
    "12h": timedelta(hours=12),
    "24h": timedelta(hours=24),
    "3d": timedelta(days=3),
    "7d": timedelta(days=7),
    "10d": timedelta(days=10),
    "15d": timedelta(days=15),
    "21d": timedelta(days=21),
    "30d": timedelta(days=30),
}

LOCAL_PRIOR_TOLERANCES: dict[str, timedelta] = {
    "1h": timedelta(minutes=45),
    "3h": timedelta(hours=1),
    "4h": timedelta(hours=1),
    "6h": timedelta(hours=2),
    "12h": timedelta(hours=3),
    "24h": timedelta(hours=4),
    "3d": timedelta(hours=8),
    "7d": timedelta(hours=12),
    "10d": timedelta(hours=18),
    "15d": timedelta(days=1),
    "21d": timedelta(days=1),
    "30d": timedelta(days=1),
}

# Compatibility name retained while the implementation is retired. Active
# production never calls this external provider.
HEISENBERG_REQUIRED_WINDOWS: set[str] = set()


class HistoryProvider(ABC):
    """Abstract interface for fetching historical market data."""

    @abstractmethod
    def fetch_market_history(
        self,
        source: str,
        market_id: str,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, Any]]:
        """Return list of snapshot-like dicts for the market over the date range."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider is configured and ready."""
        ...

    def get_window_move(
        self,
        market_id: str,
        source: str,
        window: str,
        end: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Return a single window move dict or None if unavailable.

        The dict contains at minimum:
            - current_probability
            - prior_probability
            - delta_points
            - window
            - observed_at
            - source
        If the window cannot be answered, returns {"unavailable": True, "reason": ...}.
        """
        if window not in WINDOW_OFFSETS:
            return {"unavailable": True, "reason": "unknown_window", "window": window}
        end = end or datetime.now(timezone.utc)
        start = end - WINDOW_OFFSETS[window]
        history = self.fetch_market_history(source, market_id, start, end)
        if len(history) < 2:
            return {"unavailable": True, "reason": "insufficient_history", "window": window}
        # Sort by observed_at ascending
        history = sorted(history, key=lambda r: str(r.get("observed_at", "")))
        latest = history[-1]
        prior = history[0]
        latest_dt = _parse_dt(latest.get("observed_at"))
        prior_dt = _parse_dt(prior.get("observed_at"))
        if latest_dt is None or prior_dt is None:
            return {"unavailable": True, "reason": "missing_timestamp", "window": window}
        covered = latest_dt - prior_dt
        required = WINDOW_OFFSETS[window]
        if covered < required * 0.70:
            return {
                "unavailable": True,
                "reason": "insufficient_window_coverage",
                "window": window,
                "covered_hours": round(covered.total_seconds() / 3600, 2),
                "required_hours": round(required.total_seconds() / 3600, 2),
            }
        cur = _safe_float(latest.get("probability"))
        prev = _safe_float(prior.get("probability"))
        if cur is None or prev is None:
            return {"unavailable": True, "reason": "missing_probability", "window": window}
        return {
            "current_probability": cur,
            "prior_probability": prev,
            "delta_points": round(cur - prev, 2),
            "window": window,
            "observed_at": latest.get("observed_at"),
            "prior_observed_at": prior.get("observed_at"),
            "source": source,
            "market_id": market_id,
            "volume_24h": latest.get("volume_24h"),
            "liquidity": latest.get("liquidity"),
        }

    def get_many_window_moves(
        self,
        market_id: str,
        source: str,
        windows: list[str],
    ) -> dict[str, dict[str, Any]]:
        """Return a dict mapping each requested window to its move dict."""
        return {w: self.get_window_move(market_id, source, w) for w in windows}


class LocalHistoryProvider(HistoryProvider):
    """Use the local SQLite market_snapshots table as history."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def is_available(self) -> bool:
        return True

    def fetch_market_history(
        self,
        source: str,
        market_id: str,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT *
            FROM market_snapshots
            WHERE market_id = ?
              AND observed_at >= ?
              AND observed_at <= ?
            ORDER BY observed_at ASC
            """,
            (market_id, start.isoformat().replace("+00:00", "Z"), end.isoformat().replace("+00:00", "Z")),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_window_move(
        self,
        market_id: str,
        source: str,
        window: str,
        end: datetime | None = None,
    ) -> dict[str, Any] | None:
        if window not in WINDOW_OFFSETS:
            return {"unavailable": True, "reason": "unknown_window", "window": window}
        end = end or datetime.now(timezone.utc)
        start = end - WINDOW_OFFSETS[window]
        history = self.fetch_market_history(source, market_id, start, end)
        if len(history) < 2:
            tolerance = LOCAL_PRIOR_TOLERANCES.get(window, timedelta(0))
            prior_floor = start - tolerance
            prior = self.conn.execute(
                """
                SELECT *
                FROM market_snapshots
                WHERE market_id = ?
                  AND observed_at < ?
                  AND observed_at >= ?
                ORDER BY observed_at DESC
                LIMIT 1
                """,
                (
                    market_id,
                    start.isoformat().replace("+00:00", "Z"),
                    prior_floor.isoformat().replace("+00:00", "Z"),
                ),
            ).fetchone()
            if prior is not None:
                history = [dict(prior)] + history
        move = _window_move_from_rows(history, source, market_id, window)
        if move and not move.get("unavailable"):
            move["history_provider"] = "local"
        return move

    def get_market_metadata(self, market_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM markets WHERE market_id = ?",
            (market_id,),
        ).fetchone()
        if row is None:
            return {}
        data = dict(row)
        raw_text = data.get("raw_json")
        if raw_text:
            try:
                raw = json.loads(raw_text)
                if isinstance(raw, dict):
                    data["raw"] = raw
                    data.update({k: v for k, v in raw.items() if k not in data or data.get(k) in (None, "")})
            except Exception:
                pass
        return data


class HeisenbergHistoryProvider(HistoryProvider):
    """Heisenberg external history source.

    Falls back to empty results when the API token is missing.
    """

    def __init__(
        self,
        api_token: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        transport: FakeHeisenbergTransport | None = None,
    ) -> None:
        token = api_token or api_key or os.environ.get("HEISENBERG_API_TOKEN") or os.environ.get("HEISENBERG_API_KEY")
        env_config = HeisenbergConfig.from_env()
        config = HeisenbergConfig(
            api_token=token,
            base_url=base_url or env_config.base_url,
            agent_map=env_config.agent_map,
        )
        self.client = HeisenbergClient(config=config, transport=transport)

    def is_available(self) -> bool:
        return self.client.is_available()

    def fetch_market_history(
        self,
        source: str,
        market_id: str,
        start: datetime,
        end: datetime,
        market_meta: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not self.is_available():
            return []
        return self.client.fetch_market_history(source, market_id, start, end, market_meta=market_meta)


class HybridHistoryProvider(HistoryProvider):
    """Use the correct history source for each window.

    PMN intentionally keeps short-window data local and cheap. Long windows
    (7d/30d) prefer cached source fields or Heisenberg so PMN does not confuse
    "new to us" with real older-window movement.
    """

    def __init__(self, local: LocalHistoryProvider, external: HeisenbergHistoryProvider) -> None:
        self.local = local
        self.external = external

    def is_available(self) -> bool:
        return self.local.is_available() or self.external.is_available()

    def fetch_market_history(
        self,
        source: str,
        market_id: str,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, Any]]:
        local_rows = self.local.fetch_market_history(source, market_id, start, end)
        if len(local_rows) >= 2:
            return local_rows
        if self.external.is_available():
            return self.external.fetch_market_history(source, market_id, start, end)
        return local_rows

    def get_window_move(
        self,
        market_id: str,
        source: str,
        window: str,
        end: datetime | None = None,
    ) -> dict[str, Any] | None:
        if window in HEISENBERG_REQUIRED_WINDOWS and self.external.is_available():
            meta = self.local.get_market_metadata(market_id)
            end = end or datetime.now(timezone.utc)
            start = end - WINDOW_OFFSETS[window]
            rows = self.external.fetch_market_history(source, market_id, start, end, market_meta=meta)
            external_move = _window_move_from_rows(rows, source, market_id, window)
            external_move["history_provider"] = "heisenberg"
            if not external_move.get("unavailable"):
                return external_move
            local_move = self.local.get_window_move(market_id, source, window, end=end)
            if local_move:
                local_move["heisenberg_unavailable_reason"] = external_move.get("reason")
                if not local_move.get("unavailable"):
                    local_move["history_provider"] = "local"
                return local_move
            return external_move

        local_move = self.local.get_window_move(market_id, source, window, end=end)
        if local_move and not local_move.get("unavailable"):
            local_move["history_provider"] = "local"
            return local_move
        if self.external.is_available():
            external_move = self.external.get_window_move(market_id, source, window, end=end)
            if external_move:
                external_move["history_provider"] = "heisenberg"
                external_move["local_unavailable_reason"] = (local_move or {}).get("reason")
                return external_move
        if local_move:
            local_move["history_provider"] = "local"
        return local_move


def get_history_provider(
    conn: sqlite3.Connection | None = None,
    prefer: str = "hybrid",
    api_token: str | None = None,
    transport: FakeHeisenbergTransport | None = None,
) -> HistoryProvider:
    """Return the best available history provider.

    prefer="heisenberg" tries Heisenberg first, then falls back to local.
    prefer="local" returns LocalHistoryProvider directly.
    """
    if prefer == "heisenberg":
        heisenberg = HeisenbergHistoryProvider(api_token=api_token, transport=transport)
        if heisenberg.is_available():
            return heisenberg
    if prefer == "hybrid":
        if conn is None:
            raise ValueError("SQLite connection required for HybridHistoryProvider")
        return HybridHistoryProvider(
            LocalHistoryProvider(conn),
            HeisenbergHistoryProvider(api_token=api_token, transport=transport),
        )
    if conn is None:
        raise ValueError("SQLite connection required for LocalHistoryProvider")
    return LocalHistoryProvider(conn)


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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


def _window_move_from_rows(
    rows: list[dict[str, Any]],
    source: str,
    market_id: str,
    window: str,
) -> dict[str, Any]:
    if window not in WINDOW_OFFSETS:
        return {"unavailable": True, "reason": "unknown_window", "window": window}
    if len(rows) < 2:
        return {"unavailable": True, "reason": "insufficient_history", "window": window}
    history = sorted(rows, key=lambda r: str(r.get("observed_at", "")))
    latest = history[-1]
    prior = history[0]
    latest_dt = _parse_dt(latest.get("observed_at"))
    prior_dt = _parse_dt(prior.get("observed_at"))
    if latest_dt is None or prior_dt is None:
        return {"unavailable": True, "reason": "missing_timestamp", "window": window}
    covered = latest_dt - prior_dt
    required = WINDOW_OFFSETS[window]
    if covered < required * 0.70:
        return {
            "unavailable": True,
            "reason": "insufficient_window_coverage",
            "window": window,
            "covered_hours": round(covered.total_seconds() / 3600, 2),
            "required_hours": round(required.total_seconds() / 3600, 2),
        }
    cur = _safe_float(latest.get("probability"))
    prev = _safe_float(prior.get("probability"))
    if cur is None or prev is None:
        return {"unavailable": True, "reason": "missing_probability", "window": window}
    return {
        "current_probability": cur,
        "prior_probability": prev,
        "delta_points": round(cur - prev, 2),
        "window": window,
        "observed_at": latest.get("observed_at"),
        "prior_observed_at": prior.get("observed_at"),
        "source": source,
        "market_id": market_id,
        "volume_24h": latest.get("volume_24h"),
        "liquidity": latest.get("liquidity"),
    }
