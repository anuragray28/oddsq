"""Evidence packet builder: compacts website-qualified article data for social packaging.

No raw market payloads. Only the fields needed for social copy, QA, and dedupe.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from .source import source_label


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_evidence_packet(
    *,
    post_id: str,
    signal_id: str,
    story_id: str | None,
    topic: str,
    family: str,
    surface: str,
    market: dict[str, Any],
    movement: dict[str, Any],
    context: dict[str, Any],
    safety: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a compact evidence packet from a website-qualified article.

    All fields are required except story_id and safety.
    """
    packet = {
        "post_id": post_id,
        "signal_id": signal_id,
        "story_id": story_id,
        "topic": topic,
        "family": family,
        "surface": surface,
        "market": {
            "question": market.get("question", ""),
            "source": source_label(
                market.get("source"),
                market_id=market.get("market_id"),
                source_url=market.get("source_url"),
            ),
            "source_url": market.get("source_url", ""),
            "market_id": market.get("market_id", ""),
            "event_id": market.get("event_id", ""),
            "slug": market.get("slug", ""),
        },
        "movement": {
            "window": movement.get("window", ""),
            "previous_probability": movement.get("previous_probability"),
            "current_probability": movement.get("current_probability"),
            "delta_points": movement.get("delta_points"),
            "direction": movement.get("direction", ""),
            "trigger": movement.get("trigger", ""),
            "volume": movement.get("volume"),
            "liquidity": movement.get("liquidity"),
        },
        "context": {
            "story_url": context.get("story_url", ""),
            "homepage_headline": context.get("homepage_headline", ""),
            "article_lede": context.get("article_lede", ""),
            "source_articles": context.get("source_articles", []),
        },
        "safety": safety or {"known_limitations": []},
        "built_at": _utc_now(),
    }
    packet["content_hash"] = _hash_packet(packet)
    return packet


def build_from_home_candidate(candidate: dict[str, Any]) -> dict[str, Any] | None:
    """Build an evidence packet from a candidate dict (e.g. from selectors.py).

    Returns None if the candidate is missing required fields.
    """
    market_id = candidate.get("market_id")
    headline = candidate.get("headline")
    if not market_id or not headline:
        return None

    window = candidate.get("window", "")
    post_id = f"social_{_utc_now_iso()}_{_slugify(headline)[:40]}_{window}"
    signal_id = candidate.get("candidate_id", "")
    story_id = candidate.get("story_url", "").split("/")[-1].replace(".html", "") if candidate.get("story_url") else None

    prev = candidate.get("previous_probability")
    curr = candidate.get("probability")
    delta = candidate.get("delta_points")

    return build_evidence_packet(
        post_id=post_id,
        signal_id=signal_id,
        story_id=story_id,
        topic=candidate.get("topic_class", "other"),
        family=_infer_family(candidate),
        surface=candidate.get("source", "signal"),
        market={
            "question": headline,
            "source": candidate.get("market_source"),
            "source_url": candidate.get("source_url", ""),
            "market_id": str(market_id),
            "event_id": str(candidate.get("event_id") or ""),
            "slug": "",
        },
        movement={
            "window": window,
            "previous_probability": prev,
            "current_probability": curr,
            "delta_points": delta,
            "direction": "up" if (delta and float(delta) > 0) else "down" if (delta and float(delta) < 0) else "",
            "trigger": "",
            "volume": candidate.get("volume_24h"),
            "liquidity": candidate.get("liquidity"),
        },
        context={
            "story_url": candidate.get("story_url", ""),
            "homepage_headline": headline,
            "article_lede": candidate.get("subtitle", ""),
            "source_articles": [],
        },
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hash_packet(packet: dict[str, Any]) -> str:
    """Deterministic hash for deduplication."""
    stable_packet = dict(packet)
    stable_packet.pop("built_at", None)
    canonical = json.dumps(stable_packet, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _infer_family(candidate: dict[str, Any]) -> str:
    """Map topic_class to a broader family."""
    tc = candidate.get("topic_class", "other")
    mapping = {
        "asset": "assets",
        "geo": "geopolitics",
        "politics": "politics",
        "macro": "macroeconomics",
        "sports": "sports",
        "low_value": "culture",
        "other": "general",
    }
    return mapping.get(tc, "general")


def _slugify(text: str) -> str:
    """Create a URL-safe slug from text."""
    import re
    s = str(text).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
