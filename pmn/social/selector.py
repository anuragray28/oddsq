"""Content selectors: select website-qualified articles for social distribution.

This is a repurposed version of the original selectors.py.
The key change: social does NOT apply a second editorial filter.
If an article qualified for the website, it enters the social queue.
Social only applies topic gates and dedupe.
"""

from __future__ import annotations

from typing import Any

from .source import source_key, valid_source_url


def _social_score(item: dict[str, Any]) -> float:
    """Compatibility score for manual social review tools."""
    scores = item.get("scores") or {}
    return (
        float(scores.get("hero_score") or item.get("editorial_score") or 0) * 0.45
        + float(scores.get("attention") or 0) * 0.25
        + float(scores.get("motion") or 0) * 0.2
        + float(scores.get("conviction") or 0) * 0.1
    )


def select_signals(conn, limit: int = 10) -> list[dict[str, Any]]:
    """Legacy read-only selector retained for operator tooling and tests.

    The autonomous launch path uses ``select_candidates`` below. This adapter
    applies the historical review threshold and never posts content.
    """
    rows = conn.execute(
        "SELECT s.*, m.question, m.category FROM signals s "
        "LEFT JOIN markets m ON m.market_id = s.market_id "
        "ORDER BY COALESCE(s.editorial_score, 0) DESC LIMIT ?",
        (max(int(limit) * 4, int(limit)),),
    ).fetchall()
    selected: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        if float(item.get("editorial_score") or 0) < 60:
            continue
        topic = _topic_class(f"{item.get('question') or ''} {item.get('category') or ''}")
        if topic in {"sports", "low_value"}:
            continue
        selected.append(item)
        if len(selected) >= limit:
            break
    return selected


# ---------------------------------------------------------------------------
# Topic markers (for classification, not exclusion)
# ---------------------------------------------------------------------------

_LOW_VALUE_MARKERS = {
    "weird", "kiss", "wedding", "album", "taylor swift", "visit oregon",
    "visit kansas", "spencer pratt", "celebrity feud", "elon tweet",
    "launch a token", " fdv ",
}

_SPORTS_MARKERS = {
    "nba", "nhl", "mlb", "ufc", "soccer", "football", "championship",
    "game", "match", "winner", "spread", "moneyline", "player",
    "points", "rebounds", "assists",
}

_ASSET_KEYWORDS = {
    "bitcoin", "btc", "ethereum", "eth", "solana", "sol", "xrp",
    "dogecoin", "doge", "oil", "crude", "wti", "gold", "silver",
    "natural gas", "nvidia", "aapl", "tsla", "spx",
}

_GEO_KEYWORDS = {
    "iran", "israel", "russia", "ukraine", "china", "taiwan",
    "war", "ceasefire", "invasion", "treaty", "sanctions", "hormuz",
}

_MACRO_KEYWORDS = {
    "fed", "fomc", "rate cut", "rate hike", "inflation", "cpi",
    "gdp", "recession", "oil", "gold", "commodity",
}

_POLITICS_KEYWORDS = {
    "election", "president", "senate", "congress", "minister",
    "prime minister", "vote", "ballot", "nominee",
}


def _topic_class(text: str) -> str:
    """Classify a story/signal into a topic category."""
    t = str(text).lower()
    if any(k in t for k in _ASSET_KEYWORDS):
        return "asset"
    if any(k in t for k in _GEO_KEYWORDS):
        return "geo"
    if any(k in t for k in _POLITICS_KEYWORDS):
        return "politics"
    if any(k in t for k in _MACRO_KEYWORDS):
        return "macro"
    if any(k in t for k in _SPORTS_MARKERS):
        return "sports"
    if any(k in t for k in _LOW_VALUE_MARKERS):
        return "low_value"
    return "other"


def _is_valid_polymarket_url(url: str | None) -> bool:
    return valid_source_url(url, source="Polymarket")


def _extract_candidates_from_home(home: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract postable candidates from PMN home.json payload."""
    candidates = []
    seen = set()

    for source_key, source_name in [
        ("lead", "lead"),
        ("breaking", "breaking"),
        ("trending", "trending"),
        ("assetPredictions", "asset_predictions"),
    ]:
        for item in (home.get(source_key) or [] if isinstance(home.get(source_key), list) else [home.get(source_key)] if isinstance(home.get(source_key), dict) else []):
            if not isinstance(item, dict):
                continue
            mid = item.get("marketId") or item.get("market_id")
            win = item.get("window")
            cid = f"{source_name}:{mid}:{win}"
            if cid in seen:
                continue
            seen.add(cid)
            candidates.append({
                "candidate_id": cid,
                "source": source_name,
                "market_id": mid,
                "event_id": item.get("eventId") or item.get("event_id"),
                "market_source": item.get("source") or item.get("marketSource"),
                "headline": item.get("headline"),
                "subtitle": item.get("subtitle"),
                "probability": item.get("probability"),
                "previous_probability": item.get("previousProbability") or item.get("previous_probability"),
                "delta_points": item.get("deltaPoints") or item.get("delta_points"),
                "window": win,
                "volume_24h": item.get("volumeRaw") or item.get("volume_24h"),
                "liquidity": item.get("liquidityRaw") or item.get("liquidity"),
                "source_url": item.get("sourceUrl") or item.get("url"),
                "story_url": item.get("storyUrl") or item.get("story_url"),
                "category": item.get("category"),
                "topic_class": _topic_class(item.get("headline") or ""),
                "has_story": item.get("hasStory") is True,
            })

    return candidates


def _extract_candidates_from_stories(stories_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract candidates from stories API."""
    candidates = []
    seen = set()
    items = stories_data.get("stories") or stories_data.get("items") or []
    for item in items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").lower()
        if "published" not in status and "active" not in status:
            continue
        cid = f"story:{item.get('storyId') or item.get('story_id')}"
        if cid in seen:
            continue
        seen.add(cid)
        candidates.append({
            "candidate_id": cid,
            "source": "story",
            "market_id": item.get("marketId") or item.get("market_id"),
            "event_id": item.get("eventId") or item.get("event_id"),
            "market_source": item.get("source") or item.get("marketSource"),
            "headline": item.get("headline"),
            "subtitle": item.get("subtitle"),
            "probability": item.get("probability"),
            "delta_points": item.get("deltaPoints") or item.get("delta_points"),
            "window": item.get("window"),
            "volume_24h": item.get("volume_24h") or item.get("volume24h"),
            "liquidity": item.get("liquidity"),
            "source_url": item.get("sourceUrl") or item.get("source_url"),
            "story_url": item.get("storyUrl") or item.get("story_url"),
            "category": item.get("category"),
            "topic_class": _topic_class(item.get("headline") or ""),
            "has_story": True,
            "body": item.get("body"),
            "caveat": item.get("caveat"),
        })
    return candidates


def _extract_candidates_from_signals(signals_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract candidates from signals API."""
    candidates = []
    seen = set()
    items = signals_data.get("signals") or signals_data.get("items") or []
    for item in items:
        if not isinstance(item, dict):
            continue
        cid = f"signal:{item.get('signalId') or item.get('signal_id')}:{item.get('window')}"
        if cid in seen:
            continue
        seen.add(cid)
        candidates.append({
            "candidate_id": cid,
            "source": "signal",
            "market_id": item.get("marketId") or item.get("market_id"),
            "event_id": item.get("eventId") or item.get("event_id"),
            "market_source": item.get("source") or item.get("marketSource"),
            "headline": item.get("headline") or item.get("question"),
            "probability": item.get("currentProbability") or item.get("current_probability"),
            "previous_probability": item.get("previousProbability") or item.get("previous_probability"),
            "delta_points": item.get("deltaPoints") or item.get("delta_points"),
            "window": item.get("window"),
            "volume_24h": item.get("volume24h") or item.get("volume_24h"),
            "liquidity": item.get("liquidity"),
            "source_url": item.get("sourceUrl") or item.get("url"),
            "category": item.get("category"),
            "topic_class": _topic_class(item.get("headline") or item.get("question") or ""),
            "has_story": False,
        })
    return candidates


# ---------------------------------------------------------------------------
# Social selector — no second editorial gate
# ---------------------------------------------------------------------------

def select_candidates(pmn_data: dict[str, Any], config) -> list[dict[str, Any]]:
    """Select all website-qualified candidates for social distribution.

    Unlike the original selector, this does NOT apply volume/delta gates
    as editorial filters. Those gates were already applied by the website.
    Social only:
      - deduplicates duplicate appearances of the same item in one payload
      - annotates topic/source state for later repair/QA
    """
    all_candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 1. Home payload
    home = pmn_data.get("home")
    if isinstance(home, dict):
        for c in _extract_candidates_from_home(home):
            if c["candidate_id"] not in seen_ids:
                seen_ids.add(c["candidate_id"])
                all_candidates.append(c)

    # 2. Stories API
    stories = pmn_data.get("stories")
    if isinstance(stories, dict):
        for c in _extract_candidates_from_stories(stories):
            if c["candidate_id"] not in seen_ids:
                seen_ids.add(c["candidate_id"])
                all_candidates.append(c)

    # 3. Signals API (only if enabled)
    if getattr(config, "signals_priority", False):
        signals = pmn_data.get("signals")
        if isinstance(signals, dict):
            for c in _extract_candidates_from_signals(signals):
                if c["candidate_id"] not in seen_ids:
                    seen_ids.add(c["candidate_id"])
                    all_candidates.append(c)

    # 4. Live moves
    live_moves = pmn_data.get("live_moves")
    if isinstance(live_moves, dict):
        for c in _extract_candidates_from_signals(live_moves):
            if c["candidate_id"] not in seen_ids:
                seen_ids.add(c["candidate_id"])
                all_candidates.append(c)

    # 5. Precomputed live moves
    precomputed = pmn_data.get("precomputed_live_moves")
    if isinstance(precomputed, dict):
        for c in _extract_candidates_from_signals(precomputed):
            if c["candidate_id"] not in seen_ids:
                seen_ids.add(c["candidate_id"])
                all_candidates.append(c)

    # --- Apply social annotations (NOT editorial gates) ---
    gated = []
    seen_markets: set[str] = set()

    for c in all_candidates:
        market_id = c.get("market_id")
        window = c.get("window") or ""
        cycle_key = f"{market_id}:{window}:{c.get('source')}"
        # Deduplicate duplicate appearances of the same item in one cycle.
        # Do not apply topic/importance filters here; website qualification is
        # already the editorial gate.
        if market_id and cycle_key in seen_markets:
            continue
        if market_id:
            seen_markets.add(cycle_key)

        c["source_url_valid"] = valid_source_url(
            c.get("source_url"),
            source=c.get("market_source"),
            market_id=c.get("market_id"),
        )
        topic = c.get("topic_class", "other")
        c["social_topic_class"] = topic

        gated.append(c)

    # Sort by priority: lead > breaking > asset > trending > story > signal
    def _priority(c: dict[str, Any]) -> int:
        source = c.get("source", "")
        order = {"lead": 0, "breaking": 1, "asset_predictions": 2, "trending": 3, "story": 4}
        return order.get(source, 5)

    gated.sort(key=_priority)
    return gated
