"""Supplement the public frontend with owner-requested Polymarket rails.

This module is deliberately read-only: it does not modify PMN storage, scraper
state, signals, stories, or lifecycle ledgers. It only builds lightweight
homepage rail data from public Polymarket pages/API endpoints so the website can
show:

* Finance/Crypto monthly asset hit-price odds with logos.
* Upcoming World Cup sports matches for the Live Sports rail.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import html
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .market_filters import is_public_current_market


GAMMA_EVENTS_URL = "https://gamma-api.polymarket.com/events"
SPORTS_WORLD_CUP_URL = "https://polymarket.com/sports/world-cup"
COINGECKO_SIMPLE_PRICE_URL = "https://api.coingecko.com/api/v3/simple/price"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
HTTP_TIMEOUT_SECONDS = 8
SPOT_CACHE_TTL_SECONDS = 24 * 60 * 60
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PredictionMarketIntel/1.0; +https://predictionmarketintel.local)",
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
}

ASSET_EVENT_SPECS: list[dict[str, str]] = [
    # The event key is stable while the month/year are generated per cycle.
    {"event_key": "wti", "asset": "WTI", "family": "Finance", "spot_symbol": "CL=F"},
    {"event_key": "xauusd", "asset": "Gold", "family": "Finance", "spot_symbol": "GC=F"},
    {"event_key": "xagusd", "asset": "Silver", "family": "Finance", "spot_symbol": "SI=F"},
    # Polymarket's `spy` event prices the SPY ETF, not the 10x larger ^GSPC
    # cash index. Keep that unit explicit so a $720 contract is never compared
    # against an index quote around 7,200.
    {"event_key": "spy", "asset": "S&P 500 (SPY)", "family": "Finance", "spot_symbol": "SPY"},
    {"event_key": "meta", "asset": "META", "family": "Finance", "spot_symbol": "META"},
    {"event_key": "msft", "asset": "MSFT", "family": "Finance", "spot_symbol": "MSFT"},
    {"event_key": "aapl", "asset": "AAPL", "family": "Finance", "spot_symbol": "AAPL"},
    {"event_key": "googl", "asset": "GOOGL", "family": "Finance", "spot_symbol": "GOOGL"},
    {"event_key": "amzn", "asset": "AMZN", "family": "Finance", "spot_symbol": "AMZN"},
    {"event_key": "tsla", "asset": "TSLA", "family": "Finance", "spot_symbol": "TSLA"},
    {"event_key": "hood", "asset": "HOOD", "family": "Finance", "spot_symbol": "HOOD"},
    {"event_key": "abnb", "asset": "ABNB", "family": "Finance", "spot_symbol": "ABNB"},
    {"event_key": "ng", "asset": "NatGas", "family": "Finance", "spot_symbol": "NG=F"},
    {"event_key": "nvda", "asset": "NVDA", "family": "Finance", "spot_symbol": "NVDA"},
    # Valuation/FDV/IPO markets are intentionally excluded.
    {"event_key": "bitcoin", "asset": "BTC", "family": "Crypto"},
    {"event_key": "ethereum", "asset": "ETH", "family": "Crypto"},
    {"event_key": "solana", "asset": "SOL", "family": "Crypto"},
    {"event_key": "xrp", "asset": "XRP", "family": "Crypto"},
    {"event_key": "dogecoin", "asset": "DOGE", "family": "Crypto"},
    {"event_key": "coin", "asset": "COIN", "family": "Finance", "spot_symbol": "COIN"},
]

CRYPTO_SPOT_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "XRP": "ripple",
    "DOGE": "dogecoin",
}


def _read_url(url: str) -> str:
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:  # noqa: S310 - public read-only URL
        return resp.read().decode("utf-8", "ignore")


def _fetch_event_by_slug(slug: str) -> dict[str, Any] | None:
    url = f"{GAMMA_EVENTS_URL}?{urlencode({'slug': slug})}"
    try:
        data = json.loads(_read_url(url))
    except Exception:
        return None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _fetch_crypto_spot_prices() -> dict[str, float]:
    """Fetch one bounded, read-only spot snapshot for the crypto rail.

    The arrows must describe the displayed threshold relative to a real spot
    price, never the probability move of a different contract.  Assets without
    a verified spot source deliberately receive no directional arrow.
    """
    try:
        data = json.loads(_read_url(
            f"{COINGECKO_SIMPLE_PRICE_URL}?{urlencode({'ids': ','.join(CRYPTO_SPOT_IDS.values()), 'vs_currencies': 'usd'})}"
        ))
    except Exception:
        return {}
    return {
        asset: _number((data.get(coin_id) or {}).get("usd"))
        for asset, coin_id in CRYPTO_SPOT_IDS.items()
        if _number((data.get(coin_id) or {}).get("usd")) > 0
    }


def _spot_cache_path() -> Path:
    configured = os.environ.get("PMN_ASSET_SPOT_CACHE_PATH")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "out" / "operator" / "asset_spot_cache.json"


def _parse_observed_at(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_spot_cache(now: datetime) -> dict[str, dict[str, Any]]:
    try:
        payload = json.loads(_spot_cache_path().read_text(encoding="utf-8"))
        observed_at = _parse_observed_at(payload.get("observed_at"))
        rows = payload.get("spots") if isinstance(payload, dict) else None
        if not observed_at or not isinstance(rows, dict):
            return {}
        if (now - observed_at).total_seconds() > SPOT_CACHE_TTL_SECONDS:
            return {}
        return {
            str(asset): {**dict(row), "observed_at": observed_at.isoformat().replace("+00:00", "Z")}
            for asset, row in rows.items()
            if isinstance(row, dict) and _number(row.get("price")) > 0
        }
    except Exception:
        return {}


def _write_spot_cache(now: datetime, spots: dict[str, dict[str, Any]]) -> None:
    if not spots:
        return
    path = _spot_cache_path()
    temporary: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=".asset-spot-", suffix=".json", dir=path.parent)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"observed_at": now.isoformat().replace("+00:00", "Z"), "spots": spots}, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        if temporary:
            try:
                os.unlink(temporary)
            except Exception:
                pass


def _fetch_finance_spot(asset: str, symbol: str) -> tuple[str, dict[str, Any] | None]:
    """Read a bounded market quote for one non-crypto asset.

    The endpoint is queried only when the daily cache is stale.  A failed quote
    is represented as missing, never guessed from a Polymarket target band.
    """
    try:
        url = YAHOO_CHART_URL.format(symbol=urlencode({"symbol": symbol})[7:]) + "?range=1d&interval=1m"
        data = json.loads(_read_url(url))
        result = ((data.get("chart") or {}).get("result") or [])[0]
        meta = result.get("meta") if isinstance(result, dict) else {}
        price = _number((meta or {}).get("regularMarketPrice"))
        if price <= 0:
            closes = (((result or {}).get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            price = next((_number(value) for value in reversed(closes) if _number(value) > 0), 0.0)
        if price <= 0:
            return asset, None
        return asset, {"price": price, "source": "Yahoo Finance"}
    except Exception:
        return asset, None


def _fetch_daily_spot_prices(now: datetime) -> dict[str, dict[str, Any]]:
    cached = _read_spot_cache(now)
    finance_specs = [spec for spec in ASSET_EVENT_SPECS if spec.get("spot_symbol") and spec.get("family") == "Finance"]
    spots = dict(cached)
    missing_crypto = [asset for asset in CRYPTO_SPOT_IDS if asset not in spots]
    if missing_crypto:
        fresh_crypto = _fetch_crypto_spot_prices()
        for asset in missing_crypto:
            price = fresh_crypto.get(asset)
            if price:
                spots[asset] = {
                    "price": price,
                    "source": "CoinGecko",
                    "observed_at": now.isoformat().replace("+00:00", "Z"),
                }
    missing_finance_specs = [spec for spec in finance_specs if spec["asset"] not in spots]
    if not missing_finance_specs:
        return spots

    # Four workers bound network and memory pressure on the 2 GB VPS while
    # avoiding a serial 15-request delay when a public quote source is slow.
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [
            executor.submit(_fetch_finance_spot, spec["asset"], spec["spot_symbol"])
            for spec in missing_finance_specs
        ]
        for future in as_completed(futures):
            asset, quote = future.result()
            if quote:
                quote["observed_at"] = now.isoformat().replace("+00:00", "Z")
                spots[asset] = quote
    _write_spot_cache(now, spots)
    return spots


def _asset_event_slug(spec: dict[str, str], now: datetime) -> str:
    return f"what-price-will-{spec['event_key']}-hit-in-{now.strftime('%B').lower()}-{now.year}"


def _asset_horizon_label(now: datetime) -> str:
    return f"{now.strftime('%B')} end {now.year}"


def _range_direction(low: float | None, high: float | None, spot: float | None) -> str | None:
    if low is None or high is None or spot is None or spot <= 0:
        return None
    if high < spot:
        return "down"
    if low > spot:
        return "up"
    return "flat"


def _displayed_band_bounds(band: str) -> tuple[float | None, float | None]:
    """Parse the exact rendered price band, not the event's outer ladder."""
    values = [
        float(raw.replace(",", ""))
        for raw in re.findall(r"\$([0-9]+(?:,[0-9]{3})*(?:\.\d+)?)", str(band or ""))
    ]
    if not values:
        return None, None
    return min(values), max(values)


def _first_yes_probability(market: dict[str, Any]) -> float | None:
    prices = market.get("outcomePrices")
    if isinstance(prices, str):
        try:
            prices = json.loads(prices)
        except Exception:
            prices = []
    if not isinstance(prices, list) or not prices:
        return None
    try:
        return float(prices[0]) * 100
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _target_match(market: dict[str, Any]) -> re.Match[str] | None:
    group = str(market.get("groupItemTitle") or "")
    question = str(market.get("question") or "")
    target_source = group or question
    return re.search(r"(?:↑|↓)?\s*\$?([0-9]+(?:,[0-9]{3})*(?:\.\d+)?)(k|m|b|t)?", target_source, flags=re.I)


def _target_from_market(market: dict[str, Any]) -> str:
    match = _target_match(market)
    if not match:
        return "target"
    amount = match.group(1)
    suffix = (match.group(2) or "").upper()
    return f"${amount}{suffix}"


def _target_number(market: dict[str, Any]) -> float | None:
    match = _target_match(market)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    suffix = (match.group(2) or "").lower()
    multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000, "t": 1_000_000_000_000}.get(suffix, 1)
    return value * multiplier


def _direction_from_market(market: dict[str, Any]) -> str:
    text = f"{market.get('groupItemTitle') or ''} {market.get('question') or ''}".lower()
    if "low" in text or "dip" in text or "↓" in text or "below" in text:
        return "below"
    return "to"


def _best_change(market: dict[str, Any]) -> tuple[str, float]:
    """Return the most useful Polymarket cached repricing window in percentage points."""
    one_day = _number(market.get("oneDayPriceChange")) * 100
    one_hour = _number(market.get("oneHourPriceChange")) * 100
    one_week = _number(market.get("oneWeekPriceChange")) * 100
    # The owner wants live monthly-contract repricing, not stale launch-week
    # jumps. Prefer the 24h move, then 1h, and use 7d only if shorter cached
    # windows are unavailable.
    if abs(one_day) >= 0.05:
        return "24h", one_day
    if abs(one_hour) >= 0.05:
        return "1h", one_hour
    if abs(one_week) >= 0.05:
        return "7d", one_week
    return "24h", 0.0


def _display_money(value: float | None) -> str | None:
    if value is None:
        return None
    if value >= 1000 and abs(value % 1000) < 1e-9:
        return f"${int(value):,}"
    if value >= 100:
        return f"${value:,.0f}"
    if value >= 10:
        return f"${value:,.2f}".rstrip("0").rstrip(".")
    return f"${value:,.2f}".rstrip("0").rstrip(".")


def _crossing_band(rows: list[tuple[float, float, dict[str, Any]]], *, ascending: bool = True) -> tuple[str | None, dict[str, Any] | None]:
    ordered = sorted(rows, key=lambda row: row[0], reverse=not ascending)
    for prev, cur in zip(ordered, ordered[1:]):
        low, high = (prev, cur) if prev[0] <= cur[0] else (cur, prev)
        # A useful band is the adjacent pair around the 50% yes/no boundary.
        if (prev[1] >= 50 > cur[1]) or (prev[1] < 50 <= cur[1]):
            return f"{_display_money(low[0])}–{_display_money(high[0])}", cur[2]
    if len(ordered) >= 2:
        # Fallback: nearest pair around 50, still event-level rather than branch-level.
        nearest = sorted(ordered, key=lambda row: abs(row[1] - 50))[:2]
        nearest = sorted(nearest, key=lambda row: row[0])
        return f"{_display_money(nearest[0][0])}–{_display_money(nearest[1][0])}", nearest[0][2]
    if ordered:
        target = _display_money(ordered[0][0])
        return f"near {target}", ordered[0][2]
    return None, None


def _event_range_read(asset: str, markets: list[dict[str, Any]], family: str, horizon_label: str) -> dict[str, Any]:
    priced: list[tuple[str, float, float, dict[str, Any]]] = []
    for market in markets:
        probability = _first_yes_probability(market)
        target_num = _target_number(market)
        if probability is None or target_num is None:
            continue
        priced.append((_direction_from_market(market), target_num, probability, market))
    highs = [(target, prob, market) for direction, target, prob, market in priced if direction == "to"]
    lows = [(target, prob, market) for direction, target, prob, market in priced if direction == "below"]
    moving = sorted(priced, key=lambda row: abs(_best_change(row[3])[1]), reverse=True)
    # The rail answers "where is the market pricing the asset?". Choose the
    # live direction with the strongest probability, not whichever branch had
    # the noisiest recent move.
    strongest = max(priced, key=lambda row: row[2], default=None)
    preferred_direction = strongest[0] if strongest else "to"
    if preferred_direction == "below":
        band, band_market = _crossing_band(lows, ascending=True)
        fallback_band, fallback_market = _crossing_band(highs, ascending=True)
    else:
        band, band_market = _crossing_band(highs, ascending=True)
        fallback_band, fallback_market = _crossing_band(lows, ascending=True)
    band = band or fallback_band or "monthly target band"
    band_market = band_market or fallback_market or (moving[0][3] if moving else None)
    if moving:
        _direction, _target, _prob, market = moving[0]
        window, change = _best_change(market)
        bias = "downside" if _direction == "below" else "upside"
        sign = "+" if change >= 0 else ""
        movement = f"{bias} branch {sign}{change:.1f} pts/{window}"
    else:
        movement = f"{family} monthly event"
    range_low, range_high = _displayed_band_bounds(band)
    return {
        "assetRange": f"Priced {band} by {horizon_label}",
        "assetContext": f"{horizon_label} range · {movement}",
        "band": band,
        "rangeLow": range_low,
        "rangeHigh": range_high,
        "representativeMarket": band_market,
    }

def _market_source_url(event: dict[str, Any], market: dict[str, Any]) -> str:
    event_slug = event.get("slug")
    market_slug = market.get("slug")
    if event_slug:
        return f"https://polymarket.com/event/{event_slug}"
    if market_slug:
        return f"https://polymarket.com/event/{market_slug}"
    return "https://polymarket.com/"


def build_asset_predictions(max_per_asset: int = 1, *, now: datetime | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    observation_time = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    horizon_label = _asset_horizon_label(observation_time)
    spot_prices = _fetch_daily_spot_prices(observation_time)
    for spec in ASSET_EVENT_SPECS:
        event_slug = _asset_event_slug(spec, observation_time)
        event = _fetch_event_by_slug(event_slug)
        if not event:
            continue
        markets = [
            m for m in (event.get("markets") or [])
            if isinstance(m, dict)
            and is_public_current_market(
                m,
                allow_near_settled=True,
                now=observation_time,
            )
            and 0.5 < (_first_yes_probability(m) or 0) < 99.5
        ]
        if not markets:
            continue
        event_read = _event_range_read(spec["asset"], markets, spec["family"], horizon_label)
        candidates: list[tuple[float, float, float, dict[str, Any]]] = []
        for market in markets:
            probability = _first_yes_probability(market)
            if probability is None:
                continue
            if probability <= 0.5 or probability >= 99.5:
                continue
            _window, change = _best_change(market)
            attention = _number(market.get("volume24hr")) + _number(market.get("volume")) * 0.10 + _number(market.get("liquidity")) * 0.05
            closeness_to_50 = abs(probability - 50)
            candidates.append((-abs(change), -attention, closeness_to_50, market))
        candidates.sort(key=lambda x: x[:3])
        representative = event_read.get("representativeMarket") or (candidates[0][3] if candidates else (markets[0] if markets else {}))
        probability = _first_yes_probability(representative) if representative else None
        if probability is None:
            probability = 50.0
        window, change = _best_change(representative) if representative else ("24h", 0.0)
        previous = max(0.0, min(100.0, probability - change)) if change else probability
        volume = _number(representative.get("volume24hr")) or _number(representative.get("volume")) if representative else 0.0
        liquidity = _number(representative.get("liquidity")) if representative else 0.0
        source_url = _market_source_url(event, representative or {})
        label = spec["asset"]
        spot = spot_prices.get(label) or {}
        spot_price = _number(spot.get("price")) or None
        lifecycle_source = representative or {}
        candidate_row = {
            "asset": label,
            "signalId": None,
            "marketId": f"polymarket:{event.get('slug') or event_slug}",
            "marketSlug": representative.get("slug") or event.get("slug") or event_slug,
            "slug": event.get("slug") or event_slug,
            "headline": f"{label} {event_read['assetRange']}",
            "shortLabel": label,
            "assetLabel": label,
            "assetRange": event_read["assetRange"],
            "assetContext": event_read["assetContext"],
            "assetMonth": horizon_label,
            "rangeLow": event_read.get("rangeLow"),
            "rangeHigh": event_read.get("rangeHigh"),
            "spotPrice": spot_price,
            "spotSource": spot.get("source") if spot_price is not None else None,
            "spotObservedAt": spot.get("observed_at") if spot_price is not None else None,
            "rangeDirection": _range_direction(event_read.get("rangeLow"), event_read.get("rangeHigh"), spot_price),
            "thesisLabel": event_read["assetRange"],
            "displayText": f"{label}: {event_read['assetRange']}",
            "probability": probability,
            "previousProbability": previous,
            "deltaPoints": change,
            "window": window,
            "volume24h": None,
            "volumeRaw": volume,
            "volumeWindow": volume,
            "volumeWindowRaw": volume,
            "liquidityRaw": liquidity,
            "storyUrl": None,
            "storyUrlOk": False,
            "hasStory": False,
            "sourceUrl": source_url,
            "sourceUrlOk": True,
            "url": source_url,
            "source": "Polymarket",
            "sourceContract": str(event.get("title") or representative.get("question") or label),
            "surfaceDedupeKey": f"asset-monthly:{label}:{event.get('slug') or event_slug}".lower(),
            "sourceEventTitle": event.get("title"),
            "question": str(event.get("title") or representative.get("question") or label),
            "endDate": (
                lifecycle_source.get("endDate")
                or lifecycle_source.get("end_date")
                or event.get("endDate")
                or event.get("end_date")
            ),
            "active": lifecycle_source.get("active") if lifecycle_source.get("active") is not None else event.get("active"),
            "closed": lifecycle_source.get("closed") if lifecycle_source.get("closed") is not None else event.get("closed"),
            "archived": lifecycle_source.get("archived") if lifecycle_source.get("archived") is not None else event.get("archived"),
            "acceptingOrders": (
                lifecycle_source.get("acceptingOrders")
                if lifecycle_source.get("acceptingOrders") is not None
                else event.get("acceptingOrders")
            ),
        }
        if not is_public_current_market(
            candidate_row,
            allow_near_settled=True,
            now=observation_time,
        ):
            continue
        rows.append(candidate_row)
    priority = {asset: idx for idx, asset in enumerate([
        "WTI", "Gold", "Silver", "S&P 500 (SPY)", "NatGas", "BTC", "ETH", "SOL", "XRP", "DOGE",
        "COIN", "NVDA", "TSLA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "HOOD", "ABNB",
    ])}
    rows.sort(key=lambda row: (priority.get(str(row.get("asset") or ""), 999), -abs(_number(row.get("deltaPoints"))), -_number(row.get("volumeRaw"))))
    return rows


def _iter_jsonld_objects(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _iter_jsonld_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_jsonld_objects(child)


def _sports_events_from_html(page_html: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for match in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page_html, flags=re.I | re.S):
        raw = html.unescape(match.group(1))
        try:
            data = json.loads(raw)
        except Exception:
            continue
        for obj in _iter_jsonld_objects(data):
            if obj.get("@type") != "Event":
                continue
            name = str(obj.get("name") or "")
            url = str(obj.get("url") or "")
            start = str(obj.get("startDate") or "")
            if " vs. " not in name or "/sports/world-cup/" not in url or not start:
                continue
            events.append({"name": name, "url": url, "startDate": start, "slug": url.rstrip("/").split("/")[-1]})
    # Dedupe while preserving page order.
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for event in events:
        key = event["url"]
        if key in seen:
            continue
        seen.add(key)
        out.append(event)
    return out


def _starts_label(start_iso: str) -> str:
    parsed = _parse_time(start_iso)
    if not parsed:
        return "Soon"
    now = datetime.now(timezone.utc)
    delta = parsed - now
    hours = int(delta.total_seconds() // 3600)
    if hours < -3:
        return "Live / recent"
    if hours < 1:
        return "Starts soon"
    if hours < 24:
        return f"Today · {parsed.strftime('%H:%M UTC')}"
    if hours < 48:
        return f"Tomorrow · {parsed.strftime('%H:%M UTC')}"
    return parsed.strftime("%b %-d · %H:%M UTC")


def _parse_time(value: str) -> datetime | None:
    try:
        raw = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(raw)
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _sports_candidates(event_slug: str) -> list[dict[str, Any]]:
    event = _fetch_event_by_slug(event_slug)
    if not event:
        return []
    candidates: list[dict[str, Any]] = []
    for market in event.get("markets") or []:
        if not isinstance(market, dict):
            continue
        probability = _first_yes_probability(market)
        if probability is None:
            continue
        name = str(market.get("groupItemTitle") or market.get("question") or "")
        name = re.sub(r"^Draw\s*\((.*?)\)$", "Draw", name).strip()
        candidates.append({"name": name, "probability": probability})
    candidates.sort(key=lambda row: float(row.get("probability") or 0), reverse=True)
    return candidates


def build_sports_events(limit: int = 6) -> list[dict[str, Any]]:
    try:
        page_html = _read_url(SPORTS_WORLD_CUP_URL)
    except Exception:
        return []
    events = _sports_events_from_html(page_html)
    events.sort(key=lambda row: _parse_time(row["startDate"]) or datetime.max.replace(tzinfo=timezone.utc))
    rows: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    for event in events[: max(limit * 3, limit)]:
        parsed_start = _parse_time(event["startDate"])
        if parsed_start and (now - parsed_start).total_seconds() > 3 * 3600:
            continue
        candidates = _sports_candidates(event["slug"])
        if not candidates:
            continue
        rows.append({
            "eventName": event["name"],
            "headline": event["name"],
            "subTitle": "World Cup moneyline",
            "startsIn": _starts_label(event["startDate"]),
            "startTime": event["startDate"],
            "candidates": candidates[:3],
            "sourceUrl": event["url"],
            "url": event["url"],
            "source": "Polymarket",
            "category": "Sports",
            "probability": candidates[0]["probability"],
            "window": "live",
        })
        if len(rows) >= limit:
            break
    return rows


def augment_home_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Return payload with supplemental rails when public Polymarket reads work.

    Network failures are non-fatal. Existing curated payload fields are preserved
    unless the supplement successfully returns a non-empty replacement rail.
    """
    out = dict(payload)
    assets = build_asset_predictions()
    if assets:
        out["assetPredictions"] = assets
        out["assetCoverage"] = {
            "qualifyingAssetCandidates": len(assets),
            "source": "polymarket_finance_crypto_monthly_supplement",
        }
    sports = build_sports_events()
    if sports:
        out["sportsEvents"] = sports
    return out
