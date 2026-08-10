"""Event-first thinking layer for PMN.

This module turns the current Polymarket payload into compact event packets.
It intentionally does not persist the full event/market universe; callers may
store only the tiny cache fields needed for dedupe and Heisenberg budgeting.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from ..storage.db import json_dumps, utc_now
from ..storage.snapshots import parse_money


DEFAULT_MIN_ACTIVITY = 50_000.0
DEFAULT_HEISENBERG_BUDGET = 50
DEFAULT_CACHE_TTL_HOURS = 12

ASSET_KEYWORDS = {
    "BTC": ["bitcoin", "btc"],
    "ETH": ["ethereum", "ether", "eth"],
    "SOL": ["solana", "sol"],
    "XRP": ["xrp", "ripple"],
    "DOGE": ["dogecoin", "doge"],
    "HYPE": ["hyperliquid", "hype"],
    "OIL": ["oil", "crude", "wti", "brent"],
    "GOLD": ["gold", "xau"],
    "SILVER": ["silver", "xag"],
    "NATGAS": ["natural gas", "nat gas", "henry hub"],
    "SPX": ["s&p", "spx", "s&p 500"],
    "NVDA": ["nvidia", "nvda"],
    "AAPL": ["apple", "aapl"],
    "MSFT": ["microsoft", "msft"],
    "GOOGL": ["google", "alphabet", "googl", "goog"],
    "TSLA": ["tesla", "tsla"],
}

HIGH_PRIORITY_TERMS = [
    "trump",
    "fed",
    "rate",
    "inflation",
    "bitcoin",
    "ethereum",
    "oil",
    "crude",
    "gold",
    "silver",
    "natural gas",
    "dogecoin",
    "iran",
    "israel",
    "china",
    "taiwan",
    "russia",
    "ukraine",
    "openai",
    "nvidia",
]


@dataclass
class EventBranch:
    market_id: str
    slug: str
    question: str
    branch_label: str
    probability: float | None
    volume: float
    liquidity: float
    current_price: float | None
    condition_id: str | None = None
    source_url: str | None = None
    price_change_fields: dict[str, float] = field(default_factory=dict)
    raw_compact: dict[str, Any] = field(default_factory=dict)
    closed: bool = False
    archived: bool = False

    @property
    def activity(self) -> float:
        return max(self.volume, self.liquidity)

    def to_packet(self) -> dict[str, Any]:
        return {
            "market_id": self.market_id,
            "slug": self.slug,
            "label": self.branch_label,
            "question": self.question,
            "probability": self.probability,
            "volume": self.volume,
            "liquidity": self.liquidity,
            "current_price": self.current_price,
            "condition_id": self.condition_id,
            "source_url": self.source_url,
            "price_change_fields": self.price_change_fields,
        }


@dataclass
class EventPacket:
    event_id: str
    event_title: str
    event_slug: str
    event_volume: float
    event_liquidity: float
    event_market_count: int
    family: str
    route: str
    event_label: str
    short_label: str
    headline: str
    summary: str
    reasoning: str
    confidence: float
    dedupe_key: str
    branches: list[EventBranch] = field(default_factory=list)
    reject_reason: str | None = None

    @property
    def publish(self) -> bool:
        return self.route != "reject"

    @property
    def best_branch(self) -> EventBranch | None:
        if not self.branches:
            return None
        return sorted(
            self.branches,
            key=lambda b: (b.activity, abs(_best_cached_delta(b)), b.probability or 0),
            reverse=True,
        )[0]

    def model_output(self) -> dict[str, Any]:
        return {
            "publish": self.publish,
            "route": self.route,
            "event_label": self.event_label,
            "short_label": self.short_label,
            "headline": self.headline,
            "summary": self.summary,
            "reasoning": self.reasoning if self.publish else (self.reject_reason or self.reasoning),
            "confidence": self.confidence,
            "dedupe_key": self.dedupe_key,
        }

    def to_packet(self) -> dict[str, Any]:
        return {
            "event": {
                "id": self.event_id,
                "title": self.event_title,
                "slug": self.event_slug,
                "family": self.family,
                "surface_candidates": _surface_candidates(self.family, self.route),
                "volume": self.event_volume,
                "liquidity": self.event_liquidity,
                "market_count": self.event_market_count,
            },
            "branches": [branch.to_packet() for branch in self.branches[:8]],
            "heisenberg": {
                "verified": False,
                "windows": [],
                "best_move": None,
            },
            "model_output": self.model_output(),
            "task": "classify, route, phrase, and decide whether this is publishable",
        }


def build_event_packets(
    payload: dict[str, Any],
    *,
    min_activity: float = DEFAULT_MIN_ACTIVITY,
    limit: int | None = None,
) -> list[EventPacket]:
    """Build event packets from a current Polymarket payload."""
    events = payload.get("events") or []
    markets = payload.get("markets") or []
    if not isinstance(events, list):
        events = []
    if not isinstance(markets, list):
        markets = []

    by_event: dict[str, dict[str, Any]] = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        key = _event_slug(event)
        if not key:
            continue
        by_event[key] = {
            "raw": event,
            "branches": {},
        }
        for market in event.get("markets") or []:
            if isinstance(market, dict):
                branch = _branch_from_market(market, fallback_event=event)
                if branch:
                    by_event[key]["branches"][branch.market_id] = branch

    for market in markets:
        if not isinstance(market, dict):
            continue
        event = _market_event(market)
        if not event:
            event = _synthetic_event_from_market(market)
        key = _event_slug(event)
        if not key:
            continue
        row = by_event.setdefault(key, {"raw": event, "branches": {}})
        branch = _branch_from_market(market, fallback_event=event)
        if branch:
            row["branches"][branch.market_id] = branch

    packets: list[EventPacket] = []
    for row in by_event.values():
        event = row["raw"]
        branches = [b for b in row["branches"].values() if not b.closed and not b.archived]
        if not branches:
            continue
        packet = _packet_from_event(event, branches, min_activity=min_activity)
        packets.append(packet)

    packets.sort(
        key=lambda p: (
            p.publish,
            p.confidence,
            p.best_branch.activity if p.best_branch else 0,
            p.event_market_count,
        ),
        reverse=True,
    )
    return packets if limit is None else packets[:limit]


def heisenberg_market_shortlist(
    packets: list[EventPacket],
    *,
    budget: int = DEFAULT_HEISENBERG_BUDGET,
    recent_market_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return compact market rows that deserve Heisenberg checks."""
    recent_market_ids = recent_market_ids or set()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    ranked = sorted(
        [p for p in packets if p.publish],
        key=lambda p: (
            _route_priority(p.route),
            p.confidence,
            p.best_branch.activity if p.best_branch else 0,
        ),
        reverse=True,
    )
    for packet in ranked:
        branch = packet.best_branch
        if not branch or branch.market_id in recent_market_ids or branch.market_id in seen:
            continue
        seen.add(branch.market_id)
        rows.append({
            "market_id": branch.market_id,
            "source": "Polymarket",
            "source_market_id": branch.slug,
            "slug": branch.slug,
            "question": branch.question,
            "category": packet.family,
            "probability": branch.probability,
            "volume_24h": branch.volume,
            "volume_by_window": {
                "24h": branch.volume,
                "7d": _money(branch.raw_compact, "volume1wk") if branch.raw_compact else None,
                "30d": _money(branch.raw_compact, "volume1mo") if branch.raw_compact else None,
            },
            "liquidity": branch.liquidity,
            "source_url": branch.source_url,
            "raw_json": json_dumps(branch.raw_compact) if branch.raw_compact else None,
            "event_slug": packet.event_slug,
            "event_title": packet.event_title,
        })
        if len(rows) >= budget:
            break
    return rows


def ensure_event_thinking_cache(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS event_thinking_cache (
            cache_key TEXT PRIMARY KEY,
            event_slug TEXT,
            market_id TEXT,
            last_seen_at TEXT NOT NULL,
            last_published_at TEXT,
            last_decision TEXT,
            last_heisenberg_checked_at TEXT,
            last_story_slug TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_event_thinking_event ON event_thinking_cache(event_slug)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_event_thinking_market ON event_thinking_cache(market_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_event_thinking_heisenberg ON event_thinking_cache(last_heisenberg_checked_at)")


def recently_checked_markets(
    conn: sqlite3.Connection,
    *,
    ttl_hours: int = DEFAULT_CACHE_TTL_HOURS,
) -> set[str]:
    ensure_event_thinking_cache(conn)
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=ttl_hours)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        """
        SELECT market_id FROM event_thinking_cache
        WHERE last_heisenberg_checked_at IS NOT NULL
          AND last_heisenberg_checked_at >= ?
        """,
        (cutoff,),
    ).fetchall()
    return {str(row["market_id"]) for row in rows if row["market_id"]}


def persist_event_cache(
    conn: sqlite3.Connection,
    packets: list[EventPacket],
    *,
    heisenberg_market_ids: set[str] | None = None,
) -> None:
    """Persist only tiny event/market memory, never raw packets."""
    ensure_event_thinking_cache(conn)
    checked = heisenberg_market_ids or set()
    now = utc_now()
    for packet in packets:
        branch = packet.best_branch
        market_id = branch.market_id if branch else None
        cache_key = f"{packet.event_slug}:{market_id or 'event'}"
        decision = packet.model_output()
        conn.execute(
            """
            INSERT INTO event_thinking_cache (
                cache_key, event_slug, market_id, last_seen_at,
                last_published_at, last_decision, last_heisenberg_checked_at,
                last_story_slug
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                event_slug = excluded.event_slug,
                market_id = excluded.market_id,
                last_seen_at = excluded.last_seen_at,
                last_decision = excluded.last_decision,
                last_heisenberg_checked_at = COALESCE(excluded.last_heisenberg_checked_at, event_thinking_cache.last_heisenberg_checked_at),
                last_story_slug = COALESCE(excluded.last_story_slug, event_thinking_cache.last_story_slug)
            """,
            (
                cache_key,
                packet.event_slug,
                market_id,
                now,
                now if packet.route in {"homepage_story", "top_ticker", "asset_rail", "finance_section"} else None,
                json_dumps(decision),
                now if market_id in checked else None,
                _slugify(packet.headline) if packet.publish else None,
            ),
        )


def apply_event_decisions_to_signals(
    conn: sqlite3.Connection,
    packets: list[EventPacket],
    *,
    lookback_hours: int | None = None,
) -> int:
    """Merge compact event thinking decisions into matching signal rows.

    Event thinking is advisory context. It may fill missing route/headline/summary
    fields, but it must not overwrite stronger downstream engine decisions on a
    later apply pass. The full suggestion is stored under ``event_thinking`` so
    operators can audit disagreements instead of losing provenance.
    """
    decision_by_market: dict[str, tuple[EventPacket, EventBranch]] = {}
    for packet in packets:
        for branch in packet.branches:
            if branch.market_id not in decision_by_market:
                decision_by_market[branch.market_id] = (packet, branch)

    updated = 0
    protected_keys = {"route", "headline", "summary", "scores"}
    for market_id, (packet, branch) in decision_by_market.items():
        if lookback_hours is None:
            rows = conn.execute(
                "SELECT signal_id, decision_json FROM signals WHERE market_id = ?",
                (market_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT signal_id, decision_json FROM signals WHERE market_id = ? "
                "AND datetime(detected_at) >= datetime('now', ?)",
                (market_id, f"-{max(1, int(lookback_hours))} hours"),
            ).fetchall()
        for row in rows:
            decision = _parse_json(row["decision_json"])
            suggestion = _signal_decision(packet, branch)
            event_block = {
                "route_suggestion": suggestion.get("route"),
                "event_route": suggestion.get("event_route"),
                "event_id": suggestion.get("event_id"),
                "event_slug": suggestion.get("event_slug"),
                "event_title": suggestion.get("event_title"),
                "event_family": suggestion.get("event_family"),
                "event_label": suggestion.get("event_label"),
                "short_label": suggestion.get("short_label"),
                "branch_label": suggestion.get("branch_label"),
                "dedupe_key": suggestion.get("dedupe_key"),
                "headline_suggestion": suggestion.get("headline"),
                "summary_suggestion": suggestion.get("summary"),
                "thinking_confidence": suggestion.get("thinking_confidence"),
            }
            decision["event_thinking"] = event_block
            for key, value in suggestion.items():
                if key in protected_keys and decision.get(key) not in (None, "", {}):
                    continue
                if decision.get(key) in (None, "", {}):
                    decision[key] = value
            if decision.get("route") != suggestion.get("route"):
                decision.setdefault("provenance", {})["event_thinking_route_disagreement"] = {
                    "kept_route": decision.get("route"),
                    "suggested_route": suggestion.get("route"),
                    "reason": "preserved_existing_engine_decision",
                }
            conn.execute(
                """
                UPDATE signals
                SET decision_json = ?, cluster_key = COALESCE(NULLIF(cluster_key, ''), ?)
                WHERE signal_id = ?
                """,
                (json_dumps(decision), packet.dedupe_key, row["signal_id"]),
            )
            updated += 1
    return updated


def _packet_from_event(event: dict[str, Any], branches: list[EventBranch], *, min_activity: float) -> EventPacket:
    title = _clean_label(event.get("title") or event.get("question") or event.get("slug") or "Market event")
    slug = _event_slug(event) or _slugify(title)
    event_id = str(event.get("id") or slug)
    event_volume = _money(event, "volume24hr", "volume", "volume1wk", "volume1mo")
    event_liquidity = _money(event, "liquidity", "liquidityClob")
    activity = max(event_volume, event_liquidity, max((b.activity for b in branches), default=0.0))
    family = classify_event_family(title, branches)
    route, reject_reason = route_event(title, family, branches, activity, min_activity=min_activity)
    best = sorted(branches, key=lambda b: (b.activity, abs(_best_cached_delta(b))), reverse=True)[0]
    event_label = _event_label(title, family, best)
    short_label = _short_label(family, best, event_label)
    headline = _headline(family, event_label, best)
    summary = _summary(family, best)
    confidence = _confidence(activity, branches, family, route)
    dedupe_key = _dedupe_key(family, title, best)
    return EventPacket(
        event_id=event_id,
        event_title=title,
        event_slug=slug,
        event_volume=event_volume,
        event_liquidity=event_liquidity,
        event_market_count=len(branches),
        family=family,
        route=route,
        event_label=event_label,
        short_label=short_label,
        headline=headline,
        summary=summary,
        reasoning=f"{family} event routed to {route} from {len(branches)} active branch(es).",
        confidence=confidence,
        dedupe_key=dedupe_key,
        branches=sorted(branches, key=lambda b: (b.activity, abs(_best_cached_delta(b))), reverse=True),
        reject_reason=reject_reason,
    )


def classify_event_family(title: str, branches: list[EventBranch]) -> str:
    text = _combined_text(title, branches)
    if any(term in text for term in ["launch a token", "token launch", "launch token", "airdrop", "fdv"]):
        return "low_value"
    if any(term in text for term in ["gold card", "gold cards", "golden globe"]):
        if any(term in text for term in ["trump", "government", "visa", "immigration"]):
            return "politics"
        return "low_value"
    if _asset_symbol(text) and _is_price_expression(text):
        return "asset_pricing"
    if any(term in text for term in ["largest company", "market cap", "ipo", "fed", "rate", "recession", "inflation", "valuation", "fdv"]):
        return "finance"
    if any(term in text for term in ["election", "president", "senate", "house", "governor", "mayor", "nominee", "pardon", "endorse"]):
        return "politics"
    if any(term in text for term in ["iran", "israel", "china", "taiwan", "russia", "ukraine", "nato", "war", "ceasefire", "invade", "military"]):
        return "world"
    if any(term in text for term in ["nba", "nhl", "world cup", "champion", "ballon", "f1"]):
        return "sports"
    if any(term in text for term in ["album", "taylor swift", "movie", "gta", "james bond"]):
        return "culture"
    if any(term in text for term in ["jesus christ", "kiss", "tweet"]):
        return "weird"
    return "low_value"


def route_event(
    title: str,
    family: str,
    branches: list[EventBranch],
    activity: float,
    *,
    min_activity: float,
) -> tuple[str, str | None]:
    text = _combined_text(title, branches)
    high_priority = any(term in text for term in HIGH_PRIORITY_TERMS)
    if activity < min_activity and not high_priority:
        return "reject", "below_activity_floor"
    if family == "asset_pricing":
        return "asset_rail", None
    if family == "finance":
        return "finance_section", None
    if family in {"politics", "world"}:
        return "homepage_story" if activity >= min_activity else "api_only", None
    if family in {"sports", "culture"}:
        return ("api_only", None) if activity >= min_activity * 5 else ("reject", "low_priority_category")
    return "reject", "unclear_or_low_value"


def _branch_from_market(raw: dict[str, Any], *, fallback_event: dict[str, Any]) -> EventBranch | None:
    question = str(raw.get("question") or raw.get("title") or "").strip()
    if not question:
        return None
    slug = _canonical_market_slug(raw, question)
    branch_label = _clean_label(raw.get("groupItemTitle") or question)
    return EventBranch(
        market_id=f"polymarket:{slug}",
        slug=_slugify(slug),
        question=question,
        branch_label=branch_label,
        probability=_probability(raw),
        volume=_money(raw, "volume24hr", "volume24h", "volumeNum", "volume"),
        liquidity=_money(raw, "liquidity", "liquidityNum", "liquidityClob"),
        current_price=_price(raw),
        price_change_fields=_price_changes(raw),
        condition_id=str(raw.get("conditionId") or raw.get("condition_id") or "") or None,
        source_url=str(raw.get("url") or fallback_event.get("url") or "") or (f"https://polymarket.com/event/{_event_slug(fallback_event)}" if _event_slug(fallback_event) else None),
        raw_compact=_compact_market_meta(raw),
        closed=bool(raw.get("closed")),
        archived=bool(raw.get("archived")),
    )


def _canonical_market_slug(raw: dict[str, Any], question: str) -> str:
    slug = str(raw.get("slug") or raw.get("market_slug") or "").strip()
    if slug:
        return _slugify(slug)
    source_market_id = str(raw.get("id") or "").strip()
    if source_market_id:
        return _slugify(f"poly-{source_market_id}")
    return _slugify(question)


def _market_event(raw: dict[str, Any]) -> dict[str, Any] | None:
    events = raw.get("events") or []
    if isinstance(events, list) and events and isinstance(events[0], dict):
        return events[0]
    return None


def _synthetic_event_from_market(raw: dict[str, Any]) -> dict[str, Any]:
    question = raw.get("question") or raw.get("title") or "Market event"
    return {
        "id": raw.get("id") or raw.get("slug") or _slugify(str(question)),
        "slug": raw.get("slug") or _slugify(str(question)),
        "title": question,
        "volume": raw.get("volume"),
        "liquidity": raw.get("liquidity"),
    }


def _signal_decision(packet: EventPacket, branch: EventBranch) -> dict[str, Any]:
    route_map = {
        "homepage_story": "homepage",
        "top_ticker": "live_move",
        "finance_section": "homepage",
        "asset_rail": "api_only",
        "api_only": "api_only",
        "reject": "ignore",
    }
    # Compute per-branch copy so every signal uses its own branch labels,
    # not the event-wide "best" branch.
    event_label = _event_label(packet.event_title, packet.family, branch)
    short_label = _short_label(packet.family, branch, event_label)
    headline = _headline(packet.family, event_label, branch)
    summary = _summary(packet.family, branch)
    return {
        "route": route_map.get(packet.route, packet.route),
        "event_route": packet.route,
        "event_id": packet.event_id,
        "event_slug": packet.event_slug,
        "event_title": packet.event_title,
        "event_family": packet.family,
        "event_label": event_label,
        "short_label": short_label,
        "branch_label": branch.branch_label,
        "dedupe_key": packet.dedupe_key,
        "headline": headline,
        "summary": summary,
        "thinking_confidence": packet.confidence,
    }


def _surface_candidates(family: str, route: str) -> list[str]:
    if route == "asset_rail":
        return ["asset_rail", "api_only"]
    if route == "finance_section":
        return ["finance_section", "homepage_story", "api_only"]
    if route == "homepage_story":
        return ["homepage_story", "top_ticker", "api_only"]
    return [route]


def _route_priority(route: str) -> int:
    return {
        "homepage_story": 6,
        "asset_rail": 5,
        "finance_section": 5,
        "top_ticker": 4,
        "api_only": 2,
    }.get(route, 0)


def _combined_text(title: str, branches: list[EventBranch]) -> str:
    return " ".join([title] + [b.question + " " + b.branch_label for b in branches[:12]]).lower()


def _asset_symbol(text: str) -> str | None:
    lower = text.lower()
    if any(term in lower for term in ["gold card", "gold cards", "golden globe"]):
        return None
    for symbol, keywords in ASSET_KEYWORDS.items():
        if any(re.search(rf"\b{re.escape(keyword)}\b", lower) for keyword in keywords):
            return symbol
    return None


def _is_price_expression(text: str) -> bool:
    lower = text.lower()
    return bool(re.search(r"\$[0-9]", lower)) or any(term in lower for term in ["above", "below", "under", "over", "reach", "hit", "touch", "dip", "drop"])


def _event_label(title: str, family: str, branch: EventBranch) -> str:
    symbol = _asset_symbol(f"{title} {branch.question} {branch.branch_label}")
    if family == "asset_pricing" and symbol:
        if any(w in branch.question.lower() for w in ["below", "under", "dip", "drop"]):
            return f"{symbol} downside risk"
        return f"{symbol} price target"
    if family == "finance":
        if "ipo" in title.lower() or "ipo" in branch.question.lower():
            return f"{branch.branch_label} IPO odds"[:48]
        if "market cap" in title.lower() or "largest company" in branch.question.lower():
            return "Mega-cap race"
        if "fed" in title.lower() or "rate" in branch.question.lower():
            return "Fed rate path"
    return _clean_label(title).replace("?", "")[:56]


def _short_label(family: str, branch: EventBranch, event_label: str) -> str:
    if family == "asset_pricing":
        target = re.search(r"\$[0-9][0-9,]*(?:\.[0-9]+)?[kKmMbB]?", branch.question)
        symbol = _asset_symbol(branch.question + " " + branch.branch_label) or "Asset"
        if target:
            direction = "below" if any(w in branch.question.lower() for w in ["below", "under", "dip", "drop"]) else "to"
            return f"{symbol} {direction} {target.group(0)}"
    return _clean_label(branch.branch_label or event_label)[:32]


def _headline(family: str, event_label: str, branch: EventBranch) -> str:
    if family == "asset_pricing":
        return f"{event_label}: {branch.branch_label} reprices"
    # Include the branch subject so the headline is never a generic template.
    branch_label = _clean_label(branch.branch_label)
    event_label = _clean_label(event_label)
    event_lower = event_label.lower()
    branch_lower = branch_label.lower()
    if not branch_label or branch_lower in {"yes", "no"} or branch_lower in event_lower:
        subject = event_label
    else:
        subject = f"{branch_label} {event_label}"
    verb = "reprice" if "odds" in subject.lower() else "reprices"
    return f"{subject} {verb} on prediction markets"


def _summary(family: str, branch: EventBranch) -> str:
    prob = f"{branch.probability:.0f}%" if branch.probability is not None else "unpriced"
    activity = max(branch.volume, branch.liquidity)
    delta = _best_cached_delta(branch)
    delta_str = f"{abs(delta):.1f}" if delta else "0"
    if family == "asset_pricing":
        return f"{branch.branch_label} repriced by {delta_str} points with ${activity:,.0f} visible volume."
    return f"{branch.branch_label} is at {prob} with ${activity:,.0f} visible volume."


def _confidence(activity: float, branches: list[EventBranch], family: str, route: str) -> float:
    score = 0.35
    if activity >= 50_000:
        score += 0.15
    if activity >= 250_000:
        score += 0.15
    if len(branches) >= 3:
        score += 0.1
    if family in {"asset_pricing", "finance", "politics", "world"}:
        score += 0.15
    if route == "reject":
        score -= 0.25
    return round(max(0.0, min(1.0, score)), 2)


def _dedupe_key(family: str, title: str, branch: EventBranch) -> str:
    symbol = _asset_symbol(title + " " + branch.question + " " + branch.branch_label)
    if family == "asset_pricing" and symbol:
        target = re.search(r"\$[0-9][0-9,]*(?:\.[0-9]+)?[kKmMbB]?", branch.question)
        direction = "below" if any(w in branch.question.lower() for w in ["below", "under", "dip", "drop"]) else "above"
        return f"asset:{symbol.lower()}:{direction}:{target.group(0).lower() if target else _slugify(branch.branch_label)}"
    return f"{family}:{_slugify(title)}"


def _event_slug(event: dict[str, Any]) -> str:
    return _slugify(str(event.get("slug") or event.get("ticker") or event.get("title") or event.get("id") or ""))


def _clean_label(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text or "Market branch"


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


def _money(row: dict[str, Any], *keys: str) -> float:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            parsed = parse_money(value)
            if parsed > 0:
                return parsed
    return 0.0


def _probability(row: dict[str, Any]) -> float | None:
    price = _price(row)
    if price is None:
        return None
    return round(price * 100.0, 2) if 0 <= price <= 1 else round(price, 2)


def _price(row: dict[str, Any]) -> float | None:
    for key in ("lastTradePrice", "bestBid", "bestAsk", "probability"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    raw_prices = row.get("outcomePrices")
    if isinstance(raw_prices, str):
        try:
            raw_prices = json.loads(raw_prices)
        except Exception:
            raw_prices = []
    if isinstance(raw_prices, list) and raw_prices:
        return _safe_float(raw_prices[0])
    return None


def _price_changes(row: dict[str, Any]) -> dict[str, float]:
    out = {}
    for key in ("oneDayPriceChange", "oneWeekPriceChange", "oneMonthPriceChange", "oneYearPriceChange"):
        value = _safe_float(row.get(key))
        if value is not None:
            out[key] = round(value * 100.0 if abs(value) <= 1 else value, 2)
    return out


def _compact_market_meta(row: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "slug",
        "conditionId",
        "clobTokenIds",
        "outcomePrices",
        "lastTradePrice",
        "bestBid",
        "bestAsk",
        "liquidity",
        "volume",
        "volume1wk",
        "volume1mo",
        "oneWeekPriceChange",
        "oneMonthPriceChange",
    ]
    return {key: row.get(key) for key in keys if row.get(key) not in (None, "", [], {})}


def _best_cached_delta(branch: EventBranch) -> float:
    values = list(branch.price_change_fields.values())
    if not values:
        return 0.0
    return max(values, key=lambda x: abs(x))


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}
