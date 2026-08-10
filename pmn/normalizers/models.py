"""Canonical PMN market record model.

Plain dict factory.
"""

from typing import Any


def make_market_record(
    source: str,
    source_market_id: str,
    slug: str,
    question: str,
    category: str | None,
    url: str | None,
    probability: float | None,
    volume_24h: float,
    liquidity: float,
    updated_at: str | None,
    raw: Any,
) -> dict[str, Any]:
    return {
        "source": source,
        "source_market_id": source_market_id,
        "slug": slug,
        "question": question,
        "category": category,
        "url": url,
        "probability": probability,
        "volume_24h": volume_24h,
        "liquidity": liquidity,
        "updated_at": updated_at,
        "raw": raw,
    }
