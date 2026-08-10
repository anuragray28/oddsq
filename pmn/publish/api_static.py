"""Write static API mirrors: signals.json, stories.json, health.json.

These are static JSON files that can be served by any web server
or uploaded to a CDN edge.

Gen 2: enriched signal output includes layered scores, freshness labels,
routing decisions, and structured edge metadata for API customers.
"""

import os
import json
import re
from pathlib import Path
from typing import Any

from .atomic import write_json_atomic
from .market_filters import is_public_current_market

PUBLIC_SOURCE_KEYS = {"polymarket"}


def _out_dir() -> Path:
    env = os.environ.get("PMN_API_OUT_DIR", "")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent.parent / "out" / "api" / "v1"


def publish_signals_api(signals, out_dir=None, *, allow_near_settled: bool = False):
    dest = Path(out_dir) if out_dir else _out_dir()
    dest.mkdir(parents=True, exist_ok=True)
    detail_dir = dest / "signals"
    detail_dir.mkdir(parents=True, exist_ok=True)
    signals = [
        _expand_signal(sig)
        for sig in signals
        if _is_allowed_public_source(sig)
        and is_public_current_market(sig, allow_near_settled=allow_near_settled)
    ]
    payload = {
        "signals": signals,
        "meta": {"count": len(signals), "generatedAt": _utc_now()},
    }
    path = dest / "signals.json"
    write_json_atomic(path, payload)
    for sig in signals:
        sig_id = str(sig.get("signal_id") or "").strip()
        if sig_id:
            write_json_atomic(detail_dir / f"{_safe_name(sig_id)}.json", sig)
    return path


def publish_intel_feed(signals, out_dir=None, *, allow_near_settled: bool = False):
    """Write the full intel-feed.json for API customers."""
    from ..api.schemas import intel_feed_item
    dest = Path(out_dir) if out_dir else _out_dir()
    dest.mkdir(parents=True, exist_ok=True)
    items = [
        intel_feed_item(sig)
        for sig in signals
        if _is_allowed_public_source(sig)
        and is_public_current_market(sig, allow_near_settled=allow_near_settled)
    ]
    payload = {
        "signals": items,
        "meta": {"count": len(items), "generatedAt": _utc_now()},
    }
    path = dest / "intel-feed.json"
    write_json_atomic(path, payload)
    return path


def publish_live_moves_api(
    signals,
    out_dir=None,
    *,
    assign_public: bool = True,
    allow_near_settled: bool = False,
):
    """Write live-moves.json for the live movement feed.

    Live moves are a public surface, so collapse multi-window evidence into one
    assigned row per market/event cluster before serializing.
    """
    from ..api.schemas import live_move_item
    from ..editorial.belief_shift_assignment import assign_public_belief_shifts
    dest = Path(out_dir) if out_dir else _out_dir()
    dest.mkdir(parents=True, exist_ok=True)
    public_signals = [
        sig for sig in signals
        if _is_allowed_public_source(sig)
        and is_public_current_market(sig, allow_near_settled=allow_near_settled)
    ]
    assigned = assign_public_belief_shifts(public_signals) if assign_public else public_signals
    assigned = assigned or public_signals
    items = [live_move_item(sig) for sig in assigned]
    payload = {
        "liveMoves": items,
        "meta": {"count": len(items), "generatedAt": _utc_now()},
    }
    path = dest / "live-moves.json"
    write_json_atomic(path, payload)
    return path


def publish_stories_api(stories, out_dir=None):
    """OddsQ no longer publishes a stories.json API surface."""
    return None


def _expand_story(story: dict[str, Any]) -> dict[str, Any]:
    """Expose canonical story_json fields when DB rows are passed in."""
    row = dict(story)
    raw = row.get("story_json")
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            canonical = json.loads(raw)
            merged = dict(row)
            merged.update(canonical)
            clock_candidates = [
                str(value).strip()
                for value in (
                    row.get("published_at"),
                    row.get("first_published_at"),
                    canonical.get("published_at"),
                    canonical.get("first_published_at"),
                    canonical.get("created_at"),
                )
                if value
            ]
            first = min(clock_candidates) if clock_candidates else None
            merged["first_published_at"] = first
            merged["published_at"] = first
            merged["status"] = row.get("status") or canonical.get("status")
            return _polish_public_fields(_normalize_story_identity_fields(merged))
        except json.JSONDecodeError:
            return _polish_public_fields(_normalize_story_identity_fields(row))
    return _polish_public_fields(_normalize_story_identity_fields(row))


def _normalize_story_identity_fields(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    slug = str(out.get("slug") or "").strip()
    if not out.get("market_slug") and slug:
        out["market_slug"] = slug
    # OddsQ no longer publishes local story pages.
    out["story_url"] = None
    out["storyUrl"] = None
    out["storyUrlOk"] = False
    out["hasStory"] = False
    source = out.get("source") or out.get("market_source")
    source_url = out.get("source_url") or out.get("sourceUrl") or out.get("url") or _source_url_from_slug(source, slug)
    if source_url:
        out["source_url"] = source_url
        out["sourceUrl"] = source_url
        out["url"] = source_url
        out["sourceUrlOk"] = _valid_public_url(source_url)
    return out


def _story_identity_is_clean(story: dict[str, Any]) -> bool:
    slug = str(story.get("slug") or "").strip()
    story_id = str(story.get("story_id") or "")
    if slug and "polymarket-" in story_id and slug not in story_id:
        return False
    return True


def _polish_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\b([A-Za-z][A-Za-z0-9&.'-]*)\s+\1\b", r"\1", text, flags=re.I)
    text = re.sub(r"\bodds\s+reprices\b", "odds reprice", text, flags=re.I)
    text = re.sub(r"\bodds\s+slides\b", "odds slide", text, flags=re.I)
    text = re.sub(r"\bodds\s+jumps\b", "odds jump", text, flags=re.I)
    text = re.sub(r"\bodds\s+collapses\b", "odds collapse", text, flags=re.I)
    text = re.sub(r"\bodds\s+surges\b", "odds surge", text, flags=re.I)
    text = re.sub(r"\bodds\s+rises\b", "odds rise", text, flags=re.I)
    text = re.sub(r"\bodds\s+falls\b", "odds fall", text, flags=re.I)
    return text


def _polish_public_fields(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in (
        "headline",
        "subtitle",
        "lede",
        "storyLede",
        "cardHeadline",
        "storyHeadline",
        "summary",
        "signalLine",
        "whyItMatters",
        "why_it_matters",
        "marketContext",
        "market_context",
    ):
        if out.get(key) is not None:
            out[key] = _polish_text(out.get(key))
    return out


def _expand_signal(signal: dict[str, Any]) -> dict[str, Any]:
    """Expose market metadata and edge metadata at the top level for API consumers."""
    row = dict(signal)
    decision = row.get("decision_json")
    if isinstance(decision, str) and decision.strip().startswith("{"):
        try:
            row["decision"] = json.loads(decision)
        except json.JSONDecodeError:
            pass

    source = row.get("source") or row.get("market_source")
    source_url = row.get("source_url") or row.get("url") or _source_url_from_slug(source, row.get("slug"))
    probability = row.get("current_probability")

    # Build enriched edge metadata if available
    edge: dict[str, Any] = {
        "signal_id": row.get("signal_id"),
        "market_id": row.get("market_id"),
        "source": _source_label(source),
        "source_key": _source_key(source),
        "source_url": source_url,
        "source_url_ok": _valid_public_url(source_url),
        "question": row.get("question"),
        "category": row.get("category"),
        "slug": row.get("slug"),
        "cluster_key": row.get("cluster_key"),
        "trigger_type": row.get("trigger_type"),
        "probability": probability,
        "previous_probability": row.get("previous_probability"),
        "delta_points": row.get("delta_points"),
        "window": row.get("window"),
        "volume_24h": row.get("volume_24h"),
        "liquidity": row.get("liquidity"),
        "severity": row.get("severity"),
        "confidence": row.get("confidence"),
        "detected_at": row.get("detected_at"),
        "status": row.get("status"),
        "editorial_score": row.get("editorial_score"),
        "reason_codes": row.get("reason_codes"),
    }

    # Pull layered scores and routing metadata from decision_json if present.
    # Older rows stored scores at the root; newer rows store {scores, route, ...}.
    decision_obj = row.get("decision") if isinstance(row.get("decision"), dict) else {}
    layered = {}
    route = row.get("route")
    story_type = row.get("story_type")
    dominant_window = row.get("dominant_window")
    supporting_windows = row.get("supporting_windows")
    if isinstance(row.get("decision"), dict):
        if isinstance(decision_obj.get("scores"), dict):
            layered = decision_obj["scores"]
        else:
            layered = decision_obj
        route = route or decision_obj.get("route")
        story_type = story_type or decision_obj.get("story_type")
        dominant_window = dominant_window or decision_obj.get("dominant_window")
        supporting_windows = supporting_windows or decision_obj.get("supporting_windows")
    edge["scores"] = layered if layered else _default_layered_scores()
    if not _looks_like_layered_scores(edge["scores"]):
        computed_scores, computed_route = _compute_edge_fallback(row)
        edge["scores"] = computed_scores
        route = route or computed_route
    edge["freshness_label"] = row.get("freshness_label", "fresh")
    edge["route"] = route or "track_only"
    edge["story_type"] = story_type or "live_repricing"
    edge["lifecycle_status"] = row.get("lifecycle_status", "published_active")
    edge["is_duplicate_suppressed"] = bool(row.get("is_duplicate_suppressed"))
    edge["dominant_window"] = dominant_window or row.get("window", "")
    edge["supporting_windows"] = supporting_windows or []

    row.update({
        "id": row.get("signal_id"),
        "signalId": row.get("signal_id"),
        "marketId": row.get("market_id"),
        "triggerType": row.get("trigger_type"),
        "probability": probability,
        "previousProbability": row.get("previous_probability"),
        "deltaPoints": row.get("delta_points"),
        "window": row.get("window"),
        "volume24h": row.get("volume_24h"),
        "liquidity": row.get("liquidity"),
        "editorialScore": row.get("editorial_score"),
        "clusterKey": row.get("cluster_key"),
        "source": _source_label(source),
        "sourceKey": _source_key(source),
        "sourceUrl": source_url,
        "sourceUrlOk": _valid_public_url(source_url),
        "question": row.get("question"),
        "category": row.get("category"),
        "slug": row.get("slug"),
        # Enriched Gen2 edge fields
        "edge": edge,
    })
    # OddsQ no longer publishes local story pages.
    row["story_url"] = None
    row["storyUrl"] = None
    row["storyUrlOk"] = False
    row["hasStory"] = False
    return _polish_public_fields(row)


def _default_layered_scores() -> dict[str, float]:
    return {
        "attention": 0.0,
        "narrative": 0.0,
        "conviction": 0.0,
        "motion": 0.0,
        "freshness": 0.0,
        "brand_fit": 0.0,
        "duplication_penalty": 0.0,
        "edge_score": 0.0,
        "hero_score": 0.0,
        "homepage_score": 0.0,
        "brief_score": 0.0,
        "live_move_score": 0.0,
        "api_score": 0.0,
    }


def _looks_like_layered_scores(value: Any) -> bool:
    return isinstance(value, dict) and any(
        key in value for key in ("attention", "homepage_score", "api_score", "edge_score")
    )


def _compute_edge_fallback(row: dict[str, Any]) -> tuple[dict[str, float], str]:
    """Compute deterministic API edge metadata for older rows without score JSON."""
    try:
        from ..editorial.scoring import compute_layered_scores
        from ..editorial.routing import route_candidate

        candidate = {
            "question": row.get("question") or "",
            "category": row.get("category"),
            "dominant_window": row.get("dominant_window") or row.get("window", ""),
            "delta_points": row.get("delta_points"),
            "volume_24h": row.get("volume_24h"),
            "liquidity": row.get("liquidity"),
            "confidence": row.get("confidence") or 0,
            "current_probability": row.get("current_probability"),
            "detected_at": row.get("detected_at"),
            "trigger_types": [row.get("trigger_type", "")],
        }
        scores = compute_layered_scores(candidate)
        return scores.to_dict(), route_candidate(candidate, scores).value
    except Exception:
        return _default_layered_scores(), "track_only"


def publish_health_api(health, out_dir=None):
    dest = Path(out_dir) if out_dir else _out_dir()
    dest.mkdir(parents=True, exist_ok=True)
    payload = {"health": _merge_health(health), "generatedAt": _utc_now()}
    path = dest / "health.json"
    write_json_atomic(path, payload)
    return path


def _utc_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_name(value: str) -> str:
    import re
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", value).strip("._") or "item"


def _source_key(source: Any) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return raw.strip() or "unknown"


def _allowed_source_keys() -> set[str]:
    raw = os.environ.get("PMN_PUBLIC_SOURCE_KEYS", "")
    if not raw:
        return set(PUBLIC_SOURCE_KEYS)
    return {_source_key(part.strip()) for part in raw.split(",") if part.strip()}


def _is_allowed_public_source(row: dict[str, Any]) -> bool:
    return _source_key(row.get("source") or row.get("market_source")) in _allowed_source_keys()


def _valid_public_url(value: Any) -> bool:
    return str(value or "").startswith(("http://", "https://", "stories/"))


def _source_url_from_slug(source: Any, slug: Any) -> str | None:
    if _source_key(source) == "polymarket" and slug:
        return f"https://polymarket.com/event/{slug}"
    return None


def _source_label(source: Any) -> str:
    key = _source_key(source)
    return {
        "polymarket": "Polymarket",
        "kalshi": "Kalshi",
        "galaxy": "Galaxy Research",
    }.get(key, str(source or "Market"))


def _merge_health(health: Any) -> dict[str, dict[str, Any]]:
    if isinstance(health, dict):
        rows = [dict(value, source=key) if isinstance(value, dict) else {"source": key, "status": str(value)} for key, value in health.items()]
    elif isinstance(health, list):
        rows = [dict(row) for row in health if isinstance(row, dict)]
    else:
        rows = []

    merged: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = _source_key(row.get("source"))
        if key not in _allowed_source_keys():
            continue
        current = merged.setdefault(key, {
            "source": key,
            "label": _source_label(key),
            "last_success_at": None,
            "last_failure_at": None,
            "last_error": None,
            "last_count": 0,
            "status": "unknown",
        })
        count = int(row.get("last_count") or 0)
        if count >= int(current.get("last_count") or 0):
            current.update({
                "last_success_at": row.get("last_success_at") or current.get("last_success_at"),
                "last_failure_at": row.get("last_failure_at") or current.get("last_failure_at"),
                "last_error": row.get("last_error") or current.get("last_error"),
                "last_count": count,
                "status": row.get("status") or current.get("status"),
            })

    for key in _allowed_source_keys():
        merged.setdefault(key, {
            "source": key,
            "label": _source_label(key),
            "last_success_at": None,
            "last_failure_at": None,
            "last_error": None,
            "last_count": 0,
            "status": "not_seen",
        })
    return merged
