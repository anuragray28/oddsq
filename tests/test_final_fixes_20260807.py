from __future__ import annotations

from pmn.publish.frontend import _frontend_item, _sanitize_public_payload
from pmn.publish.market_filters import (
    is_direct_asset_price_market,
    is_low_value_speculative_market,
    is_noneditorial_crypto_market,
    is_noneditorial_lifestyle_market,
    is_noneditorial_public_market,
    is_noneditorial_weather_market,
)
from pmn.social.pipeline import _telegram_identity_keys


def _movement_item(**overrides):
    row = {
        "signal_id": "signal-policy",
        "market_id": "polymarket:policy",
        "source": "Polymarket",
        "question": "Will Congress pass the bill by September 30, 2026?",
        "headline": "Congress bill odds rise",
        "slug": "congress-bill",
        "source_url": "https://polymarket.com/event/congress-bill",
        "current_probability": 65,
        "previous_probability": 40,
        "delta_points": 25,
        "window": "24h",
        "volume_24h": 250000,
        "liquidity": 100000,
        "editorial_score": 80,
        "status": "curated",
        "category": "POLITICS",
    }
    row.update(overrides)
    return row


def test_direct_asset_filter_catches_long_crypto_targets_but_preserves_policy_context():
    assert is_direct_asset_price_market(
        {"question": "Will Ethereum dip to $1,500 by December 31, 2026?"}
    )
    assert is_direct_asset_price_market(
        {"question": "Will Nasdaq be above 20,000 by December 31, 2026?"}
    )
    assert not is_direct_asset_price_market(
        {"question": "Will the Bitcoin ETF approval happen by October 1, 2026?"}
    )


def test_noneditorial_gate_blocks_crypto_directional_weather_and_wedding_markets():
    crypto = {"category": "CRYPTO", "question": "Bitcoin Up or Down on August 7?"}
    weather = {"category": "WORLD", "question": "Will Super Typhoon Dolphin make landfall?"}
    wedding = {"category": "SPORTS", "question": "Will Cristiano Ronaldo announce a wedding?"}

    assert is_noneditorial_crypto_market(crypto)
    assert is_noneditorial_weather_market(weather)
    assert is_noneditorial_lifestyle_market(wedding)
    assert all(is_noneditorial_public_market(row) for row in (crypto, weather, wedding))


def test_speculative_media_wording_is_not_editorial():
    assert is_low_value_speculative_market(
        {"question": "Will MrBeast mention Blizzter in his next YouTube video?"}
    )
    assert not is_low_value_speculative_market(
        {"question": "Will the Senate pass the sanctions bill by September 30?"}
    )


def test_last_mile_window_sanitizer_removes_asset_price_rows():
    policy = _frontend_item(_movement_item())
    asset = _frontend_item(
        _movement_item(
            signal_id="signal-eth",
            market_id="polymarket:eth-target",
            question="Will Ethereum dip to $1,500 by December 31, 2026?",
            headline="Ethereum downside target odds rise",
            slug="ethereum-dip-1500",
        )
    )
    payload = _sanitize_public_payload(
        {
            "lead": policy,
            "signals": [policy],
            "trending": [policy],
            "breaking": [policy],
            "windowSections": {"24h": [policy, asset], "1h": [], "6h": [], "7d": [], "30d": []},
            "assetPredictions": [asset],
        }
    )
    window_rows = payload["windowSections"]["24h"]
    assert all(row.get("marketId") != "polymarket:eth-target" for row in window_rows)


def test_telegram_identity_changes_only_for_a_new_verified_movement():
    evidence = {
        "market": {"market_id": "pm-1", "event_id": "event-1", "question": "Question"},
        "movement": {"previous_probability": 40, "current_probability": 60},
    }
    changed = {
        **evidence,
        "movement": {"previous_probability": 60, "current_probability": 75},
    }
    assert _telegram_identity_keys(evidence) == _telegram_identity_keys({**evidence})
    assert _telegram_identity_keys(evidence).isdisjoint(_telegram_identity_keys(changed))
