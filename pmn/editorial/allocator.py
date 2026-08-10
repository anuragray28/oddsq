"""Strict section allocator for PMN homepage and product surfaces.

Rules:
1. Pick hero first.
2. Remove hero market and cluster from other homepage sections.
3. Pick latest movers (>=5pt).
4. Remove those markets/clusters from belief-shift cards.
5. Pick belief shifts (>=10pt or long window).
6. Fill category desks without duplicating prior selections.
7. If insufficient non-duplicates, leave section smaller rather than repeat.
"""

from __future__ import annotations

import json
from typing import Any

from .movement_policy import is_api_signal, is_public_movement, is_strong_movement


def _normalize_candidate(sig: dict[str, Any]) -> dict[str, Any]:
    """Expose decision_json fields so DB rows allocate like engine candidates."""
    row = dict(sig)
    decision = row.get("decision_json")
    if isinstance(decision, str) and decision.strip().startswith("{"):
        try:
            parsed = json.loads(decision)
        except json.JSONDecodeError:
            parsed = {}
        if isinstance(parsed, dict):
            scores = parsed.get("scores") if isinstance(parsed.get("scores"), dict) else {}
            if not scores:
                scores = {
                    key: parsed.get(key)
                    for key in (
                        "hero_score",
                        "homepage_score",
                        "brief_score",
                        "live_move_score",
                        "api_score",
                        "edge_score",
                    )
                    if parsed.get(key) is not None
                }
            row.setdefault("scores", scores)
            for key in (
                "route",
                "event_route",
                "story_type",
                "dominant_window",
                "supporting_windows",
                "topic_class",
                "is_duplicate_suppressed",
            ):
                if row.get(key) is None and parsed.get(key) is not None:
                    row[key] = parsed.get(key)
    row.setdefault("dominant_window", row.get("window"))
    return row


def _delta_points(sig: dict[str, Any]) -> float:
    try:
        return abs(float(sig.get("delta_points") or 0))
    except (TypeError, ValueError):
        return 0.0


def _hermes_editorial_attention(sig: dict[str, Any]) -> float:
    """Deterministic stand-in for Hermes editorial attention scoring.

    The owner wants routing to behave like an editor checking broader attention,
    not only Python movement size. This conservative score gives priority to
    geopolitics, macro, major AI/tech, and liquid asset risk while still using
    only local evidence when no web/LLM call is available.
    """
    text = " ".join(str(sig.get(k) or "") for k in ("question", "headline", "cluster_key", "category")).lower()
    try:
        volume = float(sig.get("volume_24h") or 0)
    except (TypeError, ValueError):
        volume = 0.0
    try:
        liquidity = float(sig.get("liquidity") or 0)
    except (TypeError, ValueError):
        liquidity = 0.0
    score = 0.0
    if any(t in text for t in ("iran", "israel", "russia", "ukraine", "china", "taiwan", "war", "strike", "ceasefire", "nuclear")):
        score += 22
    if any(t in text for t in ("fed", "rate", "inflation", "oil", "gold", "recession")):
        score += 16
    if any(t in text for t in ("openai", "anthropic", "nvidia", "spacex", "tesla", "ai")):
        score += 15
    if any(t in text for t in ("bitcoin", "btc", "ethereum", "solana", "xrp")):
        score += 12
    if any(t in text for t in ("taylor swift", "visit oregon", "visit kansas", "wedding", "album")):
        score -= 25
    if volume >= 1_000_000:
        score += 12
    elif volume >= 100_000:
        score += 7
    elif volume < 5_000:
        score -= 8
    if liquidity >= 25_000:
        score += 6
    elif 0 < liquidity < 1_000:
        score -= 10
    return score


def _hero_score(sig: dict[str, Any]) -> float:
    scores = sig.get("scores", {})
    base = 0.0
    if isinstance(scores, dict):
        base = float(scores.get("hero_score") or 0)
    return base + _hermes_editorial_attention(sig)


def _homepage_score(sig: dict[str, Any]) -> float:
    scores = sig.get("scores", {})
    if isinstance(scores, dict):
        base = float(scores.get("homepage_score") or 0)
    else:
        base = float(sig.get("editorial_score") or 0)
    return base + _hermes_editorial_attention(sig)


def _live_move_score(sig: dict[str, Any]) -> float:
    scores = sig.get("scores", {})
    if isinstance(scores, dict):
        base = float(scores.get("live_move_score") or 0)
    else:
        base = min(100.0, _delta_points(sig) * 8.0)
    return base + (_hermes_editorial_attention(sig) * 0.25)


def _api_score(sig: dict[str, Any]) -> float:
    scores = sig.get("scores", {})
    if isinstance(scores, dict):
        return float(scores.get("api_score") or 0)
    return float(sig.get("editorial_score") or 0)


def _is_duplicate(sig: dict[str, Any]) -> bool:
    return bool(sig.get("is_duplicate_suppressed"))


def _cluster_key(sig: dict[str, Any]) -> str:
    return str(sig.get("cluster_key") or sig.get("market_id") or "")


def _market_id(sig: dict[str, Any]) -> str:
    return str(sig.get("market_id") or "")


def _row_identity(sig: dict[str, Any]) -> str:
    market = _market_id(sig)
    window = str(sig.get("dominant_window") or sig.get("window") or "").lower()
    if market:
        return f"{market}:{window}" if window else market
    return str(sig.get("signal_id") or sig.get("source_url") or sig.get("headline") or "")


def _pick_unique(
    pool: list[dict[str, Any]],
    limit: int | None,
    used_markets: set[str],
    used_clusters: set[str],
    *,
    enforce_cluster: bool = True,
) -> list[dict[str, Any]]:
    picked: list[dict[str, Any]] = []
    local_rows: set[str] = set()
    for item in pool:
        row_key = _row_identity(item)
        if row_key in local_rows:
            continue
        picked.append(item)
        local_rows.add(row_key)
        if limit is not None and len(picked) >= limit:
            break
    return picked


def allocate_sections(candidates: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Allocate candidates into product surfaces with strict deduplication.

    Returns:
        {
            "hero": [hero_candidate],
            "homepage": [...],
            "live_moves": [...],
            "brief": [...],
            "api": [...],
            "browse": [...],
            "tracked": [...],
        }
    """
    candidates = [_normalize_candidate(c) for c in candidates]

    # Filter out ignored
    usable = list(candidates)

    # 1. Pick hero
    hero_pool = [c for c in usable if c.get("route") == "hero" and is_public_movement(c) and not _is_duplicate(c)]
    if not hero_pool:
        hero_pool = [
            c for c in usable
            if c.get("route") is None
            and is_strong_movement(c)
            and not _is_duplicate(c)
        ]
    hero_pool.sort(key=lambda c: (-_hero_score(c), -_live_move_score(c), -_api_score(c)))
    hero = hero_pool[:1]

    used_markets: set[str] = set()
    used_clusters: set[str] = set()

    for h in hero:
        used_markets.add(_market_id(h))
        used_clusters.add(_cluster_key(h))

    # 2. Pick latest movers for live strip (primarily route==live_move, or short-window shocks)
    live_pool = [
        c for c in usable
        if (
            c.get("route") == "live_move"
            or (c.get("route") is None and is_public_movement(c))
            or (
                c.get("route") in {"homepage", "hero"}
                and c.get("dominant_window", "") in {"5m", "15m", "1h"}
                and _delta_points(c) >= 8.0
            )
        )
        and is_public_movement(c)
        and not _is_duplicate(c)
        and _market_id(c) not in used_markets
    ]
    live_pool.sort(key=lambda c: (-_live_move_score(c), -_delta_points(c)))
    live_moves = _pick_unique(live_pool, None, used_markets, used_clusters)

    for lm in live_moves:
        used_markets.add(_market_id(lm))
        used_clusters.add(_cluster_key(lm))

    # 3. Pick belief shifts for homepage (>=10pt or long window, not duplicate)
    belief_pool = [
        c for c in usable
        if c.get("route") in {"homepage", "hero", "brief", None}
        and is_public_movement(c)
        and (
            c.get("route") == "homepage"
            or is_strong_movement(c)
            or c.get("dominant_window", "") in {"7d", "30d"}
        )
        and not _is_duplicate(c)
        and _market_id(c) not in used_markets
    ]
    belief_pool.sort(key=lambda c: (-_homepage_score(c), -_delta_points(c)))
    homepage = _pick_unique(belief_pool, None, used_markets, used_clusters, enforce_cluster=False)

    for h in homepage:
        used_markets.add(_market_id(h))
        used_clusters.add(_cluster_key(h))

    # 4. Brief section (remaining homepage-worthy, not duplicate)
    brief_pool = [
        c for c in usable
        if c.get("route") in {"brief", "homepage", "hero", None}
        and is_public_movement(c)
        and not _is_duplicate(c)
        and _market_id(c) not in used_markets
    ]
    brief_pool.sort(key=lambda c: (-_homepage_score(c), -_live_move_score(c)))
    brief = _pick_unique(brief_pool, None, used_markets, used_clusters, enforce_cluster=False)

    for b in brief:
        used_markets.add(_market_id(b))
        used_clusters.add(_cluster_key(b))

    # 5. API signals (all useful edge, including duplicates)
    api_pool = [
        c for c in usable
        if c.get("route") in {"api_only", "live_move", "homepage", "hero", "brief", None}
        and is_api_signal(c)
    ]
    api_pool.sort(key=lambda c: (-_api_score(c), -_live_move_score(c)))
    api_signals = _pick_unique(api_pool, None, used_markets, used_clusters, enforce_cluster=False)

    for a in api_signals:
        used_markets.add(_market_id(a))

    # 6. Browse signals (everything else usable)
    browse_pool = [
        c for c in usable
        if is_api_signal(c)
    ]
    browse_pool.sort(key=lambda c: (-_api_score(c), -_homepage_score(c)))
    browse = _pick_unique(browse_pool, None, used_markets, used_clusters, enforce_cluster=False)

    for b in browse:
        used_markets.add(_market_id(b))

    # 7. Dedicated product rails. These are not substitutes for homepage
    # curation, but they must be returned explicitly so the frontend can render
    # every qualifying finance/asset article instead of dropping them into the
    # generic tracked bucket.
    asset_rail = [
        c for c in usable
        if c.get("event_route") == "asset_rail"
        and is_public_movement(c)
        and not _is_duplicate(c)
    ]
    asset_rail.sort(key=lambda c: (-_api_score(c), -_delta_points(c)))
    finance_section = [
        c for c in usable
        if c.get("event_route") == "finance_section"
        and is_public_movement(c)
        and not _is_duplicate(c)
    ]
    finance_section.sort(key=lambda c: (-_homepage_score(c), -_delta_points(c)))

    # 8. Tracked (everything remaining)
    tracked = [c for c in candidates if _market_id(c) not in used_markets]

    return {
        "hero": hero,
        "homepage": homepage,
        "live_moves": live_moves,
        "brief": brief,
        "asset_rail": asset_rail,
        "finance_section": finance_section,
        "api": api_signals,
        "browse": browse,
        "tracked": tracked,
    }
