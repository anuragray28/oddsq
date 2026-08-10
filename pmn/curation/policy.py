"""PMN editorial policy loader and rule functions.

Deterministic gatekeeping for serious-news surfaces.
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def load_policy() -> dict[str, Any]:
    """Load curation.json from repo root, falling back to defaults."""
    path = _repo_root() / "curation.json"
    defaults = {
        "exclude_patterns": [],
        "quality_weights": {
            "absolute_move": 8,
            "volume_24h": 18,
            "liquidity": 8,
            "source_freshness": 30,
            "topic_repetition_penalty": 25,
            "serious_news_bonus": 35,
            "near_settled_penalty": 60,
        },
        "source_freshness": {
            "fresh_hours": 24,
            "soft_demote_after_hours": 72,
            "hard_demote_after_hours": 336,
        },
    }
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        merged = dict(defaults)
        for k, v in loaded.items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k] = {**merged[k], **v}
            else:
                merged[k] = v
        return merged
    except Exception:
        return defaults


# Compile exclude patterns once
_POLICY = load_policy()
_EXCLUDE_RES = [re.compile(p, re.I) for p in _POLICY.get("exclude_patterns", [])]

# Regexes for weird / low-quality / sports / celebrity detection
_WEIRD_RE = re.compile(
    r"weird|kiss|elon.*mars|hantavirus|pandemic|celebrity|survivor|song|album|movie|"
    r"publicly insult|public insult|insult marjorie|celebrity feud|twitter feud|"
    r"ufc|nba|nhl|mlb|world cup|sports|game [0-9]|winner|spread|moneyline|parlay|"
    r"o/u|set [0-9]|lol|fc win|quadra|total [0-9]|player|points|rebounds|assists|"
    r"spencer pratt|harvey weinstein|kardashian|kanye|bieber|taylor swift|lebron|brady|messi|ronaldo",
    re.I,
)

_SPORTS_RE = re.compile(
    r"\b(nba|nhl|mlb|ufc|tennis|soccer|football|baseball|championship|game [0-9]|"
    r"match|league|world cup|winner|spread|moneyline|parlay|o/u|set [0-9]|"
    r"runs scored|player|points|rebounds|assists|total [0-9])\b",
    re.I,
)

_CELEBRITY_LOCAL_RE = re.compile(
    r"spencer pratt|los angeles mayor|la mayor|mayor of [a-z]+|"
    r"local election|city council|school board",
    re.I,
)

_UNCLEAR_RE = re.compile(r"\bthis\b|\bthat\b|unclear|other|any of|which .* first|above \$[0-9,]+ on", re.I)


def is_excluded_market(text: str) -> bool:
    """Return True if the market text matches an explicit exclude pattern from curation.json."""
    raw = str(text or "")
    if any(rx.search(raw) for rx in _EXCLUDE_RES):
        return True
    return False


def is_weird_or_low_quality(text: str, category: str | None = None) -> bool:
    """Return True for sports, celebrity, meme, viral, or otherwise low-news-value markets."""
    raw = str(text or "")
    cat = str(category or "").upper()
    if cat in {"SPORTS", "CULTURE", "ENTERTAINMENT"}:
        return True
    if _SPORTS_RE.search(raw):
        return True
    if _WEIRD_RE.search(raw):
        return True
    if _CELEBRITY_LOCAL_RE.search(raw):
        return True
    if _UNCLEAR_RE.search(raw):
        return True
    return False


def is_serious_news_topic(text: str, category: str | None = None) -> bool:
    """Return True for topics that belong on the premium serious-news surface.

    Serious topics: geopolitics, macro, policy, commodities, crypto, technology,
    major elections, institutional prediction-market news.
    """
    raw = str(text or "").lower()
    cat = str(category or "").upper()

    # Reject explicitly non-serious first
    if is_weird_or_low_quality(text, category):
        return False

    # Accept known serious categories
    if cat in {"WORLD", "MACRO", "POLITICS", "CRYPTO", "TECH", "COMMODITIES", "RESEARCH"}:
        return True

    # Keyword-based serious topic detection for uncategorized or edge cases
    serious_keywords = [
        "war", "peace", "ceasefire", "iran", "israel", "russia", "china", "taiwan",
        "hormuz", "airspace", "diplomatic", "invasion", "treaty", "sanctions",
        "fed", "rate cut", "rate hike", "inflation", "cpi", "gdp", "recession",
        "oil", "wti", "crude", "gold", "silver", "commodity",
        "bitcoin", "btc", "ethereum", "eth", "crypto", "microstrategy",
        "election", "president", "senate", "congress", "minister", "prime minister",
        "regulation", "court", "legal", "lawsuit",
        "openai", "anthropic", "nvidia", "spacex", "ai", "artificial intelligence",
    ]
    if any(kw in raw for kw in serious_keywords):
        return True

    return False


def freshness_score(updated_at: str | None, observed_at: str | None) -> dict[str, Any]:
    """Compute freshness score and penalty based on age.

    Returns a dict with score (0-1), penalty (0-100), and label.
    """
    cfg = _POLICY.get("source_freshness", {})
    fresh_h = cfg.get("fresh_hours", 24)
    soft_h = cfg.get("soft_demote_after_hours", 72)
    hard_h = cfg.get("hard_demote_after_hours", 336)

    def _parse(value):
        if not value:
            return None
        s = str(value).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            return None

    now = datetime.now(timezone.utc)
    dt = _parse(updated_at) or _parse(observed_at)
    if dt is None:
        return {"score": 0.15, "penalty": 45, "label": "unknown"}

    age_h = max(0, (now - dt).total_seconds() / 3600)
    if age_h > hard_h:
        return {"score": 0.0, "penalty": 90, "label": "stale"}
    if age_h > soft_h:
        return {"score": 0.35, "penalty": 45, "label": "soft_stale"}
    if age_h > fresh_h:
        return {"score": 0.65, "penalty": 18, "label": "aging"}
    return {"score": 1.0, "penalty": 0, "label": "fresh"}
