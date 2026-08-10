"""API response contracts.

Plain dict factories, no Pydantic dependency.
Gen 2: expanded intel feed, live moves, and structured edge metadata.
"""

from typing import Any

from ..editorial.movement_policy import is_api_signal, is_first_read, is_public_movement


def signal_list_item(sig: dict[str, Any]) -> dict[str, Any]:
    source_url = sig.get("source_url") or sig.get("url")
    return {
        "signalId": sig.get("signal_id"),
        "marketId": sig.get("market_id"),
        "source": _source_label(sig.get("source")),
        "sourceKey": _source_key(sig.get("source")),
        "sourceUrl": source_url,
        "sourceUrlOk": _valid_public_url(source_url),
        "triggerType": sig.get("trigger_type"),
        "currentProbability": sig.get("current_probability"),
        "previousProbability": sig.get("previous_probability"),
        "deltaPoints": sig.get("delta_points"),
        "window": sig.get("window"),
        "volume24h": sig.get("volume_24h"),
        "liquidity": sig.get("liquidity"),
        "detectedAt": sig.get("detected_at"),
        "status": sig.get("status"),
    }


def signal_detail(sig: dict[str, Any]) -> dict[str, Any]:
    return {
        **signal_list_item(sig),
        "decision": sig.get("decision_json"),
        "editorialScore": sig.get("editorial_score"),
        "clusterKey": sig.get("cluster_key"),
    }


def story_item(st: dict[str, Any]) -> dict[str, Any]:
    source_url = st.get("source_url")
    return {
        "storyId": st.get("story_id"),
        "signalId": st.get("signal_id"),
        "marketId": st.get("market_id"),
        "headline": st.get("headline"),
        "subtitle": st.get("subtitle"),
        "body": st.get("body"),
        "probability": st.get("probability"),
        "deltaPoints": st.get("delta_points"),
        "caveat": st.get("caveat"),
        "sourceUrl": source_url,
        "sourceUrlOk": _valid_public_url(source_url),
        "publishedAt": st.get("first_published_at") or st.get("published_at"),
        "lastRefreshedAt": st.get("last_refreshed_at"),
        "lastRequalifiedAt": st.get("last_requalified_at"),
        "expiresAt": st.get("expires_at"),
        "status": st.get("status"),
    }


def health_item(source: str, h: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": source,
        "status": h.get("status"),
        "lastSuccessAt": h.get("last_success_at"),
        "lastFailureAt": h.get("last_failure_at"),
        "lastError": h.get("last_error"),
        "lastCount": h.get("last_count"),
    }


def homepage_payload(lead, hot, sharp, browse):
    return {
        "lead": story_item(lead) if lead else None,
        "hot": [story_item(s) for s in hot],
        "sharpMoves": [story_item(s) for s in sharp],
        "browse": [story_item(s) for s in browse],
        "meta": {"generatedAt": _utc_now()},
    }


def intel_feed_item(sig: dict[str, Any]) -> dict[str, Any]:
    """Full edge intel for API customers."""
    decision = _parse_decision(sig)
    scores = decision.get("scores", {})
    route = _effective_route(sig, decision)
    source_url = sig.get("source_url") or sig.get("url")
    market_slug = _market_slug(sig)
    event_slug = _event_slug(sig, decision, source_url)
    return {
        "signalId": sig.get("signal_id"),
        "marketId": sig.get("market_id"),
        "eventId": sig.get("event_id") or decision.get("event_id"),
        "eventSlug": event_slug,
        "marketSlug": market_slug,
        "sourceContract": sig.get("source_contract") or sig.get("question") or sig.get("headline"),
        "source": _source_label(sig.get("source")),
        "sourceKey": _source_key(sig.get("source")),
        "sourceUrl": source_url,
        "sourceUrlOk": _valid_public_url(source_url),
        "question": sig.get("question"),
        "cleanHeadline": sig.get("headline") or sig.get("question"),
        "category": sig.get("category"),
        "topic": sig.get("cluster_key"),
        "clusterKey": sig.get("cluster_key"),
        "currentProbability": sig.get("current_probability"),
        "previousProbability": sig.get("previous_probability"),
        "deltaPoints": sig.get("delta_points"),
        "window": sig.get("window"),
        "dominantWindow": decision.get("dominant_window", sig.get("window")),
        "supportingWindows": decision.get("supporting_windows", []),
        "triggerTypes": [sig.get("trigger_type")] if sig.get("trigger_type") else [],
        "route": route,
        "storyType": decision.get("story_type", "live_repricing"),
        "severity": sig.get("severity"),
        "confidence": sig.get("confidence"),
        "liquidity": sig.get("liquidity"),
        "volume24h": sig.get("volume_24h"),
        "freshnessLabel": sig.get("freshness_label", "fresh"),
        "isDuplicateSuppressed": bool(sig.get("is_duplicate_suppressed")),
        "relatedMarkets": [],
        "whySurfaced": sig.get("selection_reason") or _why_surfaced(sig),
        "suggestedUsage": _suggested_usage(route),
        "caveat": "Market-implied probability is not certainty.",
        "scores": scores,
        "detectedAt": sig.get("detected_at"),
        "updatedAt": sig.get("updated_at"),
    }


def live_move_item(sig: dict[str, Any]) -> dict[str, Any]:
    """Lightweight live-move feed item."""
    source_url = sig.get("source_url") or sig.get("url")
    decision = _parse_decision(sig)
    market_slug = _market_slug(sig)
    event_slug = _event_slug(sig, decision, source_url)
    return {
        "signalId": sig.get("signal_id"),
        "marketId": sig.get("market_id"),
        "eventId": sig.get("event_id") or decision.get("event_id"),
        "eventSlug": event_slug,
        "marketSlug": market_slug,
        "sourceContract": sig.get("source_contract") or sig.get("question") or sig.get("headline"),
        "source": _source_label(sig.get("source")),
        "sourceKey": _source_key(sig.get("source")),
        "sourceUrl": source_url,
        "sourceUrlOk": _valid_public_url(source_url),
        "headline": sig.get("headline") or sig.get("question"),
        "category": sig.get("category"),
        "currentProbability": sig.get("current_probability"),
        "previousProbability": sig.get("previous_probability"),
        "deltaPoints": sig.get("delta_points"),
        "window": sig.get("window"),
        "volume24h": sig.get("volume_24h"),
        "liquidity": sig.get("liquidity"),
        "detectedAt": sig.get("detected_at"),
    }


def api_signal_item(sig: dict[str, Any]) -> dict[str, Any]:
    """Browse/API signal item."""
    return intel_feed_item(sig)


def _parse_decision(sig: dict[str, Any]) -> dict[str, Any]:
    import json
    raw = sig.get("decision_json")
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    return sig.get("decision", {}) if isinstance(sig.get("decision"), dict) else {}


def _market_slug(sig: dict[str, Any]) -> str | None:
    slug = sig.get("market_slug") or sig.get("marketSlug") or sig.get("slug")
    if slug:
        return str(slug)
    market_id = str(sig.get("market_id") or sig.get("marketId") or "")
    if market_id.startswith("polymarket:"):
        return market_id.split(":", 1)[1]
    return None


def _event_slug(sig: dict[str, Any], decision: dict[str, Any], source_url: Any) -> str | None:
    slug = sig.get("event_slug") or sig.get("eventSlug") or decision.get("event_slug")
    if slug:
        return str(slug)
    url = str(source_url or "")
    marker = "/event/"
    if marker in url:
        return url.split(marker, 1)[1].split("?", 1)[0].strip("/") or None
    return None


def _source_key(source: Any) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return raw.strip() or "unknown"


def _source_label(source: Any) -> str:
    key = _source_key(source)
    return {
        "polymarket": "Polymarket",
        "kalshi": "Kalshi",
        "galaxy": "Galaxy Research",
    }.get(key, str(source or "Market"))


def _valid_public_url(value: Any) -> bool:
    return str(value or "").startswith(("http://", "https://", "stories/"))


def _why_surfaced(sig: dict[str, Any]) -> str:
    delta = abs(float(sig.get("delta_points") or 0))
    window = sig.get("window", "")
    if delta >= 10:
        return f"{delta:.0f}-point move over {window} with meaningful volume."
    if delta >= 5:
        return f"{delta:.0f}-point move over {window}."
    return "Tracked market with editorial relevance."


def _suggested_usage(route: str) -> str:
    mapping = {
        "hero": "homepage",
        "homepage": "homepage",
        "live_move": "live_move",
        "brief": "homepage",
        "api_only": "api_only",
        "track_only": "ignore",
        "ignore": "ignore",
    }
    return mapping.get(route, "api_only")


def _effective_route(sig: dict[str, Any], decision: dict[str, Any]) -> str:
    """Do not let stale decision_json label no-history markets as homepage/hero."""
    route = str(decision.get("route") or sig.get("route") or "track_only")
    if is_public_movement(sig):
        return route if route not in {"ignore", "track_only"} else "live_move"
    if is_first_read(sig) and is_api_signal(sig):
        return "api_only"
    if is_api_signal(sig):
        return "api_only"
    return "track_only"


def _utc_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
