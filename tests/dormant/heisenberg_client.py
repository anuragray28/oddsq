"""Tests for the Heisenberg long-history client."""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.history.heisenberg import (
    FakeHeisenbergTransport,
    HeisenbergAPIError,
    HeisenbergClient,
    HeisenbergConfig,
    HeisenbergRateLimiter,
)


class TestHeisenbergClient(unittest.TestCase):
    def _client(self, responses):
        config = HeisenbergConfig(
            api_token="fake",
            base_url="https://narrative.agent.heisenberg.so",
            agent_map={
                "polymarket_markets": 574,
                "polymarket_candlesticks": 568,
                "markets": 574,
            },
        )
        transport = FakeHeisenbergTransport(responses=responses)
        return HeisenbergClient(config=config, transport=transport), transport

    def test_fetch_polymarket_candlesticks_uses_documented_agent(self):
        client, transport = self._client([{
            "data": {
                "results": [
                    {"token_id": "tok1", "timestamp": "2026-06-01T00:00:00Z", "close": "0.42", "volume": "10000"}
                ]
            }
        }])
        rows = client.fetch_polymarket_candlesticks(
            token_id="tok1",
            interval="1h",
            start=datetime(2026, 6, 1, tzinfo=timezone.utc),
            end=datetime(2026, 6, 2, tzinfo=timezone.utc),
        )
        body = json.loads(transport.calls[0]["body"].decode("utf-8"))
        self.assertEqual(body["agent_id"], 568)
        self.assertEqual(body["params"]["token_id"], "tok1")
        self.assertEqual(body["params"]["interval"], "1h")
        self.assertEqual(rows[0]["close"], "0.42")

    def test_fetch_polymarket_history_resolves_slug_then_candles(self):
        client, transport = self._client([
            {
                "data": {
                    "results": [
                        {
                            "slug": "will-x-happen",
                            "side_a_token_id": "yes-token",
                            "volume": "25000",
                            "liquidity": "30000",
                        }
                    ]
                }
            },
            {
                "data": {
                    "results": [
                        {"timestamp": "2026-05-01T00:00:00Z", "close": "0.20"},
                        {"timestamp": "2026-06-01T00:00:00Z", "close": "0.55"},
                    ]
                }
            },
        ])
        rows = client.fetch_market_history(
            "Polymarket",
            "polymarket:will-x-happen",
            datetime(2026, 5, 1, tzinfo=timezone.utc),
            datetime(2026, 6, 1, tzinfo=timezone.utc),
        )
        first_body = json.loads(transport.calls[0]["body"].decode("utf-8"))
        second_body = json.loads(transport.calls[1]["body"].decode("utf-8"))
        self.assertEqual(first_body["agent_id"], 574)
        self.assertEqual(first_body["params"]["market_slug"], "will-x-happen")
        self.assertEqual(second_body["agent_id"], 568)
        self.assertEqual(second_body["params"]["token_id"], "yes-token")
        self.assertEqual(rows[0]["probability"], 20.0)
        self.assertEqual(rows[1]["probability"], 55.0)
        self.assertEqual(rows[1]["liquidity"], 30000.0)

    def test_error_payload_raises_instead_of_becoming_empty_candles(self):
        client, _transport = self._client([
            {"error": "HTTP Error 429: Too Many Requests", "status_code": 429, "retry_after": "1", "results": []}
        ])

        with self.assertRaises(HeisenbergAPIError) as ctx:
            client.fetch_polymarket_candlesticks(
                token_id="tok1",
                interval="1d",
                start=datetime(2026, 6, 1, tzinfo=timezone.utc),
                end=datetime(2026, 6, 2, tzinfo=timezone.utc),
            )

        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.retry_after, 1.0)

    def test_config_caps_requested_rps_at_owner_safe_ceiling(self):
        old = os.environ.get("HEISENBERG_MAX_RPS")
        os.environ["HEISENBERG_MAX_RPS"] = "50"
        try:
            cfg = HeisenbergConfig.from_env()
        finally:
            if old is None:
                os.environ.pop("HEISENBERG_MAX_RPS", None)
            else:
                os.environ["HEISENBERG_MAX_RPS"] = old

        self.assertEqual(cfg.max_rps, 30.0)

    def test_rate_limiter_sleeps_before_exceeding_per_second_cap(self):
        now = [0.0]
        sleeps: list[float] = []

        def monotonic() -> float:
            return now[0]

        def sleep(seconds: float) -> None:
            sleeps.append(round(seconds, 3))
            now[0] += seconds

        limiter = HeisenbergRateLimiter(max_rps=2, monotonic=monotonic, sleep=sleep)
        limiter.acquire()
        limiter.acquire()
        limiter.acquire()

        self.assertEqual(sleeps, [1.0])


if __name__ == "__main__":
    unittest.main()
