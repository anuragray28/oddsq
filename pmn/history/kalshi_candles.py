"""Official Kalshi candle evidence for the dormant cross-venue adapter.

This module is intentionally not imported by the production cycle. It gives
the Kalshi shadow provider the same source-bound historical-evidence contract
as Polymarket without changing the current Polymarket-only public path.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.parse import urlencode

from ..collectors.http import fetch_json
from ..collectors.kalshi import KALSHI_API_BASE


class KalshiHistoryError(RuntimeError):
    """Raised when official Kalshi history cannot prove a window baseline."""


WINDOW_SECONDS = {
    "1h": 60 * 60,
    "6h": 6 * 60 * 60,
    "24h": 24 * 60 * 60,
    "7d": 7 * 24 * 60 * 60,
    "30d": 30 * 24 * 60 * 60,
}

# Kalshi documents these candle intervals in minutes. Hourly candles preserve
# useful intraday timing; daily candles keep long windows bounded and light.
WINDOW_INTERVAL_MINUTES = {
    "1h": 60,
    "6h": 60,
    "24h": 60,
    "7d": 1440,
    "30d": 1440,
}


@dataclass(frozen=True)
class KalshiWindowEvidence:
    market_ticker: str
    window: str
    current_probability: float
    baseline_probability: float
    delta_points: float
    observation_ts: int
    target_ts: int
    actual_baseline_ts: int
    interval_minutes: int


def candle_request_url(
    market_tickers: list[str],
    *,
    start_ts: int,
    end_ts: int,
    period_interval: int,
) -> str:
    """Build a bounded official Kalshi batch-candlestick request URL."""
    unique = list(dict.fromkeys(str(ticker).strip() for ticker in market_tickers if str(ticker).strip()))
    if not unique:
        raise ValueError("at least one Kalshi market ticker is required")
    if len(unique) > 100:
        raise ValueError("Kalshi batch candle requests support at most 100 market tickers")
    if int(period_interval) not in {1, 60, 1440}:
        raise ValueError("Kalshi candle interval must be 1, 60, or 1440 minutes")
    query = urlencode({
        "market_tickers": ",".join(unique),
        "start_ts": int(start_ts),
        "end_ts": int(end_ts),
        "period_interval": int(period_interval),
        # Kalshi supplies the last pre-start close as a synthetic first candle.
        # It is useful only as continuity metadata; baseline selection below
        # still requires a real close at or before the target time.
        "include_latest_before_start": "true",
    })
    return f"{KALSHI_API_BASE}/markets/candlesticks?{query}"


def fetch_batch_candles(
    market_tickers: list[str],
    *,
    start_ts: int,
    end_ts: int,
    period_interval: int,
    transport: Callable[[str], dict[str, Any]] = fetch_json,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch official candles keyed by their exact Kalshi market ticker."""
    payload = transport(candle_request_url(
        market_tickers,
        start_ts=start_ts,
        end_ts=end_ts,
        period_interval=period_interval,
    ))
    if not isinstance(payload, dict) or not isinstance(payload.get("markets"), list):
        raise KalshiHistoryError("Kalshi batch candle response did not contain markets")

    requested = set(str(ticker).strip() for ticker in market_tickers)
    result: dict[str, list[dict[str, Any]]] = {}
    for row in payload["markets"]:
        if not isinstance(row, dict):
            continue
        ticker = str(row.get("market_ticker") or "").strip()
        candles = row.get("candlesticks")
        if ticker not in requested or not isinstance(candles, list):
            continue
        result[ticker] = [candle for candle in candles if isinstance(candle, dict)]
    return result


def build_window_evidence(
    market_ticker: str,
    *,
    current_probability: float,
    observation_ts: int,
    window: str,
    transport: Callable[[str], dict[str, Any]] = fetch_json,
    tolerance_seconds: int | None = None,
) -> KalshiWindowEvidence:
    """Calculate one verified same-YES-side Kalshi movement window.

    The history request is intentionally one ticker here. Future production
    orchestration must first select eligible candidates and then batch this
    function's request geometry in groups of at most 100 tickers.
    """
    key = str(window or "").lower()
    if key not in WINDOW_SECONDS:
        raise ValueError(f"unsupported Kalshi movement window: {window!r}")
    ticker = str(market_ticker or "").strip()
    if not ticker:
        raise ValueError("Kalshi market ticker is required")
    current = _probability(current_probability, field="current probability")
    interval = WINDOW_INTERVAL_MINUTES[key]
    target_ts = int(observation_ts) - WINDOW_SECONDS[key]
    # Request only the history necessary for this one baseline plus a bounded
    # lookback. Long-window requests remain small on a 2 GB VPS.
    tolerance = int(tolerance_seconds or max(interval * 60 * 2, 30 * 60))
    candles = fetch_batch_candles(
        [ticker],
        start_ts=target_ts - tolerance,
        end_ts=int(observation_ts),
        period_interval=interval,
        transport=transport,
    ).get(ticker, [])
    baseline, actual_ts = _select_baseline(candles, target_ts=target_ts, tolerance_seconds=tolerance)
    return KalshiWindowEvidence(
        market_ticker=ticker,
        window=key,
        current_probability=current,
        baseline_probability=baseline,
        delta_points=round((current - baseline) * 100.0, 4),
        observation_ts=int(observation_ts),
        target_ts=target_ts,
        actual_baseline_ts=actual_ts,
        interval_minutes=interval,
    )


def build_batch_window_evidence(
    current_probabilities: Mapping[str, float],
    *,
    observation_ts: int,
    window: str,
    transport: Callable[[str], dict[str, Any]] = fetch_json,
    tolerance_seconds: int | None = None,
) -> tuple[dict[str, KalshiWindowEvidence], dict[str, str]]:
    """Build bounded, same-side evidence for a candidate-only ticker batch.

    One malformed or stale market must not discard its neighbours. Callers use
    the rejected map as explicit audit evidence and never substitute a zero or
    a price from another ticker.
    """
    key = str(window or "").lower()
    if key not in WINDOW_SECONDS:
        raise ValueError(f"unsupported Kalshi movement window: {window!r}")

    requested: dict[str, float] = {}
    rejected: dict[str, str] = {}
    for raw_ticker, raw_probability in current_probabilities.items():
        ticker = str(raw_ticker or "").strip()
        if not ticker:
            rejected[str(raw_ticker)] = "missing Kalshi market ticker"
            continue
        try:
            requested[ticker] = _probability(raw_probability, field="current probability")
        except KalshiHistoryError as exc:
            rejected[ticker] = str(exc)
    if not requested:
        return {}, rejected
    if len(requested) > 100:
        raise ValueError("Kalshi batch candle requests support at most 100 market tickers")

    interval = WINDOW_INTERVAL_MINUTES[key]
    target_ts = int(observation_ts) - WINDOW_SECONDS[key]
    tolerance = int(tolerance_seconds or max(interval * 60 * 2, 30 * 60))
    candles_by_ticker = fetch_batch_candles(
        list(requested),
        start_ts=target_ts - tolerance,
        end_ts=int(observation_ts),
        period_interval=interval,
        transport=transport,
    )

    evidence: dict[str, KalshiWindowEvidence] = {}
    for ticker, current in requested.items():
        try:
            baseline, actual_ts = _select_baseline(
                candles_by_ticker.get(ticker, []),
                target_ts=target_ts,
                tolerance_seconds=tolerance,
            )
        except KalshiHistoryError as exc:
            rejected[ticker] = str(exc)
            continue
        evidence[ticker] = KalshiWindowEvidence(
            market_ticker=ticker,
            window=key,
            current_probability=current,
            baseline_probability=baseline,
            delta_points=round((current - baseline) * 100.0, 4),
            observation_ts=int(observation_ts),
            target_ts=target_ts,
            actual_baseline_ts=actual_ts,
            interval_minutes=interval,
        )
    return evidence, rejected


def build_batch_multi_window_evidence(
    current_probabilities: Mapping[str, float],
    *,
    observation_ts: int,
    windows: tuple[str, ...] | list[str] | None = None,
    transport: Callable[[str], dict[str, Any]] = fetch_json,
    tolerance_seconds: int | None = None,
) -> tuple[
    dict[str, dict[str, KalshiWindowEvidence]],
    dict[str, dict[str, str]],
    dict[str, Any],
]:
    """Fetch one hourly and one daily range, then derive all five windows.

    Baseline selection is the same ``_select_baseline`` used by the legacy
    per-window path. A caller can therefore compare values exactly before
    enabling this lower-request geometry in production.
    """
    requested_windows = tuple(dict.fromkeys(
        str(window or "").lower() for window in (windows or tuple(WINDOW_SECONDS))
    ))
    unsupported = [window for window in requested_windows if window not in WINDOW_SECONDS]
    if unsupported:
        raise ValueError(f"unsupported Kalshi movement windows: {unsupported!r}")

    requested: dict[str, float] = {}
    invalid: dict[str, str] = {}
    for raw_ticker, raw_probability in current_probabilities.items():
        ticker = str(raw_ticker or "").strip()
        if not ticker:
            invalid[str(raw_ticker)] = "missing Kalshi market ticker"
            continue
        try:
            requested[ticker] = _probability(raw_probability, field="current probability")
        except KalshiHistoryError as exc:
            invalid[ticker] = str(exc)
    if len(requested) > 100:
        raise ValueError("Kalshi batch candle requests support at most 100 market tickers")

    evidence_by_window = {window: {} for window in requested_windows}
    rejected_by_window = {
        window: dict(invalid) for window in requested_windows
    }
    if not requested:
        return evidence_by_window, rejected_by_window, {
            "request_count": 0,
            "intervals": [],
            "mode": "consolidated",
        }

    intervals: dict[int, list[str]] = {}
    for window in requested_windows:
        intervals.setdefault(WINDOW_INTERVAL_MINUTES[window], []).append(window)

    request_count = 0
    for interval, interval_windows in sorted(intervals.items()):
        tolerances = {
            window: int(tolerance_seconds or max(interval * 60 * 2, 30 * 60))
            for window in interval_windows
        }
        earliest_start = min(
            int(observation_ts) - WINDOW_SECONDS[window] - tolerances[window]
            for window in interval_windows
        )
        candles_by_ticker = fetch_batch_candles(
            list(requested),
            start_ts=earliest_start,
            end_ts=int(observation_ts),
            period_interval=interval,
            transport=transport,
        )
        request_count += 1
        for window in interval_windows:
            target_ts = int(observation_ts) - WINDOW_SECONDS[window]
            tolerance = tolerances[window]
            for ticker, current in requested.items():
                try:
                    baseline, actual_ts = _select_baseline(
                        candles_by_ticker.get(ticker, []),
                        target_ts=target_ts,
                        tolerance_seconds=tolerance,
                    )
                except KalshiHistoryError as exc:
                    rejected_by_window[window][ticker] = str(exc)
                    continue
                evidence_by_window[window][ticker] = KalshiWindowEvidence(
                    market_ticker=ticker,
                    window=window,
                    current_probability=current,
                    baseline_probability=baseline,
                    delta_points=round((current - baseline) * 100.0, 4),
                    observation_ts=int(observation_ts),
                    target_ts=target_ts,
                    actual_baseline_ts=actual_ts,
                    interval_minutes=interval,
                )
    return evidence_by_window, rejected_by_window, {
        "request_count": request_count,
        "intervals": sorted(intervals),
        "mode": "consolidated",
    }


def _select_baseline(
    candles: list[dict[str, Any]],
    *,
    target_ts: int,
    tolerance_seconds: int,
) -> tuple[float, int]:
    eligible: list[tuple[int, float]] = []
    for candle in candles:
        try:
            timestamp = int(candle.get("end_period_ts"))
        except (TypeError, ValueError):
            continue
        # A candle that closes after the target would leak future price data.
        if timestamp > target_ts or target_ts - timestamp > tolerance_seconds:
            continue
        close = ((candle.get("price") or {}).get("close_dollars"))
        if close in (None, ""):
            continue
        try:
            eligible.append((timestamp, _probability(close, field="candle close")))
        except KalshiHistoryError:
            continue
    if not eligible:
        raise KalshiHistoryError("no valid Kalshi candle baseline within the documented tolerance")
    actual_ts, probability = max(eligible, key=lambda row: row[0])
    return probability, actual_ts


def _probability(value: Any, *, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise KalshiHistoryError(f"invalid Kalshi {field}") from exc
    if not 0.0 <= parsed <= 1.0:
        raise KalshiHistoryError(f"Kalshi {field} is outside [0, 1]")
    return parsed
