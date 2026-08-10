"""PMN topic classification and attention/brand-fit scoring.

Deterministic, no LLM. Classifies markets into editorial topic classes and
computes attention/brand-fit scores based on entity power and category.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any


class TopicClass(str, Enum):
    CORE = "core"               # Class A: best fit for PMN brand
    ADJACENT = "adjacent"       # Class B: high attention, gated
    SPORTS = "sports"           # Class D: capped, separate desk
    LOW_VALUE = "low_value"     # Class C: data-only or excluded


# High-attention named entities and keywords
HIGH_ATTENTION_ENTITIES = {
    "trump", "biden", "putin", "zelensky", "netanyahu",
    "iran", "israel", "russia", "ukraine", "china", "taiwan",
    "hormuz", "hezbollah", "hamas", "gaza",
    "fed", "fomc", "powell", "treasury",
    "bitcoin", "btc", "ethereum", "eth", "crypto",
    "nvidia", "openai", "anthropic", "chatgpt", "ai",
    "spacex", "tesla", "musk",
    "oil", "crude", "wti", "brent", "gold",
}

# Core PMN topics
CORE_CATEGORIES = {"WORLD", "MACRO", "POLITICS", "CRYPTO", "TECH", "COMMODITIES", "RESEARCH"}
CORE_KEYWORDS = [
    "war", "peace", "ceasefire", "invasion", "treaty", "sanctions", "diplomatic",
    "rate cut", "rate hike", "inflation", "cpi", "gdp", "recession",
    "election", "president", "senate", "congress", "governor",
    "regulation", "court", "legal", "lawsuit", "policy",
]

# Adjacent high-attention topics
ADJACENT_KEYWORDS = [
    "album", "movie", "celebrity", "entertainment", "grammy", "oscar",
    "company", "merger", "acquisition", "ipo",
]

# Sports keywords
SPORTS_KEYWORDS = [
    "nba", "nfl", "mlb", "nhl", "ufc", "soccer", "football", "tennis", "golf",
    "f1", "formula 1", "world cup", "olympic", "playoff", "playoffs", "championship",
    "finals", "semifinal", "quarterfinal",
    "game", "match", "winner", "spread", "moneyline", "parlay",
    "points", "rebounds", "assists", "runs scored",
    "lakers", "knicks", "celtics", "warriors", "bucks", "nets",
]

# Low-value / junk markers
LOW_VALUE_KEYWORDS = [
    "weird", "kiss", "hantavirus", "ufo", "alien", "bigfoot", "flat earth",
    "moon landing", "area 51", "simulation", "matrix", "zombie", "apocalypse",
    "rapture", "second coming", "end of the world", "doomsday",
    "spencer pratt", "harvey weinstein", "kardashian",
    "publicly insult", "public insult", "insult marjorie", "praise elon",
    "publicly praise", "celebrity feud", "twitter feud",
    "launch a token", "token launch", "launch token", "airdrop", "fdv",
    "richest person", "richest man", "tweet count", "elon musk post", "musk tweet",
    "post count", "richest person on", "net worth",
]

# Unclear wording markers
UNCLEAR_MARKERS = ["this", "that", "unclear", "other", "any of", "which "]


_ENTITY_RE = re.compile(r"\b(" + "|".join(re.escape(e) for e in HIGH_ATTENTION_ENTITIES) + r")\b", re.I)


def _normalize(text: str) -> str:
    return " " + str(text or "").lower() + " "


def topic_class_for(text: str, category: str | None = None) -> TopicClass:
    """Classify a market into PMN editorial topic class."""
    raw = _normalize(text)
    cat = str(category or "").upper()

    # Explicit low-value first
    if any(kw in raw for kw in LOW_VALUE_KEYWORDS):
        return TopicClass.LOW_VALUE

    # Sports detection
    if cat == "SPORTS" or any(kw in raw for kw in SPORTS_KEYWORDS):
        return TopicClass.SPORTS

    # Core detection
    if cat in CORE_CATEGORIES:
        return TopicClass.CORE
    if any(kw in raw for kw in CORE_KEYWORDS):
        return TopicClass.CORE

    # Adjacent detection (requires stronger gates elsewhere)
    if cat in {"CULTURE", "ENTERTAINMENT"} or any(kw in raw for kw in ADJACENT_KEYWORDS):
        return TopicClass.ADJACENT

    # Unclear / synthetic markets
    if any(re.search(r"\b" + re.escape(m) + r"\b", raw, re.I) for m in UNCLEAR_MARKERS):
        return TopicClass.LOW_VALUE

    return TopicClass.ADJACENT


def attention_score(text: str, category: str | None = None, volume_24h: float | None = None) -> float:
    """Return 0-100 attention score.

    Based on named entities, category, and volume proxy.
    """
    raw = _normalize(text)
    score = 30.0  # baseline

    # Named entity power
    entities = set(_ENTITY_RE.findall(raw))
    score += min(40, len(entities) * 12)

    # Strong single entity bonus
    if any(e in raw for e in ["trump", "iran", "israel", "bitcoin", "fed", "putin"]):
        score += 12

    # Category baseline
    cat = str(category or "").upper()
    if cat in {"WORLD", "POLITICS", "MACRO"}:
        score += 25
    elif cat in {"CRYPTO", "TECH"}:
        score += 10
    elif cat in {"CULTURE", "ENTERTAINMENT"}:
        score += 5
    elif cat == "SPORTS":
        score += 8

    # Volume as attention proxy
    vol = volume_24h or 0
    if vol >= 1_000_000:
        score += 15
    elif vol >= 500_000:
        score += 10
    elif vol >= 100_000:
        score += 5
    elif vol >= 10_000:
        score += 2

    # Local / obscure penalty
    if any(kw in raw for kw in ["city council", "school board", "mayor of", "local election"]):
        score -= 20

    return max(0.0, min(100.0, score))


def brand_fit_score(text: str, category: str | None = None, topic_class: TopicClass | None = None) -> float:
    """Return 0-100 brand-fit score.

    Core PMN topics score highest. Sports and adjacent are gated.
    """
    tclass = topic_class or topic_class_for(text, category)
    raw = _normalize(text)

    if tclass == TopicClass.CORE:
        base = 85.0
    elif tclass == TopicClass.ADJACENT:
        base = 50.0
    elif tclass == TopicClass.SPORTS:
        base = 25.0
    else:
        base = 5.0

    # Boost for especially PMN-native keywords
    if any(kw in raw for kw in ["iran", "israel", "fed", "bitcoin", "election", "openai", "nvidia"]):
        base += 8

    # Cap sports/adjacent
    if tclass == TopicClass.SPORTS:
        return min(60.0, base)
    if tclass == TopicClass.ADJACENT:
        return min(85.0, base)

    return min(100.0, base)


def topic_category_for_score(text: str, category: str | None = None) -> dict[str, Any]:
    """Expose topic classification details for debugging."""
    tclass = topic_class_for(text, category)
    return {
        "topic_class": tclass.value,
        "attention": round(attention_score(text, category), 2),
        "brand_fit": round(brand_fit_score(text, category, tclass), 2),
    }
