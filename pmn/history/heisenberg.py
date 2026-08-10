"""Heisenberg API client for long-memory history backfill.

Auth is strictly via HEISENBERG_API_TOKEN env var. No token is ever hard-coded.
The client supports configurable agent IDs per data product.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


HEISENBERG_BASE_URL = "https://narrative.agent.heisenberg.so"
DEFAULT_AGENT_MAP = {
    "markets": 574,
    "polymarket_markets": 574,
    "polymarket_trades": 556,
    "polymarket_candlesticks": 568,
    "polymarket_price_jumps": 596,
    "kalshi_markets": 565,
    "kalshi_trades": 573,
    "wallet_360": 581,
    "social_pulse": None,
}

PARAMETERIZED_PATH = "/api/v2/semantic/retrieve/parameterized"
OWNER_SAFE_MAX_RPS = 30.0


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


class HeisenbergAPIError(RuntimeError):
    """Raised when Heisenberg returns an API/HTTP error.

    PMN must not treat these as empty candle responses; queue workers should
    retry/back off instead of marking the job complete.
    """

    def __init__(self, message: str, *, status_code: int | None = None, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class HeisenbergRateLimiter:
    """Thread-safe process-local request limiter.

    It enforces a strict rolling one-second cap. This intentionally avoids
    bursts so PMN stays below the owner's ceiling even when backfill uses
    several worker threads.
    """

    def __init__(self, max_rps: float, *, monotonic=time.monotonic, sleep=time.sleep) -> None:
        self.max_rps = max(0.1, float(max_rps))
        self._monotonic = monotonic
        self._sleep = sleep
        self._lock = threading.Lock()
        self._starts: list[float] = []

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = self._monotonic()
                self._starts = [t for t in self._starts if now - t < 1.0]
                if len(self._starts) < int(self.max_rps):
                    self._starts.append(now)
                    return
                wait = max(0.0, 1.0 - (now - self._starts[0]))
            if wait > 0:
                self._sleep(wait)


@dataclass
class HeisenbergConfig:
    api_token: str | None
    base_url: str
    agent_map: dict[str, int | None]
    timeout: int = 30
    max_rps: float = OWNER_SAFE_MAX_RPS

    @classmethod
    def from_env(cls) -> "HeisenbergConfig":
        token = os.environ.get("HEISENBERG_API_TOKEN") or os.environ.get("HEISENBERG_API_KEY")
        base = os.environ.get("HEISENBERG_BASE_URL", HEISENBERG_BASE_URL).rstrip("/")
        max_rps = min(max(_env_float("HEISENBERG_MAX_RPS", OWNER_SAFE_MAX_RPS), 0.1), OWNER_SAFE_MAX_RPS)
        # Allow override of agent map via JSON env var
        raw_map = os.environ.get("HEISENBERG_AGENT_MAP", "")
        agent_map = DEFAULT_AGENT_MAP.copy()
        if raw_map:
            try:
                parsed = json.loads(raw_map)
                if isinstance(parsed, dict):
                    agent_map.update({k: v for k, v in parsed.items() if v is None or isinstance(v, int)})
            except Exception:
                pass
        return cls(api_token=token, base_url=base, agent_map=agent_map, max_rps=max_rps)


class FakeHeisenbergTransport:
    """Test-only transport that returns canned responses."""

    def __init__(self, responses: list[dict[str, Any]] | None = None) -> None:
        self.responses = responses or []
        self.calls: list[dict[str, Any]] = []

    def post(self, url: str, headers: dict[str, str], body: bytes) -> dict[str, Any]:
        self.calls.append({"url": url, "headers": headers, "body": body})
        if self.responses:
            return self.responses.pop(0)
        return {"results": [], "meta": {"total": 0}}


class HeisenbergClient:
    """Low-level Heisenberg API client.

    Uses the semantic retrieval endpoint. In production this can be swapped
    for a historical-market endpoint when the correct agent ID is known.
    """

    _limiters: dict[tuple[str, float], HeisenbergRateLimiter] = {}
    _limiters_lock = threading.Lock()

    def __init__(
        self,
        config: HeisenbergConfig | None = None,
        transport: FakeHeisenbergTransport | None = None,
    ) -> None:
        self.config = config or HeisenbergConfig.from_env()
        self._transport = transport
        self._rate_limiter = self._shared_limiter(self.config)

    @classmethod
    def _shared_limiter(cls, config: HeisenbergConfig) -> HeisenbergRateLimiter:
        key = (config.base_url, float(config.max_rps))
        with cls._limiters_lock:
            limiter = cls._limiters.get(key)
            if limiter is None:
                limiter = HeisenbergRateLimiter(config.max_rps)
                cls._limiters[key] = limiter
            return limiter

    def is_available(self) -> bool:
        return bool(self.config.api_token)

    def _request(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_available():
            return {"error": "no_token", "results": []}
        url = f"{self.config.base_url}{endpoint}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_token}",
        }
        self._rate_limiter.acquire()
        if self._transport is not None:
            return self._transport.post(url, headers, body)
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                payload_out = json.loads(resp.read().decode("utf-8"))
                if isinstance(payload_out, dict):
                    payload_out.setdefault("status_code", getattr(resp, "status", None))
                return payload_out
        except urllib.error.HTTPError as e:
            retry_after = _safe_float(e.headers.get("Retry-After")) if e.headers else None
            return {"error": str(e), "status_code": int(e.code), "retry_after": retry_after, "results": []}
        except Exception as e:
            return {"error": str(e), "results": []}

    def retrieve_parameterized(
        self,
        agent_key: str = "markets",
        params: dict[str, str] | None = None,
        pagination: dict[str, int] | None = None,
        formatter_config: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        agent_id = self.config.agent_map.get(agent_key)
        if agent_id is None:
            return {"error": "unknown_agent", "results": []}
        payload: dict[str, Any] = {"agent_id": agent_id}
        if params:
            payload["params"] = params
        if pagination:
            payload["pagination"] = pagination
        if formatter_config:
            payload["formatter_config"] = formatter_config
        return self._request(PARAMETERIZED_PATH, payload)

    def fetch_polymarket_market(
        self,
        *,
        condition_id: str | None = None,
        market_slug: str | None = None,
    ) -> dict[str, Any] | None:
        """Return one Polymarket market metadata row from Heisenberg.

        Heisenberg's historical candle route needs an outcome token id. The
        public route for resolving it is Polymarket Markets (`agent_id=574`).
        """
        params: dict[str, str] = {"closed": "False"}
        if condition_id:
            params["condition_id"] = condition_id
        if market_slug:
            params["market_slug"] = market_slug
        result = self.retrieve_parameterized(
            agent_key="polymarket_markets",
            params=params,
            pagination={"limit": 1, "offset": 0},
            formatter_config={"format_type": "raw"},
        )
        _raise_for_api_error(result)
        rows = _extract_results(result)
        return rows[0] if rows else None

    def fetch_polymarket_candlesticks(
        self,
        *,
        token_id: str,
        start: datetime,
        end: datetime,
        interval: str,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Fetch OHLCV candles for a Polymarket outcome token.

        Route: Heisenberg parameterized endpoint with Polymarket Candlesticks
        (`agent_id=568`). Params must be strings per Heisenberg docs.
        """
        result = self.retrieve_parameterized(
            agent_key="polymarket_candlesticks",
            params={
                "token_id": str(token_id),
                "interval": str(interval),
                "start_time": str(int(start.timestamp())),
                "end_time": str(int(end.timestamp())),
            },
            pagination={"limit": min(max(int(limit), 1), 200), "offset": 0},
            formatter_config={"format_type": "raw"},
        )
        _raise_for_api_error(result)
        return _extract_results(result)

    def fetch_market_history(
        self,
        source: str,
        market_id: str,
        start: datetime,
        end: datetime,
        market_meta: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return snapshot-like history rows for a market.

        For Polymarket, old history is pulled via Heisenberg candlesticks:
        resolve token id with `agent_id=574`, then fetch candles with
        `agent_id=568`. The returned rows use PMN's probability-in-points
        convention so the rest of the engine does not need to know where the
        history came from.
        """
        if not self.is_available():
            return []
        if "poly" in str(source).lower():
            return self._fetch_polymarket_history(market_id, start, end, market_meta or {})
        # Kalshi has trade history through Heisenberg, but no public candle
        # route in the current docs. Keep a generic semantic fallback so future
        # custom agents can be mapped without changing the provider interface.
        result = self.retrieve_parameterized(
            agent_key="markets",
            params={
                "source": source,
                "market_id": market_id,
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
            pagination={"limit": 100, "offset": 0},
            formatter_config={"format_type": "raw"},
        )
        _raise_for_api_error(result)
        return [_normalize_history_row(row, source, market_id) for row in _extract_results(result)]

    def _fetch_polymarket_history(
        self,
        market_id: str,
        start: datetime,
        end: datetime,
        market_meta: dict[str, Any],
    ) -> list[dict[str, Any]]:
        token_id = _extract_yes_token_id(market_meta)
        if not token_id:
            condition_id = _first_text(market_meta, "condition_id", "source_market_id")
            market_slug = _first_text(market_meta, "slug", "market_slug") or _market_slug_from_id(market_id)
            row = self.fetch_polymarket_market(condition_id=condition_id, market_slug=market_slug)
            if row:
                market_meta = {**row, **market_meta}
                token_id = _extract_yes_token_id(market_meta)
        if not token_id:
            return []

        interval = _interval_for_range(start, end)
        candles = self.fetch_polymarket_candlesticks(
            token_id=str(token_id),
            start=start,
            end=end,
            interval=interval,
        )
        return [_normalize_candle_row(row, market_id, market_meta) for row in candles]


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _raise_for_api_error(payload: dict[str, Any]) -> None:
    error = payload.get("error") if isinstance(payload, dict) else None
    if not error:
        return
    retry_after = _safe_float(payload.get("retry_after"))
    status_code = payload.get("status_code") or payload.get("status")
    try:
        status_code = int(status_code) if status_code not in (None, "") else None
    except (TypeError, ValueError):
        status_code = None
    raise HeisenbergAPIError(str(error), status_code=status_code, retry_after=retry_after)


def _extract_results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Handle both documented and older/canned response shapes."""
    rows = payload.get("results")
    if rows is None:
        rows = (payload.get("data") or {}).get("results")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _normalize_probability(value: Any) -> float | None:
    number = _safe_float(value)
    if number is None:
        return None
    return round(number * 100.0, 4) if 0 <= number <= 1 else round(number, 4)


def _normalize_history_row(row: dict[str, Any], source: str, market_id: str) -> dict[str, Any]:
    return {
        "source": row.get("source", source),
        "market_id": row.get("market_id") or row.get("condition_id") or row.get("slug") or market_id,
        "probability": _normalize_probability(
            row.get("probability")
            or row.get("current_probability")
            or row.get("price")
            or row.get("yes_price")
            or row.get("close")
        ),
        "volume_24h": _safe_float(row.get("volume_24h") or row.get("volume")),
        "liquidity": _safe_float(row.get("liquidity")),
        "observed_at": row.get("observed_at") or row.get("timestamp") or datetime.now(timezone.utc).isoformat(),
    }


def _normalize_candle_row(row: dict[str, Any], market_id: str, market_meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": "Polymarket",
        "market_id": market_id,
        "probability": _normalize_probability(row.get("close")),
        "volume_24h": _safe_float(market_meta.get("volume_24h") or market_meta.get("volume")),
        "liquidity": _safe_float(market_meta.get("liquidity")),
        "observed_at": row.get("timestamp") or row.get("observed_at") or datetime.now(timezone.utc).isoformat(),
        "raw_json": row,
    }


def _first_text(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def _extract_yes_token_id(row: dict[str, Any]) -> str | None:
    for key in ("side_a_token_id", "yes_token_id", "token_id"):
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    clob = row.get("clobTokenIds") or row.get("clob_token_ids")
    if isinstance(clob, str):
        try:
            clob = json.loads(clob)
        except Exception:
            clob = []
    if isinstance(clob, list) and clob:
        return str(clob[0])
    raw_json = row.get("raw_json")
    if isinstance(raw_json, str) and raw_json.strip().startswith("{"):
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return _extract_yes_token_id(parsed)
        except Exception:
            pass
    raw = row.get("raw")
    if isinstance(raw, dict):
        return _extract_yes_token_id(raw)
    return None


def _market_slug_from_id(market_id: str) -> str | None:
    text = str(market_id or "")
    if ":" in text:
        return text.split(":", 1)[1]
    return text or None


def _interval_for_range(start: datetime, end: datetime) -> str:
    hours = max((end - start).total_seconds() / 3600.0, 1.0)
    # Keep responses under Heisenberg's documented 200-row page cap.
    if hours <= 168:
        return "1h"
    return "1d"
