from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest

from pmn.history.kalshi_candles import (
    KalshiHistoryError,
    build_batch_window_evidence,
    build_window_evidence,
    candle_request_url,
)


def test_candle_request_is_batched_bounded_and_uses_official_continuity_flag():
    url = candle_request_url(["KXTEST-A", "KXTEST-B"], start_ts=100, end_ts=200, period_interval=60)
    query = parse_qs(urlparse(url).query)
    assert query["market_tickers"] == ["KXTEST-A,KXTEST-B"]
    assert query["period_interval"] == ["60"]
    assert query["include_latest_before_start"] == ["true"]


def test_candle_request_rejects_more_than_official_batch_limit():
    with pytest.raises(ValueError, match="at most 100"):
        candle_request_url([f"KX{i}" for i in range(101)], start_ts=0, end_ts=1, period_interval=60)


def test_six_hour_evidence_uses_same_ticker_yes_close_and_records_timestamps():
    observed = 2_000_000
    target = observed - 6 * 60 * 60

    def transport(_: str):
        return {"markets": [{"market_ticker": "KXTEST", "candlesticks": [
            {"end_period_ts": target - 3_600, "price": {"close_dollars": "0.31"}},
            {"end_period_ts": target, "price": {"close_dollars": "0.42"}},
            {"end_period_ts": target + 3_600, "price": {"close_dollars": "0.99"}},
        ]}]}

    evidence = build_window_evidence(
        "KXTEST", current_probability=0.57, observation_ts=observed, window="6h", transport=transport,
    )
    assert evidence.baseline_probability == 0.42
    assert evidence.delta_points == 15.0
    assert evidence.target_ts == target
    assert evidence.actual_baseline_ts == target
    assert evidence.interval_minutes == 60


@pytest.mark.parametrize("window,interval", [("1h", 60), ("24h", 60), ("7d", 1440), ("30d", 1440)])
def test_all_enabled_windows_choose_documented_candle_resolution(window, interval):
    observed = 4_000_000

    def transport(url: str):
        query = parse_qs(urlparse(url).query)
        target = int(query["end_ts"][0]) - {"1h": 3600, "24h": 86400, "7d": 604800, "30d": 2592000}[window]
        assert int(query["period_interval"][0]) == interval
        return {"markets": [{"market_ticker": "KXTEST", "candlesticks": [
            {"end_period_ts": target, "price": {"close_dollars": "0.40"}},
        ]}]}

    evidence = build_window_evidence(
        "KXTEST", current_probability=0.55, observation_ts=observed, window=window, transport=transport,
    )
    assert evidence.interval_minutes == interval
    assert evidence.delta_points == 15.0


def test_missing_or_future_only_baseline_is_rejected():
    def transport(_: str):
        return {"markets": [{"market_ticker": "KXTEST", "candlesticks": [
            {"end_period_ts": 9_999_999, "price": {"close_dollars": "0.20"}},
        ]}]}

    with pytest.raises(KalshiHistoryError, match="no valid Kalshi candle baseline"):
        build_window_evidence(
            "KXTEST", current_probability=0.55, observation_ts=2_000_000, window="6h", transport=transport,
        )


def test_batch_evidence_keeps_verified_ticker_when_neighbour_has_no_baseline():
    observed = 1_000_000
    target = observed - 6 * 60 * 60

    def transport(_: str):
        return {"markets": [
            {"market_ticker": "KX-YES", "candlesticks": [
                {"end_period_ts": target, "price": {"close_dollars": "0.30"}},
            ]},
            {"market_ticker": "KX-MISSING", "candlesticks": []},
        ]}

    evidence, rejected = build_batch_window_evidence(
        {"KX-YES": 0.45, "KX-MISSING": 0.55},
        observation_ts=observed,
        window="6h",
        transport=transport,
    )
    assert evidence["KX-YES"].delta_points == 15.0
    assert "KX-MISSING" in rejected
