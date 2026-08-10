"""Canonical venue labels for social evidence and delivery."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse


def source_key(value: Any = None, *, market_id: Any = None, source_url: Any = None) -> str:
    """Resolve a venue from stable identity before display metadata."""
    market_prefix = str(market_id or "").strip().lower().split(":", 1)[0]
    if market_prefix in {"polymarket", "kalshi"}:
        return market_prefix

    raw = str(value or "").strip().lower()
    if "kalshi" in raw:
        return "kalshi"
    if "polymarket" in raw:
        return "polymarket"

    host = (urlparse(str(source_url or "")).hostname or "").lower()
    if "kalshi" in host:
        return "kalshi"
    if "polymarket" in host:
        return "polymarket"
    return raw.replace(" ", "_") if raw else ""


def source_label(value: Any = None, *, market_id: Any = None, source_url: Any = None) -> str:
    key = source_key(value, market_id=market_id, source_url=source_url)
    if key == "polymarket":
        return "Polymarket"
    if key == "kalshi":
        return "Kalshi"
    if key in {"prediction_market", "prediction_markets"}:
        return "Prediction markets"
    return str(value or "Prediction markets").strip() or "Prediction markets"


def valid_source_url(url: Any, *, source: Any = None, market_id: Any = None) -> bool:
    """Accept only the public URL host belonging to the resolved venue."""
    raw = str(url or "").strip()
    if not raw.startswith("https://"):
        return False
    host = (urlparse(raw).hostname or "").lower()
    key = source_key(source, market_id=market_id, source_url=raw)
    if key == "kalshi":
        return host in {"kalshi.com", "www.kalshi.com"}
    if key == "polymarket":
        return host in {"polymarket.com", "www.polymarket.com"}
    return False
