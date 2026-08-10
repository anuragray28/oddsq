"""Build frontend payloads for the static PMN site.

The legacy `data.json` contract stays in place for compatibility. The richer
`out/frontend/v2/home.json` contract powers the next newsroom UI.
"""

import calendar
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .atomic import write_json_atomic
from .market_filters import (
    is_editorial_public_market,
    effective_deadline_at,
    is_public_current_market,
    is_public_market_retainable,
    is_direct_asset_price_market,
)
from ..editorial.topics import TopicClass, topic_class_for
from ..editorial.movement_policy import (
    KALSHI_MIN_CONTRACTS_24H,
    KALSHI_MIN_RESTING_BID_DEPTH_DOLLARS,
    WINDOW_GATES,
    OFFICIAL_PUBLIC_WINDOWS as POLICY_OFFICIAL_PUBLIC_WINDOWS,
    evaluate_public_qualification,
)
from ..newsroom.lifecycle import story_memory_ttl_hours



# Keywords for category inference when source categories are unreliable
_SPORTS_KEYWORDS = [
    # Multi-word first
    "formula 1", "world cup", "super bowl", "march madness",
    "nba ", " nfl", "mlb ", "nhl ", "ufc ",
    "soccer", "football", "tennis", "golf", "cycling", "tour de france", "f1 ", "f1?",
    "olympic", "playoff", "playoffs", "finals", "cricket",
    "baseball", "basketball", "champion", " championship",
    "mls cup", "nfc championship", "afc championship",
    "league championship series", "top goalscorer", "golden boot", "golden ball", "ballon d'or",
    "esports", "dota", "lck", "exact score", "o/u ", "spread:",
    "team to advance", "game winner", "bo3",
    "knicks", "lakers", "celtics", "warriors", "spurs", "nets", "bucks",
    "vs.", " vs ", "wimbledon", "masters", "pga", "nascar",
]
_WEIRD_KEYWORDS = [
    "gta", "grand theft auto", "jesus christ", "jesus return",
    "rihanna", "kardashian", "bieber", "taylor swift pregnant",
    "album before", "return before", "alien", "ufo", "bigfoot", "flat earth",
    "moon landing", "area 51", " simulation", "matrix", "zombie", "apocalypse",
    "rapture", "second coming", "end of the world", "doomsday",
]
_TECH_KEYWORDS = [
    "apple", "google", "microsoft", "amazon", "meta ", "nvidia", "tsmc",
    "openai", "chatgpt", "ai model", "llm", "semiconductor", "chip",
    "iphone", "android", "spacex", "starship", "mars mission", "robotaxi",
]
_CRYPTO_KEYWORDS = [
    "bitcoin", "btc", "ethereum", "ether", "eth", "solana", "sol ",
    "xrp", "ripple", "dogecoin", "doge", "bnb", "binance", "crypto",
    "microstrategy", "coinbase", "stablecoin",
]
_LABEL_DANGLING_WORDS = frozenset({
    "to", "of", "for", "the", "a", "an", "in", "on", "at", "with",
    "and", "or", "by", "as", "is", "be", "will", "stays", "remains",
    "hits", "hit", "reach", "reaches", "above", "below", "before", "after",
})

ASSET_KEYWORDS = [
    ("Bitcoin", ["bitcoin", "btc"]),
    ("Ethereum", ["ethereum", "ether", "eth "]),
    ("Solana", ["solana", "sol "]),
    ("XRP", ["xrp", "ripple"]),
    ("Dogecoin", ["dogecoin", "doge"]),
    ("BNB", ["bnb", "binance coin"]),
    ("WTI Crude", ["wti", "crude oil", "oil price", "brent"]),
    ("Gold", ["gold", "xau"]),
    ("Silver", ["silver", "xag"]),
    ("Natural Gas", ["natural gas", "henry hub", "nat gas"]),
    ("S&P 500", ["s&p", "spx", "s&p 500", "s & p"]),
    ("OpenAI", ["openai"]),
    ("Anthropic", ["anthropic"]),
    ("Nvidia", ["nvidia", "nvda"]),
    ("Tesla", ["tesla", "tsla"]),
    ("Apple", ["apple", "aapl"]),
    ("Alphabet", ["alphabet", "google", "googl", "goog"]),
    ("Microsoft", ["microsoft", "msft"]),
    ("Meta", ["meta ", "facebook"]),
    ("Amazon", ["amazon", "amzn"]),
    ("Airbnb", ["airbnb", "abnb"]),
    ("MicroStrategy", ["microstrategy", "strategy", "mstr"]),
    ("Hyperliquid", ["hyperliquid", "hype"]),
]

PUBLIC_LAUNCH_SOURCES = {"Polymarket"}
PUBLIC_LAUNCH_SOURCE_KEYS = {"polymarket"}
OFFICIAL_PUBLIC_WINDOWS = POLICY_OFFICIAL_PUBLIC_WINDOWS
RAIL_WINDOWS = OFFICIAL_PUBLIC_WINDOWS
TOP_STORY_WINDOWS = {"1h", "6h", "24h"}
ASSET_FALLBACK_WINDOWS: set[str] = set()

# These two upper-page desks are intentionally not ordinary story shelves.
# They have their own contracts: Certain News is for liquid, future contracts
# that are close to resolution; New Markets is for recently opened, liquid
# contracts. Neither is allowed to leak into the standard movement windows
# unless it separately clears the normal movement policy.
CERTAIN_NEWS_MIN_VOLUME = 25_000.0
CERTAIN_NEWS_MIN_LIQUIDITY = 2_500.0
CERTAIN_NEWS_MAX_EVIDENCE_AGE_HOURS = 72
PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS = 2
# Machine-readable reason recorded when a row is removed from a fast movement
# surface for stale source evidence. Must match pmn/operator/public_qa.py.
STALE_EVIDENCE_OMISSION_REASON = "stale_evidence_public_movement"
SPECIAL_SURFACE_MIN_REMAINING_HOURS = 24
# Certain News is a near-term intelligence rail. Long-dated contracts may be
# liquid and highly priced, but they do not belong in a daily certainty panel.
CERTAIN_NEWS_PREFERRED_MAX_DAYS = 60
CERTAIN_NEWS_FALLBACK_MAX_DAYS = 90
TOP_STORY_MIN_DELTA_POINTS = 20.0
TOP_STORY_MIN_VOLUME = 100_000.0
# Discovery is earlier than movement coverage: $5K plus $5K resting liquidity
# admits a small set of genuinely tradable launches without turning the rail
# into low-conviction, zero-volume listings.
NEW_MARKETS_MIN_VOLUME = 5_000.0
NEW_MARKETS_MIN_LIQUIDITY = 5_000.0
# This is a discovery rail, not a second general-news shelf.  A market that
# first appeared days ago must not keep returning merely because its quote is
# refreshed on every cycle.
# New/Unpriced is a discovery rail. Prefer markets opened in the last day;
# only use the preceding day when that first pool cannot fill its three slots.
NEW_MARKETS_PRIMARY_MAX_AGE_HOURS = 24
NEW_MARKETS_MAX_AGE_HOURS = 72


import re


def _infer_category(question: str | None, existing: str | None = None) -> str:
    """Override poorly-assigned categories based on question text."""
    q = (question or "").lower()
    existing_upper = (existing or "").upper()

    def _matches(keywords):
        for kw in keywords:
            if " " in kw or len(kw) > 5:
                if kw in q:
                    return True
            elif re.search(r'\b' + re.escape(kw) + r'\b', q):
                return True
        return False

    if any(kw in q for kw in [
        "iran", "israel", "hezbollah", "hormuz", "airspace", "ceasefire",
        "peace deal", "invasion", "russia", "ukraine", "china", "taiwan",
    ]):
        return "WORLD"
    if any(kw in q for kw in ["election", "president", "senate", "congress", "mayoral", "by-election", "governor", "republicans win", "democrats win", "endorse"]):
        return "POLITICS"
    if _matches(["crude oil", "oil", "fed", "interest rates", "cpi", "inflation"]):
        return "MACRO"
    # Match text is more reliable than a bad upstream category assignment.
    if _matches(_SPORTS_KEYWORDS):
        return "SPORTS"
    # Generated editorial copy can reveal an explicit crypto subject even when
    # the upstream category is stale or overly broad (for example WORLD).
    # Keep that subject out of general public rails before trusting the source
    # taxonomy below.
    if _matches(_CRYPTO_KEYWORDS):
        return "CRYPTO"
    if _matches([
        "box office", "film", "movie", "cinema", "oscar", "emmy",
        "grammy", "album", "spotify", "billboard", "television", "tv show",
    ]):
        return "ENTERTAINMENT"
    if _matches([
        "acquisition", "acquire", "merger", "ipo", "bankruptcy", "earnings",
        "revenue", "chief executive", "ceo", "company valuation", "market cap",
    ]):
        return "BUSINESS"
    if _matches([
        "nasa", "space mission", "spacecraft", "moon landing", "clinical trial",
        "fda approval", "scientific", "research breakthrough",
    ]):
        return "SCIENCE"
    # Keep known-good categories
    if existing_upper in {
        "POLITICS", "CRYPTO", "MACRO", "ECONOMY", "COMMODITIES", "TECH",
        "SPORTS", "BUSINESS", "ENTERTAINMENT", "SCIENCE",
    }:
        return existing_upper
    # Infer tech
    if _matches(_TECH_KEYWORDS):
        return "TECH"
    # Infer weird/fun
    if _matches(_WEIRD_KEYWORDS):
        return "WEIRD"

    # World is the default fallback
    if existing_upper in {"WORLD", "CANADA VS. UZBEKISTAN", "FED DECISION IN JUNE?", "WORLD CUP WINNER", "2026 NBA CHAMPION"}:
        return "WORLD"
    return existing_upper if existing_upper else "WORLD"


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _out_dir() -> Path:
    env = os.environ.get("PMN_OUT_DIR", "")
    if env:
        return Path(env)
    return _repo_root()


def _frontend_v2_dir() -> Path:
    env = os.environ.get("PMN_FRONTEND_V2_DIR", "")
    if env:
        return Path(env)
    return _repo_root() / "out" / "frontend" / "v2"


SOURCE_META = {
    "polymarket": {
        "color": "#052D78",
        "logo": "/assets/source-logos/polymarket.ico",
        "label": "Polymarket",
    },
    "kalshi": {
        "color": "#0BDC9A",
        "logo": "/assets/source-logos/kalshi.svg",
        "label": "Kalshi",
    },
    "galaxy": {
        "color": "#10b981",
        "logo": "assets/source-logos/galaxy.ico",
        "label": "Galaxy Research",
    },
}


def _source_key(source: str | None) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return raw.strip() or "unknown"


def _source_meta(source: str | None) -> dict[str, str]:
    key = _source_key(source)
    for name, meta in SOURCE_META.items():
        if name in key:
            return meta
    return {"color": "#64748b", "logo": "", "label": source or "Market"}


def _cluster_label(value: str | None) -> str:
    labels = {
        "commodities:oil": "Oil / Energy",
        "commodities:gold": "Gold / Metals",
        "commodities:gas": "Natural gas",
        "geo:iran-peace": "Iran peace risk",
        "geo:hormuz": "Hormuz shipping risk",
        "geo:iran": "Iran risk",
        "geo:israel-hezbollah": "Israel-Hezbollah peace risk",
        "politics:russia-succession": "Russia succession",
        "politics:colombia-election": "Colombia election",
        "politics:seoul-mayor": "Seoul mayor race",
        "politics:indonesia-legal-risk": "Indonesia legal risk",
        "politics:uk-by-election": "UK by-election",
        "macro:fed": "Fed policy",
        "crypto:bitcoin": "Bitcoin",
        "tech:ai": "AI policy and markets",
        "sports": "Sports",
        "weird": "Low-quality markets",
    }
    if value in labels:
        return labels[value]
    raw = str(value or "market").replace(":", " / ").replace("-", " ")
    return " ".join(part.capitalize() for part in raw.split()[:4])


def _trigger_label(value: str | None) -> str:
    labels = {
        "new_high_volume_market": "Current pricing",
        "major_repricing": "Major repricing",
        "absolute_delta": "24h move",
        "velocity_delta": "Velocity move",
        "threshold_crossing": "Threshold crossing",
    }
    return labels.get(str(value or ""), str(value or "Signal").replace("_", " ").title())


def _is_movement_item(item: dict[str, Any]) -> bool:
    """True when the story has a prior price and a real probability move."""
    trigger = str(item.get("triggerType") or item.get("trigger_type") or "")
    delta = item.get("deltaPoints", item.get("delta_points"))
    try:
        abs_delta = abs(float(delta or 0))
    except (TypeError, ValueError):
        abs_delta = 0.0
    return trigger != "new_high_volume_market" and item.get("previousProbability", item.get("previous_probability")) is not None and abs_delta >= 0.05


def _movement_sort_key(item: dict[str, Any]) -> tuple[float, float, float]:
    try:
        abs_delta = abs(float(item.get("deltaPoints", item.get("delta_points")) or 0))
    except (TypeError, ValueError):
        abs_delta = 0.0
    try:
        score = float(item.get("editorialScore", item.get("editorial_score")) or 0)
    except (TypeError, ValueError):
        score = 0.0
    try:
        volume = float(item.get("volumeRaw", item.get("volume_24h")) or 0)
    except (TypeError, ValueError):
        volume = 0.0
    return (abs_delta, score, volume)


def _public_launch_source_keys() -> set[str]:
    """Read the candidate/production source gate without widening defaults."""
    raw = os.environ.get("PMN_PUBLIC_SOURCE_KEYS", "").strip()
    if not raw:
        return set(PUBLIC_LAUNCH_SOURCE_KEYS)
    return {_source_key(source) for source in raw.split(",") if source.strip()}


def _launch_source_label(items: list[dict[str, Any]]) -> str:
    """Describe enabled rendered sources without claiming a merged venue."""
    keys = {_source_key(item.get("source")) for item in items}
    keys &= _public_launch_source_keys()
    if keys == {"polymarket", "kalshi"}:
        return "Polymarket + Kalshi"
    if keys == {"kalshi"}:
        return "Kalshi"
    return "Polymarket"


def _is_public_launch_item(item: dict[str, Any]) -> bool:
    """Keep launch website surfaces focused until non-Polymarket sources mature."""
    return _source_key(item.get("source")) in _public_launch_source_keys()


def _has_fresh_public_movement_evidence(
    item: dict[str, Any],
    *,
    max_age_hours: float = PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS,
) -> bool:
    """Prevent retained copy from presenting an old quote as a fresh movement."""
    observed_at = _parse_timestamp(
        item.get("evidenceObservedAt")
        or item.get("evidence_observed_at")
        or item.get("observedAt")
        or item.get("observed_at")
        or item.get("latestSnapshotAt")
    )
    if observed_at is None:
        # Some legacy/test rows lack a source timestamp. Keep their existing
        # qualification behavior; rows with an actual stale timestamp are
        # always excluded below.
        return True
    return (datetime.now(timezone.utc) - observed_at).total_seconds() <= max_age_hours * 3600


def _fast_movement_evidence_observed_at(item: dict[str, Any]) -> datetime | None:
    """Return the source-evidence clock for a public row.

    ``updatedAt``/``lastRefreshedAt`` are deliberately excluded. Those are
    republication clocks: a retained story is re-stamped on every cycle even
    when no new quote was observed. Treating them as evidence is what let a
    14-hour-old quote render as a fresh movement.
    """
    return _parse_timestamp(
        item.get("evidenceObservedAt")
        or item.get("evidence_observed_at")
        or item.get("observedAt")
        or item.get("observed_at")
        or item.get("latestSnapshotAt")
    )


def _is_fresh_fast_movement_row(item: dict[str, Any] | None) -> bool:
    """True when a row may occupy a fast public movement surface.

    Fast surfaces (lead, breaking, trending, signals) assert "this is moving
    now", so they always use the 2-hour evidence contract even for retained
    long-window inventory whose lifecycle TTL is much longer. The long-window
    shelves keep their own retention rules; this gate only governs fast surfaces.
    """
    if not item:
        return False
    return _has_fresh_public_movement_evidence(item)


def _fast_movement_omission(item: dict[str, Any], surface: str) -> dict[str, Any]:
    """Describe one quarantined fast-movement row for operator diagnostics."""
    observed_at = _fast_movement_evidence_observed_at(item)
    age_hours = None
    if observed_at is not None:
        age_hours = round(
            (datetime.now(timezone.utc) - observed_at).total_seconds() / 3600.0, 2
        )
    return {
        "surface": surface,
        "reason": "stale_evidence_public_movement",
        "marketId": item.get("marketId") or item.get("market_id"),
        "storyId": item.get("storyId") or item.get("story_id"),
        "slug": item.get("slug"),
        "headline": str(item.get("headline") or item.get("question") or "")[:140],
        "window": str(item.get("window") or "").lower(),
        "storyWindow": str(item.get("storyWindow") or item.get("story_window") or "").lower(),
        "evidenceObservedAt": item.get("evidenceObservedAt")
        or item.get("evidence_observed_at")
        or item.get("observedAt")
        or item.get("observed_at")
        or item.get("latestSnapshotAt"),
        "evidenceAgeHours": age_hours,
        "maxEvidenceAgeHours": float(PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS),
        "publishedAt": item.get("publishedAt"),
        "updatedAt": item.get("updatedAt"),
        "retainedInLongWindow": str(item.get("window") or "").lower() in {"7d", "30d"},
    }


def _partition_fast_movement_rows(
    items: list[dict[str, Any]],
    surface: str,
    omissions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep fresh fast-movement rows; record every stale row that is removed."""
    kept: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if _is_fresh_fast_movement_row(item):
            kept.append(item)
        else:
            omissions.append(_fast_movement_omission(item, surface))
    return kept


def _attention_for_item(item: dict[str, Any]) -> float:
    values: list[float] = []
    for key in ("volumeRaw", "volume_24h", "liquidityRaw", "liquidity"):
        try:
            values.append(float(item.get(key) or 0))
        except (TypeError, ValueError):
            pass
    return max(values) if values else 0.0


def _money_pair_for_item(item: dict[str, Any]) -> tuple[float, float]:
    def number(*keys: str) -> float:
        for key in keys:
            try:
                value = float(item.get(key) or 0)
            except (TypeError, ValueError):
                value = 0.0
            if value:
                return value
        return 0.0
    window = str(item.get("window") or item.get("dominant_window") or "").lower()
    base_volume = max(
        number("volumeRaw"),
        number("volume_24h", "volume24h"),
    )
    if window in {"7d", "30d"}:
        base_volume = max(
            base_volume,
            number("volume_window", "volumeWindow", "volumeWindowRaw"),
            number("source_volume_1wk"),
            number("source_volume_1mo"),
        )
    return base_volume, number("liquidityRaw", "liquidity")


def _public_story_activity_ok(item: dict[str, Any]) -> bool:
    """Owner activity gate for public homepage/story surfaces.

    The public gate is explicit by window: movement threshold plus BOTH volume
    and liquidity floors. Importance/taste is allowed to rank, not disqualify.
    """
    # Canonical Polymarket selector rows already come from the current
    # lifecycle ledger, where the owner activity gate was evaluated. Repeating
    # a different raw-value calculation here can remove an otherwise verified
    # current card. Kalshi is deliberately not trusted this way: its contract
    # and resting-book proof remains mandatory at every public boundary.
    if (
        _source_key(item.get("source")) == "polymarket"
        and item.get("qualificationReason") == "lifecycle_ledger_qualified"
        and item.get("gateVersion") == "polymarket_lifecycle_ledger_v1"
    ):
        return True
    return evaluate_public_qualification(item).qualified


def _source_event_slug(value: Any) -> str | None:
    """Extract the Polymarket event slug from a canonical source URL.

    This is a fallback only. We still prefer eventSlug from the Python packet or
    decision_json, but public link QA needs a stable event slug when Polymarket
    URL is present and event metadata is missing.
    """
    url = str(value or "").strip()
    match = re.search(r"polymarket\.com/event/([^/?#]+)", url, flags=re.I)
    if match:
        return match.group(1)
    return None


def _major_sports_signal(item: dict[str, Any]) -> bool:
    text = f"{item.get('question') or ''} {item.get('headline') or ''}".lower()
    if not any(kw in text for kw in ("world cup", "fifa", "soccer", "football", "super bowl", "nba finals", "champions league")):
        return False
    try:
        delta = abs(float(item.get("deltaPoints", item.get("delta_points")) or 0))
        volume = float(item.get("volumeRaw", item.get("volume_24h")) or 0)
        liquidity = float(item.get("liquidityRaw", item.get("liquidity")) or 0)
    except (TypeError, ValueError):
        return False
    return delta >= 8 and (volume >= 20_000 or liquidity >= 50_000)


def _frontpage_importance_score(item: dict[str, Any]) -> float:
    """Editorial score for picking the public lead story.

    This intentionally differs from raw movement sorting: PMN's lead must be
    important, legible, liquid, fresh, and source-grounded — not merely the
    largest percentage move in a niche board.
    """
    text = f"{item.get('question') or ''} {item.get('headline') or ''} {item.get('sourceUrl') or item.get('source_url') or ''}".lower()
    category = _infer_category(item.get("question") or item.get("headline"), item.get("category"))
    topic_class = topic_class_for(text, category)
    if category == "WEIRD" or topic_class == TopicClass.LOW_VALUE:
        return -1000.0
    major_sports = category == "SPORTS" and _major_sports_signal(item)
    if category == "SPORTS" and not major_sports:
        return -1000.0

    try:
        editorial = float(item.get("editorialScore", item.get("editorial_score")) or 0)
    except (TypeError, ValueError):
        editorial = 0.0
    try:
        volume = float(item.get("volumeRaw", item.get("volume_24h")) or 0)
    except (TypeError, ValueError):
        volume = 0.0
    try:
        liquidity = float(item.get("liquidityRaw", item.get("liquidity")) or 0)
    except (TypeError, ValueError):
        liquidity = 0.0
    try:
        delta = abs(float(item.get("deltaPoints", item.get("delta_points")) or 0))
    except (TypeError, ValueError):
        delta = 0.0
    try:
        prob = float(item.get("probability", item.get("current_probability")) or 0)
    except (TypeError, ValueError):
        prob = 0.0

    importance = 0.0
    if any(kw in text for kw in ["nuclear deal", "peace deal", "ceasefire", "hormuz"]):
        importance += 70
    if any(kw in text for kw in ["iran", "israel", "russia", "ukraine", "china", "taiwan", "invasion", "war"]):
        importance += 55
    if any(kw in text for kw in ["fed", "rate hike", "rate cut", "treasury", "inflation", "cpi"]):
        importance += 50
    if any(kw in text for kw in ["openai", "spacex", "nvidia", "bitcoin", "btc", "ethereum", "eth", "congress", "ai safety"]):
        importance += 45
    if category in {"WORLD", "MACRO", "CRYPTO", "TECH"}:
        importance += 12
    elif category == "SPORTS" and major_sports:
        importance += 28
    elif category == "POLITICS":
        importance += 6

    # Demote niche/local boards and low-substance attention traps.
    if any(kw in text for kw in ["endorse", "gold card", "pardon", "visit kansas", "visit new hampshire", "visit north dakota"]):
        importance -= 35
    if any(kw in text for kw in ["launch a token", "fdv", "airdrop"]):
        importance -= 80
    if any(kw in text for kw in ["governor democratic primary", "governor republican primary", "house seat", "by-election"]):
        importance -= 18

    window = str(item.get("window") or "").lower()
    freshness = {
        "5m": 28, "15m": 27, "1h": 26, "3h": 25, "4h": 24,
        "6h": 23, "12h": 22, "24h": 21, "3d": 12, "7d": 8,
        "10d": 4, "15d": 0, "21d": -4, "30d": -10,
    }.get(window, 4)

    import math
    if _source_key(item.get("source")) == "kalshi":
        contracts = max(_as_float(item.get("activityValue")), _as_float(item.get("activity_value")))
        depth = max(_as_float(item.get("bookDepthRaw")), _as_float(item.get("top_of_book_depth_dollars")))
        # These are source-relative scores, not dollar conversions. They use
        # the same published K public floors as the eligibility contract.
        volume_score = min(60.0, 30.0 * (contracts / 500.0))
        liquidity_score = min(28.0, 14.0 * (depth / 1_000.0))
        weak_board_penalty = 30.0 if contracts < 500 or depth < 1_000 else 0.0
    else:
        volume_score = min(60.0, math.log10(max(volume, 0.0) + 1.0) * 8.0)
        liquidity_score = min(28.0, math.log10(max(liquidity, 0.0) + 1.0) * 4.0)
        weak_board_penalty = 30.0 if volume < 10_000 or liquidity < 1_000 else 0.0
    movement_score = min(32.0, delta * 1.2)
    near_settled_penalty = 28.0 if prob <= 2 or prob >= 98 else 12.0 if prob <= 5 or prob >= 95 else 0.0

    return (editorial * 0.35) + importance + volume_score + liquidity_score + movement_score + freshness - near_settled_penalty - weak_board_penalty


def _is_political_story(item: dict[str, Any]) -> bool:
    text = _public_category_text(item).lower()
    if _infer_category(text, item.get("category")) == "POLITICS":
        return True
    return bool(re.search(
        r"\b(election|president|presidential|senate|congress|governor|mayor|minister|"
        r"parliament|republican|democrat|government|administration|nominee|primary|ballot|vote)\b",
        text,
    ))


def _rank_liquidity(item: dict[str, Any], *, combined_sources: bool) -> float:
    if _source_key(item.get("source")) == "kalshi":
        depth = max(
            _as_float(item.get("bookDepthRaw")),
            _as_float(item.get("top_of_book_depth_dollars")),
        )
        return depth / 1_000.0 if combined_sources else depth
    liquidity = max(
        _as_float(item.get("liquidityRaw")),
        _as_float(item.get("liquidity")),
    )
    return liquidity / 1_000.0 if combined_sources else liquidity


def _editorial_rank(
    items: list[dict[str, Any]],
    *,
    top_story: bool = False,
) -> list[dict[str, Any]]:
    """Rank an eligible pool by market quality and editorial importance."""
    if not items:
        return []

    now = datetime.now(timezone.utc)
    combined_sources = len({_source_key(item.get("source")) for item in items}) > 1
    prepared: list[tuple[dict[str, Any], float, float, float, float, float, str]] = []
    maxima = {"activity": 0.0, "liquidity": 0.0, "movement": 0.0, "relevance": 0.0}
    for item in items:
        activity = _relative_rank_activity(item) if combined_sources else _raw_rank_volume(item)
        liquidity = _rank_liquidity(item, combined_sources=combined_sources)
        movement = _delta_for_item(item)
        relevance = max(0.0, _frontpage_importance_score(item))
        observed = _story_timestamp(
            item,
            "evidenceObservedAt", "evidence_observed_at", "observed_at",
            "detectedAt", "detected_at", "publishedAt", "published_at",
        )
        observed_at = _parse_utc(observed)
        age_hours = max(0.0, (now - observed_at).total_seconds() / 3600) if observed_at else 72.0
        freshness = max(0.0, 1.0 - min(age_hours, 72.0) / 72.0)
        maxima["activity"] = max(maxima["activity"], math.log1p(activity))
        maxima["liquidity"] = max(maxima["liquidity"], math.log1p(liquidity))
        maxima["movement"] = max(maxima["movement"], movement)
        maxima["relevance"] = max(maxima["relevance"], relevance)
        prepared.append((item, activity, liquidity, movement, relevance, freshness, observed or ""))

    ranked: list[dict[str, Any]] = []
    for item, activity, liquidity, movement, relevance, freshness, observed in prepared:
        activity_norm = math.log1p(activity) / maxima["activity"] if maxima["activity"] else 0.0
        liquidity_norm = math.log1p(liquidity) / maxima["liquidity"] if maxima["liquidity"] else 0.0
        movement_norm = movement / maxima["movement"] if maxima["movement"] else 0.0
        relevance_norm = relevance / maxima["relevance"] if maxima["relevance"] else 0.0
        if top_story:
            market_quality = 30.0 * activity_norm + 20.0 * liquidity_norm
            editorial_quality = 25.0 * movement_norm + 20.0 * relevance_norm + 5.0 * freshness
        else:
            market_quality = 35.0 * activity_norm + 15.0 * liquidity_norm
            editorial_quality = 22.0 * movement_norm + 18.0 * relevance_norm + 10.0 * freshness
        boost = 1.30 if _is_political_story(item) else 1.0
        market_quality = min(50.0, market_quality * boost)
        editorial_quality = min(50.0, editorial_quality * boost)
        scored = dict(item)
        scored["politicalBoost"] = boost
        scored["marketQualityRank"] = round(market_quality, 4)
        scored["editorialQualityRank"] = round(editorial_quality, 4)
        if top_story:
            scored["topStoryRank"] = round(market_quality + editorial_quality, 4)
            scored["topStoryVolumeRank"] = round(market_quality, 4)
            scored["topStoryFreshnessRank"] = round(editorial_quality, 4)
            scored["topStoryRankObservedAt"] = observed
        else:
            # Preserve public payload compatibility while exposing honest names
            # above for the richer market/editorial ranking contract.
            scored["displayRank"] = round(market_quality + editorial_quality, 4)
            scored["volumeRank"] = round(market_quality, 4)
            scored["freshnessRank"] = round(editorial_quality, 4)
            scored["rankObservedAt"] = observed
        ranked.append(scored)
    score_key = "topStoryRank" if top_story else "displayRank"
    market_key = "topStoryVolumeRank" if top_story else "volumeRank"
    editorial_key = "topStoryFreshnessRank" if top_story else "freshnessRank"
    observed_key = "topStoryRankObservedAt" if top_story else "rankObservedAt"
    return sorted(
        ranked,
        key=lambda item: (
            float(item.get(score_key) or 0),
            float(item.get(market_key) or 0),
            float(item.get(editorial_key) or 0),
            str(item.get(observed_key) or ""),
            str(item.get("marketId") or item.get("market_id") or ""),
        ),
        reverse=True,
    )


def _freshness_volume_rank(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compatibility entry point for the richer homepage story ranking."""
    return _editorial_rank(items)


def _top_story_rank(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank the already-qualified 1h/6h/24h Top Story pool."""
    return _editorial_rank(items, top_story=True)


def _editorial_track_override(item: dict[str, Any]) -> bool:
    """Allow a few high-value track_only rows onto public surfaces.

    Track-only is normally respected. This override exists for PMN's owner rule:
    Hermes must not bury clearly important, liquid, readable stories because a
    conservative upstream route left them in track_only.
    """
    if _route_for_item(item) != "track_only":
        return False
    if _is_excluded_public_editorial_topic(item):
        return False
    if not _is_public_launch_item(item):
        return False
    previous = item.get("previous_probability", item.get("previousProbability"))
    if previous is None or _delta_for_item(item) < 8:
        return False
    try:
        prob = float(item.get("probability", item.get("current_probability")) or 0)
        prev = float(previous)
    except (TypeError, ValueError):
        return False
    if not (0 <= prob <= 100 and 0 <= prev <= 100):
        return False
    return _frontpage_importance_score(item) >= 150


def _route_for_item(item: dict[str, Any]) -> str | None:
    route = item.get("route")
    if route:
        return str(route)
    decision = item.get("decision_json")
    if isinstance(decision, str) and decision.strip().startswith("{"):
        try:
            parsed = json.loads(decision)
        except json.JSONDecodeError:
            parsed = {}
        if isinstance(parsed, dict) and parsed.get("route"):
            return str(parsed["route"])
    return None


def _decision_obj(item: dict[str, Any]) -> dict[str, Any]:
    decision = item.get("decision_json")
    if isinstance(decision, dict):
        return decision
    if isinstance(decision, str) and decision.strip().startswith("{"):
        try:
            parsed = json.loads(decision)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _delta_for_item(item: dict[str, Any]) -> float:
    try:
        return abs(float(item.get("delta_points", item.get("deltaPoints")) or 0))
    except (TypeError, ValueError):
        return 0.0


def _passes_owner_window_threshold(item: dict[str, Any]) -> bool:
    """True only for owner-approved 1h/6h/24h/7d/30d movement thresholds."""
    window = str(item.get("window") or item.get("dominant_window") or "").lower()
    gate = WINDOW_GATES.get(window)
    if gate is None:
        return False
    return _delta_for_item(item) >= gate.public_delta


def _is_public_reset_signal(item: dict[str, Any]) -> bool:
    """Hard-reset gate for every public frontend refresh.

    A refresh rebuilds the public website from current qualifying movement
    signals. Routing labels may rank/place rows, but they must not suppress a
    market that clears the owner movement + volume + liquidity contract.
    """
    # This is also applied to retained lifecycle inventory. Otherwise a topic
    # that was allowed by an older release can survive indefinitely despite a
    # newer public-editorial exclusion.
    if _is_excluded_public_editorial_topic(item):
        return False
    if not _is_public_launch_item(item):
        return False
    try:
        prob = float(item.get("probability", item.get("current_probability")))
    except (TypeError, ValueError):
        return False
    # Values below 0.5 or at/above 99.5 render as 0%/100% in the browser and
    # read like settled results. Keep them in storage, but never publish them
    # as forward-looking intelligence.
    if not (0.5 <= prob < 99.5):
        return False
    # Public eligibility is the owner movement contract: official-window delta
    # plus BOTH volume and liquidity, but the market must still be current and
    # carry current active-market evidence. Probability extremes are allowed
    # when the market remains open and the owner money/movement contract passes.
    lifecycle_action = str(
        item.get("lifecycleAction") or item.get("lifecycle_action") or ""
    ).strip()
    lifecycle_retained = bool(
        item.get("lifecycleRetained")
        or item.get("lifecycle_retained")
        or (lifecycle_action and lifecycle_action != "publish_new")
    )
    current_gate = is_public_market_retainable if lifecycle_retained else is_public_current_market
    if not current_gate(item, allow_near_settled=True):
        return False
    evidence_max_age = PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS
    if lifecycle_retained:
        evidence_max_age = max(evidence_max_age, story_memory_ttl_hours(item))
    if not _has_fresh_public_movement_evidence(item, max_age_hours=evidence_max_age):
        return False
    # Retained inventory already passed the entry movement and activity gates
    # when it was published. Keep it on its lifecycle shelf while the market
    # and evidence remain current; separate expiry and safety rules retire it.
    if lifecycle_retained:
        return True
    previous = item.get("previous_probability", item.get("previousProbability"))
    if previous is not None:
        if not _passes_owner_window_threshold(item):
            return False
        if not _public_story_activity_ok(item):
            return False
        try:
            prev = float(previous)
        except (TypeError, ValueError):
            return False
        if not (0 <= prev <= 100):
            return False
        return True
    return False


def _is_public_homepage_item(item: dict[str, Any]) -> bool:
    return _is_public_reset_signal(item)


def _is_general_public_story(item: dict[str, Any] | None) -> bool:
    """Keep non-editorial categories out of general public story surfaces."""
    if not item:
        return False
    return not (
        _is_asset_price_editorial_item(item)
        or not is_editorial_public_market(item)
    )


def _is_existing_asset_prediction(item: dict[str, Any] | None) -> bool:
    """Recognize a normalized Asset Price Odds row without reopening news shelves.

    The final public sanitizer receives already-rendered asset rows. Their display
    headline is intentionally shorter than the original market question, so the
    decision must be verified against ``sourceContract`` rather than headline
    text alone. This preserves the dedicated crypto rail while crypto stays out
    of every general-story surface.
    """
    if not isinstance(item, dict):
        return False
    if str(item.get("window") or "").lower() not in OFFICIAL_PUBLIC_WINDOWS:
        return False
    if not str(item.get("asset") or item.get("assetLabel") or "").strip():
        return False
    source_url = item.get("sourceUrl") or item.get("source_url") or item.get("url")
    if not _valid_public_url(source_url):
        return False
    source_contract = str(
        item.get("sourceContract")
        or item.get("question")
        or item.get("marketQuestion")
        or ""
    ).strip()
    if not source_contract:
        return False
    return _is_asset_pricing_item({
        **item,
        "question": source_contract,
        "marketQuestion": source_contract,
        "headline": source_contract,
    })


def _is_public_frontend_item(item: dict[str, Any] | None) -> bool:
    if not item:
        return False
    expires_at = _parse_utc(item.get("expires_at") or item.get("expiresAt"))
    if expires_at and expires_at <= datetime.now(timezone.utc):
        return False
    return _is_public_reset_signal(item)


def _frontend_expiry_at(story: dict[str, Any], published_at: Any) -> str | None:
    """Provide an explicit lifecycle clock for every visible card.

    Story-backed rows already carry the newsroom clock. Belief-shift rows can
    be published directly from fresh evidence, so derive the same window TTL
    from their current observation rather than leaving a static release with no
    expiry boundary.
    """
    explicit = story.get("expires_at") or story.get("expiresAt")
    if explicit:
        return str(explicit)
    window = str(story.get("story_window") or story.get("storyWindow") or story.get("window") or "").lower()
    if window not in OFFICIAL_PUBLIC_WINDOWS:
        return None
    anchor = _parse_utc(
        story.get("last_requalified_at")
        or story.get("lastRequalifiedAt")
        or story.get("evidence_observed_at")
        or story.get("observed_at")
        or story.get("updated_at")
        or published_at
    )
    if not anchor:
        return None
    ttl_hours = story_memory_ttl_hours({**story, "window": window})
    return (anchor + timedelta(hours=ttl_hours)).isoformat().replace("+00:00", "Z")


def _public_item_identity(item: dict[str, Any]) -> str:
    """Dedupe only true same-market/same-window rows, not whole clusters/events."""
    window = str(item.get("window") or item.get("dominant_window") or "").lower()
    for key in ("marketId", "market_id", "signalId", "signal_id", "sourceUrl", "source_url", "url", "slug"):
        value = item.get(key)
        if value:
            base = str(value).strip().lower()
            return f"{base}:{window}" if window else base
    return str(item.get("headline") or "").strip().lower()


_PUBLIC_MARKET_IDENTITY_KEYS = (
    "marketId", "market_id", "sourceUrl", "source_url", "url", "slug",
    "surfaceDedupeKey",
)


def _normalize_public_market_identity(value: Any) -> str:
    identity = str(value or "").strip().lower()
    if identity.startswith(("http://", "https://")):
        identity = re.sub(r"[?#].*$", "", identity).rstrip("/")
    return identity


def _public_market_identity_aliases(item: dict[str, Any]) -> set[str]:
    """Return exact-contract aliases carried by one public payload row."""
    return {
        identity
        for key in _PUBLIC_MARKET_IDENTITY_KEYS
        if (identity := _normalize_public_market_identity(item.get(key)))
    }


def _public_market_identity(item: dict[str, Any]) -> str:
    """Dedupe homepage cards by contract/event, regardless of movement window."""
    for key in _PUBLIC_MARKET_IDENTITY_KEYS:
        value = item.get(key)
        if value:
            return _normalize_public_market_identity(value)
    return str(item.get("headline") or "").strip().lower()


def _dedupe_homepage_cards(items: list[dict[str, Any]], used: set[str] | None = None, limit: int | None = None) -> list[dict[str, Any]]:
    used = used if used is not None else set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = _public_market_identity(item)
        if not key or key in used:
            continue
        used.add(key)
        out.append(item)
        if limit is not None and len(out) >= limit:
            break
    return out


def _dedupe_surface(items: list[dict[str, Any]], used: set[str], limit: int | None = None) -> list[dict[str, Any]]:
    """Keep only exact row duplicates out of public surfaces."""
    out: list[dict[str, Any]] = []
    for item in items:
        key = _public_item_identity(item)
        if not key or key in used:
            continue
        used.add(key)
        out.append(item)
        if limit is not None and len(out) >= limit:
            break
    return out


def _asset_thesis_label(item: dict[str, Any], asset: str) -> str:
    text = f"{item.get('headline') or ''} {item.get('question') or ''} {item.get('marketQuestion') or ''}".lower()
    if "largest company" in text or "market cap" in text:
        return "Market-cap lead"
    if "all-time high" in text or "ath" in text:
        return "High watch"
    if "above" in text or "touch" in text or re.search(r"\$\d", text):
        return "Price target"
    if "below" in text or "drop" in text or "dip" in text:
        return "Downside risk"
    if "etf" in text:
        return "ETF risk"
    return f"{asset} odds"


def _market_text(item: dict[str, Any]) -> str:
    return f"{item.get('question') or ''} {item.get('marketQuestion') or ''} {item.get('headline') or ''}".strip()


def _contract_text(item: dict[str, Any]) -> str:
    text = f"{item.get('question') or ''} {item.get('marketQuestion') or ''}".strip()
    return text or str(item.get("headline") or "").strip()


def _public_category_text(item: dict[str, Any]) -> str:
    """Return all user-facing and source text used for public taxonomy checks.

    Contract parsing intentionally stays narrow for asset-price detection. Public
    routing must also inspect generated card copy because editorial text can make
    an otherwise stale source category explicitly crypto-related.
    """
    return " ".join(
        str(item.get(key) or "")
        for key in (
            "question",
            "marketQuestion",
            "headline",
            "cardHeadline",
            "storyHeadline",
            "eventTitle",
            "slug",
            "marketId",
        )
    ).strip()


def _target_text(text: str) -> str | None:
    range_match = re.search(r"between\s+\$([0-9]+(?:,[0-9]{3})*(?:\.\d+)?)(k|m|b|t)?\s+and\s+\$([0-9]+(?:,[0-9]{3})*(?:\.\d+)?)(k|m|b|t)?", text, flags=re.I)
    if range_match:
        left = f"${range_match.group(1)}{(range_match.group(2) or '').upper()}"
        right = f"${range_match.group(3)}{(range_match.group(4) or '').upper()}"
        return f"{left}-{right}"
    match = re.search(r"\$([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)(k|m|b|t)?", text, flags=re.I)
    if match:
        amount = match.group(1)
        suffix = (match.group(2) or "").upper()
        try:
            value = float(amount.replace(",", ""))
        except ValueError:
            return f"${amount}{suffix}"
        if value >= 1000 and not suffix:
            compact = value / 1000
            return f"${compact:g}K"
        return f"${amount}{suffix}"
    # Index contracts on Polymarket are often written without a dollar sign,
    # e.g. S&P 500 above 6,500 in June 2026.
    if re.search(r"\b(s&p|spx|s\s*&\s*p)\b", text, flags=re.I):
        idx = re.search(r"\b([4-8],[0-9]{3}|[4-8][0-9]{3})\b", text)
        if idx:
            return idx.group(1)
    return None


def _asset_symbol_and_target(item: dict[str, Any]) -> tuple[str | None, str | None, str]:
    text = _contract_text(item)
    lower = text.lower()
    asset = None
    symbol_map = {
        "Bitcoin": "BTC",
        "Ethereum": "ETH",
        "Solana": "SOL",
        "XRP": "XRP",
        "Dogecoin": "DOGE",
        "BNB": "BNB",
        "WTI Crude": "WTI",
        "Gold": "Gold",
        "Silver": "Silver",
        "Natural Gas": "NatGas",
        "S&P 500": "S&P 500",
        "OpenAI": "OpenAI",
        "Anthropic": "Anthropic",
        "Nvidia": "NVDA",
        "Tesla": "TSLA",
        "Apple": "AAPL",
        "Alphabet": "GOOGL",
        "Microsoft": "MSFT",
        "Meta": "META",
        "Amazon": "AMZN",
        "Airbnb": "ABNB",
        "MicroStrategy": "MSTR",
        "Hyperliquid": "HYPE",
    }
    if "fed" in lower or "rate cut" in lower or "interest rate" in lower or "rate path" in lower:
        return "Fed", None, text
    for label, keywords in ASSET_KEYWORDS:
        if any(keyword in lower for keyword in keywords):
            asset = label
            break
    return symbol_map.get(asset or ""), _target_text(text), text


def _asset_direction(text: str) -> str:
    lower = text.lower()
    if any(word in lower for word in ["below", "under", "dip", "drop", "downside"]):
        return "below"
    if any(word in lower for word in ["above", "over", "reach", "hit", "touch"]):
        return "above"
    return "target"


def _asset_public_label(item: dict[str, Any]) -> str:
    symbol, target, text = _asset_symbol_and_target(item)
    if not symbol:
        return str(item.get("shortLabel") or item.get("asset") or "Asset")
    lower = text.lower()
    direction = _asset_direction(text)
    if target:
        if "market cap" in lower or "valuation" in lower:
            return f"{symbol} valuation {target}"
        if direction == "below":
            return f"{symbol} below {target}"
        return f"{symbol} to {target}"
    if "market cap" in lower or "valuation" in lower:
        return f"{symbol} valuation odds"
    if symbol == "Fed":
        return "Fed rate-path odds"
    return f"{symbol} price odds"


def _asset_public_context(item: dict[str, Any]) -> str:
    _, _, text = _asset_symbol_and_target(item)
    lower = text.lower()
    direction = _asset_direction(text)
    if "market cap" in lower or "valuation" in lower:
        base = "Valuation band"
    elif "fed" in lower or "rate cut" in lower or "interest rate" in lower or "rate path" in lower:
        base = "Rate-path risk"
    elif direction == "below":
        base = "Downside risk"
    elif direction == "above":
        base = "Upside target"
    elif "oil" in lower or "crude" in lower or "wti" in lower:
        base = "Oil price risk"
    elif "gold" in lower or "silver" in lower:
        base = "Metals price risk"
    elif "natural gas" in lower or "henry hub" in lower:
        base = "Natural-gas price risk"
    elif "s&p" in lower or "spx" in lower:
        base = "Index target"
    else:
        base = "Price target"
    if _is_month_end_asset_item(item):
        return f"Month-end · {base}"
    return base


def _move_verb(delta: Any) -> str:
    try:
        value = float(delta or 0)
    except (TypeError, ValueError):
        value = 0.0
    magnitude = abs(value)
    if value >= 0:
        if magnitude >= 25:
            return "surge"
        if magnitude >= 12:
            return "jump"
        return "rise"
    if magnitude >= 25:
        return "collapse"
    if magnitude >= 12:
        return "slide"
    return "fall"


def _ticker_branch(item: dict[str, Any]) -> str:
    branch = str(item.get("branchLabel") or item.get("shortLabel") or "").strip()
    if branch and len(branch) <= 34 and not re.search(r"^\d+(?:\.\d+)?$", branch):
        return branch
    question = str(item.get("question") or item.get("marketQuestion") or item.get("headline") or "")
    patterns = [
        r"Will\s+(.+?)\s+advance from",
        r"Will\s+Donald Trump visit\s+(.+?)\s+in",
        r"Will\s+(.+?)\s+leave the Trump administration",
        r"Will\s+(.+?)\s+win the",
        r"Will\s+(.+?)\s+be acquired",
        r"Will\s+(.+?)\s+close .+ acquisition",
        r"Will\s+(.+?)\s+IPO",
        r"Will\s+(.+?)\s+step down",
        r"Will\s+(.+?)\s+be the (?:Democratic|Republican)\s+nominee",
        r"Will\s+(.+?)\s+strike",
    ]
    for pattern in patterns:
        match = re.search(pattern, question, flags=re.I)
        if match:
            return match.group(1).strip()
    return ""


def _company_subject(item: dict[str, Any]) -> str:
    question = str(item.get("question") or item.get("marketQuestion") or item.get("headline") or "").strip()
    lower = question.lower()
    if "openai" in lower and ("ipo" in lower or "market cap" in lower):
        return "OpenAI"
    if "spacex" in lower and ("ipo" in lower or "market cap" in lower):
        return "SpaceX"
    if "anthropic" in lower and ("ipo" in lower or "market cap" in lower):
        return "Anthropic"
    patterns = [
        r"Will\s+(.+?)\s+IPO\b",
        r"^(.+?)\s+IPO\b",
        r"Will\s+(.+?)['’]s market cap\b",
        r"^(.+?)['’]s market cap\b",
        r"^(.+?)\s+FDV\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, question, flags=re.I)
        if match:
            return match.group(1).strip()
    if "spacex" in question.lower():
        return "SpaceX"
    return ""


def _ticker_move_suffix(item: dict[str, Any]) -> str:
    prev = item.get("previousProbability", item.get("previous_probability"))
    prob = item.get("probability", item.get("current_probability"))
    window = item.get("window") or "latest"
    try:
        return f"{float(prev):.0f}%→{float(prob):.0f}% over {window}"
    except (TypeError, ValueError):
        return f"{window} move"


def _ticker_label(item: dict[str, Any]) -> str:
    verb = _move_verb(item.get("deltaPoints") or item.get("delta_points"))
    text = _market_text(item)
    lower = text.lower()
    branch = _ticker_branch(item)
    event = str(item.get("eventLabel") or item.get("clusterLabel") or "").strip()
    subject = _company_subject(item)

    if "donald trump visit" in lower:
        place = branch or "Trump visit"
        return f"{place} visit odds {verb}"
    if "how many different countries will israel strike" in lower or ("israel strike" in lower and "countries" in lower):
        return f"Israel multi-country strike odds {verb}"
    if "advance from" in lower and "california governor" in lower:
        return f"{branch or 'California primary'} odds {verb}"
    if "leave the trump administration" in lower:
        return f"{branch or 'Trump admin exit'} exit odds {verb}"
    if "pizza hut" in lower and "acquired" in lower:
        return f"Pizza Hut acquisition odds {verb}"
    if "acquisition" in lower and branch:
        return f"{branch} deal odds {verb}"
    if "afa president" in lower:
        return f"AFA president exit odds {verb}"
    if "next prime minister of israel" in lower:
        return f"{branch or 'Israel PM'} PM odds {verb}"
    if "step down from the senate" in lower or "resign from the senate" in lower:
        return f"{branch or 'Senate resignation'} resignation odds {verb}"
    if "fdv" in lower and subject:
        return f"{subject} FDV odds {verb}"
    if "fed" in lower and ("rate" in lower or "policy" in lower):
        if "hike" in lower or "raise" in lower:
            return f"Fed rate-hike odds {verb}"
        if "cut" in lower:
            return f"Fed rate-cut odds {verb}"
        return f"Fed policy-rate odds {verb}"
    if "iran" in lower and "nuclear" in lower:
        return f"Iran nuclear-deal odds {verb}"
    if "iran" in lower and ("invade" in lower or "invasion" in lower):
        return f"U.S.-Iran invasion risk {verb}"
    if "nominee" in lower and branch:
        return f"{branch} nomination odds {verb}"
    if ("ipo" in lower or "market cap" in lower) and subject:
        if "market cap" in lower:
            return f"{subject} IPO value odds {verb}"
        return f"{subject} IPO odds {verb}"
    if "colombian presidential" in lower and "1st round" in lower:
        return f"Colombia first-round odds {verb}"
    if "colombian presidential" in lower:
        return f"Colombia president odds {verb}"
    if "maine senate" in lower:
        party = "GOP" if "republican" in lower else "Democratic" if "democrat" in lower else "Senate"
        return f"Maine Senate {party} odds {verb}"
    if branch and re.search(r"election|primary|governor|senate|mayor|presidential", lower):
        return f"{branch} odds {verb}"
    if event and event.lower() not in {"market", "misc", "misc / will", "misc / will the"} and not event.lower().startswith(("who will", "which countries", "election odds")):
        return f"{event} {verb}"
    cleaned = re.sub(r"^Will\s+", "", text, flags=re.I).rstrip("?")
    cleaned = re.sub(r"\s+in\s+20\d{2}.*$", "", cleaned)
    words = [w for w in re.split(r"\s+", cleaned) if w.lower() not in {"the", "a", "an", "will", "be", "by", "before"}]
    return f"{' '.join(words[:4]) or 'Market'} {verb}"


def _ticker_context(item: dict[str, Any]) -> str:
    prev = item.get("previousProbability")
    prob = item.get("probability")
    window = item.get("window") or "latest"
    delta = item.get("deltaPoints") or item.get("delta_points")
    try:
        prev_f = float(prev)
        prob_f = float(prob)
    except (TypeError, ValueError):
        return f"{window} move"
    delta_text = ""
    try:
        delta_f = float(delta or (prob_f - prev_f))
        sign = "+" if delta_f > 0 else ""
        delta_text = f" ({sign}{delta_f:.0f} pts)"
    except (TypeError, ValueError):
        pass
    if prev is not None and prob is not None:
        return f"{prev_f:.0f}% → {prob_f:.0f}%{delta_text} · {window}"
    return f"{window} move"


def _bounded_surface_label(value: Any, *, max_words: int = 8, max_chars: int = 64) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip().rstrip("?.")
    words = text.split()
    if len(words) > max_words:
        words = words[:max_words]
    text = " ".join(words)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,:;-")
    # A public label must never end on a dangling connective or auxiliary:
    # truncation may not leave "...remains a long shot to" on the live tape.
    words = text.split()
    while len(words) > 3 and words[-1].lower().rstrip(" ,:;-") in _LABEL_DANGLING_WORDS:
        words.pop()
    text = " ".join(words).rstrip(" ,:;-")
    return text or "Market odds move"


def _surface_key(item: dict[str, Any]) -> str:
    """Return a surface dedupe key that is unique per public market, not per event.

    Event-level keys collapse sibling markets (e.g., National Rally candidate
    markets for Marine Le Pen and Jordan Bardella) into one identity. That
    triggers the public QA duplicate gate while leaving the actual homepage
    rows undeduped. Always include a market-specific slug so sibling markets
    from the same event are distinct public surface items.
    """
    market_part = str(item.get("marketSlug") or item.get("slug") or item.get("marketId") or item.get("signalId") or "market").lower()
    if _is_asset_pricing_item(item):
        symbol, target, text = _asset_symbol_and_target(item)
        return f"asset:{symbol or 'asset'}:{_asset_direction(text)}:{target or market_part}".lower()
    text = _market_text(item).lower()
    branch = _ticker_branch(item).lower()
    if "donald trump visit" in text:
        return f"world:trump-visit:{branch}:{market_part}"
    if "leave the trump administration" in text:
        return f"politics:admin-exit:{branch}:{market_part}"
    if re.search(r"election|primary|governor|senate|mayor|presidential", text):
        return f"politics:{item.get('eventSlug') or item.get('clusterKey') or item.get('slug')}:{branch}:{market_part}".lower()
    if item.get("eventRoute") == "finance_section":
        return f"finance:{item.get('eventSlug') or item.get('clusterKey') or item.get('slug')}:{branch}:{market_part}".lower()
    return str(item.get("dedupeKey") or item.get("clusterKey") or item.get("slug") or item.get("signalId") or "").lower()


def _is_rail_window(item: dict[str, Any]) -> bool:
    return str(item.get("window") or "").lower() in RAIL_WINDOWS


def _is_top_story_item(item: dict[str, Any] | None) -> bool:
    headline = str((item or {}).get("headline") or "").strip()
    return (
        bool(item)
        and str(item.get("window") or "").lower() in TOP_STORY_WINDOWS
        and _is_public_homepage_item(item)
        and _is_general_public_story(item)
        and bool(headline)
        and not headline.endswith("?")
    )


def _top_story_market_strength(item: dict[str, Any]) -> tuple[float, float]:
    """Return the verified repricing and relevant volume used by the hero gate."""
    delta = abs(_as_float(item.get("deltaPoints", item.get("delta_points"))))
    volume = max(
        _as_float(item.get("relevantVolume")),
        _as_float(item.get("volumeWindowRaw", item.get("volume_window"))),
        _as_float(item.get("volumeRaw", item.get("volume_24h"))),
    )
    return delta, volume


def _raw_rank_volume(item: dict[str, Any]) -> float:
    try:
        return max(0.0, float(item.get("relevantVolume") or item.get("volumeWindowRaw") or item.get("volumeRaw") or item.get("volume_24h") or 0))
    except (TypeError, ValueError):
        return 0.0


def _relative_rank_activity(item: dict[str, Any]) -> float:
    """Return a source-relative ranking measure for a mixed-venue pool.

    Raw Kalshi contracts and Polymarket USD are deliberately never compared.
    Both values are normalized against their own public evidence floors.
    """
    existing = _as_float(item.get("sourceRelativeQuality") or item.get("source_relative_quality"))
    if existing > 0:
        return existing
    if _source_key(item.get("source")) == "kalshi":
        contracts = max(_as_float(item.get("activityValue")), _as_float(item.get("activity_value")))
        depth = max(_as_float(item.get("bookDepthRaw")), _as_float(item.get("top_of_book_depth_dollars")))
        return min(10.0, (contracts / 500.0) + (depth / 1_000.0))
    volume, liquidity = _money_pair_for_item(item)
    return min(10.0, (volume / 10_000.0) + (liquidity / 1_000.0))


def _top_story_strength_passes(item: dict[str, Any]) -> bool:
    delta, volume = _top_story_market_strength(item)
    if _source_key(item.get("source")) == "kalshi":
        contracts = max(_as_float(item.get("activityValue")), _as_float(item.get("activity_value")))
        depth = max(_as_float(item.get("bookDepthRaw")), _as_float(item.get("top_of_book_depth_dollars")))
        return delta >= TOP_STORY_MIN_DELTA_POINTS and contracts >= 1_000 and depth >= 2_000
    return delta >= TOP_STORY_MIN_DELTA_POINTS and volume >= TOP_STORY_MIN_VOLUME


def _top_story_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [
        item
        for item in _unique_frontend_items(items)
        if (
            _is_top_story_item(item)
            and _frontpage_importance_score(item) > -1000
            and _top_story_strength_passes(item)
        )
    ]
    return _top_story_rank(rows)


def _top_story_fallback_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return an honest non-crypto hero when no item clears the strict gate.

    The hero must not become an empty-state merely because the strict 20-point /
    $100k gate has no qualifying row.  Prefer the first ranked 24h story, then
    the remaining approved short-window inventory.  This does not fabricate a
    signal or relax lifecycle/public-market validation.
    """
    rows = [
        item
        for item in _unique_frontend_items(items)
        if _is_top_story_item(item) and _frontpage_importance_score(item) > -1000
    ]
    day_rows = _freshness_volume_rank([item for item in rows if str(item.get("window") or "").lower() == "24h"])
    if day_rows:
        return day_rows
    return _freshness_volume_rank(rows)


def _is_month_end_asset_item(item: dict[str, Any], *, allow_current_snapshot_deadline: bool = False) -> bool:
    text = _contract_text(item).lower()
    if "market cap" in text or "valuation" in text or "fdv" in text:
        return False
    if any(term in text for term in ["ipo day", "before 2027", "december 31", "2027", "2028"]):
        return False
    deadline = effective_deadline_at(item)
    if deadline is None:
        return False
    now = datetime.now(timezone.utc)
    deadline_index = deadline.year * 12 + deadline.month
    month_index = now.year * 12 + now.month
    deadline_is_month_end = deadline.day == calendar.monthrange(deadline.year, deadline.month)[1]
    if not deadline_is_month_end:
        return False
    # Published movement rows must describe this calendar month's close. Live
    # snapshot candidates may prepare the immediately following month when the
    # current month no longer has enough tradable contracts.
    allowed_months = {month_index, month_index + 1} if allow_current_snapshot_deadline else {month_index}
    if deadline_index not in allowed_months:
        return False
    return any(term in text for term in ["hit", "reach", "above", "below", "over", "under", "less than", "between", "dip", "drop", "touch"])


def _asset_key(item: dict[str, Any], asset: str) -> str:
    text = _contract_text(item).lower()
    target = re.search(r"\$([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)(k|m|b)?", text)
    if target:
        direction = "below" if any(w in text for w in ["below", "dip", "drop", "under"]) else "above"
        return f"{asset}:{direction}:{target.group(0)}"
    return f"{asset}:{item.get('slug') or item.get('signalId') or item.get('headline')}"


def _previous_lead_identity() -> set[str]:
    try:
        path = _frontend_v2_dir() / "home.json"
        if not path.exists():
            return set()
        payload = json.loads(path.read_text())
        lead = payload.get("lead") if isinstance(payload, dict) else None
        if not isinstance(lead, dict):
            return set()
        return {
            str(value)
            for value in (
                lead.get("slug"),
                lead.get("marketId"),
                lead.get("eventSlug"),
                lead.get("clusterKey"),
                lead.get("surfaceDedupeKey"),
            )
            if value
        }
    except Exception:
        return set()


def _is_repeated_lead(item: dict[str, Any] | None, identities: set[str]) -> bool:
    if not item or not identities:
        return False
    values = {
        str(value)
        for value in (
            item.get("slug"),
            item.get("marketId"),
            item.get("eventSlug"),
            item.get("clusterKey"),
            item.get("surfaceDedupeKey"),
        )
        if value
    }
    return bool(values & identities)


def _sanitize_public_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Last-mile public website gate before writing frontend JSON.

    This is intentionally defensive: even if an upstream publisher path hands in
    unapproved source rows, first reads, impossible probabilities, or stale tracked rows,
    the launch website payload is rebuilt from the allowed public item set.

    Stale-evidence quarantine: fast movement surfaces (lead, breaking, trending,
    signals) assert "this is moving now" and always use the 2-hour evidence contract.
    Retained long-window stories may remain in their editorial sections under longer
    lifecycle rules, but must not present 14-hour-old evidence as a fresh movement.
    """
    payload = dict(payload)
    stale_omissions: list[dict[str, Any]] = []

    # Quarantine stale evidence from fast movement surfaces before general sanitization.
    # Long-window shelves keep their own retention rules; this gate only governs
    # lead/breaking/trending/signals.
    if payload.get("lead") and not _is_fresh_fast_movement_row(payload["lead"]):
        stale_omissions.append(_fast_movement_omission(payload["lead"], "lead"))
        payload["lead"] = None

    for surface in ("breaking", "trending", "signals"):
        rows = payload.get(surface, [])
        if isinstance(rows, list):
            payload[surface] = _partition_fast_movement_rows(rows, surface, stale_omissions)

    incoming_window_items = []
    for rows in (payload.get("windowSections") or {}).values():
        if isinstance(rows, list):
            incoming_window_items.extend([x for x in rows if isinstance(x, dict)])
    current_signal_items = _unique_frontend_items([
        x for x in payload.get("signals", [])
        if _is_public_frontend_item(x) and _is_general_public_story(x)
    ])
    all_items = _unique_frontend_items([
        x for x in (current_signal_items + incoming_window_items)
        if _is_public_frontend_item(x)
    ])
    homepage_items = [
        x for x in payload.get("trending", [])
        if _is_public_frontend_item(x) and _is_public_homepage_item(x) and _is_general_public_story(x)
    ]
    breaking_items = [
        x for x in payload.get("breaking", [])
        if _is_public_frontend_item(x) and _is_public_homepage_item(x) and _is_general_public_story(x)
    ]
    fallback_homepage_pool = sorted(
        [x for x in current_signal_items if _is_public_homepage_item(x) and _is_general_public_story(x)],
        key=_frontpage_importance_score,
        reverse=True,
    )
    fallback_breaking_pool = sorted(
        [
            x for x in current_signal_items
            if _is_public_homepage_item(x) and _is_general_public_story(x)
            and str(x.get("window") or "").lower() in RAIL_WINDOWS
        ],
        key=lambda x: (
            _frontpage_importance_score(x),
            abs(float(x.get("deltaPoints") or 0)),
            float(x.get("volumeRaw") or 0),
        ),
        reverse=True,
    )

    lead = payload.get("lead") if _is_top_story_item(payload.get("lead")) else None
    # Retained, unexpired 1h/6h/24h stories live in window inventory rather
    # than the current-cycle signal rail. They remain valid Top Story
    # candidates until their lifecycle expires, so include the complete
    # sanitized inventory in the 70/30 volume/freshness ranking.
    top_story_inputs = (
        all_items
        + fallback_homepage_pool
        + fallback_breaking_pool
        + homepage_items
        + breaking_items
    )
    # The lead is a fast movement surface. Retained window inventory is a valid
    # source of hero candidates, but only while its source evidence is current;
    # otherwise a stale retained quote could be re-promoted into the hero after
    # the incoming quarantine pass. Filtering here lets a fresh alternative take
    # the slot instead of emptying the hero.
    top_story_inputs = [
        item for item in top_story_inputs if _is_fresh_fast_movement_row(item)
    ]
    short_homepage_pool = _top_story_candidates(top_story_inputs)
    if not short_homepage_pool:
        short_homepage_pool = _top_story_fallback_candidates(top_story_inputs)
    if short_homepage_pool:
        # Backend ranking is authoritative. A supplied lead may come from an
        # earlier allocation pass and must not keep the hero empty or stale.
        lead = short_homepage_pool[0]
    previous_leads = _previous_lead_identity()
    if lead and _is_repeated_lead(lead, previous_leads):
        current_score = float(lead.get("topStoryRank") or 0)
        for alternative in short_homepage_pool:
            if alternative.get("slug") == lead.get("slug") or _is_repeated_lead(alternative, previous_leads):
                continue
            if float(alternative.get("topStoryRank") or 0) >= current_score - 8:
                lead = alternative
                break
    if lead:
        homepage_items = [x for x in homepage_items if x.get("slug") != lead.get("slug")]

    used: set[str] = set()
    lead_items = _dedupe_surface([lead] if lead else [], used, 1)
    lead = lead_items[0] if lead_items else None
    used_cards = {_public_market_identity(lead)} if lead and _public_market_identity(lead) else set()
    if len(breaking_items) < 8:
        breaking_items = _unique_frontend_items(breaking_items + fallback_breaking_pool)
    breaking_items = sorted(breaking_items, key=_frontpage_importance_score, reverse=True)
    breaking_items = _dedupe_homepage_cards(breaking_items, used_cards, None)
    if len(homepage_items) < 12:
        homepage_items = _unique_frontend_items(homepage_items + fallback_homepage_pool)
    homepage_items = _dedupe_homepage_cards(homepage_items, used_cards, None)

    category_desks: dict[str, list[dict[str, Any]]] = {
        "world": [],
        "macro": [],
        "crypto": [],
        "politics": [],
        "tech": [],
        "sports": [],
        "weird": [],
    }
    for item in homepage_items:
        cat = str(item.get("category") or "").upper()
        if cat == "WORLD":
            category_desks["world"].append(item)
        elif cat in {"MACRO", "ECONOMY", "COMMODITIES"}:
            category_desks["macro"].append(item)
        elif cat == "CRYPTO":
            category_desks["crypto"].append(item)
        elif cat == "POLITICS":
            category_desks["politics"].append(item)
        elif cat == "TECH":
            category_desks["tech"].append(item)
        elif cat == "SPORTS":
            category_desks["sports"].append(item)
        else:
            category_desks["weird"].append(item)

    window_items = _unique_frontend_items([
        x for x in (incoming_window_items + all_items)
        if _is_public_homepage_item(x)
        and _is_general_public_story(x)
    ])
    window_sections = _allocate_unique_window_sections(
        window_items,
        preferred_items=[lead] if lead else [],
    )
    existing_assets = [
        x for x in (payload.get("assetPredictions") or [])
        if _is_existing_asset_prediction(x)
    ]
    asset_predictions = _unique_asset_predictions(_asset_predictions(all_items) + existing_assets)
    # These panels use current-market state, not ordinary movement stories. Keep
    # them isolated so a near-resolved contract never leaks into a window shelf.
    primary_surface_ids = {
        identity
        for identity in (_public_market_identity(lead) if lead else "",)
        if identity
    }
    # The panel and ticker share the same 80-99% certainty contract. Backfill
    # the three-card panel from ticker candidates when Top Story dedupe removes
    # one of its initially selected rows.
    certain_source_rows = _unique_frontend_items(
        list(payload.get("certainNews") or [])
        + list(payload.get("certainTicker") or [])
    )
    certain_news = _select_certain_news(certain_source_rows, excluded=primary_surface_ids)
    certain_news_ids = {
        identity
        for identity in (_public_market_identity(row) for row in certain_news)
        if identity
    }
    certain_ticker = _select_certain_ticker(
        certain_source_rows,
        excluded=primary_surface_ids | certain_news_ids,
    )
    primary_surface_ids.update(certain_news_ids)
    new_markets = _select_new_markets(payload.get("newMarkets") or [], excluded=primary_surface_ids)
    finance_items = _finance_section_items(_unique_frontend_items(
        list(payload.get("financeSection") or []) + all_items
    ))
    source_rows = _normalize_source_health(payload.get("sourceHealth"), all_items)

    # Authoritative fast-movement freshness pass. The surfaces above are rebuilt
    # from several pools (incoming rows, signal rail, retained window inventory),
    # so this is the single choke point that guarantees no stale-evidence row
    # reaches a fast movement surface. windowSections is deliberately untouched:
    # a valid retained 7d/30d story keeps its editorial shelf.
    if lead is not None and not _is_fresh_fast_movement_row(lead):
        stale_omissions.append(_fast_movement_omission(lead, "lead"))
        lead = None
    breaking_items = _partition_fast_movement_rows(
        breaking_items, "breaking", stale_omissions
    )
    homepage_items = _partition_fast_movement_rows(
        homepage_items, "trending", stale_omissions
    )
    current_signal_items = _partition_fast_movement_rows(
        current_signal_items, "signals", stale_omissions
    )

    payload.update({
        "lead": lead,
        "breaking": breaking_items,
        "trending": homepage_items,
        "firstReadings": [],
        "categoryDesks": category_desks,
        "windowSections": window_sections,
        "assetPredictions": asset_predictions,
        "certainNews": certain_news,
        "certainTicker": certain_ticker,
        "newMarkets": new_markets,
        "financeSection": finance_items,
        "sourceHealth": source_rows,
        # Signals are fresh current-cycle moves. Retained stories remain in
        # windowSections, where their shelf-life semantics are explicit.
        "signals": current_signal_items,
    })
    payload["_allocated"] = {
        "hero": [lead] if lead else [],
        "homepage": homepage_items,
        "liveMoves": breaking_items,
        "brief": [],
        "browse": current_signal_items,
        "api": current_signal_items,
        "certainNews": certain_news,
        "newMarkets": new_markets,
    }
    payload["marketTape"] = [
        {"label": "Public signals", "value": len(current_signal_items)},
        {"label": "Homepage stories", "value": (1 if lead else 0) + len(homepage_items)},
        {"label": "Launch source", "value": _launch_source_label(all_items)},
        {"label": "First reads", "value": "Hidden"},
        {"label": "Certain events", "value": len(certain_news)},
        {"label": "New liquid markets", "value": len(new_markets)},
    ]
    # Publish the quarantine ledger so removals are explainable downstream rather
    # than looking like data that silently vanished between cycles.
    if stale_omissions:
        deduped: dict[str, dict[str, Any]] = {}
        for entry in stale_omissions:
            key = f"{entry.get('surface')}:{entry.get('marketId') or entry.get('slug') or entry.get('headline')}"
            deduped.setdefault(key, entry)
        ordered = list(deduped.values())
        payload["_quarantineDiagnostics"] = {
            "staleEvidenceOmitted": len(ordered),
            "staleEvidenceOmissions": ordered[:20],
            "reason": STALE_EVIDENCE_OMISSION_REASON,
            "maxEvidenceAgeHours": float(PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS),
        }
    return payload


def _quarantine_item_scoped_qa_rows(
    payload: dict[str, Any],
    refs: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Remove exact market/window rows identified by deterministic public QA.

    The caller must rerun the complete QA suite afterward; this helper never
    turns a structural/global payload risk into a warning or a pass.
    """
    blocked = [
        {
            "market_key": _normalize_public_market_identity(ref.get("market_key")),
            "item_key": _normalize_public_market_identity(ref.get("item_key")),
            "item_ref": str(ref.get("item_ref") or ""),
            "surface": str(ref.get("surface") or "").strip(),
            "window": str(ref.get("window") or "").strip().lower(),
            "scope": str(ref.get("scope") or "market_window").strip().lower(),
            "reason": str(ref.get("reason") or "item_scoped_public_qa"),
            "headline": ref.get("headline"),
            "aliases": {
                identity
                for identity in (
                    _normalize_public_market_identity(ref.get("market_key")),
                    _normalize_public_market_identity(ref.get("item_key")),
                )
                if identity
            },
            "seed_identities": {
                identity
                for identity in (
                    _normalize_public_market_identity(ref.get("market_key")),
                    _normalize_public_market_identity(ref.get("item_key")),
                )
                if identity
            },
        }
        for ref in refs
        if str(ref.get("market_key") or ref.get("item_key") or "").strip()
    ]
    removed: list[dict[str, Any]] = []

    def collect_aliases(value: Any) -> None:
        if isinstance(value, list):
            for entry in value:
                collect_aliases(entry)
            return
        if not isinstance(value, dict):
            return
        aliases = _public_market_identity_aliases(value)
        headline_identity = _normalize_public_market_identity(value.get("headline"))
        if headline_identity:
            aliases.add(headline_identity)
        for ref in blocked:
            # Expand only from the QA-selected row itself. A shared event URL
            # must not transitively quarantine valid sibling contracts.
            if ref["seed_identities"] & aliases:
                ref["aliases"].update(aliases)
        for entry in value.values():
            collect_aliases(entry)

    collect_aliases(payload)

    def omission(ref: dict[str, Any], entry: dict[str, Any], surface: str) -> dict[str, Any]:
        return {
            key: value for key, value in ref.items()
            if key not in {"aliases", "seed_identities"}
        } | {
            "surface": surface,
            "market_id": entry.get("marketId") or entry.get("market_id"),
            "headline": entry.get("headline") or ref.get("headline"),
        }

    def matched_ref(item: dict[str, Any], path: str) -> dict[str, Any] | None:
        aliases = _public_market_identity_aliases(item)
        strong_aliases: set[str] = set()
        # One canonical contract identifier outranks secondary aliases. This is
        # essential when malformed legacy rows contain a stale slug belonging to
        # another contract on the same event.
        for key in ("marketId", "market_id", "surfaceDedupeKey", "slug"):
            identity = _normalize_public_market_identity(item.get(key))
            if identity:
                strong_aliases.add(identity)
                break
        headline_identity = _normalize_public_market_identity(item.get("headline"))
        if headline_identity:
            aliases.add(headline_identity)
        window = str(item.get("window") or item.get("storyWindow") or "").strip().lower()
        normalized_path = re.sub(r"\[\d+\]", "", path).removeprefix("payload.")
        for ref in blocked:
            # Prefer exact contract identifiers. Expanded URL aliases exist only
            # for internal derivative rows that carry no contract identity; they
            # must not make a valid sibling on the same event URL disappear.
            if strong_aliases:
                identity_matches = bool(strong_aliases & ref["aliases"])
            else:
                identity_matches = bool(aliases & ref["aliases"])
            if not identity_matches:
                continue
            if ref["window"] and window and ref["window"] != window:
                continue
            if ref["scope"] == "surface" and normalized_path != ref["surface"]:
                continue
            return ref
        return None

    def walk(value: Any, path: str, *, allow_drop: bool = True) -> Any:
        if isinstance(value, list):
            rows: list[Any] = []
            for index, entry in enumerate(value):
                if isinstance(entry, dict) and (ref := matched_ref(entry, path)) is not None:
                    removed.append(omission(ref, entry, path))
                    continue
                rows.append(walk(entry, f"{path}[{index}]"))
            return rows
        if isinstance(value, dict):
            if allow_drop and (ref := matched_ref(value, path)) is not None:
                removed.append(omission(ref, value, path))
                return None
            return {
                key: walk(entry, f"{path}.{key}")
                for key, entry in value.items()
            }
        return value

    repaired = walk(payload, "payload", allow_drop=False)
    repaired = _sanitize_public_payload(repaired)
    deduped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in removed:
        key = (
            str(entry.get("item_ref") or entry.get("market_key") or entry.get("item_key") or ""),
            str(entry.get("window") or ""),
            str(entry.get("reason") or ""),
        )
        deduped.setdefault(key, entry)
    omissions = list(deduped.values())
    diagnostics = dict(repaired.get("_quarantineDiagnostics") or {})
    prior_omissions = [
        dict(entry)
        for entry in diagnostics.get("qaItemOmissions") or []
        if isinstance(entry, dict)
    ]
    accumulated: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in [*prior_omissions, *omissions]:
        key = (
            str(entry.get("item_ref") or entry.get("market_key") or entry.get("item_key") or ""),
            str(entry.get("window") or ""),
            str(entry.get("reason") or ""),
        )
        accumulated.setdefault(key, entry)
    all_omissions = list(accumulated.values())
    diagnostics.update({
        "qaItemsOmitted": len(all_omissions),
        "qaItemOmissions": all_omissions[:20],
        "qaReason": "item_scoped_public_qa",
    })
    repaired["_quarantineDiagnostics"] = diagnostics
    return repaired, omissions


def _valid_public_url(value: Any) -> bool:
    url = str(value or "").strip()
    return bool(re.match(r"^(https?://|#)", url, flags=re.I))


def _safe_slug(value: Any) -> str:
    raw = str(value or "story").strip().lower()
    raw = re.sub(r"[^a-z0-9._-]+", "-", raw).strip("-")
    return raw[:160] or "story"


def _polymarket_source_url(item: dict[str, Any]) -> str | None:
    """Return a Polymarket event URL, constructing one from the slug if needed."""
    url = item.get("source_url") or item.get("url") or item.get("sourceUrl")
    if url:
        return url
    if _source_key(item.get("source")) != "polymarket":
        return None
    slug = (
        item.get("eventSlug")
        or item.get("event_slug")
        or item.get("slug")
        or item.get("marketSlug")
        or item.get("market_slug")
        or str(item.get("market_id", "")).replace("polymarket:", "").replace(":", "-")
    )
    if slug and slug != "market":
        return f"https://polymarket.com/event/{slug}"
    return None


def _money(value: Any) -> str:
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return "n/a"
    if n >= 1_000_000_000:
        return f"${n / 1_000_000_000:.1f}B"
    if n >= 1_000_000:
        return f"${n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"${n / 1_000:.0f}K"
    return f"${n:.0f}"


def _signal_line(story: dict[str, Any]) -> str:
    trigger = story.get("trigger_type")
    prob = story.get("probability")
    delta = story.get("delta_points")
    volume = _money(story.get("volume_24h"))
    previous = story.get("previous_probability")
    if trigger == "new_high_volume_market":
        return f"Current market price. {volume} in visible activity gives this board enough attention to monitor."
    if delta is not None and abs(float(delta or 0)) > 0:
        direction = "higher" if float(delta) > 0 else "lower"
        if previous is not None and prob is not None:
            return f"Odds moved from {float(previous):.0f}% to {float(prob):.0f}%, a {abs(float(delta)):.0f}-point repricing over the {story.get('window') or 'latest'} window."
        return f"Odds moved {abs(float(delta)):.0f} points {direction} over the {story.get('window') or 'latest'} window."
    if prob is not None:
        return f"Current market-implied probability is {float(prob):.0f}%. Prediction Market Intel is watching for the next confirming catalyst."
    return "Prediction Market Intel surfaced this because attention and money are concentrating around a defined outcome."


def _why_it_matters(story: dict[str, Any]) -> str:
    category = str(story.get("category") or "").upper()
    cluster = _cluster_label(story.get("cluster_key"))
    question = str(story.get("question") or "").lower()
    if "iran" in question and "peace" in question:
        return "The price shows traders still view a near-term diplomatic breakthrough as unlikely, despite meaningful flow."
    if "hormuz" in question:
        return "Hormuz pricing is a direct read on whether traders expect shipping stress to normalize."
    if "putin" in question:
        return "Leadership-risk markets make Russia succession anxiety visible before it becomes a conventional headline."
    if "election" in question:
        return "Election markets can surface early candidate strength before polls and media coverage converge."
    if "album" in question or "billie eilish" in question or "taylor swift" in question:
        return "Entertainment boards are useful when a slow repricing reveals sustained belief rather than one burst of speculation."
    if category in {"WORLD", "POLITICS"}:
        return f"The {cluster.lower()} story can become headline-relevant before traditional coverage has a clean narrative."
    if category in {"MACRO", "CRYPTO"}:
        return "Market-implied odds can reveal changing expectations around prices, policy, and liquidity-sensitive events."
    if category == "TECH":
        return "Tech contracts can show whether a product, policy, or company narrative is strengthening before broader market consensus settles."
    return "The signal matters because money and probability are concentrating around a clearly defined future outcome."


def _headline_verb(delta: Any) -> str:
    try:
        value = float(delta or 0)
    except (TypeError, ValueError):
        value = 0.0
    magnitude = abs(value)
    if value >= 0:
        if magnitude >= 25:
            return "surge"
        if magnitude >= 12:
            return "jump"
        return "rise"
    if magnitude >= 25:
        return "collapse"
    if magnitude >= 12:
        return "slide"
    return "fall"


_POSITIVE_MOVE_COPY_RE = re.compile(
    r"\b(?:rise[sn]?|rose|climb(?:s|ed)?|gain(?:s|ed)?|"
    r"jump(?:s|ed)?|surge(?:s|d)?|strengthen(?:s|ed)?|advance(?:s|d)?|"
    r"move(?:s|d)? higher)\b",
    re.IGNORECASE,
)
_NEGATIVE_MOVE_COPY_RE = re.compile(
    r"\b(?:decline[sd]?|fall(?:s|en)?|fell|drop(?:s|ped)?|"
    r"slide(?:s|d)?|slip(?:s|ped)?|collapse(?:s|d)?|weaken(?:s|ed)?|"
    r"retreat(?:s|ed)?|lose(?:s|d)? ground|move(?:s|d)? lower)\b",
    re.IGNORECASE,
)
_MARKET_MOVEMENT_NOUN = (
    r"(?:odds?|chances?|probabilit(?:y|ies)|likelihood|expectations?|"
    r"betting\s+interest|market\s+pricing)"
)
_AMBIGUOUS_POSITIVE_MOVE_RE = re.compile(
    rf"(?:\b{_MARKET_MOVEMENT_NOUN}\b[^.!?]{{0,48}}\b(?:increase[sd]?|raise[sd]?)\b|"
    rf"\b(?:increase[sd]?|raise[sd]?)\b[^.!?]{{0,48}}\b{_MARKET_MOVEMENT_NOUN}\b)",
    re.IGNORECASE,
)
_AMBIGUOUS_NEGATIVE_MOVE_RE = re.compile(
    rf"(?:\b{_MARKET_MOVEMENT_NOUN}\b[^.!?]{{0,48}}\b(?:decrease[sd]?|lower(?:s|ed)?)\b|"
    rf"\b(?:decrease[sd]?|lower(?:s|ed)?)\b[^.!?]{{0,48}}\b{_MARKET_MOVEMENT_NOUN}\b)",
    re.IGNORECASE,
)


def _public_copy_direction_conflicts(text: Any, delta: Any) -> bool:
    """Reject copy whose explicit movement verb disagrees with its evidence."""
    try:
        movement = float(delta)
    except (TypeError, ValueError):
        return False
    if abs(movement) < 0.05:
        return False
    value = str(text or "")
    positive = bool(
        _POSITIVE_MOVE_COPY_RE.search(value)
        or _AMBIGUOUS_POSITIVE_MOVE_RE.search(value)
    )
    negative = bool(
        _NEGATIVE_MOVE_COPY_RE.search(value)
        or _AMBIGUOUS_NEGATIVE_MOVE_RE.search(value)
    )
    if positive == negative:
        return False
    return (movement < 0 and positive) or (movement > 0 and negative)


def _public_copy_evidence_conflicts(text: Any, story: dict[str, Any]) -> bool:
    """Detect an authored movement sentence carrying an older evidence frame."""
    value = str(text or "")
    try:
        current = float(story.get("probability", story.get("current_probability")))
        previous = float(story.get("previous_probability", story.get("previousProbability")))
        delta = float(story.get("delta_points", story.get("deltaPoints")))
    except (TypeError, ValueError):
        return False
    pair = re.search(
        r"\bfrom\s+([0-9]+(?:\.[0-9]+)?)%\s+to\s+([0-9]+(?:\.[0-9]+)?)%",
        value,
        flags=re.IGNORECASE,
    )
    if pair and (
        abs(float(pair.group(1)) - previous) > 0.75
        or abs(float(pair.group(2)) - current) > 0.75
    ):
        return True
    points = re.search(
        r"\b(?:up|down|rose|fell|increased|decreased)\s+(?:by\s+)?"
        r"([0-9]+(?:\.[0-9]+)?)\s+(?:percentage\s+)?points?\b",
        value,
        flags=re.IGNORECASE,
    )
    return bool(points and abs(float(points.group(1)) - abs(delta)) > 0.75)


def _is_generic_public_headline(text: Any) -> bool:
    lower = str(text or "").lower().strip()
    if not lower:
        return True
    markers = (
        "draws fresh prediction-market interest",
        "shifts on prediction-market repricing",
        "reprices on prediction markets",
        "reprice on prediction markets",
        " reprices",
        "who will ",
        "which countries ",
        "election odds ",
        "? will ",
    )
    if lower.endswith("?"):
        return True
    if re.search(r"\bbefore\s+20\d{2}\b", lower) and "odds" not in lower:
        return True
    if re.search(r"\bwin odds (surge|jump|rise|fall|slide|collapse)\b", lower) and not re.search(r"\b(primary|governor|senate|president|presidential|mayor|house|race)\b", lower):
        return True
    if re.search(r"\b(?:step down from|being top) odds\b", lower):
        return True
    return any(marker in lower for marker in markers)


_DANGLING_PUBLIC_END_RE = re.compile(
    r"\b(?:over|during|within|through|toward|towards|from|to|by|before|after|"
    r"amid|while|because|of|for|with|in|on|at)\s*[.!?]*$",
    flags=re.I,
)
_REDUNDANT_PUBLIC_WINDOW_END_RE = re.compile(
    r"\s+(?:in|over|across|through|during|within)\s+(?:the\s+)?"
    r"(?:latest\s+|past\s+)?(?:1h|6h|24h|7d|30d)\s*[.!?]*$",
    flags=re.I,
)


def _is_editorially_ready_public_headline(text: Any) -> bool:
    """Accept concise writer copy without forcing visible probability pairs."""
    headline = re.sub(r"\s+", " ", str(text or "")).strip()
    words = headline.rstrip("?.").split()
    lower = headline.lower()
    if _is_generic_public_headline(headline):
        return False
    if not headline or headline.endswith("?") or re.match(r"^will\b", headline, flags=re.I):
        return False
    if _DANGLING_PUBLIC_END_RE.search(headline) or _REDUNDANT_PUBLIC_WINDOW_END_RE.search(headline):
        return False
    if len(words) < 7 or len(words) > 16 or len(headline) > 105:
        return False
    return not bool(re.search(r"\bodds?\s+(?:jump|jumps|surge|surges|collapse|collapses|fall|falls|slide|slides)\b", lower))


def _polish_public_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    # Cached rows intentionally preserve story copy to save model budget. Clean
    # obvious generator artifacts at the public edge without forcing rewrites.
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\b([A-Za-z][A-Za-z0-9&.'-]*)\s+\1\b", r"\1", text, flags=re.I)
    # Some exchange labels use "x" as a terse separator ("US x Iran"). It
    # reads like internal contract syntax in a public headline.
    text = re.sub(
        r"\b([A-Z][A-Za-z.]*)\s+[xX]\s+([A-Z][A-Za-z.]*)\b",
        r"\1-\2",
        text,
    )
    text = re.sub(r"\bodds\s+reprices\b", "odds reprice", text, flags=re.I)
    text = re.sub(r"\bodds\s+slides\b", "odds slide", text, flags=re.I)
    text = re.sub(r"\bodds\s+jumps\b", "odds jump", text, flags=re.I)
    text = re.sub(r"\bodds\s+collapses\b", "odds collapse", text, flags=re.I)
    text = re.sub(r"\bodds\s+surges\b", "odds surge", text, flags=re.I)
    text = re.sub(r"\bodds\s+rises\b", "odds rise", text, flags=re.I)
    text = re.sub(r"\bodds\s+falls\b", "odds fall", text, flags=re.I)
    # Lead with the subject instead of repeating a generic market label across
    # the page. Keep this list narrow so real phrases such as "market cap" are
    # not damaged.
    generic_openers = (
        (r"^Market participants\b", "Traders"),
        (r"^Market confidence\b", "Confidence"),
        (r"^Market probability\b", "Probability"),
        (r"^Market sentiment\b", "Sentiment"),
        (r"^Market support\b", "Support"),
        (r"^Market pricing\b", "Pricing"),
        (r"^Market odds\b", "Odds"),
        (r"^Market skepticism\b", "Skepticism"),
        (r"^Market bets\b", "Bets"),
        (r"^Market anticipation\b", "Expectations"),
        (r"^Market expectations\b", "Expectations"),
        (r"^Markets\b", "Traders"),
    )
    for pattern, replacement in generic_openers:
        text = re.sub(pattern, replacement, text, flags=re.I)
    # Keep numerical claims compact and scannable.  These are deliberately
    # narrow public-edge repairs for recurring generator wording, rather than
    # a broad word-to-number conversion that could corrupt names or context.
    money_words = {
        "ten": 10, "twenty": 20, "thirty": 30, "forty": 40,
        "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
        "ninety": 90, "one hundred": 100,
    }
    for words, amount in money_words.items():
        text = re.sub(
            rf"\b{re.escape(words)}\s+dollars?\b",
            f"${amount:,}",
            text,
            flags=re.I,
        )
    date_words = {
        "first": 1, "second": 2, "third": 3, "fourth": 4,
        "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
        "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12,
        "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
        "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
        "nineteenth": 19, "twentieth": 20, "twenty first": 21,
        "twenty second": 22, "twenty third": 23, "twenty fourth": 24,
        "twenty fifth": 25, "twenty sixth": 26, "twenty seventh": 27,
        "twenty eighth": 28, "twenty ninth": 29, "thirtieth": 30,
        "thirty first": 31,
    }
    for words, day in date_words.items():
        text = re.sub(
            rf"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+{re.escape(words)}\b",
            rf"\1 {day}",
            text,
            flags=re.I,
        )
    # Date ordinals add clutter ("July 31", not "July 31st"), but electoral
    # district ordinals carry meaning and must never become "1 District".
    text = re.sub(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:st|nd|rd|th)\b",
        r"\1 \2",
        text,
        flags=re.I,
    )

    def district_ordinal(match: re.Match[str]) -> str:
        value = int(match.group(1))
        suffix = "th" if 10 <= value % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
        qualifier = f"{match.group(2)} " if match.group(2) else ""
        return f"{value}{suffix} {qualifier}District"

    text = re.sub(r"\b(\d{1,3})\s+(?:(Congressional)\s+)?District\b", district_ordinal, text, flags=re.I)
    # The page already labels the movement window. Do not repeat it in every
    # headline or ticker item.
    text = re.sub(
        r"\s+(?:in|over|across|through|during|within)\s+(?:the\s+)?(?:latest\s+|past\s+)?(?:one|1|six|6|twenty[- ]four|24|seven|7|thirty|30)\s+(?:hour|hours|day|days|week|weeks|month|months)(?:\s+(?:window|period|trading))?\s*[.!?]*$",
        "",
        text,
        flags=re.I,
    )
    text = _REDUNDANT_PUBLIC_WINDOW_END_RE.sub("", text).strip()
    # A provider response may be cut off immediately after a connective. Do not
    # expose fragments such as "... from 34% to 68% over" in the hero or cards.
    text = _DANGLING_PUBLIC_END_RE.sub("", text).strip()
    return text


_CONTEXT_ANCHOR_STOPWORDS = frozenset({
    "will", "the", "a", "an", "and", "or", "of", "to", "in", "on", "at",
    "by", "before", "after", "from", "for", "with", "than", "into", "over",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "market", "markets", "odds",
})


def _question_context_anchors(value: Any) -> set[str]:
    """Return named subject tokens a standalone public label must retain."""
    question = re.sub(r"\s+", " ", str(value or "")).strip()
    anchors = {
        token.lower()
        for token in re.findall(r"\b[A-Z][A-Za-z0-9&'-]{2,}\b", question)
        if token.lower() not in _CONTEXT_ANCHOR_STOPWORDS
    }
    if anchors:
        return anchors
    # Lower-case venue questions still need one meaningful anchor. Keep this
    # conservative so common grammatical words never reject usable copy.
    words = re.findall(r"[A-Za-z][A-Za-z0-9&'-]{3,}", question.lower())
    return {word for word in words[:4] if word not in _CONTEXT_ANCHOR_STOPWORDS}


def _surface_preserves_question_context(label: Any, question: Any) -> bool:
    """Reject abbreviated labels that hide who or what the market is about."""
    anchors = _question_context_anchors(question)
    if not anchors:
        return True
    label_tokens = set(re.findall(r"[A-Za-z][A-Za-z0-9&'-]*", str(label or "").lower()))
    return bool(anchors & label_tokens)


_DEADLINE_RE = re.compile(
    r"\b(?:by|before|through|until|on|in)\s+(?:(?:the\s+)?end\s+of\s+)?"
    r"(?P<deadline>"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"(?:\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+20\d{2})?|\s+20\d{2})?"
    r"|Q[1-4]\s+20\d{2}|20\d{2})\b",
    flags=re.I,
)


def _surface_preserves_question_deadline(label: Any, question: Any) -> bool:
    """Require the exact dated horizon when the source proposition supplies it."""
    match = _DEADLINE_RE.search(str(question or ""))
    if not match:
        return True
    normalize = lambda value: re.findall(r"[a-z]+|\d+", re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", str(value).lower()))
    required = normalize(match.group("deadline"))
    available = set(normalize(label))
    return all(token in available for token in required)


def _headline_move_phrase(story: dict[str, Any]) -> str:
    prev = story.get("previous_probability", story.get("previousProbability"))
    prob = story.get("probability", story.get("current_probability"))
    window = story.get("window")
    try:
        prev_text = f"{float(prev):.0f}%"
        prob_text = f"{float(prob):.0f}%"
    except (TypeError, ValueError):
        try:
            prob_text = f"{float(prob):.0f}%"
        except (TypeError, ValueError):
            return ""
        return f"to {prob_text}"
    # The section label already communicates the window. Keep the factual
    # probability change, but leave the headline to explain the event.
    if window:
        return f"from {prev_text} to {prob_text}"
    return f"from {prev_text} to {prob_text}"


_QUESTION_HEADLINE_VERB_RE = re.compile(
    r"^(?P<subject>.+?)\s+(?P<verb>agree|win|lose|reach|hit|hold|visit|become|remain|"
    r"approve|pass|sign|launch|release|end|change|happen|occur|close|trade|fall|rise|drop|"
    r"exceed|stay|return|join|leave|survive|enter|extend|continue|normalize|go|be)\b(?P<tail>.*)$",
    flags=re.IGNORECASE,
)


def _headline_gerund(verb: str) -> str:
    normalized = str(verb or "").lower()
    irregular = {"be": "being", "go": "going", "lose": "losing", "win": "winning"}
    if normalized in irregular:
        return irregular[normalized]
    if normalized.endswith("ie"):
        return f"{normalized[:-2]}ying"
    if normalized.endswith("e") and not normalized.endswith(("ee", "ye", "oe")):
        return f"{normalized[:-1]}ing"
    return f"{normalized}ing"


def _question_probability_subject(question: Any) -> str:
    """Turn a raw ``Will ...?`` contract into a grammatical headline subject."""
    outcome = re.sub(r"\s+", " ", str(question or "")).strip(" ?.!")
    if outcome.lower().startswith("will "):
        outcome = outcome[5:].strip()
    match = _QUESTION_HEADLINE_VERB_RE.match(outcome)
    if not match:
        return ""
    return (
        f"Chances of {match.group('subject').strip()} "
        f"{_headline_gerund(match.group('verb'))}{match.group('tail')}"
    )


def _component_headline(base: str, verb: str, story: dict[str, Any]) -> str:
    base = re.sub(r"\bnuclear-deal\b", "nuclear deal", str(base or "Market odds"), flags=re.I).strip()
    phrase = _headline_move_phrase(story)
    if phrase:
        return f"{base} {verb} {phrase}".replace("  ", " ").strip()
    return f"{base} {verb}".replace("  ", " ").strip()


def _headline_has_move_context(text: Any, story: dict[str, Any]) -> bool:
    lower = str(text or "").lower()
    if not lower:
        return False
    window = str(story.get("window") or "").lower()
    prob = story.get("probability", story.get("current_probability"))
    previous = story.get("previous_probability", story.get("previousProbability"))
    has_window = bool(window and window in lower)
    try:
        prob_text = f"{float(prob):.0f}%"
        prev_text = f"{float(previous):.0f}%"
    except (TypeError, ValueError):
        return has_window
    return has_window and prob_text.lower() in lower and (prev_text.lower() in lower or "→" in lower or "to " in lower)


def _public_headline(story: dict[str, Any]) -> str:
    """Clean raw market questions into homepage-ready editorial headlines."""
    raw = str(story.get("headline") or story.get("question") or "Market move").strip()
    question = str(story.get("question") or raw).strip()
    slug = str(story.get("slug") or "").lower()
    prob = story.get("probability")
    previous = story.get("previous_probability")
    delta = story.get("delta_points")
    verb = _headline_verb(delta)

    def pct(value: Any) -> str:
        try:
            return f"{float(value):.0f}%"
        except (TypeError, ValueError):
            return "--%"

    def delta_points(value: Any) -> str:
        try:
            return f"{abs(float(value)):.0f} points"
        except (TypeError, ValueError):
            return "several points"

    lowered = f"{slug} {raw} {question}".lower()
    # A writer may return the source contract itself despite the prompt. Do not
    # expose raw question syntax; preserve its exact outcome and deterministic
    # probability pair in a grammatical public fallback instead.
    if re.match(r"^will\b", raw, flags=re.IGNORECASE):
        subject = _question_probability_subject(question)
        phrase = _headline_move_phrase(story)
        if subject and phrase:
            direction = "rose" if _as_float(delta) > 0 else "fell" if _as_float(delta) < 0 else "held"
            return f"{subject} {direction} {phrase}"
    if "us-iran" in lowered and "nuclear deal" in lowered:
        return _component_headline("US-Iran nuclear deal odds", verb, story)
    if "u.s. invade iran" in lowered or "us invade iran" in lowered or "the us invade iran" in lowered:
        return _component_headline("U.S. invasion of Iran odds", verb, story)
    if "spacex ipo" in lowered and ("$2t" in lowered or "above 2t" in lowered):
        return _component_headline("SpaceX $2T IPO valuation odds", verb, story)
    if "openai" in lowered and "market cap" in lowered and "ipo" in lowered:
        if "1.5t" in lowered or "1pt5t" in lowered:
            return _component_headline("OpenAI $1.5T IPO valuation odds", verb, story)
        return _component_headline("OpenAI IPO valuation odds", verb, story)
    if "openai" in lowered and "ipo" in lowered:
        if "not ipo" in lowered or "no ipo" in lowered:
            return _component_headline("OpenAI no-IPO odds", verb, story)
        return _component_headline("OpenAI 2026 IPO odds", verb, story)
    if "israel" in lowered and "strike" in lowered and "countries" in lowered:
        if "4 countries" in lowered or "4 different" in lowered:
            return _component_headline("Israel four-country strike odds", verb, story)
        if "5 countries" in lowered or "5 different" in lowered:
            return _component_headline("Israel five-country strike odds", verb, story)
        return _component_headline("Israel strike-count odds", verb, story)
    if "fed rate hike" in lowered:
        return _component_headline("Fed 2026 rate-hike odds", verb, story)
    if "bitcoin" in lowered and any(word in lowered for word in ["dip", "below", "under"]):
        target = _target_text(question) or "target"
        return _component_headline(f"BTC {target} downside risk", verb + "s", story)
    if "bitcoin" in lowered and any(word in lowered for word in ["reach", "hit", "above", "over"]):
        target = _target_text(question) or "target"
        return _component_headline(f"BTC {target} upside odds", verb, story)
    if "ethereum" in lowered and "gas price" not in lowered and any(word in lowered for word in ["dip", "below", "under"]):
        target = _target_text(question) or "target"
        return _component_headline(f"ETH {target} downside risk", verb + "s", story)
    if "ethereum" in lowered and "gas price" not in lowered and any(word in lowered for word in ["reach", "hit", "above", "over"]):
        target = _target_text(question) or "target"
        return _component_headline(f"ETH {target} upside odds", verb, story)
    if "next prime minister of israel" in lowered and "netanyahu" in lowered:
        return _component_headline("Netanyahu Israeli PM odds", verb, story)
    if match := re.match(r"Will\s+Russia\s+capture\s+(.+?)\s+by\b", question, flags=re.I):
        return _component_headline(f"Russia {match.group(1).strip()} capture odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+be the top grossing movie\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} box-office odds", verb, story)
    if match := re.match(r"Will\s+Trump\s+pardon\s+(.+?)\s+before\b", question, flags=re.I):
        return _component_headline(f"Trump {match.group(1).strip()} pardon odds", verb, story)
    if match := re.match(r"(.+?)\s+IPO\s+before\s+20\d{2}\??$", question, flags=re.I):
        return f"{match.group(1).strip()} IPO odds {verb}"
    if "tennessee" in lowered and "governor" in lowered:
        return f"Tennessee GOP odds fall from {pct(previous)} to {pct(prob)}"
    if "new hampshire" in lowered and "senate" in lowered:
        return f"New Hampshire Senate odds fall to {pct(prob)}"
    if "stock trading" in lowered and "congress" in lowered:
        return f"Congress trading-ban odds fall to {pct(prob)}"
    if "stephen miller" in lowered:
        return f"Stephen Miller exit odds fall {delta_points(delta)}"
    if "bernie" in lowered or "osborn" in lowered:
        return f"Bernie endorsement odds rise {delta_points(delta)}"
    if "iran" in lowered and "npt" in lowered:
        return f"Iran NPT exit odds cross {pct(prob)}"
    if match := re.match(r"Will\s+Donald Trump visit\s+(.+?)\s+in\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} visit odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+advance from\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} primary odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+be acquired\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} acquisition odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+leave the Trump administration\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} exit odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+not\s+IPO\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} no-IPO odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+IPO\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} IPO odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+be the (?:Democratic|Republican)\s+nominee\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} nomination odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+be the largest company.*market cap\b", question, flags=re.I):
        return _component_headline(f"{match.group(1).strip()} market-cap lead odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+win the\s+20\d{2}\s+(.+? Governor)\s+((?:Democratic|Republican)\s+)?primary election\b", question, flags=re.I):
        subject = match.group(1).strip()
        race = match.group(2).strip().replace("Governor", "governor")
        party = (match.group(3) or "").strip()
        party_part = f" {party}" if party else ""
        return _component_headline(f"{subject} {race}{party_part} primary odds", verb, story)
    if match := re.match(r"Will\s+(.+?)\s+win the\b", question, flags=re.I):
        subject = match.group(1).strip()
        if "colombian presidential" in lowered:
            return _component_headline(f"{subject} Colombia odds", verb, story)
        return _component_headline(f"{subject} win odds", verb, story)

    cleaned = re.sub(r"^probability check:\s*", "", raw, flags=re.I)
    cleaned = re.sub(r"^the\s+", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+odds\s+(falls|fall|rises|rise)\s+([0-9.]+)\s+points\s+to\s+([0-9.]+)%$", r" odds \1 \2 points to \3%", cleaned, flags=re.I)
    cleaned = re.sub(r"^will\s+(.+?)\?$", r"\1", cleaned, flags=re.I)
    cleaned = re.sub(r"^(.+?)\s+advance from\b", r"\1 advances from", cleaned, flags=re.I)
    cleaned = re.sub(r"^(.+?)\s+win the\b", r"\1 winning the", cleaned, flags=re.I)
    cleaned = re.sub(r"^(.+?)\s+be the next\b", r"\1 as next", cleaned, flags=re.I)
    cleaned = re.sub(r"^(.+?)\s+reach\b", r"\1 reaching", cleaned, flags=re.I)
    cleaned = re.sub(r"^(.+?)\s+strike\b", r"\1 striking", cleaned, flags=re.I)
    cleaned = re.sub(r"^(.+?)\s+sell\b", r"\1 selling", cleaned, flags=re.I)
    if cleaned and cleaned != raw:
        return cleaned[0].upper() + cleaned[1:]
    return raw[:1].upper() + raw[1:]


def _public_subtitle(story: dict[str, Any]) -> str:
    prob = story.get("probability")
    previous = story.get("previous_probability")
    delta = story.get("delta_points")
    window = story.get("window") or "latest"
    volume = _money(story.get("volume_24h"))
    try:
        delta_value = float(delta or 0)
    except (TypeError, ValueError):
        delta_value = 0.0
    if previous is not None and abs(delta_value) > 0:
        verb = "rose" if delta_value > 0 else "fell"
        return f"Odds {verb} from {float(previous):.0f}% to {float(prob):.0f}% in the {window} window."
    return f"{volume} traded while the market formed its first useful reading."


def _related_branch_label(question: Any) -> str:
    text = re.sub(r"\s+", " ", str(question or "").strip()).rstrip("?")
    text = re.sub(r"^will\s+", "", text, flags=re.I)
    for pattern in (
        r"\s+be the top Spotify album.*$",
        r"\s+win the .*$",
        r"\s+be the .*$",
    ):
        shortened = re.sub(pattern, "", text, flags=re.I).strip()
        if shortened and shortened != text:
            return shortened
    return text


def _contextual_support_line(story: dict[str, Any]) -> str | None:
    """Use sibling-event prices for the hero deck instead of repeating stats."""
    related = (
        story.get("qualified_event_branches")
        or story.get("qualifiedEventBranches")
        or story.get("related_markets")
        or story.get("relatedMarkets")
        or []
    )
    if not isinstance(related, list):
        return None
    primary_market = str(story.get("market_id") or story.get("marketId") or "").strip().lower()
    primary_question = re.sub(r"\W+", " ", str(story.get("question") or "").lower()).strip()
    primary_event_id = str(story.get("event_id") or story.get("eventId") or "").strip()
    primary_event_slug = str(story.get("event_slug") or story.get("eventSlug") or "").strip().lower()
    window = str(story.get("window") or story.get("dominant_window") or "").lower()
    branches: list[tuple[str, float, float | None]] = []
    for row in related:
        if not isinstance(row, dict):
            continue
        sibling_event_id = str(row.get("event_id") or row.get("eventId") or "").strip()
        sibling_event_slug = str(row.get("event_slug") or row.get("eventSlug") or "").strip().lower()
        same_event = (
            bool(primary_event_id and sibling_event_id and primary_event_id == sibling_event_id)
            or bool(primary_event_slug and sibling_event_slug and primary_event_slug == sibling_event_slug)
        )
        if not same_event or not is_public_current_market(row, allow_near_settled=False):
            continue
        observed = _parse_utc(row.get("observed_at") or row.get("evidence_observed_at"))
        if observed is None or not 0 <= (datetime.now(timezone.utc) - observed).total_seconds() <= 2 * 3600:
            continue
        label = _related_branch_label(row.get("question"))
        related_market = str(row.get("market_id") or row.get("marketId") or "").strip().lower()
        related_question = re.sub(r"\W+", " ", str(row.get("question") or "").lower()).strip()
        if (primary_market and related_market == primary_market) or (
            primary_question and related_question == primary_question
        ):
            continue
        try:
            probability = float(row.get("probability", row.get("current_probability")))
        except (TypeError, ValueError):
            continue
        previous = row.get("previous_probability", row.get("previousProbability"))
        try:
            sibling_delta = probability - float(previous) if previous is not None else None
        except (TypeError, ValueError):
            sibling_delta = None
        if sibling_delta is None:
            native_changes = row.get("native_changes") or row.get("nativeChanges") or {}
            native_delta = native_changes.get(window) if isinstance(native_changes, dict) else None
            try:
                sibling_delta = float(native_delta) if native_delta is not None else None
                # Venue APIs expose native change as a 0-1 probability delta.
                if sibling_delta is not None and abs(sibling_delta) <= 1:
                    sibling_delta *= 100
            except (TypeError, ValueError):
                sibling_delta = None
        if label:
            branches.append((label, probability, sibling_delta))
    if not branches:
        return None
    moved = [branch for branch in branches if branch[2] is not None and abs(branch[2]) >= 1]
    if moved:
        label, probability, sibling_delta = max(moved, key=lambda branch: abs(branch[2] or 0))
        direction = "up" if (sibling_delta or 0) > 0 else "down"
        return f"{label}'s odds went {direction} {abs(sibling_delta or 0):.0f} points and now stand at {probability:.0f}%."
    return None


def _is_generic_top_story_subtitle(value: Any) -> bool:
    text = str(value or "").lower()
    return any(marker in text for marker in (
        "underrated:",
        "headline relevant",
        "traditional coverage",
        "market story can become",
        "live read on crowd expectations",
    ))


def _chart_for(story: dict[str, Any]) -> dict[str, Any]:
    series = story.get("series") or []
    if isinstance(series, list) and len(series) >= 4:
        return {
            "status": "available",
            "series": series,
            "markers": [],
            "thresholds": [10, 25, 50, 75, 90],
        }
    return {
        "status": "no_history",
        "series": [],
        "markers": [],
        "thresholds": [10, 25, 50, 75, 90],
        "message": "Chart hidden until enough real probability history is available.",
    }


def _parse_utc(value: Any):
    if not value:
        return None
    from datetime import datetime, timezone

    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _story_timestamp(story: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = story.get(key)
        if _parse_utc(value):
            return str(value)
    return None


def _public_updated_timestamp(
    story: dict[str, Any],
    published_at: str | None,
    fallback: str | None,
) -> str | None:
    """Return a chronologically valid public update clock."""
    updated_at = _story_timestamp(
        story,
        "last_refreshed_at", "lastRefreshedAt", "updated_at", "updatedAt",
    ) or fallback
    published = _parse_utc(published_at)
    updated = _parse_utc(updated_at)
    if published and updated and updated <= published:
        return published_at
    return updated_at


def _age_label(age_minutes: int | None) -> str:
    if age_minutes is None:
        return "live"
    if age_minutes < 1:
        return "just now"
    if age_minutes < 60:
        return f"{age_minutes}m ago"
    hours = age_minutes // 60
    if hours < 48:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


def _freshness(story: dict[str, Any]) -> dict[str, Any]:
    ts = _story_timestamp(story, "last_refreshed_at", "updated_at", "published_at", "created_at", "detected_at", "observed_at")
    parsed = _parse_utc(ts)
    age_minutes = None
    if parsed:
        from datetime import datetime, timezone

        age_seconds = max(0, (datetime.now(timezone.utc) - parsed).total_seconds())
        age_minutes = int(age_seconds // 60)
    return {
        "label": _age_label(age_minutes),
        "ageMinutes": age_minutes,
        "updatedAt": ts,
    }


def _frontend_item(story: dict[str, Any]) -> dict[str, Any]:
    story = dict(story)
    if story.get("probability") is None and story.get("current_probability") is not None:
        story["probability"] = story.get("current_probability")
    if story.get("previous_probability") is None and story.get("previousProbability") is not None:
        story["previous_probability"] = story.get("previousProbability")
    if story.get("delta_points") is None and story.get("deltaPoints") is not None:
        story["delta_points"] = story.get("deltaPoints")
    if story.get("source_url") is None and story.get("url") is not None:
        story["source_url"] = story.get("url")
    if story.get("source_url") is None and story.get("sourceUrl") is not None:
        story["source_url"] = story.get("sourceUrl")
    meta = _source_meta(story.get("source"))
    decision = _decision_obj(story)
    # Defensive: construct Polymarket URL from event/market metadata if nothing
    # else is present. Once decision_json is available, prefer its event slug.
    if not story.get("source_url"):
        constructed = _polymarket_source_url(
            {
                **story,
                "eventSlug": decision.get("event_slug"),
                "marketSlug": story.get("market_slug") or story.get("slug"),
            }
        )
        if constructed:
            story["source_url"] = constructed
    slug = story.get("slug") or str(story.get("market_id", "market")).replace(":", "-")
    prob = story.get("probability")
    delta = story.get("delta_points")
    signal_line = str(story.get("signalLine") or "")
    if not signal_line or "live editorial signal" in signal_line.lower():
        signal_line = _signal_line(story)
    # Do not let old event-thinking summaries override accurate signal lines.
    # Event-thinking copy may incorrectly label a branch as "strongest".
    decision_summary = str(decision.get("summary") or "")
    if decision_summary and "strongest" not in decision_summary.lower() and not signal_line:
        signal_line = decision_summary
    why_it_matters = str(story.get("whyItMatters") or "")
    if not why_it_matters or "cluster can become headline-relevant" in why_it_matters.lower():
        why_it_matters = _why_it_matters(story)
    freshness = _freshness(story)
    published_at = _story_timestamp(
        story,
        "first_published_at", "firstPublishedAt",
        "published_at", "publishedAt", "created_at", "createdAt",
        "detected_at", "detectedAt", "observed_at", "observedAt",
    )
    updated_at = _public_updated_timestamp(story, published_at, freshness["updatedAt"])
    # Prefer the story's own headline (from variant generation / rule_based)
    # over the generic event-thinking headline stored in decision_json.
    headline_seed = {
        **story,
        "branchLabel": decision.get("branch_label"),
    }
    public_headline = story.get("headline") or decision.get("headline") or _public_headline(headline_seed)
    approved_card = story.get("cardHeadline") or story.get("card_headline")
    factual_headline_seed = {
        **headline_seed,
        "headline": story.get("question") or story.get("marketQuestion") or "Market move",
    }
    if _public_copy_direction_conflicts(public_headline, delta):
        public_headline = _public_headline(factual_headline_seed)
    if _public_copy_direction_conflicts(approved_card, delta):
        approved_card = None
    # The cards already render current probability, prior probability, delta,
    # and window. Preserve a validated writer headline instead of overwriting
    # it with old mechanical "odds jump from X to Y" copy.
    def complete_headline(value: Any) -> bool:
        return (
            _is_editorially_ready_public_headline(value)
            and _surface_preserves_question_context(value, story.get("question"))
            and _surface_preserves_question_deadline(value, story.get("question"))
        )

    if not complete_headline(public_headline):
        public_headline = approved_card if complete_headline(approved_card) else _public_headline(factual_headline_seed)
    # The editorial-readiness fallback above may select the original writer
    # headline. Recheck it here so an old directional verb can never bypass
    # the factual movement invariant established at the start of this block.
    if _public_copy_direction_conflicts(public_headline, delta):
        public_headline = _public_headline(factual_headline_seed)
    public_headline = _polish_public_text(public_headline)
    # Event identity may live only in decision_json for a top-story inventory
    # row. Merge it before sibling selection so valid exact-event context is
    # not discarded and replaced by a repetition of the lead movement.
    contextual_support = _contextual_support_line({
        **story,
        "event_id": story.get("event_id") or story.get("eventId") or decision.get("event_id"),
        "event_slug": story.get("event_slug") or story.get("eventSlug") or decision.get("event_slug"),
    })
    authored_subtitle = story.get("subtitle")
    if (
        not authored_subtitle
        or _is_generic_top_story_subtitle(authored_subtitle)
        or _public_copy_evidence_conflicts(authored_subtitle, story)
    ):
        authored_subtitle = _public_subtitle(story)
    public_subtitle = contextual_support or authored_subtitle
    public_subtitle = _polish_public_text(public_subtitle)
    signal_line = _polish_public_text(signal_line)
    why_it_matters = _polish_public_text(why_it_matters)
    source_url = story.get("source_url")
    fallback_event_slug = (
        decision.get("event_slug")
        or story.get("event_slug")
        or story.get("eventSlug")
        or _source_event_slug(source_url)
    )
    surface_seed = {
        **story,
        "headline": public_headline,
        "subtitle": public_subtitle,
        "probability": prob,
        "previousProbability": story.get("previous_probability"),
        "deltaPoints": delta,
        "eventLabel": decision.get("event_label"),
        "shortLabel": decision.get("short_label"),
        "branchLabel": decision.get("branch_label"),
        "eventRoute": decision.get("event_route") or story.get("eventRoute") or story.get("event_route"),
        "eventSlug": fallback_event_slug,
        "clusterLabel": decision.get("event_label") or _cluster_label(story.get("cluster_key")),
        "clusterKey": decision.get("dedupe_key") or story.get("cluster_key"),
    }
    requested_ticker = _polish_public_text(story.get("tickerLabel") or story.get("ticker_label"))
    if _public_copy_direction_conflicts(requested_ticker, delta):
        requested_ticker = ""
    ticker_label = _bounded_surface_label(requested_ticker or _ticker_label(surface_seed), max_words=5, max_chars=42)
    requested_card = _polish_public_text(story.get("cardHeadline") or story.get("card_headline"))
    if _public_copy_direction_conflicts(requested_card, delta):
        requested_card = public_headline
    # A card is often the only copy visible at a glance. Never let an
    # abbreviated AI card remove the country, company, person, or event that
    # makes the market intelligible. The full approved headline is the safe
    # fallback because it has passed the stricter editorial contract.
    if (
        not _surface_preserves_question_context(requested_card, story.get("question"))
        or not _surface_preserves_question_deadline(requested_card, story.get("question"))
    ):
        requested_card = public_headline
    card_headline = _bounded_surface_label(requested_card or public_headline, max_words=17, max_chars=110)
    if not _surface_preserves_question_deadline(card_headline, story.get("question")):
        # A source deadline is factual content, not decorative card copy. Keep
        # the complete validated headline instead of publishing "by August"
        # for a contract that resolves "by August 31".
        card_headline = public_headline
    # Bounded display labels are a separate public surface. Keep their
    # directional language aligned with the same verified delta as the lead.
    if _public_copy_direction_conflicts(card_headline, delta):
        card_headline = _bounded_surface_label(public_headline, max_words=17, max_chars=110)
    return {
        "signalId": story.get("signal_id"),
        "storyId": story.get("story_id"),
        "lifecycleAction": story.get("lifecycle_action"),
        "lifecycleRetained": bool(
            story.get("lifecycle_retained")
            or (
                story.get("lifecycle_action")
                and story.get("lifecycle_action") != "publish_new"
            )
        ),
        "identityRepairedFrom": story.get("identity_repaired_from"),
        "marketId": story.get("market_id"),
        "marketSlug": story.get("market_slug") or story.get("slug"),
        "slug": slug,
        "headline": public_headline,
        "subtitle": public_subtitle,
        "cardHeadline": card_headline,
        "storyHeadline": public_headline,
        "storyLede": public_subtitle,
        "tickerLabel": ticker_label,
        "tickerContext": _ticker_context(surface_seed),
        "assetLabel": _asset_public_label(surface_seed) if _is_asset_pricing_item(surface_seed) else None,
        "assetContext": _asset_public_context(surface_seed) if _is_asset_pricing_item(surface_seed) else None,
        "surfaceDedupeKey": _surface_key(surface_seed),
        "signalLine": signal_line,
        "whyItMatters": why_it_matters,
        "question": story.get("question") or story.get("headline"),
        "marketQuestion": story.get("question") or story.get("headline"),
        "probability": prob,
        "previousProbability": story.get("previous_probability"),
        "change24h": delta,
        "deltaPoints": delta,
        "window": story.get("window") or "new",
        "storyWindow": story.get("story_window") or story.get("storyWindow") or story.get("window") or "new",
        "volume24h": _money(story.get("volume_24h")),
        "volumeRaw": story.get("volume_24h") or 0,
        "volumeWindow": story.get("volume_window") or story.get("volumeWindow") or story.get("volume_24h") or 0,
        "volumeWindowRaw": story.get("volume_window") or story.get("volumeWindow") or story.get("volume_24h") or 0,
        "relevantVolume": story.get("relevant_volume") or story.get("relevantVolume") or story.get("volume_window") or story.get("volume_24h") or 0,
        "activityValue": story.get("activity_value") or story.get("activityValue") or story.get("volume_24h_contracts") or 0,
        "activityUnit": story.get("activity_unit") or story.get("activityUnit") or ("contracts_24h" if _source_key(story.get("source")) == "kalshi" else "usd"),
        "bookDepthRaw": story.get("top_of_book_depth_dollars") or story.get("book_depth_dollars") or story.get("bookDepthRaw") or 0,
        "liquidityUnit": story.get("liquidity_unit") or story.get("liquidityUnit"),
        "qualificationReason": story.get("qualificationReason") or story.get("qualification_reason"),
        "gateVersion": story.get("gateVersion") or story.get("gate_version"),
        "evidenceProvider": story.get("evidence_provider") or story.get("evidenceProvider"),
        "sourcePublicContract": story.get("source_public_contract") or story.get("sourcePublicContract"),
        "sourceRelativeQuality": story.get("source_relative_quality") or story.get("sourceRelativeQuality") or 0,
        "liquidity": _money(story.get("liquidity")),
        "liquidityRaw": story.get("liquidity") or 0,
        "source": meta["label"],
        "sourceKey": _source_key(story.get("source")),
        "sourceContract": story.get("question") or story.get("headline"),
        "sourceColor": meta["color"],
        "sourceLogo": meta["logo"],
        "url": source_url,
        "sourceUrl": source_url,
        "sourceUrlOk": _valid_public_url(source_url),
        # OddsQ no longer publishes per-story article pages.
        "storyUrl": None,
        "storyUrlOk": False,
        "hasStory": False,
        "category": _infer_category(story.get("question"), story.get("category")),
        "topicKey": decision.get("dedupe_key") or story.get("cluster_key") or story.get("category") or "market",
        "clusterKey": decision.get("dedupe_key") or story.get("cluster_key"),
        "clusterLabel": decision.get("event_label") or _cluster_label(story.get("cluster_key")),
        "eventId": decision.get("event_id") or story.get("event_id") or story.get("eventId"),
        "eventSlug": fallback_event_slug,
        "eventTitle": decision.get("event_title") or story.get("event_title") or story.get("eventTitle"),
        "eventFamily": decision.get("event_family"),
        "eventRoute": decision.get("event_route") or story.get("eventRoute") or story.get("event_route"),
        "eventLabel": decision.get("event_label"),
        "shortLabel": decision.get("short_label"),
        "branchLabel": decision.get("branch_label"),
        "dedupeKey": decision.get("dedupe_key"),
        "triggerType": story.get("trigger_type"),
        "triggerLabel": _trigger_label(story.get("trigger_type")),
        "editorialScore": story.get("editorial_score") or 0,
        "selectionReason": story.get("selection_reason") or _signal_line(story),
        "demotionReason": story.get("demotion_reason"),
        "freshness": freshness,
        "chart": _chart_for(story),
        "series": story.get("series") or [],
        "seriesIsReal": bool(story.get("series")),
        "share": {
            "text": f"{_public_headline(story)} Market-implied probability, not certainty.",
            "imageUrl": f"out/social/cards/{slug}.svg",
        },
        "caveat": story.get("caveat") or "Market-implied probability is not certainty.",
        "publishedAt": published_at,
        "updatedAt": updated_at,
        # A republication clock is not source evidence; preserve missing evidence as missing.
        "evidenceObservedAt": story.get("evidence_observed_at") or story.get("observed_at") or story.get("detected_at"),
        "expiresAt": _frontend_expiry_at(story, published_at),
        "endDate": story.get("market_end_date") or story.get("endDate") or story.get("end_date"),
        "active": story.get("active"),
        "closed": story.get("closed"),
        "archived": story.get("archived"),
        "acceptingOrders": story.get("accepting_orders") if story.get("accepting_orders") is not None else story.get("acceptingOrders"),
        "story": False,
        # Editorial fields remain available to API consumers, but OddsQ no
        # longer exposes a local memo page or turns the headline into a link.
        "lede": story.get("lede") or public_subtitle,
        "whatMoved": story.get("what_moved") or "",
        "whyItMatters": why_it_matters,
        "marketContext": story.get("market_context") or "",
        "externalContext": story.get("external_context") or [],
        "researchBrief": story.get("research_brief") or "",
        "pmnRead": story.get("pmn_read") or "",
        "relatedMarkets": story.get("related_markets") or [],
        "sourceLinks": story.get("source_links") or [],
        "imageUrl": story.get("image_url") or story.get("imageUrl"),
        "imageAlt": story.get("image_alt") or story.get("imageAlt"),
        "imageCaption": story.get("image_caption") or story.get("imageCaption"),
        "imageCredit": story.get("image_credit") or story.get("imageCredit"),
        "imageSourceUrl": story.get("image_source_url") or story.get("imageSourceUrl"),
        "imageLicense": story.get("image_license") or story.get("imageLicense"),
        "imageLicenseUrl": story.get("image_license_url") or story.get("imageLicenseUrl"),
        "lastUpdatedAt": story.get("last_updated_at") or story.get("last_refreshed_at") or published_at,
    }


def _market_to_frontend_item(market: dict[str, Any], snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    """Convert a raw market + optional snapshot into a frontend item.

    Used for lightweight supplemental frontend items when we intentionally
    expose tracked markets outside the curated story set.
    """
    meta = _source_meta(market.get("source"))
    slug = market.get("slug") or str(market.get("market_id", "market")).replace(":", "-")
    prob = snapshot.get("probability") if snapshot else market.get("probability")
    vol = snapshot.get("volume_24h") if snapshot else market.get("volume_24h")
    liq = snapshot.get("liquidity") if snapshot else market.get("liquidity")
    q = market.get("question") or "Market"
    cat = _infer_category(q, market.get("category"))
    updated_at = snapshot.get("observed_at") if snapshot else market.get("updated_at") or market.get("created_at")
    freshness = _freshness({"updated_at": updated_at})
    # Defensive: ensure Polymarket URL is present even if market.url is missing.
    source_url = market.get("url") or _polymarket_source_url(market)
    try:
        probability_label = f"{float(prob):.1f}".rstrip("0").rstrip(".") if prob is not None else "--"
    except (TypeError, ValueError):
        probability_label = "--"
    source_key = _source_key(market.get("source"))
    activity_value = (
        snapshot.get("activity_value") if snapshot else None
    ) or market.get("activity_value") or 0
    book_depth = (
        snapshot.get("top_of_book_depth_dollars") if snapshot else None
    ) or market.get("top_of_book_depth_dollars") or 0
    return {
        "signalId": None,
        "storyId": None,
        "marketId": market.get("market_id"),
        "marketSlug": market.get("market_slug") or market.get("slug"),
        "slug": slug,
        "headline": q,
        "subtitle": None,
        "signalLine": f"{probability_label}% implied probability",
        "whyItMatters": "Tracked market note.",
        "question": q,
        "marketQuestion": q,
        "probability": prob,
        "previousProbability": None,
        "change24h": None,
        "deltaPoints": None,
        "window": "new",
        "volume24h": _money(vol),
        "volumeRaw": vol or 0,
        "liquidity": _money(liq),
        "liquidityRaw": liq or 0,
        "activityValue": activity_value,
        "activityUnit": (
            (snapshot.get("activity_unit") if snapshot else None)
            or market.get("activity_unit")
            or ("contracts_24h" if source_key == "kalshi" else "usd")
        ),
        "bookDepthRaw": book_depth,
        "source": meta["label"],
        "sourceKey": source_key,
        "sourceContract": q,
        "sourceColor": meta["color"],
        "sourceLogo": meta["logo"],
        "url": source_url,
        "sourceUrl": source_url,
        "storyUrl": None,
        "storyUrlOk": False,
        "hasStory": False,
        "sourceUrlOk": _valid_public_url(source_url),
        "category": cat,
        "topicKey": market.get("cluster_key") or cat or "market",
        "clusterKey": market.get("cluster_key"),
        "clusterLabel": _cluster_label(market.get("cluster_key")),
        "triggerType": None,
        "triggerLabel": None,
        "editorialScore": 0,
        "selectionReason": "Tracked market",
        "demotionReason": None,
        "freshness": freshness,
        "chart": {"status": "no_history", "series": [], "markers": [], "thresholds": [10, 25, 50, 75, 90], "message": "Chart hidden until enough real probability history is available."},
        "series": [],
        "seriesIsReal": False,
        "share": {"text": f"{q} Market-implied probability, not certainty.", "imageUrl": f"out/social/cards/{slug}.svg"},
        "caveat": "Market-implied probability is not certainty.",
        "publishedAt": market.get("created_at"),
        "updatedAt": freshness["updatedAt"],
        "endDate": market.get("market_end_date") or market.get("endDate") or market.get("end_date"),
        "active": market.get("active"),
        "closed": market.get("closed"),
        "archived": market.get("archived"),
        "acceptingOrders": market.get("accepting_orders") if market.get("accepting_orders") is not None else market.get("acceptingOrders"),
        "story": False,
    }


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _market_payload(market: dict[str, Any]) -> dict[str, Any]:
    raw = market.get("raw_json")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {}
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
    return {}


def _special_surface_item(market: dict[str, Any], snapshot: dict[str, Any] | None, surface: str) -> dict[str, Any]:
    """Create a direct-to-Polymarket panel row from a tracked market."""
    item = _market_to_frontend_item(market, snapshot)
    raw = _market_payload(market)
    item.update({
        "eventId": market.get("event_id") or raw.get("eventId"),
        "eventSlug": market.get("event_slug") or raw.get("eventSlug"),
        "eventTitle": market.get("event_title") or raw.get("eventTitle"),
        "status": market.get("status") or raw.get("status"),
        # New Markets is about venue creation, not when a repaired collector
        # first discovered a previously existing contract.
        "firstSeenAt": (
            market.get("market_created_at")
            or raw.get("createdAt")
            or raw.get("created_at")
            or market.get("first_seen_at")
            or market.get("created_at")
        ),
        "endDate": market.get("market_end_date") or raw.get("endDate") or raw.get("end_date") or market.get("end_date"),
        "specialSurface": surface,
        "triggerType": "certain_market" if surface == "certain_news" else "new_market",
        "selectionReason": "Liquid future contract near resolution." if surface == "certain_news" else "Recently opened liquid market.",
        # Certain-news items are point-in-time consensus reads, not a movement
        # window. Keep that internal distinction out of the public payload.
        "window": None if surface == "certain_news" else "new",
        "hasStory": False,
        "story": False,
        "storyUrl": None,
        "storyUrlOk": False,
    })
    probability = _as_float(item.get("probability"), -1)
    if surface == "certain_news":
        if probability <= 10:
            declarative = _unlikely_news_headline(item.get("question") or item.get("headline"))
        else:
            declarative = _certain_news_headline(item.get("question") or item.get("headline"))
        item["headline"] = declarative
        item["cardHeadline"] = _bounded_surface_label(declarative, max_words=17, max_chars=110)
        item["tickerLabel"] = _certainty_ticker_label(
            item.get("question") or item.get("headline"),
            probability,
        )
    elif surface == "new_markets":
        declarative = _new_market_declarative_headline(item)
        item["headline"] = declarative
        item["cardHeadline"] = _bounded_surface_label(declarative, max_words=17, max_chars=110)
        item["tickerLabel"] = _bounded_surface_label(declarative, max_words=10, max_chars=80)
    return item


def _certainty_event_phrase(value: Any) -> str:
    """Convert a market question into a short, neutral event proposition."""
    text = re.sub(r"\s+", " ", str(value or "Near-certain market outcome")).strip().rstrip("?")
    text = re.sub(
        r"^(?:thin support|pricing skepticism|market consensus|new market|first read)\s*[:\-]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = text[:1].upper() + text[1:]
    asset_threshold = re.match(
        r"^Will\s+(.+?)\s+hit\s+\((LOW|HIGH)\)\s+(.+?)(?:\s+in\s+(.+))?$",
        text,
        flags=re.I,
    )
    if asset_threshold:
        subject, direction, threshold, timing = asset_threshold.groups()
        subject = re.sub(r"\s+\([A-Z0-9.-]+\)\s*$", "", subject.strip())
        timing_text = f" in {timing.strip()}" if timing else ""
        verb = "fall" if direction.upper() == "LOW" else "rise"
        return f"{subject} to {verb} to {threshold.strip()}{timing_text}"
    if re.search(r"OpenAI(?:'s|’s) market cap.*between \$750B and \$1T.*IPO day", text, flags=re.I):
        return "OpenAI $750B-$1T IPO valuation"
    if re.search(r"upper bound of the target federal funds rate.*(?:>=|≥)\s*4\.5%", text, flags=re.I):
        return "Fed upper bound ≥ 4.5% at year-end 2026"
    if re.search(r"Lai Ching-te out as President of Taiwan", text, flags=re.I):
        return "Lai Ching-te leaving Taiwan's presidency by year-end"
    office_exit = re.match(
        r"^Will\s+(.+?)\s+be\s+out\s+as\s+(.+?)\s+Prime Minister\s+by\s+(.+)$",
        text,
        flags=re.I,
    )
    if office_exit:
        subject, country, deadline = office_exit.groups()
        return (
            f"{subject.strip()} to leave office as {country.strip()}'s "
            f"prime minister by {deadline.strip()}"
        )
    if re.search(r"Fed Pause.*next three decisions", text, flags=re.I):
        return "Fed expected to hold rates at its April, June and July meetings"
    if re.search(r"ACA premium tax credits not be extended.*Democratic Party win the House", text, flags=re.I):
        return "ACA tax credits to lapse while Democrats win the U.S. House in 2026"
    if re.search(r"Partido Liberal \(PL\).*most seats.*Brazilian Senate election", text, flags=re.I):
        return "Partido Liberal to win most seats in Brazil's next Senate election"
    if re.search(r"at least 3000 measles cases.*U\.S\. in 2026", text, flags=re.I):
        return "U.S. measles cases to exceed 3,000 in 2026"
    no_release = re.match(
        r"^Will\s+there be no next\s+(.+?)\s+model\s+release\s+by\s+(.+)$",
        text,
        flags=re.I,
    )
    if no_release:
        model, deadline = no_release.groups()
        month = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\b", deadline, flags=re.I)
        if month:
            return f"{model.strip()} model release not expected in {month.group(1)}"
        return f"{model.strip()} model release not expected by {deadline.strip()}"
    if not re.match(r"^Will\s+", text, flags=re.I):
        return text
    body = re.sub(r"^Will\s+", "", text, flags=re.I).strip()
    if re.search(r"no change in Fed interest rates", body, flags=re.I):
        return "Fed July rate hold"
    price_match = re.match(r"^the price of (.+?)\s+be\s+(.+)$", body, flags=re.I)
    if price_match:
        asset, outcome = price_match.groups()
        return f"{asset.strip()} to finish {outcome.strip()}"
    prime_minister_match = re.match(
        r"^(.+?)\s+be\s+the\s+next\s+Prime Minister\s+of\s+(.+)$",
        body,
        flags=re.I,
    )
    if prime_minister_match:
        subject, country = prime_minister_match.groups()
        return f"{subject.strip()} as {country.strip()}'s next prime minister"
    richest_match = re.match(r"^(.+?)\s+be\s+richest person\s+(.+)$", body, flags=re.I)
    if richest_match:
        subject, timing = richest_match.groups()
        return f"{subject.strip()} to be richest person {timing.strip()}"
    for verb in (
        " qualify for ", " advance to ", " qualify ", " advance ",
        " announce ", " approve ", " release ", " resign ", " retire ",
        " invade ", " strike ", " sign ", " meet ", " launch ", " cancel ",
        " nominate ", " cut ", " raise ", " lower ", " hold ", " have ", " get ", " use ",
        " be ", " win ", " become ", " reach ",
    ):
        if verb in body.lower():
            index = body.lower().index(verb)
            subject = body[:index].strip()
            outcome = body[index + len(verb):].strip()
            infinitive = verb.strip()
            if subject.lower() == "there" and infinitive == "be":
                outcome = outcome[:1].upper() + outcome[1:]
                return outcome
            subject = subject[:1].upper() + subject[1:]
            return f"{subject} to {infinitive} {outcome}".strip()
    return body


def _certainty_surface_phrase(event: str, *, high: bool) -> str:
    """Return the event itself; the section and probability provide the frame."""
    event = re.sub(r"\s+", " ", str(event or "this outcome")).strip()
    return event


def _certain_news_headline(value: Any) -> str:
    """Write a readable high-consensus headline without AI filler."""
    return _certainty_surface_phrase(_certainty_event_phrase(value), high=True)


def _unlikely_news_headline(value: Any) -> str:
    """Write a readable low-consensus headline without recycled negatives."""
    return _certainty_surface_phrase(_certainty_event_phrase(value), high=False)


def _certainty_ticker_label(value: Any, probability: float) -> str:
    """Write a complete, compact label for the live certainty tape."""
    headline = _unlikely_news_headline(value) if probability <= 10 else _certain_news_headline(value)
    # This tape scrolls horizontally, so preserving a complete proposition is
    # more important than forcing a fragment into a static card-width budget.
    return _bounded_surface_label(headline, max_words=15, max_chars=180)


def _new_market_headline(value: Any, *, event_title: Any = None) -> str:
    """Turn a new venue question into one clear event label without odds."""
    text = re.sub(r"\s+", " ", str(value or "New market")).strip().rstrip("?")
    event_text = re.sub(r"\s+", " ", str(event_title or "")).strip().rstrip("?")
    text = re.sub(
        r"^(?:thin support|pricing skepticism|market consensus|new market|first read)\s*[:\-]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s+[xX]\s+", "-", text)
    text = text[:1].upper() + text[1:]
    # New-market questions commonly split one event across several deadlines.
    # Surface the complete calendar-year event instead of one short-dated leg.
    visit = re.match(r"^Will\s+(.+?)\s+visit\s+(.+?)\s+by\s+(.+)$", text, flags=re.I)
    if visit:
        subject, location, deadline = visit.groups()
        year = re.search(r"\b(20\d{2})\b", deadline)
        year_text = year.group(1) if year else str(datetime.now(timezone.utc).year)
        return f"{subject.strip()} visit to {location.strip()} by {year_text}"
    there_be = re.match(r"^Will\s+there be\s+(.+)$", text, flags=re.I)
    if there_be:
        outcome = there_be.group(1).strip()
        return outcome[:1].upper() + outcome[1:]
    target = re.match(r"^Will\s+(.+?)\s+reach\s+([^\s]+)(?:\s+(.+))?$", text, flags=re.I)
    if target:
        subject, level, timing = target.groups()
        timing_text = f" for {timing.strip()}" if timing else ""
        return f"{subject.strip()} {level.strip()} target{timing_text}"
    ceasefire = re.match(r"^(?:Will\s+)?(.+?)\s+(?:effective\s+)?ceasefire\s+(.+)$", text, flags=re.I)
    if ceasefire:
        parties, timing = ceasefire.groups()
        parties = parties.strip()
        parties = parties[:1].upper() + parties[1:]
        return f"{parties} ceasefire {timing.strip()}"
    withdrawal = re.match(r"^Will\s+(.+?)\s+announce withdrawal from\s+(.+)$", text, flags=re.I)
    if withdrawal:
        subject, detail = withdrawal.groups()
        subject = subject.strip()
        subject = subject[:1].upper() + subject[1:]
        return f"{subject} withdrawal from {detail.strip()}"
    capture = re.match(r"^Will\s+(.+?)\s+capture\s+(.+)$", text, flags=re.I)
    if capture:
        subject, detail = capture.groups()
        subject = subject.strip()
        subject = subject[:1].upper() + subject[1:]
        return f"{subject} capture of {detail.strip()}"
    acquired = re.match(r"^Will\s+(.+?)\s+be acquired\s+(.+)$", text, flags=re.I)
    if acquired:
        subject, timing = acquired.groups()
        subject = subject.strip()
        subject = subject[:1].upper() + subject[1:]
        return f"{subject} acquisition {timing.strip()}"
    meeting = re.match(r"^(.+?)\s+diplomatic meeting\s+(.+)$", text, flags=re.I)
    if meeting:
        parties, timing = meeting.groups()
        parties = parties.strip()
        parties = parties[:1].upper() + parties[1:]
        return f"{parties} diplomatic meeting {timing.strip()}"
    asset_event = re.match(
        r"^(?:What(?: price)? will|Where will)\s+(.+?)\s+hit\s+in\s+(.+)$",
        event_text,
        flags=re.I,
    )
    if asset_event:
        subject, timing = asset_event.groups()
        subject = re.sub(r"\s+\([A-Z0-9.-]+\)\s*$", "", subject.strip())
        return f"{subject} price levels in {timing.strip()}"
    future_action = re.match(
        r"^Will\s+(.+?)\s+"
        r"(target|approve|adopt|announce|ban|be|begin|cancel|cut|enter|hit|hold|host|"
        r"join|launch|leave|normalize|pass|reach|release|resume|return|sign|start|"
        r"strike|visit|withdraw)\s+(.+)$",
        text,
        flags=re.I,
    )
    if future_action:
        subject, verb, detail = future_action.groups()
        return f"{subject.strip()} to {verb.lower()} {detail.strip()}"
    # A new-market panel is a declarative label, not a copied venue question.
    # Preserve question grammar when no safe declarative transformation exists.
    # A complete proposition is preferable to a fragment such as
    # "The Odyssey be the #1 searched movie".
    return text


def _new_market_declarative_headline(item: dict[str, Any]) -> str:
    """Choose a usable declarative label for a New Markets card.

    Upstream records frequently provide both a cleaned headline and the raw
    venue question. Prefer the cleaned version, then fall back to the question
    only when the normalizer can turn it into a declarative proposition.
    """
    event_title = item.get("eventTitle") or item.get("event_title")
    for value in (item.get("headline"), item.get("question")):
        if not str(value or "").strip():
            continue
        headline = _new_market_headline(value, event_title=event_title)
        if headline and not headline.lstrip().lower().startswith("will ") and "?" not in headline:
            return headline
    return ""


_SPECIAL_SURFACE_BETTING_RE = re.compile(
    r"\b(?:exact score|o/u|over/under|spread|handicap|game \d+ winner|map \d+|bo\d)\b|"
    r"\b(?:vs\.?|versus)\b.*\b(?:winner|draw|total)\b",
    re.IGNORECASE,
)

_INCOMPLETE_MARKET_DEADLINE_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?\s+\d{1,3}\s*$",
    re.IGNORECASE,
)

_PUBLIC_EDITORIAL_EXCLUSION_RE = re.compile(
    r"\b(?:"
    r"(?:crypto\s+)?token\s+(?:launch|listing)|launch(?:ing)?\s+(?:a\s+)?(?:new\s+)?(?:crypto\s+)?token|"
    r"airdrop|(?:nft|non[-\s]?fungible token)(?:\s+launch|\s+drop)?|fdv|"
    r"elon\s+musk.*\b(?:tweets?|posts?)\b|(?:tweet|post)\s+count"
    r")\b",
    re.IGNORECASE,
)


def _is_excluded_public_editorial_topic(item: dict[str, Any]) -> bool:
    """Keep token-launch and personal-post-count contracts off every public rail."""
    text = " ".join(
        str(item.get(key) or "")
        for key in ("question", "headline", "subtitle", "eventTitle", "eventSlug", "slug", "marketId")
    )
    return bool(_PUBLIC_EDITORIAL_EXCLUSION_RE.search(text))


# League-prefixed venue slugs (mlb-nym-phi-2026-07-16, nba-bos-lal-...) are the
# most reliable sports signal when the question text itself is just two teams.
_SPORTS_SLUG_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:mlb|nba|nfl|nhl|mls|wnba|ncaab|ncaaf|epl|ufc|f1|pga|atp|wta|lpl|lck|cs2|dota2|ipl|nfl-draft|nascar)-",
    flags=re.I,
)
_EDITORIAL_FUTURE_SPORTS_RE = re.compile(
    r"\b(?:"
    r"ballon d['’]?or|golden (?:ball|boot)|world cup|champions league|"
    r"premier league|super bowl|stanley cup|world series|"
    r"wimbledon|australian open|french open|u\.?s\.? open|"
    r"nba (?:title|championship)|formula 1|f1 (?:driver|constructor)"
    r")\b.*\b(?:win|winner|champion|championship|title|award|qualify)\w*\b|"
    r"\b(?:win|winner|champion|championship|title|award|qualify)\w*\b.*\b(?:"
    r"ballon d['’]?or|golden (?:ball|boot)|world cup|champions league|"
    r"premier league|super bowl|stanley cup|world series|"
    r"wimbledon|australian open|french open|u\.?s\.? open|nba|formula 1|f1"
    r")\b",
    flags=re.I,
)


def _is_editorial_future_sports_event(item: dict[str, Any], text: str | None = None) -> bool:
    """Allow broad future tournament/award markets, never game-level props."""
    combined = text or " ".join(
        str(item.get(key) or "")
        for key in ("question", "headline", "eventTitle", "eventSlug", "marketId", "slug")
    )
    return bool(_EDITORIAL_FUTURE_SPORTS_RE.search(combined))


def _is_premium_special_surface_item(item: dict[str, Any]) -> bool:
    if _is_excluded_public_editorial_topic(item):
        return False
    text = _public_category_text(item)
    category = _infer_category(text, item.get("category"))
    future_sports = category == "SPORTS" and _is_editorial_future_sports_event(item, text)
    if category == "WEIRD" or (category == "SPORTS" and not future_sports):
        return False
    slug_text = " ".join(
        str(item.get(key) or "")
        for key in ("eventSlug", "marketSlug", "slug", "marketId")
    ).lower()
    # Venue sports slugs are league-prefixed and hyphenated (mlb-nym-phi-...),
    # which word-keyword sports lists never match.
    if _SPORTS_SLUG_RE.search(slug_text) and not future_sports:
        return False
    # Game questions are phrased "Team A vs. Team B"; the period defeats the
    # plain " vs " keyword, so premium surfaces reject the pattern directly.
    if re.search(r"\bvs\.?\b", str(item.get("question") or item.get("headline") or ""), flags=re.I):
        return False
    if _SPECIAL_SURFACE_BETTING_RE.search(text):
        return False
    # Reject malformed provider rows such as "... by December 31, 2". A
    # premium headline must never guess or expose a truncated deadline.
    if any(
        _INCOMPLETE_MARKET_DEADLINE_RE.search(
            str(item.get(key) or "").rstrip(" ?.")
        )
        for key in ("question", "headline", "eventTitle")
    ):
        return False
    if re.search(r"\b(?:fifwc|fdv|metadao|public sale|count binface|exactly\s+\d+)\b", text, flags=re.I):
        return False
    return True


def _has_special_surface_lifetime(item: dict[str, Any]) -> bool:
    deadline = effective_deadline_at(item)
    if not deadline:
        return False
    remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
    return remaining >= SPECIAL_SURFACE_MIN_REMAINING_HOURS * 3600


def _certain_news_within_horizon(item: dict[str, Any], *, max_days: int) -> bool:
    """Keep certainty surfaces useful for the next three months, not years."""
    deadline = effective_deadline_at(item)
    if not deadline:
        return False
    remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
    return (
        remaining >= SPECIAL_SURFACE_MIN_REMAINING_HOURS * 3600
        and remaining <= max_days * 24 * 3600
    )


def _special_key(item: dict[str, Any]) -> str:
    return str(item.get("eventSlug") or item.get("event_slug") or item.get("marketId") or item.get("slug") or "")


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_certain_news_item(
    item: dict[str, Any],
    *,
    max_days: int = CERTAIN_NEWS_FALLBACK_MAX_DAYS,
) -> bool:
    if _source_key(item.get("source")) not in _public_launch_source_keys():
        return False
    if not _is_general_public_story(item):
        return False
    if not is_public_current_market(item, allow_near_settled=True):
        return False
    if not _has_special_surface_lifetime(item) or not _certain_news_within_horizon(item, max_days=max_days):
        return False
    if not _is_premium_special_surface_item(item):
        return False
    evidence_at = _parse_timestamp(
        item.get("updatedAt")
        or item.get("observedAt")
        or (item.get("freshness") or {}).get("updatedAt")
    )
    if evidence_at and (datetime.now(timezone.utc) - evidence_at).total_seconds() > CERTAIN_NEWS_MAX_EVIDENCE_AGE_HOURS * 3600:
        return False
    probability = _as_float(item.get("probability"), -1)
    if not (80 <= probability < 99):
        return False
    if not _special_surface_activity_ok(
        item,
        min_polymarket_volume=CERTAIN_NEWS_MIN_VOLUME,
        min_polymarket_liquidity=CERTAIN_NEWS_MIN_LIQUIDITY,
    ):
        return False
    return _valid_public_url(item.get("sourceUrl") or item.get("url"))


def _special_surface_activity_ok(
    item: dict[str, Any],
    *,
    min_polymarket_volume: float,
    min_polymarket_liquidity: float,
) -> bool:
    """Apply venue-native activity floors without comparing unlike volume units."""
    if _source_key(item.get("source")) == "kalshi":
        return (
            _as_float(item.get("activityValue") or item.get("activity_value"))
            >= KALSHI_MIN_CONTRACTS_24H
            and _as_float(item.get("bookDepthRaw") or item.get("liquidityRaw"))
            >= KALSHI_MIN_RESTING_BID_DEPTH_DOLLARS
        )
    return (
        _as_float(item.get("volumeRaw")) >= min_polymarket_volume
        and _as_float(item.get("liquidityRaw")) >= min_polymarket_liquidity
    )


def _is_new_market_item(item: dict[str, Any], *, max_age_hours: float = NEW_MARKETS_MAX_AGE_HOURS) -> bool:
    if _source_key(item.get("source")) not in _public_launch_source_keys():
        return False
    # New Markets is an editorial discovery rail, not an asset-price rail.
    # Apply the same authoritative-question filter used by the other public
    # surfaces before spending work on headline/priority selection.
    if not _is_general_public_story(item):
        return False
    if not is_public_current_market(item):
        return False
    text = " ".join(
        str(item.get(key) or "")
        for key in ("question", "headline", "eventTitle", "eventSlug", "marketId", "slug")
    )
    if _infer_category(text, item.get("category")) == "CRYPTO":
        return False
    if not _has_special_surface_lifetime(item) or not _is_premium_special_surface_item(item):
        return False
    # The New Markets rail is a concise editorial panel. If the normalizer
    # cannot make a declarative card heading, reject the raw question instead
    # of letting the public QA gate fail at the end of a full cycle.
    if not _new_market_declarative_headline(item):
        return False
    first_seen = _parse_timestamp(item.get("firstSeenAt") or item.get("created_at"))
    if not first_seen or (datetime.now(timezone.utc) - first_seen).total_seconds() > max_age_hours * 3600:
        return False
    if not _special_surface_activity_ok(
        item,
        min_polymarket_volume=NEW_MARKETS_MIN_VOLUME,
        min_polymarket_liquidity=NEW_MARKETS_MIN_LIQUIDITY,
    ):
        return False
    return _valid_public_url(item.get("sourceUrl") or item.get("url"))


def _select_special_rows(
    items: list[dict[str, Any]],
    predicate,
    limit: int,
    priority=None,
    *,
    excluded: set[str] | None = None,
    diversify_topics: bool = False,
) -> list[dict[str, Any]]:
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    seen_topics: set[str] = set()
    blocked = set(excluded or ())
    for item in sorted(items, key=lambda row: (
        priority(row) if priority else 0,
        _as_float(row.get("volumeRaw")),
        _as_float(row.get("liquidityRaw")),
        _as_float(row.get("probability")),
    ), reverse=True):
        key = _special_key(item)
        topic_key = _special_topic_key(item)
        market_identity = _public_market_identity(item)
        if (
            not key
            or key in seen
            or (diversify_topics and topic_key in seen_topics)
            or market_identity in blocked
            or not predicate(item)
        ):
            continue
        seen.add(key)
        if diversify_topics:
            seen_topics.add(topic_key)
        if market_identity:
            blocked.add(market_identity)
        chosen.append(item)
        if len(chosen) >= limit:
            break
    return chosen


def _special_surface_candidates(
    all_markets: list[tuple[dict[str, Any], dict[str, Any] | None]],
    surface: str,
    predicate,
) -> list[dict[str, Any]]:
    """Stream special-rail candidates without expanding the full universe.

    The current market table can contain more than one hundred thousand rows.
    Building a rich frontend object for every row just to select three Certain
    News or New Market cards exhausts the small production VPS. Every market is
    still evaluated; only rows that satisfy the surface predicate are retained.
    """
    rows: list[dict[str, Any]] = []
    for market, snapshot in all_markets:
        item = _special_surface_item(market, snapshot, surface)
        if predicate(item):
            rows.append(item)
    return rows


def _select_certain_news(items: list[dict[str, Any]], *, excluded: set[str] | None = None) -> list[dict[str, Any]]:
    near_term = _select_special_rows(
        [row for row in items if isinstance(row, dict)],
        lambda row: _is_certain_news_item(row, max_days=CERTAIN_NEWS_PREFERRED_MAX_DAYS),
        3,
        priority=_certain_news_priority,
        excluded=excluded,
        diversify_topics=True,
    )
    if len(near_term) >= 3:
        return near_term
    selected_ids = {
        identity
        for identity in (_public_market_identity(row) for row in near_term)
        if identity
    }
    fallback = _select_special_rows(
        [row for row in items if isinstance(row, dict)],
        lambda row: (
            _is_certain_news_item(row, max_days=CERTAIN_NEWS_FALLBACK_MAX_DAYS)
            and not _certain_news_within_horizon(row, max_days=CERTAIN_NEWS_PREFERRED_MAX_DAYS)
        ),
        3 - len(near_term),
        priority=_certain_news_priority,
        excluded=set(excluded or ()) | selected_ids,
        diversify_topics=True,
    )
    return near_term + fallback


def _is_certain_ticker_item(item: dict[str, Any]) -> bool:
    """Return current, liquid contracts priced at a meaningful extreme."""
    return _is_certain_news_item(item, max_days=CERTAIN_NEWS_FALLBACK_MAX_DAYS)


def _select_certain_ticker(items: list[dict[str, Any]], *, excluded: set[str] | None = None) -> list[dict[str, Any]]:
    return _select_special_rows(
        [row for row in items if isinstance(row, dict)],
        _is_certain_ticker_item,
        15,
        priority=_certain_news_priority,
        excluded=excluded,
        diversify_topics=True,
    )


def _select_new_markets(items: list[dict[str, Any]], *, excluded: set[str] | None = None) -> list[dict[str, Any]]:
    # Do not let a 24-72 hour-old market outrank a fresh launch purely because
    # it has more volume. Older rows only fill genuine daily discovery gaps.
    primary = _select_special_rows(
        [row for row in items if isinstance(row, dict)],
        lambda row: _is_new_market_item(row, max_age_hours=NEW_MARKETS_PRIMARY_MAX_AGE_HOURS),
        3,
        priority=_new_market_topic_priority,
        excluded=excluded,
        diversify_topics=True,
    )
    if len(primary) >= 3:
        return primary

    primary_ids = {
        identity
        for identity in (_public_market_identity(row) for row in primary)
        if identity
    }
    fallback = _select_special_rows(
        [row for row in items if isinstance(row, dict)],
        lambda row: _is_new_market_item(row, max_age_hours=NEW_MARKETS_MAX_AGE_HOURS),
        3 - len(primary),
        priority=_new_market_topic_priority,
        excluded=set(excluded or ()) | primary_ids,
        diversify_topics=True,
    )
    return [*primary, *fallback]


def _new_market_topic_priority(item: dict[str, Any]) -> int:
    """Prefer broad-interest politics/technology/world launches over finance."""
    text = " ".join(str(item.get(key) or "") for key in ("category", "question", "headline", "eventTitle")).lower()
    if re.search(r"\b(politic|election|government|president|senate|governor|tech|openai|anthropic|artificial intelligence|ai|science|world|geopolit)\w*\b", text):
        return 3
    if re.search(r"\b(crypto|bitcoin|ethereum|token|airdrop|fdv|finance|stock|price|valuation|ipo|fed|rate)\w*\b", text):
        return 0
    return 2


def _certain_news_topic_priority(item: dict[str, Any]) -> int:
    """Rank broad, useful consensus intelligence above tail-market noise."""
    text = " ".join(str(item.get(key) or "") for key in ("question", "headline", "eventTitle")).lower()
    score = 0
    if re.search(r"\b(fed|interest rate|inflation|cpi|rate cut|rate hike)\b", text):
        score += 10
    if re.search(r"\b(openai|anthropic|nvidia|artificial intelligence|ai|spacex)\b", text):
        score += 9
    if re.search(r"\b(ceasefire|nuclear|invasion|war|iran|israel|ukraine|taiwan)\b", text):
        score += 8
    if re.search(r"\b(president|governor|senate|election|nominee|prime minister)\b", text):
        score += 7
    if re.search(r"\b(richest person|market cap|ipo|acquired)\b", text):
        score += 6
    if re.search(r"\b(exactly|fdv|airdrop|token launch)\b", text):
        score -= 5
    return score


def _certain_news_priority(item: dict[str, Any]) -> tuple[int, int]:
    """Prefer near-term consensus, with a limited 61-90 day fallback.

    Deadline proximity is intentionally the first sort key: a liquid 90%+
    market resolving within two months is more useful daily intelligence than
    an otherwise identical 2027 contract.  Topic relevance only breaks the
    tie within a proximity band.
    """
    deadline = effective_deadline_at(item)
    if deadline is None:
        proximity = 0
    else:
        hours = max(0.0, (deadline - datetime.now(timezone.utc)).total_seconds() / 3600)
        if hours <= 24 * CERTAIN_NEWS_PREFERRED_MAX_DAYS:
            proximity = 4
        elif hours <= 24 * CERTAIN_NEWS_FALLBACK_MAX_DAYS:
            proximity = 3
        else:
            proximity = 0
    return proximity, _certain_news_topic_priority(item)


def _special_topic_key(item: dict[str, Any]) -> str:
    """Return a broad editorial topic key for premium-rail diversification."""
    text = " ".join(
        str(item.get(key) or "")
        for key in ("question", "headline", "eventTitle", "eventSlug")
    ).lower()
    if re.search(r"\b(?:openai|anthropic|spacex|artificial intelligence|ai)\b", text):
        return "tech:ai"
    if re.search(r"\b(?:fed|federal reserve|interest rate|rate cut|rate hike|inflation|cpi)\b", text):
        return "macro:policy"
    if re.search(r"\b(?:ceasefire|nuclear|invasion|war|iran|israel|ukraine|taiwan)\b", text):
        return "world:geopolitics"
    if re.search(r"\b(?:election|primary|nominee|senate|governor|president|prime minister|house seat)\b", text):
        return "politics:elections"
    if re.search(r"\b(?:richest person|wealth)\b", text):
        return "business:wealth"
    if re.search(r"\bipo\b", text):
        return "business:ipo"
    event_key = str(
        item.get("eventSlug")
        or item.get("event_slug")
        or item.get("eventId")
        or item.get("event_id")
        or item.get("marketId")
        or item.get("slug")
        or "market"
    ).lower()
    return f"event:{event_key}"


def _normalize_source_health(source_health: Any, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge source-health rows by canonical source key for frontend use."""
    item_counts: dict[str, int] = {}
    for item in items:
        key = _source_key(item.get("source"))
        if key not in _public_launch_source_keys():
            continue
        item_counts[key] = item_counts.get(key, 0) + 1

    if isinstance(source_health, dict):
        raw_rows = [
            dict(value, source=key) if isinstance(value, dict) else {"source": key, "status": str(value)}
            for key, value in source_health.items()
        ]
    elif isinstance(source_health, list):
        raw_rows = [dict(row) for row in source_health if isinstance(row, dict)]
    else:
        raw_rows = []

    merged: dict[str, dict[str, Any]] = {}
    for row in raw_rows:
        key = _source_key(row.get("source"))
        if key not in _public_launch_source_keys():
            continue
        meta = _source_meta(key)
        current = merged.setdefault(key, {
            "source": key,
            "label": meta["label"],
            "logo": meta["logo"],
            "color": meta["color"],
            "collectorStatus": "unknown",
            "collectorCount": 0,
            "publishableSignals": item_counts.get(key, 0),
            "lastSuccessAt": None,
            "lastFailureAt": None,
            "lastError": None,
            "displayStatus": "offline",
            "message": "",
        })
        count = int(row.get("last_count") or row.get("collectorCount") or 0)
        if count >= int(current.get("collectorCount") or 0):
            current["collectorStatus"] = row.get("status") or row.get("collectorStatus") or current["collectorStatus"]
            current["collectorCount"] = count
            current["lastSuccessAt"] = row.get("last_success_at") or row.get("lastSuccessAt")
            current["lastFailureAt"] = row.get("last_failure_at") or row.get("lastFailureAt")
            current["lastError"] = row.get("last_error") or row.get("lastError")

    for key, meta in SOURCE_META.items():
        if key not in _public_launch_source_keys():
            continue
        row = merged.setdefault(key, {
            "source": key,
            "label": meta["label"],
            "logo": meta["logo"],
            "color": meta["color"],
            "collectorStatus": "not_seen",
            "collectorCount": 0,
            "publishableSignals": 0,
            "lastSuccessAt": None,
            "lastFailureAt": None,
            "lastError": None,
            "displayStatus": "offline",
            "message": "",
        })
        row["publishableSignals"] = item_counts.get(key, 0)
        if row["publishableSignals"]:
            row["displayStatus"] = "live"
            row["message"] = f"{row['publishableSignals']} publishable PMN signals."
        elif row.get("collectorStatus") == "healthy":
            row["displayStatus"] = "empty"
            row["message"] = "Collector reachable, but no publishable PMN signals in this refresh."
        elif row.get("collectorStatus") == "not_seen":
            row["displayStatus"] = "offline"
            row["message"] = "Source has not produced data in this run."
        else:
            row["displayStatus"] = "offline"
            row["message"] = row.get("lastError") or "Collector is not producing usable data."

    order = {"polymarket": 0, "kalshi": 1, "galaxy": 2}
    return sorted(merged.values(), key=lambda row: order.get(row["source"], 99))


def build_data_json(stories: list[dict[str, Any]], existing_path: str | Path | None = None, source_health: Any = None) -> dict[str, Any]:
    """Build the data.json payload from curated story objects.

    Maintains backward compatibility with the frontend expectations:
        items  -> list of market-like objects
        meta   -> timestamp, source count, story count
    """
    items = [_frontend_item(s) for s in stories if _is_public_reset_signal(s)]
    movement_items = [x for x in items if _is_movement_item(x)]
    first_read_items = [x for x in items if x not in movement_items]
    by_score = sorted(items, key=lambda x: float(x.get("editorialScore") or 0), reverse=True)
    by_movement = sorted(movement_items, key=_movement_sort_key, reverse=True)
    by_frontpage = sorted([x for x in movement_items if _is_public_homepage_item(x)], key=_frontpage_importance_score, reverse=True)
    ranked_items = by_frontpage + [x for x in by_movement + [y for y in by_score if y not in by_movement] if x not in by_frontpage]

    lead = ranked_items[0] if ranked_items else None
    payload = {
        "generated_at": _utc_now(),
        "source_note": "Prediction Market Intel curated market-implied signals from public prediction-market data.",
        "sources": sorted({x.get("source") for x in items if x.get("source")}),
        "backend_status": ["Prediction Market Intel publisher generated from curated signal/story objects"],
        "lead": lead,
        "hot": ranked_items[:12],
        "sharp_moves": by_movement[:10],
        "first_readings": first_read_items[:12],
        "high_probability": [x for x in items if (x.get("probability") or 0) >= 75][:10],
        "tail_risks": [x for x in items if 0 < (x.get("probability") or 0) <= 15][:10],
        "mild": items[12:40],
        "kalshi_markets": [x for x in items if str(x.get("source")).lower() == "kalshi"],
        "items": ranked_items,
        "sourceHealth": _normalize_source_health(source_health, items),
        "meta": {
            "generatedAt": _utc_now(),
            "storyCount": len(items),
            "source": "pmn-publisher",
        },
    }
    return payload


def build_frontend_v2(
    stories: list[dict[str, Any]],
    source_health: Any = None,
    all_markets: list[tuple[dict[str, Any], dict[str, Any] | None]] | None = None,
    allocated: dict[str, list[dict[str, Any]]] | None = None,
    rail_candidates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the richer newsroom payload used by the next frontend.

    Args:
        stories: Curated story dicts (lead, breaking, trending come from here).
        source_health: Optional source health rows.
        all_markets: Optional list of (market_dict, snapshot_dict) tuples to
            populate browse mode and category desks with every tracked market.
    """
    story_items = [_frontend_item(s) for s in stories if _is_public_reset_signal(s)]
    movement_story_items = [x for x in story_items if _is_movement_item(x)]
    first_read_story_items = [x for x in story_items if x not in movement_story_items]

    # The public homepage should stay editorial and small. We only expose
    # curated story items here, not the entire tracked market universe.
    all_items = list(story_items)

    # If allocated sections are provided, use them for split surfaces
    window_candidate_items: list[dict[str, Any]] = []
    window_inventory_items: list[dict[str, Any]] = []
    top_story_inventory_items: list[dict[str, Any]] = []
    canonical_live_move_mode = bool(allocated is not None and "live_moves" in allocated)
    canonical_current_items: list[dict[str, Any]] = []
    if allocated:
        hero_items = [_frontend_item(c) for c in allocated.get("hero", []) if _is_public_homepage_item(c)]
        homepage_items = [
            _frontend_item(c)
            for c in allocated.get("homepage", [])
            if _is_public_homepage_item(c) and _is_general_public_story(c)
        ]
        live_move_items = [
            _frontend_item(c)
            for c in allocated.get("live_moves", [])
            if _is_public_homepage_item(c) and _is_general_public_story(c)
        ]
        window_inventory_items = [
            _frontend_item(c)
            for c in allocated.get("window_inventory", [])
            if _is_public_homepage_item(c) and _is_general_public_story(c)
        ]
        top_story_inventory_items = [
            _frontend_item(c)
            for c in allocated.get("top_story_inventory", [])
            if _is_public_homepage_item(c) and _is_general_public_story(c)
        ]
        brief_items = [
            _frontend_item(c)
            for c in allocated.get("brief", [])
            if _is_public_homepage_item(c) and _is_general_public_story(c)
        ]
        asset_rail_items = [_frontend_item(c) for c in allocated.get("asset_rail", []) if _is_public_reset_signal(c)]
        finance_allocated_items = [_frontend_item(c) for c in allocated.get("finance_section", []) if _is_public_reset_signal(c)]
        browse_items = [_frontend_item(c) for c in allocated.get("browse", []) if _is_public_reset_signal(c)]
        api_items = [_frontend_item(c) for c in allocated.get("api", []) if _is_public_reset_signal(c)]
        # Canonical live rows are authoritative whenever they exist. A caller
        # may omit them in a lightweight/static build, where the supplied
        # story set is the only current input and remains a safe fallback.
        canonical_current_items = list(live_move_items) if live_move_items else list(story_items)
        if window_inventory_items:
            window_candidate_items = _unique_frontend_items(window_inventory_items + top_story_inventory_items)
        elif top_story_inventory_items:
            window_candidate_items = list(top_story_inventory_items)
        elif canonical_live_move_mode:
            window_candidate_items = [item for item in canonical_current_items if _is_public_homepage_item(item)]
        else:
            window_candidate_items = [
                item for item in (hero_items + live_move_items + homepage_items + brief_items + asset_rail_items + finance_allocated_items + browse_items + api_items + story_items)
                if _is_public_homepage_item(item)
            ]
        # Do not reserve a provisional hero here. The strict Top Story gate
        # below is authoritative; reserving one early removes it from the live
        # shelf even when it is later rejected as an unqualified lead.
        used_public: set[str] = set()
        hero_items = _dedupe_surface(hero_items, used_public, 1)
        homepage_items = _dedupe_surface(homepage_items, used_public, None)
        if canonical_live_move_mode:
            # Public lead/breaking cards should not repeat the same contract in
            # multiple windows; the API and window sections still expose every
            # canonical window row.
            used_cards = {_public_market_identity(item) for item in hero_items if _public_market_identity(item)}
            live_move_items = _dedupe_homepage_cards(live_move_items, used_cards, None)
        else:
            live_move_items = _dedupe_surface(live_move_items, set(), None)
        brief_items = _dedupe_surface(brief_items, used_public, None)
        browse_items = _dedupe_surface(browse_items, used_public, None)
        api_items = _dedupe_surface(api_items, used_public, None)
        all_items = _unique_frontend_items(
            hero_items + canonical_current_items + window_inventory_items + top_story_inventory_items + homepage_items
            + brief_items + asset_rail_items + finance_allocated_items
            + browse_items + api_items
            # In canonical mode, raw story input can be a stale persistence
            # row. It must not compete with verified live moves unless the
            # live feed is absent, in which case canonical_current_items holds
            # that explicit fallback.
            + ([] if canonical_live_move_mode else story_items)
        )
        if not window_candidate_items:
            window_candidate_items = list(all_items)
    else:
        by_score = sorted(story_items, key=lambda x: float(x.get("editorialScore") or 0), reverse=True)
        by_move = sorted(movement_story_items, key=_movement_sort_key, reverse=True)
        ranked_story_items = [
            x for x in by_move + [x for x in by_score if x not in by_move]
            if _is_public_homepage_item(x) and _is_general_public_story(x)
        ]
        used_public: set[str] = set()
        hero_items = _dedupe_surface(ranked_story_items, used_public, 1)
        homepage_items = _dedupe_surface(ranked_story_items, used_public, None)
        live_move_items = _dedupe_surface(
            [x for x in by_move if _is_general_public_story(x)],
            set(),
            None,
        )
        brief_items = _dedupe_surface(ranked_story_items, used_public, None)
        browse_items = _dedupe_surface(all_items, used_public, None)
        api_items = _dedupe_surface(all_items, used_public, None)
        window_candidate_items = list(all_items)

    source_rows = _normalize_source_health(source_health, all_items)

    short_lead_pool = _top_story_candidates(
        hero_items + live_move_items + window_inventory_items + top_story_inventory_items + homepage_items
        + brief_items + browse_items + api_items
        + ([] if canonical_live_move_mode else story_items)
    )
    if short_lead_pool:
        hero_items = [short_lead_pool[0]]
        homepage_items = [x for x in homepage_items if x.get("slug") != hero_items[0].get("slug")]
    else:
        hero_items = []

    categories: dict[str, list[dict[str, Any]]] = {
        "world": [],
        "macro": [],
        "crypto": [],
        "politics": [],
        "tech": [],
        "sports": [],
        "weird": [],
    }
    for item in homepage_items + brief_items:
        cat = str(item.get("category") or "").upper()
        if cat == "WORLD":
            categories["world"].append(item)
        elif cat in {"MACRO", "ECONOMY", "COMMODITIES"}:
            categories["macro"].append(item)
        elif cat == "CRYPTO":
            categories["crypto"].append(item)
        elif cat == "POLITICS":
            categories["politics"].append(item)
        elif cat == "TECH":
            categories["tech"].append(item)
        elif cat == "SPORTS":
            categories["sports"].append(item)
        else:
            categories["weird"].append(item)

    topic_map: dict[str, dict[str, Any]] = {}
    for item in homepage_items + brief_items:
        key = item.get("clusterKey") or item.get("topicKey") or "market"
        row = topic_map.setdefault(key, {
            "clusterKey": key,
            "label": item.get("clusterLabel") or _cluster_label(key),
            "count": 0,
            "volume24h": 0.0,
            "topProbability": 0,
            "dominantSource": item.get("source"),
        })
        row["count"] += 1
        row["volume24h"] += float(item.get("volumeRaw") or 0)
        row["topProbability"] = max(float(row["topProbability"] or 0), float(item.get("probability") or 0))
    hot_topics = sorted(topic_map.values(), key=lambda x: (x["volume24h"], x["count"]), reverse=True)[:12]
    live_sources = sum(1 for row in source_rows if row.get("publishableSignals"))
    source_gaps = [str(row["label"]).replace(" Research", "") for row in source_rows if not row.get("publishableSignals")]
    canonical_window_items = window_candidate_items or (
        live_move_items + homepage_items + brief_items + browse_items + api_items + story_items
    )
    canonical_window_identities = {
        _public_item_identity(item)
        for item in canonical_window_items
        if _public_item_identity(item)
    }
    # A hero must remain in its native shelf, but canonical live-move mode may
    # not let a stale story-only fallback create a new shelf row. Retained rows
    # are eligible only when window_inventory explicitly carries them.
    hero_window_items = [
        item for item in hero_items
        if not canonical_live_move_mode or _public_item_identity(item) in canonical_window_identities
    ]
    window_pool_items = [
        item for item in _unique_frontend_items(hero_window_items + canonical_window_items)
        if _is_public_homepage_item(item) and _is_general_public_story(item)
    ]
    if canonical_live_move_mode:
        # The lead is a public signal in every mode. Without hero_items here,
        # the hero only reached `signals` through the window-section rebuild
        # downstream, and lead/window dedupe removed it from the payload.
        public_signal_items = _unique_frontend_items([
            item for item in (hero_items + canonical_current_items)
            if _is_public_homepage_item(item) and _is_general_public_story(item)
        ])
    else:
        public_signal_items = _unique_frontend_items([
            item for item in (hero_items + live_move_items + homepage_items + brief_items + story_items)
            if _is_public_homepage_item(item) and _is_general_public_story(item)
        ])
    window_sections = _allocate_unique_window_sections(
        window_pool_items,
        preferred_items=hero_items,
    )
    if canonical_live_move_mode:
        lead_card_keys = {_public_market_identity(item) for item in hero_items if _public_market_identity(item)}
        public_breaking_items = _dedupe_homepage_cards(live_move_items, lead_card_keys, None)
    else:
        public_breaking_items = live_move_items
    asset_predictions = _asset_predictions(all_items)
    # The asset rail is a live month-end pricing board, not an article shelf.
    # Keep movement-qualified rows first, then fill missing asset families from
    # current active Polymarket snapshots so Gold, WTI, Silver, S&P 500 and
    # Natural Gas do not disappear simply because no fresh article was written.
    rail_candidates = rail_candidates or collect_frontend_rail_candidates(all_markets or [])
    snapshot_asset_rows = _asset_predictions_from_market_snapshots(
        rail_candidates.get("asset_snapshots", []),
        asset_predictions,
        limit=8,
    )
    asset_predictions = _unique_asset_predictions([*asset_predictions, *snapshot_asset_rows])[:8]
    asset_coverage = {
        "qualifyingAssetCandidates": len(asset_predictions),
        "source": "active_owner_window_asset_candidates",
    }
    finance_items = _finance_section_items(all_items)
    raw_market_rows = list(rail_candidates.get("certain_news", []))
    primary_surface_ids = {
        identity
        for identity in (_public_market_identity(hero_items[0]) if hero_items else "",)
        if identity
    }
    certain_news = _select_certain_news(raw_market_rows, excluded=primary_surface_ids)
    certain_news_ids = {
        identity
        for identity in (_public_market_identity(row) for row in certain_news)
        if identity
    }
    certain_ticker = _select_certain_ticker(
        raw_market_rows,
        excluded=primary_surface_ids | certain_news_ids,
    )
    primary_surface_ids.update(certain_news_ids)
    new_market_rows = list(rail_candidates.get("new_markets", []))
    new_markets = _select_new_markets(new_market_rows, excluded=primary_surface_ids)

    payload = {
        "version": 2,
        "generatedAt": _utc_now(),
        "mode": "static",
        "status": "healthy",
        "lead": hero_items[0] if hero_items else None,
        "breaking": public_breaking_items,
        "trending": homepage_items,
        "firstReadings": first_read_story_items,
        "categoryDesks": categories,
        "hotTopics": hot_topics,
        "windowSections": window_sections,
        "assetPredictions": asset_predictions,
        "assetCoverage": asset_coverage,
        "certainNews": certain_news,
        "certainTicker": certain_ticker,
        "newMarkets": new_markets,
        "financeSection": finance_items,
        "marketTape": [
            {"label": "Curated signals", "value": len(story_items)},
            {"label": "Active stories", "value": len(homepage_items + brief_items)},
            {"label": "Top cluster", "value": hot_topics[0]["label"] if hot_topics else "None"},
            {"label": "Live sources", "value": f"{live_sources}/{len(source_rows)}"},
            {"label": "Source gaps", "value": f"{', '.join(source_gaps)} empty" if source_gaps else "None"},
            {"label": "Certain events", "value": len(certain_news)},
            {"label": "New liquid markets", "value": len(new_markets)},
        ],
        "sourceHealth": source_rows,
        "signals": public_signal_items,
        "caveat": "Market-implied probability is not certainty.",
        "_allocated": {
            "hero": hero_items,
            "homepage": homepage_items,
            "liveMoves": live_move_items,
            "brief": brief_items,
            "browse": browse_items,
            "api": api_items,
            "certainNews": certain_news,
            "newMarkets": new_markets,
        },
    }
    return _sanitize_public_payload(payload)


def _unique_frontend_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = _public_item_identity(item)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _section_top_items(
    items: list[dict[str, Any]],
    key: str,
    limit: int | None = None,
    exclude_identities: set[str] | None = None,
) -> list[dict[str, Any]]:
    ranked = [
        item for item in items
        if str(item.get("window") or "").lower() == key.lower()
        and _is_public_homepage_item(item)
        and _is_general_public_story(item)
        and not (
            exclude_identities
            and _public_market_identity(item)
            and _public_market_identity(item) in exclude_identities
        )
    ]
    ranked = _freshness_volume_rank(ranked)

    # One event gets one story per window. Sibling contracts stay available to
    # the writer as context instead of flooding the public shelf.
    seen_events: set[str] = set()
    grouped: list[dict[str, Any]] = []
    for item in ranked:
        event_key = str(
            item.get("eventId")
            or item.get("event_id")
            or item.get("eventSlug")
            or item.get("event_slug")
            or item.get("clusterKey")
            or _public_market_identity(item)
        ).strip().lower()
        if not event_key or event_key in seen_events:
            continue
        seen_events.add(event_key)
        grouped.append(item)

    # After sibling-event grouping, retain the 50/50 freshness-volume order.
    return grouped if limit is None else grouped[:limit]


def _cross_window_strength(item: dict[str, Any]) -> tuple[float, float, float, str]:
    """Rank duplicate market rows so only their strongest window is public."""
    try:
        movement = abs(float(item.get("deltaPoints", item.get("delta_points")) or 0))
    except (TypeError, ValueError):
        movement = 0.0
    try:
        volume = float(
            item.get("relevantVolume")
            or item.get("volumeWindowRaw")
            or item.get("volumeRaw")
            or item.get("volume_24h")
            or 0
        )
    except (TypeError, ValueError):
        volume = 0.0
    observed = _story_timestamp(
        item,
        "evidenceObservedAt", "evidence_observed_at", "observed_at",
        "detectedAt", "detected_at", "updatedAt", "publishedAt",
    )
    observed_epoch = _parse_utc(observed).timestamp() if _parse_utc(observed) else 0.0
    return (movement, volume, observed_epoch, str(item.get("window") or ""))


def _allocate_unique_window_sections(
    items: list[dict[str, Any]],
    *,
    preferred_items: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Allocate each exact market to one window while preserving shelf order.

    Lifecycle records remain distinct per window in storage, but the public
    homepage shows the strongest shelf for a market so one contract cannot
    crowd multiple columns at once.
    """
    windows = ["1h", "6h", "24h", "7d", "30d"]
    general_items = [item for item in items if _is_general_public_story(item)]
    sections = {key: _section_top_items(general_items, key, None) for key in windows}
    preferred = {
        (_public_market_identity(item), str(item.get("window") or "").lower())
        for item in (preferred_items or [])
        if _public_market_identity(item)
    }
    winner_by_market: dict[str, tuple[str, dict[str, Any]]] = {}
    for window, rows in sections.items():
        for item in rows:
            market_key = _public_market_identity(item)
            if not market_key:
                continue
            existing = winner_by_market.get(market_key)
            candidate_is_preferred = (market_key, window) in preferred
            existing_is_preferred = bool(
                existing and (market_key, existing[0]) in preferred
            )
            if (
                existing is None
                or (candidate_is_preferred and not existing_is_preferred)
                or (
                    candidate_is_preferred == existing_is_preferred
                    and _cross_window_strength(item) > _cross_window_strength(existing[1])
                )
            ):
                winner_by_market[market_key] = (window, item)

    return {
        window: [
            item
            for item in rows
            if winner_by_market.get(_public_market_identity(item), (window,))[0] == window
        ]
        for window, rows in sections.items()
    }


def _asset_predictions(items: list[dict[str, Any]], limit: int | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ranked_items: list[dict[str, Any]] = []
    for item in items:
        if not _is_public_launch_item(item):
            continue
        if not is_public_current_market(item):
            continue
        if not _passes_owner_window_threshold(item):
            continue
        if not _public_story_activity_ok(item):
            continue
        if not _is_asset_pricing_item(item):
            continue
        asset_label, _, _ = _asset_symbol_and_target(item)
        if not asset_label:
            continue
        window = str(item.get("window") or "").lower()
        if window not in RAIL_WINDOWS and window not in ASSET_FALLBACK_WINDOWS:
            continue
        ranked_items.append(item)

    def rank_key(row: dict[str, Any]) -> tuple[int, float, float, float]:
        window = str(row.get("window") or "").lower()
        freshness_priority = 1 if window in {"1h", "6h", "24h", "7d"} else 0
        return (
            freshness_priority,
            abs(float(row.get("deltaPoints") or 0)),
            float(row.get("volumeRaw") or 0),
            float(row.get("liquidityRaw") or 0),
        )

    seen_assets: set[str] = set()
    for item in sorted(ranked_items, key=rank_key, reverse=True):
        asset_label, _, _ = _asset_symbol_and_target(item)
        asset_key = str(asset_label or "").strip().lower()
        if not asset_key or asset_key in seen_assets:
            continue
        seen_assets.add(asset_key)
        label = _asset_public_label(item)
        context = _asset_public_context(item)
        source_url = item.get("sourceUrl") or item.get("source_url") or item.get("url")
        rows.append({
            "asset": asset_label,
            "signalId": item.get("signalId"),
            "marketId": item.get("marketId"),
            "marketSlug": item.get("marketSlug"),
            "slug": item.get("slug"),
            "headline": item.get("headline"),
            "eventLabel": item.get("eventLabel"),
            "eventSlug": item.get("eventSlug"),
            "shortLabel": label,
            "branchLabel": item.get("branchLabel"),
            "assetLabel": label,
            "assetContext": context,
            "thesisLabel": context,
            "displayText": f"{label}: {item.get('previousProbability'):.0f}% -> {item.get('probability'):.0f}%",
            "probability": item.get("probability"),
            "previousProbability": item.get("previousProbability"),
            "deltaPoints": item.get("deltaPoints"),
            "window": item.get("window"),
            "volume24h": item.get("volume24h"),
            "volumeRaw": item.get("volumeRaw"),
            "volumeWindow": item.get("volumeWindow"),
            "volumeWindowRaw": item.get("volumeWindowRaw"),
            "liquidityRaw": item.get("liquidityRaw"),
            "storyUrl": None,
            "storyUrlOk": False,
            "hasStory": False,
            "sourceUrl": source_url,
            "sourceUrlOk": _valid_public_url(source_url),
            "url": source_url,
            "source": item.get("source"),
            "sourceContract": item.get("sourceContract") or item.get("question") or item.get("marketQuestion") or item.get("headline"),
            "surfaceDedupeKey": _surface_key(item),
            "endDate": item.get("endDate") or item.get("market_end_date") or item.get("end_date"),
            "active": item.get("active"),
            "closed": item.get("closed"),
            "archived": item.get("archived"),
            "acceptingOrders": item.get("acceptingOrders") if item.get("acceptingOrders") is not None else item.get("accepting_orders"),
        })
        if limit is not None and len(rows) >= limit:
            break
    return rows


def _unique_asset_predictions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for row in rows:
        key = _public_item_identity(row)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out

def _asset_prediction_from_market_snapshot(
    market: dict[str, Any],
    snap: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Convert one current market snapshot into a safe asset-rail candidate."""
    """Backfill asset rail from current Polymarket snapshots when moves are sparse.

    This does not pretend to be a movement signal. It gives the asset rail useful
    current pricing for BTC/ETH/SOL/XRP/etc. when no recent delta passed the
    movement gates, matching the owner's request to avoid an empty asset rail.
    """
    snap = snap or {}
    seed = {
            "source": market.get("source"),
            "question": market.get("question"),
            "marketQuestion": market.get("question"),
            "headline": market.get("question"),
            "sourceUrl": market.get("url"),
            "url": market.get("url"),
            "slug": market.get("slug"),
            "marketId": market.get("market_id"),
            "marketSlug": market.get("slug"),
            "probability": snap.get("probability"),
            "previousProbability": snap.get("probability"),
            "deltaPoints": 0,
            "window": "current",
            "volumeRaw": snap.get("volume_24h") or 0,
            "volume24h": _money(snap.get("volume_24h")),
            "liquidityRaw": snap.get("liquidity") or 0,
            "eventSlug": market.get("event_slug") or market.get("slug"),
            "endDate": market.get("market_end_date") or market.get("endDate") or market.get("end_date"),
            "active": market.get("active"),
            "closed": market.get("closed"),
            "archived": market.get("archived"),
            "acceptingOrders": market.get("accepting_orders") if market.get("accepting_orders") is not None else market.get("acceptingOrders"),
    }
    if not _is_public_launch_item(seed) or not _is_asset_pricing_item(
        seed,
        allow_current_snapshot_deadline=True,
    ):
        return None
    asset, _, _ = _asset_symbol_and_target(seed)
    if not asset:
        return None
    # Asset rails may retain high-volume tail-risk bands, but never a closed or
    # past-deadline contract. Near-settled probability is handled separately so
    # it cannot accidentally bypass the current-market check.
    if not is_public_current_market({**market, **seed}, allow_near_settled=True):
        return None
    try:
        probability = float(seed.get("probability") or 0)
    except (TypeError, ValueError):
        return None
    if probability <= 0 or probability >= 95:
        return None
    try:
        volume = float(seed["volumeRaw"] or 0)
        liquidity = float(seed["liquidityRaw"] or 0)
    except (TypeError, ValueError):
        return None
    if volume < 5_000 or liquidity < 500:
        return None
    label = _asset_public_label(seed)
    context = _asset_public_context(seed)
    return {
            "asset": asset,
            "signalId": None,
            "marketId": seed.get("marketId"),
            "marketSlug": seed.get("marketSlug"),
            "slug": seed.get("slug"),
            "headline": f"{label} current market pricing",
            "eventSlug": seed.get("eventSlug"),
            "shortLabel": label,
            "assetLabel": label,
            "assetContext": f"{context} · current price",
            "thesisLabel": f"{context} · current price",
            "displayText": f"{label}: {float(seed.get('probability') or 0):.0f}% current",
            "probability": seed.get("probability"),
            "previousProbability": seed.get("previousProbability"),
            "deltaPoints": 0,
            "window": "current",
            "volume24h": seed.get("volume24h"),
            "volumeRaw": seed.get("volumeRaw"),
            "liquidityRaw": seed.get("liquidityRaw"),
            "storyUrl": None,
            "storyUrlOk": False,
            "hasStory": False,
            "sourceUrl": seed.get("sourceUrl"),
            "sourceUrlOk": _valid_public_url(seed.get("sourceUrl")),
            "url": seed.get("sourceUrl"),
            "source": _source_meta(seed.get("source"))["label"],
            "sourceContract": market.get("question"),
            "surfaceDedupeKey": f"asset-current:{asset}".lower(),
    }


def _asset_predictions_from_market_snapshots(
    snapshot_candidates: list[dict[str, Any]],
    existing: list[dict[str, Any]],
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Backfill the asset rail from bounded, prebuilt snapshot candidates."""
    existing_assets = {str(row.get("asset") or "").upper() for row in existing}
    candidates = [
        candidate
        for candidate in snapshot_candidates
        if str(candidate.get("asset") or "").upper() not in existing_assets
    ]
    candidates.sort(key=lambda row: (float(row.get("volumeRaw") or 0), float(row.get("liquidityRaw") or 0)), reverse=True)
    return candidates[:limit]


def collect_frontend_rail_candidates(
    all_markets,
    *,
    max_asset_candidates_per_asset: int = 8,
) -> dict[str, Any]:
    """Collect bounded special-rail candidates in one pass over all markets.

    Full-universe evaluation is preserved. Only market rows that can populate
    Certain News, New Unpriced, or the eight-slot asset rail are retained,
    avoiding a second 100k-row Python object graph during publication.
    """
    certain_news: list[dict[str, Any]] = []
    new_markets: list[dict[str, Any]] = []
    assets_by_symbol: dict[str, list[dict[str, Any]]] = {}
    scanned = 0
    for market, snapshot in all_markets:
        scanned += 1
        certain_item = _special_surface_item(market, snapshot, "certain_news")
        if _is_certain_news_item(certain_item):
            certain_news.append(certain_item)
        new_item = _special_surface_item(market, snapshot, "new_markets")
        if _is_new_market_item(new_item):
            new_markets.append(new_item)
        asset_item = _asset_prediction_from_market_snapshot(market, snapshot)
        if asset_item is None:
            continue
        symbol = str(asset_item.get("asset") or "").upper()
        bucket = assets_by_symbol.setdefault(symbol, [])
        bucket.append(asset_item)
        bucket.sort(key=lambda row: (float(row.get("volumeRaw") or 0), float(row.get("liquidityRaw") or 0)), reverse=True)
        del bucket[max_asset_candidates_per_asset:]
    asset_snapshots = [row for bucket in assets_by_symbol.values() for row in bucket]
    return {
        "certain_news": certain_news,
        "new_markets": new_markets,
        "asset_snapshots": asset_snapshots,
        "scanned_market_count": scanned,
    }


def _is_asset_pricing_item(
    item: dict[str, Any],
    *,
    allow_current_snapshot_deadline: bool = False,
) -> bool:
    text = _contract_text(item).lower()
    excluded = [
        "largest company", "gold card", "gold cards",
        "acquired", "acquisition",
        "fdv", "airdrop", "gas price", "gwei",
        "market cap", "valuation", "ipo day",
    ]
    if any(term in text for term in excluded):
        return False
    has_asset = any(any(keyword in text for keyword in keywords) for _, keywords in ASSET_KEYWORDS)
    if not has_asset:
        return False
    return _is_month_end_asset_item(
        item,
        allow_current_snapshot_deadline=allow_current_snapshot_deadline,
    )


def _is_asset_price_editorial_item(item: dict[str, Any]) -> bool:
    """Identify direct asset/index price contracts without hiding policy news."""
    if is_direct_asset_price_market(item):
        return True
    text = _contract_text(item).lower()
    if re.search(
        r"\b(etf approval|approve.{0,20}etf|sec|regulat(?:e|ion|or)|legislation|law|policy|"
        r"congress|government|ban|tax|tariff|sanction)\b",
        text,
    ):
        return False
    if _is_asset_pricing_item(item):
        return True
    index_subject = re.search(
        r"\b(nasdaq(?:-100)?|sensex|s&p(?: 500)?|spx|dow(?: jones)?|djia|ftse|dax|"
        r"nikkei|stock market|equities|share price|market cap|largest company)\b",
        text,
    )
    asset_subject = any(
        any(keyword in text for keyword in keywords)
        for _, keywords in ASSET_KEYWORDS
    )
    direct_outcome = re.search(
        r"\b(price|priced|close|finish|trade|reach|hit|touch|above|below|over|under|"
        r"between|target|range|market cap|largest company)\b",
        text,
    )
    return bool(index_subject or (asset_subject and direct_outcome))


def _finance_section_items(items: list[dict[str, Any]], limit: int | None = None) -> list[dict[str, Any]]:
    rows = [
        item for item in items
        if _is_public_launch_item(item)
        and item.get("eventRoute") == "finance_section"
        and str(item.get("window") or "").lower() in OFFICIAL_PUBLIC_WINDOWS
        and is_public_current_market(item)
        and _passes_owner_window_threshold(item)
    ]
    rows.sort(key=lambda x: (float(x.get("editorialScore") or 0), abs(float(x.get("deltaPoints") or 0))), reverse=True)
    return _unique_frontend_items(rows) if limit is None else _unique_frontend_items(rows)[:limit]


def publish_frontend_v2(
    stories: list[dict[str, Any]],
    out_dir: str | Path | None = None,
    source_health: Any = None,
    all_markets: list[tuple[dict[str, Any], dict[str, Any] | None]] | None = None,
    allocated: dict[str, list[dict[str, Any]]] | None = None,
    prepared_payload: dict[str, Any] | None = None,
    enforce_qa: bool = False,
) -> Path:
    dest = Path(out_dir) if out_dir else _frontend_v2_dir()
    dest.mkdir(parents=True, exist_ok=True)
    payload = prepared_payload or prepare_frontend_v2_payload(
        stories,
        source_health=source_health,
        all_markets=all_markets,
        allocated=allocated,
    )
    if enforce_qa:
        from ..operator.public_qa import evaluate_home_payload

        quarantine_passes = 0
        while True:
            qa = evaluate_home_payload(payload)
            if qa.get("safe_to_publish") == "yes":
                if quarantine_passes:
                    diagnostics = dict(payload.get("_quarantineDiagnostics") or {})
                    diagnostics["qaQuarantinePasses"] = quarantine_passes
                    payload["_quarantineDiagnostics"] = diagnostics
                break
            refs = (qa.get("diagnostics") or {}).get("quarantinable_items") or []
            if not refs:
                raise RuntimeError(f"public_payload_qa_failed: {json.dumps(qa.get('risks') or [])}")
            if quarantine_passes >= 5:
                raise RuntimeError(
                    "public_payload_qa_failed_after_item_quarantine_limit: "
                    f"{json.dumps(qa.get('risks') or [])}"
                )
            repaired, omissions = _quarantine_item_scoped_qa_rows(payload, refs)
            if not omissions:
                raise RuntimeError(
                    "public_payload_qa_failed_after_item_quarantine_no_progress: "
                    f"{json.dumps(qa.get('risks') or [])}"
                )
            payload = repaired
            quarantine_passes += 1

    home = dest / "home.json"
    # Preserve the previous known-good edition before atomically publishing the new one.
    from .atomic import write_json_atomic_with_backup
    write_json_atomic_with_backup(home, payload)
    write_json_atomic_with_backup(dest / "signals.json", {"generatedAt": payload["generatedAt"], "signals": payload["signals"]})
    write_json_atomic_with_backup(dest / "topics.json", {"generatedAt": payload["generatedAt"], "topics": payload["hotTopics"]})
    write_json_atomic_with_backup(dest / "share-cards.json", {"generatedAt": payload["generatedAt"], "cards": [x["share"] for x in payload["signals"]]})

    # Split surfaces
    alloc = payload.get("_allocated", {})
    write_json_atomic_with_backup(dest / "live-moves.json", {
        "generatedAt": payload["generatedAt"],
        "liveMoves": alloc.get("liveMoves", []),
    })
    write_json_atomic_with_backup(dest / "browse-signals.json", {
        "generatedAt": payload["generatedAt"],
        "browseSignals": alloc.get("browse", []),
    })
    return home


def prepare_frontend_v2_payload(
    stories: list[dict[str, Any]],
    *,
    source_health: Any = None,
    all_markets: list[tuple[dict[str, Any], dict[str, Any] | None]] | None = None,
    allocated: dict[str, list[dict[str, Any]]] | None = None,
    rail_candidates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the complete public payload without touching the live filesystem."""
    payload = build_frontend_v2(
        stories,
        source_health=source_health,
        all_markets=all_markets,
        allocated=allocated,
        rail_candidates=rail_candidates,
    )
    if os.environ.get("PMN_DISABLE_POLYMARKET_SUPPLEMENT", "").lower() not in {"1", "true", "yes"}:
        try:
            from .polymarket_supplement import augment_home_payload

            payload = augment_home_payload(payload)
        except Exception:
            # Public rails should never break the solid backend publishing path.
            # If Polymarket blocks or changes a public endpoint, keep the
            # curated PMN payload rather than failing the full publish.
            pass
    return payload


def publish_data_json(stories: list[dict[str, Any]], out_path: str | Path | None = None, source_health: Any = None) -> Path:
    """Write data.json to disk."""
    payload = build_data_json(stories, source_health=source_health)
    path = Path(out_path) if out_path else _out_dir() / "data.json"
    write_json_atomic(path, payload)
    # Preserve the explicit legacy integration contract without adding a
    # second production publish path. Normal cycles call publish_frontend_v2
    # directly; this compatibility branch runs only when an output directory
    # is deliberately supplied by an operator or test.
    if os.environ.get("PMN_FRONTEND_V2_DIR"):
        publish_frontend_v2(stories, source_health=source_health)
    return path


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
