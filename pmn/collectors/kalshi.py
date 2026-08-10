"""Strict, public-market-data collector for Kalshi.

Kalshi remains a shadow source until its cross-venue and volume semantics pass
the V5 launch gate. This module nevertheless treats collection completeness as
a production invariant: a partial traversal raises instead of returning a
plausible-looking truncated universe.
"""

from __future__ import annotations

import hashlib
import os
import random
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import quote, urlencode

from .http import FetchError, fetch_json

KALSHI_API_BASE = "https://external-api.kalshi.com/trade-api/v2"
KALSHI_SCHEMA_VERSION = "2026-04-fixed-point-v1"
KALSHI_PROJECTION_VERSION = "shadow-market-v1"

MARKET_FIELDS = (
    "ticker", "event_ticker", "market_type", "title", "subtitle",
    "yes_sub_title", "no_sub_title", "status", "result", "created_time",
    "updated_time", "open_time", "close_time", "expected_expiration_time",
    "latest_expiration_time", "settlement_ts", "settlement_timer_seconds",
    "yes_bid_dollars", "yes_ask_dollars", "no_bid_dollars", "no_ask_dollars",
    "yes_bid_size_fp", "yes_ask_size_fp", "no_bid_size_fp", "no_ask_size_fp",
    "last_price_dollars", "previous_yes_bid_dollars", "previous_yes_ask_dollars",
    "previous_price_dollars", "volume_fp", "volume_24h_fp", "open_interest_fp",
    "liquidity_dollars", "notional_value_dollars", "settlement_value_dollars",
    "can_close_early", "early_close_condition", "occurrence_datetime",
    "rules_primary", "price_level_structure", "price_ranges", "floor_strike",
    "cap_strike", "functional_strike", "custom_strike", "expiration_value",
    "mve_collection_ticker", "mve_selected_legs", "primary_participant_key",
    "is_provisional", "exchange_index",
)
EVENT_FIELDS = (
    "event_ticker", "series_ticker", "title", "sub_title", "category",
    "mutually_exclusive", "available_on_brokers", "settlement_sources",
    "strike_date", "strike_period", "last_updated_ts", "collateral_return_type",
    "fee_type_override", "fee_multiplier_override", "exchange_index",
)
SERIES_FIELDS = (
    "ticker", "frequency", "title", "category", "tags", "settlement_sources",
    "contract_url", "contract_terms_url", "fee_multiplier", "last_updated_ts",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class _RequestTelemetry:
    def __init__(self) -> None:
        self.requests = Counter()
        self.statuses = Counter()
        self.retries = 0
        self.failures = 0
        self.rate_limits = 0
        self.latencies_ms: list[float] = []

    def as_dict(self) -> dict[str, Any]:
        latencies = sorted(self.latencies_ms)
        count = len(latencies)
        p95_index = max(0, min(count - 1, int(count * 0.95) - 1)) if count else 0
        return {
            "requests_total": sum(self.requests.values()),
            "requests_by_endpoint": dict(self.requests),
            "http_status_counts": dict(self.statuses),
            "retries": self.retries,
            "failures": self.failures,
            "rate_limits": self.rate_limits,
            "latency_ms": {
                "average": round(sum(latencies) / count, 2) if count else 0.0,
                "p95": round(latencies[p95_index], 2) if count else 0.0,
                "maximum": round(latencies[-1], 2) if count else 0.0,
            },
        }


class _RateLimiter:
    def __init__(self, minimum_interval: float) -> None:
        self.minimum_interval = max(0.0, float(minimum_interval))
        self._last_request_at: float | None = None

    def wait(self) -> None:
        now = time.monotonic()
        if self._last_request_at is not None:
            remaining = self.minimum_interval - (now - self._last_request_at)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_at = time.monotonic()


def _endpoint_name(url: str) -> str:
    path = url.split("?", 1)[0].split("/trade-api/v2/", 1)[-1].strip("/")
    if path.startswith("series/"):
        return "series_detail"
    return path.split("/", 1)[0] or "root"


def _fetch_with_retry(
    url: str,
    *,
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
    attempts: int = 4,
    backoff: float = 0.25,
    jitter: float = 0.10,
) -> dict[str, Any]:
    """Fetch one Kalshi payload with bounded backoff and request telemetry."""
    attempts = max(1, int(attempts))
    endpoint = _endpoint_name(url)
    last_error: Exception | None = None
    last_status_code: int | None = None
    last_retry_after: float | None = None
    for attempt in range(attempts):
        if limiter is not None:
            limiter.wait()
        started = time.monotonic()
        if telemetry is not None:
            telemetry.requests[endpoint] += 1
        try:
            # Shared helper performs ordinary certificate and hostname checks.
            payload = fetch_json(url, retries=0)
            if telemetry is not None:
                telemetry.statuses["200"] += 1
                telemetry.latencies_ms.append((time.monotonic() - started) * 1000.0)
            if not isinstance(payload, dict):
                raise FetchError(f"Kalshi {endpoint} response was not an object")
            return payload
        except Exception as exc:
            last_error = exc
            last_status_code = getattr(exc, "status_code", None)
            last_retry_after = getattr(exc, "retry_after_seconds", None)
            message = str(exc)
            if telemetry is not None:
                telemetry.latencies_ms.append((time.monotonic() - started) * 1000.0)
                status_label = str(last_status_code) if last_status_code is not None else (
                    "429" if "429" in message else "error"
                )
                telemetry.statuses[status_label] += 1
                if last_status_code == 429 or "429" in message:
                    telemetry.rate_limits += 1
            if attempt + 1 >= attempts:
                if telemetry is not None:
                    telemetry.failures += 1
                break
            if telemetry is not None:
                telemetry.retries += 1
            delay = max(
                max(0.0, backoff) * (2**attempt)
                + random.uniform(0.0, max(0.0, jitter)),
                max(0.0, float(last_retry_after or 0.0)),
            )
            time.sleep(delay)
    status = f" status_code={last_status_code}" if last_status_code is not None else ""
    raise FetchError(
        f"Kalshi {endpoint} failed after {attempts} attempts:{status}: {last_error}",
        attempts=attempts,
        status_code=last_status_code,
        retry_after_seconds=last_retry_after,
    )


def _url(path: str, params: dict[str, Any] | None = None) -> str:
    clean = {key: value for key, value in (params or {}).items() if value not in (None, "")}
    # Kalshi batch endpoints use repeated query keys (for example
    # ``tickers=A&tickers=B``).  Serialising a Python list as one string turns
    # it into a nonexistent market ticker and can silently produce an empty
    # book, so retain list semantics here.
    query = urlencode(clean, doseq=True)
    return f"{KALSHI_API_BASE}/{path.lstrip('/')}" + (f"?{query}" if query else "")


def fetch_orderbooks(
    market_tickers: list[str],
    *,
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
) -> dict[str, dict[str, Any]]:
    """Return bounded current order books keyed by their exact market ticker.

    The endpoint accepts at most 100 tickers.  Callers must use it only after
    lifecycle and basic-quality filtering; it is not a universe crawler.
    """
    tickers = list(dict.fromkeys(str(ticker).strip() for ticker in market_tickers if str(ticker).strip()))
    if not tickers:
        return {}
    if len(tickers) > 100:
        raise ValueError("Kalshi batch orderbook requests support at most 100 market tickers")
    payload = _fetch_with_retry(
        _url("markets/orderbooks", {"tickers": tickers}),
        telemetry=telemetry,
        limiter=limiter,
    )
    rows = payload.get("orderbooks")
    if not isinstance(rows, list):
        raise FetchError("Kalshi batch orderbook response did not contain orderbooks")
    requested = set(tickers)
    return {
        str(row.get("ticker") or "").strip(): row
        for row in rows
        if isinstance(row, dict) and str(row.get("ticker") or "").strip() in requested
    }


def orderbook_depth_dollars(orderbook: dict[str, Any]) -> float:
    """Calculate resting bid notional from an exact Kalshi order book.

    Kalshi returns YES and NO bids.  ASK levels are binary complements, so
    summing only the returned bid sides avoids double-counting the same resting
    order.  This is displayed as *book depth*, never as traded USD volume.
    """
    book = orderbook.get("orderbook_fp") if isinstance(orderbook, dict) else None
    if not isinstance(book, dict):
        return 0.0
    total = 0.0
    for side in ("yes_dollars", "no_dollars"):
        levels = book.get(side)
        if not isinstance(levels, list):
            continue
        for level in levels:
            if not isinstance(level, (list, tuple)) or len(level) < 2:
                continue
            try:
                price = float(level[0])
                contracts = float(level[1])
            except (TypeError, ValueError):
                continue
            if 0.0 <= price <= 1.0 and contracts > 0.0:
                total += price * contracts
    return round(total, 4)


def fetch_markets_page(
    *,
    limit: int = 1000,
    cursor: str | None = None,
    status: str = "open",
    mve_filter: str = "exclude",
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
) -> dict[str, Any]:
    return _fetch_with_retry(
        _url(
            "markets",
            {
                "limit": min(max(int(limit), 1), 1000),
                "cursor": cursor,
                "status": status,
                "mve_filter": mve_filter,
            },
        ),
        telemetry=telemetry,
        limiter=limiter,
    )


def fetch_events_page(
    *,
    limit: int = 200,
    cursor: str | None = None,
    status: str = "open",
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
) -> dict[str, Any]:
    return _fetch_with_retry(
        _url(
            "events",
            {
                "limit": min(max(int(limit), 1), 200),
                "cursor": cursor,
                "status": status,
                "with_nested_markets": "false",
                "with_milestones": "false",
            },
        ),
        telemetry=telemetry,
        limiter=limiter,
    )


def fetch_series(
    series_ticker: str,
    *,
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
) -> dict[str, Any]:
    return _fetch_with_retry(
        _url(f"series/{quote(str(series_ticker), safe='')}"),
        telemetry=telemetry,
        limiter=limiter,
    )


def fetch_market(
    market_ticker: str,
    *,
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
) -> dict[str, Any]:
    """Fetch one exact market payload, including complete settlement rules."""
    ticker = str(market_ticker or "").strip()
    if not ticker:
        raise ValueError("Kalshi market ticker is required")
    return _fetch_with_retry(
        _url(f"markets/{quote(ticker, safe='')}"),
        telemetry=telemetry,
        limiter=limiter,
    )


def fetch_event(
    event_ticker: str,
    *,
    telemetry: _RequestTelemetry | None = None,
    limiter: _RateLimiter | None = None,
) -> dict[str, Any]:
    """Fetch one exact event payload for settlement-source provenance."""
    ticker = str(event_ticker or "").strip()
    if not ticker:
        raise ValueError("Kalshi event ticker is required")
    return _fetch_with_retry(
        _url(f"events/{quote(ticker, safe='')}", {"with_nested_markets": "false"}),
        telemetry=telemetry,
        limiter=limiter,
    )


def fetch_markets_for_event(event_ticker: str) -> dict[str, Any]:
    """Compatibility helper; full collection never uses event-by-event N+1 calls."""
    return _fetch_with_retry(
        _url("markets", {"event_ticker": event_ticker, "limit": 1000, "mve_filter": "exclude"})
    )


def fetch_events(limit: int = 200, cursor: str | None = None) -> dict[str, Any]:
    """Backward-compatible alias for one strict open-event page."""
    return fetch_events_page(limit=limit, cursor=cursor)


def fetch_markets(limit: int = 1000, cursor: str | None = None) -> dict[str, Any]:
    """Backward-compatible alias for one strict open-market page."""
    return fetch_markets_page(limit=limit, cursor=cursor)


def _page_signature(rows: list[dict[str, Any]], identity_key: str) -> str:
    identities = sorted(str(row.get(identity_key) or "") for row in rows)
    return hashlib.sha256("\x1f".join(identities).encode("utf-8")).hexdigest()


def _project(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {key: row.get(key) for key in fields if row.get(key) not in (None, "", [], {})}


def _compact_market(row: dict[str, Any]) -> dict[str, Any]:
    compact = _project(row, MARKET_FIELDS)
    secondary = row.get("rules_secondary")
    if secondary not in (None, ""):
        text = str(secondary)
        compact["rules_secondary_excerpt"] = text[:512]
        compact["rules_secondary_length"] = len(text)
        compact["rules_secondary_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return compact


def _compact_event(row: dict[str, Any]) -> dict[str, Any]:
    return _project(row, EVENT_FIELDS)


def _compact_series(row: dict[str, Any]) -> dict[str, Any]:
    return _project(row, SERIES_FIELDS)


def _paginate(
    fetch_page: Callable[..., dict[str, Any]],
    item_key: str,
    identity_key: str,
    *,
    page_limit: int,
    max_pages: int,
    telemetry: _RequestTelemetry,
    limiter: _RateLimiter,
    project_row: Callable[[dict[str, Any]], dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    cursor: str | None = None
    seen_cursors: set[str] = set()
    seen_pages: set[str] = set()
    unique: dict[str, dict[str, Any]] = {}
    raw_count = 0
    duplicate_count = 0
    pages = 0

    for _ in range(max(1, int(max_pages))):
        payload = fetch_page(
            limit=page_limit,
            cursor=cursor,
            telemetry=telemetry,
            limiter=limiter,
        )
        rows = payload.get(item_key)
        if not isinstance(rows, list):
            raise FetchError(f"Kalshi {item_key} response omitted a list-valued '{item_key}'")
        if payload.get("cursor") and not rows:
            raise FetchError(f"Kalshi {item_key} returned an empty page with a continuation cursor")
        raw_rows = [row for row in rows if isinstance(row, dict)]
        if len(raw_rows) != len(rows):
            raise FetchError(f"Kalshi {item_key} page contained a non-object row")
        valid_rows = [project_row(row) for row in raw_rows]

        signature = _page_signature(valid_rows, identity_key)
        if valid_rows and signature in seen_pages:
            raise FetchError(f"Kalshi {item_key} page repeated before traversal completed")
        if valid_rows:
            seen_pages.add(signature)

        pages += 1
        raw_count += len(valid_rows)
        for row in valid_rows:
            identity = str(row.get(identity_key) or "").strip()
            if not identity:
                raise FetchError(f"Kalshi {item_key} row omitted stable identity '{identity_key}'")
            if identity in unique:
                duplicate_count += 1
                continue
            unique[identity] = row

        next_cursor = str(payload.get("cursor") or "").strip()
        if not next_cursor:
            return list(unique.values()), {
                "pages": pages,
                "raw_count": raw_count,
                "unique_count": len(unique),
                "duplicate_count": duplicate_count,
            }
        if next_cursor == cursor or next_cursor in seen_cursors:
            raise FetchError(f"Kalshi {item_key} cursor repeated before traversal completed")
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    raise FetchError(
        f"Kalshi {item_key} traversal incomplete after {max_pages} pages; "
        "refusing to return a truncated universe"
    )


def collect_all(
    *,
    market_page_limit: int | None = None,
    event_page_limit: int | None = None,
    max_market_pages: int | None = None,
    max_event_pages: int | None = None,
    include_events: bool = True,
    include_series: bool = False,
    minimum_request_interval: float | None = None,
) -> dict[str, Any]:
    """Collect a complete open, non-MVE Kalshi shadow universe."""
    started_wall = _utc_now()
    started = time.monotonic()
    market_limit = int(market_page_limit or os.environ.get("PMN_KALSHI_MARKET_PAGE_LIMIT", "1000"))
    event_limit = int(event_page_limit or os.environ.get("PMN_KALSHI_EVENT_PAGE_LIMIT", "200"))
    market_pages_cap = int(max_market_pages or os.environ.get("PMN_KALSHI_MAX_MARKET_PAGES", "250"))
    event_pages_cap = int(max_event_pages or os.environ.get("PMN_KALSHI_MAX_EVENT_PAGES", "250"))
    interval = (
        float(minimum_request_interval)
        if minimum_request_interval is not None
        else float(os.environ.get("PMN_KALSHI_MIN_REQUEST_INTERVAL", "0.05"))
    )
    telemetry = _RequestTelemetry()
    limiter = _RateLimiter(interval)

    markets, market_meta = _paginate(
        fetch_markets_page,
        "markets",
        "ticker",
        page_limit=min(max(market_limit, 1), 1000),
        max_pages=market_pages_cap,
        telemetry=telemetry,
        limiter=limiter,
        project_row=_compact_market,
    )

    events: list[dict[str, Any]] = []
    event_meta = {"pages": 0, "raw_count": 0, "unique_count": 0, "duplicate_count": 0}
    if include_events:
        events, event_meta = _paginate(
            fetch_events_page,
            "events",
            "event_ticker",
            page_limit=min(max(event_limit, 1), 200),
            max_pages=event_pages_cap,
            telemetry=telemetry,
            limiter=limiter,
            project_row=_compact_event,
        )

    series: list[dict[str, Any]] = []
    series_references = sorted(
        {
            str(row.get("series_ticker") or "").strip()
            for row in events
            if str(row.get("series_ticker") or "").strip()
        }
    )
    if include_series:
        max_series_requests = int(os.environ.get("PMN_KALSHI_MAX_SERIES_REQUESTS", "500"))
        if len(series_references) > max_series_requests:
            raise FetchError(
                f"Kalshi active universe references {len(series_references)} series, above the "
                f"bounded enrichment cap of {max_series_requests}"
            )
        for ticker in series_references:
            series_payload = fetch_series(ticker, telemetry=telemetry, limiter=limiter)
            row = series_payload.get("series")
            if not isinstance(row, dict) or str(row.get("ticker") or "").strip() != ticker:
                raise FetchError(f"Kalshi series detail for {ticker} returned a malformed identity")
            series.append(_compact_series(row))

    statuses = Counter(str(row.get("status") or "unknown") for row in markets)
    return {
        "events": events,
        "markets": markets,
        "series": series,
        "_meta": {
            "provider": "kalshi",
            "provider_base": KALSHI_API_BASE,
            "schema_version": KALSHI_SCHEMA_VERSION,
            "projection_version": KALSHI_PROJECTION_VERSION,
            "mode": "shadow",
            "public_eligible": False,
            "complete": True,
            "pagination": "cursor",
            "market_status_filter": "open",
            "mve_filter": "exclude",
            "tls_verified": True,
            "collected_at": started_wall,
            "duration_seconds": round(time.monotonic() - started, 3),
            "market_pages": market_meta["pages"],
            "market_raw_count": market_meta["raw_count"],
            "market_count": market_meta["unique_count"],
            "market_duplicate_count": market_meta["duplicate_count"],
            "event_pages": event_meta["pages"],
            "event_raw_count": event_meta["raw_count"],
            "event_count": event_meta["unique_count"],
            "event_duplicate_count": event_meta["duplicate_count"],
            "series_count": len(series),
            "series_reference_count": len(series_references),
            "series_enrichment_enabled": include_series,
            "market_status_counts": dict(statuses),
            "request_telemetry": telemetry.as_dict(),
        },
    }
