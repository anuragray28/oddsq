"""Polymarket collector via Gamma API.

Fetches events and markets. Returns raw payloads only.
"""

import hashlib
import os
import time
from typing import Any, Iterator
from urllib.parse import quote, urlencode

from .http import fetch_json, FetchError

GAMMA_EVENTS_URL = "https://gamma-api.polymarket.com/events"
GAMMA_MARKETS_URL = "https://gamma-api.polymarket.com/markets"
GAMMA_EVENTS_KEYSET_URL = "https://gamma-api.polymarket.com/events/keyset"
GAMMA_MARKETS_KEYSET_URL = "https://gamma-api.polymarket.com/markets/keyset"


def _latency_summary(values: list[float]) -> dict[str, Any]:
    ordered = sorted(max(0.0, float(value)) for value in values)
    if not ordered:
        return {"count": 0, "total_seconds": 0.0, "p50_seconds": None, "p95_seconds": None, "max_seconds": None}
    percentile = lambda fraction: ordered[min(len(ordered) - 1, max(0, int((len(ordered) - 1) * fraction)))]
    return {
        "count": len(ordered),
        "total_seconds": round(sum(ordered), 3),
        "p50_seconds": round(percentile(0.50), 3),
        "p95_seconds": round(percentile(0.95), 3),
        "max_seconds": round(ordered[-1], 3),
    }


def _cursor_fingerprint(cursor: str | None) -> str | None:
    """Identify traversal position without exposing Gamma's opaque cursor."""
    if not cursor:
        return None
    return hashlib.sha256(str(cursor).encode("utf-8")).hexdigest()[:12]


def _fetch_gamma_json(url: str) -> dict[str, Any] | list[Any]:
    """Use a bounded backoff for transient Gamma/WAF responses.

    A complete keyset traversal can take several minutes. The old three
    attempts with one-second backoff allowed one transient 403 to abort a
    healthy cycle after it had already ingested many pages.
    """
    retries = max(int(os.environ.get("PMN_GAMMA_FETCH_RETRIES", "5")), 2)
    backoff = max(float(os.environ.get("PMN_GAMMA_FETCH_BACKOFF_SECONDS", "2")), 0.1)
    total_backoff = max(
        float(os.environ.get("PMN_GAMMA_FETCH_TOTAL_BACKOFF_SECONDS", "90")),
        0.0,
    )
    return fetch_json(
        url,
        retries=retries,
        backoff=backoff,
        max_backoff=60.0,
        max_total_backoff=total_backoff,
    )

MARKET_FIELDS = (
    "id", "slug", "question", "title", "groupItemTitle", "category", "topic",
    "url", "probability", "outcomePrices", "outcomes", "lastTradePrice", "yes",
    "bestBid", "bestAsk", "volume", "volume24Hour", "volume24h", "volume24hr",
    "volume1wk", "volume1mo", "liquidity", "liquidityNum", "liquidityClob",
    "totalLiquidity", "oneHourPriceChange", "oneDayPriceChange",
    "oneWeekPriceChange", "oneMonthPriceChange", "conditionId", "questionID",
    "clobTokenIds", "yesTokenId", "noTokenId", "active", "closed", "archived",
    "acceptingOrders", "enableOrderBook", "new", "createdAt", "updatedAt",
    "lastUpdated", "startDate", "startDateIso", "endDate", "endDateIso",
)

EVENT_FIELDS = (
    "id", "ticker", "slug", "title", "question", "url", "category", "tags",
    "startDate", "creationDate", "createdAt", "updatedAt", "endDate", "active",
    "closed", "archived", "new", "liquidity", "liquidityClob", "volume",
    "volume24hr", "volume1wk", "volume1mo",
)


def fetch_events(limit=100, offset=0):
    """Fetch events from Polymarket Gamma API."""
    url = f"{GAMMA_EVENTS_URL}?closed=false&limit={limit}&offset={offset}"
    return _fetch_gamma_json(url)


def fetch_markets(limit=100, offset=0, active=True):
    """Fetch markets from Polymarket Gamma API."""
    url = f"{GAMMA_MARKETS_URL}?limit={limit}&offset={offset}"
    if active:
        url += "&active=true"
    return _fetch_gamma_json(url)


def fetch_markets_keyset(limit=100, after_cursor: str | None = None, active=True):
    """Fetch one stable keyset page from Gamma.

    Gamma rejects large offset pagination. Keyset traversal is the supported
    complete-universe path and returns an opaque next cursor.
    """
    params: dict[str, Any] = {
        "limit": min(max(int(limit), 1), 100),
        "closed": "false",
        "ascending": "true",
    }
    if active:
        params["active"] = "true"
    if after_cursor:
        params["after_cursor"] = after_cursor
    return _fetch_gamma_json(f"{GAMMA_MARKETS_KEYSET_URL}?{urlencode(params)}")


def fetch_events_keyset(limit=100, after_cursor: str | None = None, active=True):
    params: dict[str, Any] = {
        "limit": min(max(int(limit), 1), 100),
        "closed": "false",
        "ascending": "true",
    }
    if active:
        params["active"] = "true"
    if after_cursor:
        params["after_cursor"] = after_cursor
    return _fetch_gamma_json(f"{GAMMA_EVENTS_KEYSET_URL}?{urlencode(params)}")


def fetch_market_by_id(market_id: str | int) -> dict[str, Any]:
    """Fetch one exact Gamma market, including description and resolution source."""
    identity = str(market_id or "").strip()
    if not identity:
        raise ValueError("Polymarket market ID is required")
    payload = _fetch_gamma_json(f"{GAMMA_MARKETS_URL}/{quote(identity, safe='')}")
    if not isinstance(payload, dict) or str(payload.get("id") or "").strip() != identity:
        raise FetchError(f"Gamma market detail for {identity} returned a malformed identity")
    return payload


def _compact_event(event: dict[str, Any], *, include_markets: bool = False) -> dict[str, Any]:
    compact = {key: event.get(key) for key in EVENT_FIELDS if event.get(key) not in (None, "", [], {})}
    if include_markets:
        compact["markets"] = [
            _compact_market(row, event_cache={})
            for row in (event.get("markets") or [])
            if isinstance(row, dict)
        ]
    return compact


def _compact_market(market: dict[str, Any], *, event_cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    compact = {key: market.get(key) for key in MARKET_FIELDS if market.get(key) not in (None, "", [], {})}
    events: list[dict[str, Any]] = []
    raw_events = market.get("events") or ([market.get("event")] if isinstance(market.get("event"), dict) else [])
    for event in raw_events:
        if not isinstance(event, dict):
            continue
        cache_key = str(event.get("id") or event.get("slug") or "")
        cached = event_cache.get(cache_key) if cache_key else None
        if cached is None:
            cached = _compact_event(event)
            if cache_key:
                event_cache[cache_key] = cached
        events.append(cached)
    if events:
        compact["events"] = events
    return compact


def _stable_row_identity(row: dict[str, Any]) -> str:
    """Return the Gamma identity used for dedupe and repeated-page checks."""
    return str(row.get("id") or row.get("marketId") or row.get("slug") or "").strip()


class MarketPageStream:
    """Memory-bounded complete Gamma market traversal.

    ``meta`` is populated only after natural completion.  Callers therefore
    cannot mark markets stale or publish from a partial traversal.

    Two bounded resilience behaviors protect a long traversal without ever
    permitting a partial publish:

    - ``page_pacing_seconds`` inserts a small gentle delay between page
      requests so a 500+ page walk does not look like a burst to the edge.
    - ``traversal_cooldown_seconds`` allows a single traversal-level cooldown
      and retry of the *exact same cursor* after an exhausted HTTP 403, but
      only once at least one page already completed. If the retry also fails
      the original explicit incomplete-traversal failure is raised.
    """

    def __init__(
        self,
        *,
        page_limit: int,
        page_count: int,
        page_pacing_seconds: float = 0.05,
        traversal_cooldown_seconds: float = 15.0,
        max_traversal_recoveries: int = 1,
    ) -> None:
        self.page_limit = page_limit
        self.page_count = page_count
        self.page_pacing_seconds = min(2.0, max(0.0, float(page_pacing_seconds or 0.0)))
        self.traversal_cooldown_seconds = min(
            120.0,
            max(0.0, float(traversal_cooldown_seconds or 0.0)),
        )
        self.max_traversal_recoveries = min(3, max(0, int(max_traversal_recoveries or 0)))
        self.meta: dict[str, Any] = {
            "pagination": "keyset",
            "complete": False,
            "market_pages": 0,
            "market_raw_count": 0,
            "market_count": 0,
            "market_duplicate_count": 0,
            "last_completed_cursor_fingerprint": None,
            "next_cursor_fingerprint": None,
            "failure": None,
            "page_pacing_seconds": self.page_pacing_seconds,
            "traversal_cooldown_seconds": self.traversal_cooldown_seconds,
            "traversal_recovery_attempts": 0,
            "traversal_recovery_successes": 0,
        }

    def _fetch_page_with_recovery(self, cursor: str | None) -> dict[str, Any]:
        """Fetch one page, allowing one bounded cooldown retry on HTTP 403.

        Recovery is deliberately narrow: only an exhausted 403, only after at
        least one completed page, only the same cursor, and only up to
        ``max_traversal_recoveries`` times for the whole traversal.
        """
        try:
            return fetch_markets_keyset(limit=self.page_limit, after_cursor=cursor, active=True)
        except FetchError as exc:
            recoveries_used = int(self.meta["traversal_recovery_attempts"])
            can_recover = (
                exc.status_code == 403
                and int(self.meta["market_pages"]) > 0
                and recoveries_used < self.max_traversal_recoveries
            )
            if not can_recover:
                raise
            self.meta["traversal_recovery_attempts"] = recoveries_used + 1
            cooldown = self.traversal_cooldown_seconds
            if exc.retry_after_seconds is not None:
                try:
                    cooldown = min(120.0, max(cooldown, float(exc.retry_after_seconds)))
                except (TypeError, ValueError):
                    pass
            if cooldown > 0:
                time.sleep(cooldown)
            # Retry the exact same cursor once. If it fails again the caller
            # raises the existing explicit incomplete-traversal failure and
            # nothing partial is published.
            payload = fetch_markets_keyset(
                limit=self.page_limit, after_cursor=cursor, active=True
            )
            self.meta["traversal_recovery_successes"] = (
                int(self.meta["traversal_recovery_successes"]) + 1
            )
            return payload

    def __iter__(self) -> Iterator[list[dict[str, Any]]]:
        cursor: str | None = None
        seen_cursors: set[str] = set()
        seen_page_fingerprints: set[tuple[str, ...]] = set()
        seen_market_ids: set[str] = set()
        page_latencies: list[float] = []

        for _ in range(self.page_count):
            if self.page_pacing_seconds > 0 and int(self.meta["market_pages"]) > 0:
                # Gentle inter-page pacing. Never applied before the first page.
                time.sleep(self.page_pacing_seconds)
            request_started = time.monotonic()
            try:
                try:
                    payload = self._fetch_page_with_recovery(cursor)
                except FetchError as exc:
                    failure = {
                        "reason": "request_failed",
                        "completed_pages": int(self.meta["market_pages"]),
                        "raw_rows_fetched": int(self.meta["market_raw_count"]),
                        "unique_rows_fetched": int(self.meta["market_count"]),
                        "cursor_fingerprint": _cursor_fingerprint(cursor),
                        "status_code": exc.status_code,
                        "attempts": exc.attempts,
                        "retry_after_seconds": exc.retry_after_seconds,
                        "traversal_recovery_attempts": int(self.meta["traversal_recovery_attempts"]),
                        "traversal_recovery_successes": int(
                            self.meta["traversal_recovery_successes"]
                        ),
                    }
                    self.meta["failure"] = failure
                    status = f" status={exc.status_code}" if exc.status_code is not None else ""
                    attempts = f" attempts={exc.attempts}" if exc.attempts is not None else ""
                    cursor_marker = failure["cursor_fingerprint"] or "initial"
                    raise FetchError(
                        "Gamma keyset markets request failed after "
                        f"{failure['completed_pages']} completed pages and "
                        f"{failure['raw_rows_fetched']} raw rows; "
                        f"cursor_fingerprint={cursor_marker};{status}{attempts}; "
                        "incomplete traversal; refusing to publish a truncated universe",
                        attempts=exc.attempts,
                        status_code=exc.status_code,
                        retry_after_seconds=exc.retry_after_seconds,
                    ) from exc
            finally:
                page_latencies.append(time.monotonic() - request_started)
                self.meta["request_latency_seconds"] = _latency_summary(page_latencies)
            if not isinstance(payload, dict):
                raise FetchError("Gamma keyset markets response was not an object")
            page = payload.get("markets")
            if not isinstance(page, list):
                raise FetchError("Gamma keyset markets response omitted 'markets'")
            next_cursor = payload.get("next_cursor")
            if not page and next_cursor:
                raise FetchError("Gamma keyset markets returned an empty page before completion")

            page_ids: list[str] = []
            compact_page: list[dict[str, Any]] = []
            for row in page:
                if not isinstance(row, dict):
                    continue
                identity = _stable_row_identity(row)
                if not identity:
                    raise FetchError("Gamma keyset market row omitted stable identity")
                page_ids.append(identity)
                self.meta["market_raw_count"] += 1
                if identity in seen_market_ids:
                    self.meta["market_duplicate_count"] += 1
                    continue
                seen_market_ids.add(identity)
                # Market payloads embed their parent event. Do not keep a
                # full-universe event cache merely to compact one page.
                compact_page.append(_compact_market(row, event_cache={}))

            fingerprint = tuple(page_ids)
            if fingerprint and fingerprint in seen_page_fingerprints:
                raise FetchError("Gamma keyset markets page repeated before completion")
            if fingerprint:
                seen_page_fingerprints.add(fingerprint)
            self.meta["market_pages"] += 1
            self.meta["market_count"] = len(seen_market_ids)
            self.meta["last_completed_cursor_fingerprint"] = _cursor_fingerprint(cursor)
            self.meta["next_cursor_fingerprint"] = _cursor_fingerprint(str(next_cursor)) if next_cursor else None
            if compact_page:
                yield compact_page

            if not next_cursor:
                self.meta["complete"] = True
                return
            next_cursor = str(next_cursor)
            if next_cursor == cursor or next_cursor in seen_cursors:
                raise FetchError("Gamma keyset markets cursor repeated before completion")
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        raise FetchError(
            f"Gamma keyset markets traversal incomplete after {self.meta['market_pages']} pages "
            f"and {self.meta['market_raw_count']} rows (cap {self.page_count}); "
            "refusing to publish a truncated universe"
        )


def stream_markets(
    limit: int | None = None,
    max_pages: int | None = None,
    *,
    page_pacing_seconds: float | None = None,
    traversal_cooldown_seconds: float | None = None,
    max_traversal_recoveries: int | None = None,
) -> MarketPageStream:
    """Return a lazy, complete market traversal for production ingestion."""
    return MarketPageStream(
        page_limit=int(limit or os.environ.get("PMN_POLYMARKET_PAGE_LIMIT", "100")),
        page_count=int(max_pages or os.environ.get("PMN_POLYMARKET_MAX_PAGES", "750")),
        page_pacing_seconds=(
            float(os.environ.get("PMN_POLYMARKET_PAGE_PACING_SECONDS", "0.05"))
            if page_pacing_seconds is None
            else float(page_pacing_seconds)
        ),
        traversal_cooldown_seconds=(
            float(os.environ.get("PMN_POLYMARKET_TRAVERSAL_COOLDOWN_SECONDS", "15"))
            if traversal_cooldown_seconds is None
            else float(traversal_cooldown_seconds)
        ),
        max_traversal_recoveries=(
            int(os.environ.get("PMN_POLYMARKET_MAX_TRAVERSAL_RECOVERIES", "1"))
            if max_traversal_recoveries is None
            else int(max_traversal_recoveries)
        ),
    )


def _collect_keyset(
    fetch_page,
    item_key: str,
    *,
    page_limit: int,
    page_count: int,
) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    event_cache: dict[str, dict[str, Any]] = {}
    cursor: str | None = None
    pages = 0
    seen_cursors: set[str] = set()
    for _ in range(page_count):
        payload = fetch_page(limit=page_limit, after_cursor=cursor, active=True)
        if not isinstance(payload, dict):
            raise FetchError(f"Gamma keyset {item_key} response was not an object")
        page = payload.get(item_key)
        if not isinstance(page, list):
            raise FetchError(f"Gamma keyset {item_key} response omitted '{item_key}'")
        for row in page:
            if not isinstance(row, dict):
                continue
            if item_key == "markets":
                rows.append(_compact_market(row, event_cache=event_cache))
            elif item_key == "events":
                rows.append(_compact_event(row, include_markets=True))
            else:
                rows.append(dict(row))
        pages += 1
        next_cursor = payload.get("next_cursor")
        if not next_cursor:
            return rows, pages
        next_cursor = str(next_cursor)
        if next_cursor == cursor or next_cursor in seen_cursors:
            raise FetchError(f"Gamma keyset {item_key} cursor repeated before completion")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    raise FetchError(
        f"Gamma keyset {item_key} traversal incomplete after {page_count} pages; "
        "refusing to publish a truncated universe"
    )


def collect_all(
    limit: int | None = None,
    max_pages: int | None = None,
    *,
    include_events: bool = True,
) -> dict[str, Any]:
    """Collect raw Polymarket data.

    Returns a dict with 'events' and 'markets' keys.
    Performs pagination up to a safety limit.
    """
    events = []
    page_limit = int(limit or os.environ.get("PMN_POLYMARKET_PAGE_LIMIT", "100"))
    page_count = int(max_pages or os.environ.get("PMN_POLYMARKET_MAX_PAGES", "750"))

    event_pages = 0
    if include_events:
        events, event_pages = _collect_keyset(
            fetch_events_keyset,
            "events",
            page_limit=page_limit,
            page_count=page_count,
        )

    stream = stream_markets(limit=page_limit, max_pages=page_count)
    markets = [market for page in stream for market in page]

    return {
        "events": events,
        "markets": markets,
        "_meta": {
            "pagination": "keyset",
            "complete": True,
            "market_pages": stream.meta["market_pages"],
            "event_pages": event_pages,
            "market_count": stream.meta["market_count"],
            "market_raw_count": stream.meta["market_raw_count"],
            "market_duplicate_count": stream.meta["market_duplicate_count"],
            "event_count": len(events),
            "page_pacing_seconds": stream.meta["page_pacing_seconds"],
            "traversal_recovery_attempts": stream.meta["traversal_recovery_attempts"],
            "traversal_recovery_successes": stream.meta["traversal_recovery_successes"],
        },
    }
