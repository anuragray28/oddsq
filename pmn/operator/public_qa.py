from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..orchestrator.config import get_out_dir
from ..editorial.movement_policy import evaluate_public_qualification
from ..publish.frontend_contract import validate_frontend_contract
from ..publish.market_filters import (
    effective_deadline_at,
    is_direct_asset_price_market,
    is_closed_or_inactive,
    is_noneditorial_crypto_market,
    is_noneditorial_lifestyle_market,
    is_noneditorial_sports_contract,
    is_noneditorial_weather_market,
    is_low_value_speculative_market,
    is_past_deadline,
    is_public_current_market,
    is_public_market_retainable,
)

FORBIDDEN_PUBLIC_COPY = (
    "reprices on prediction markets",
    "draws fresh prediction-market interest",
    "pmn is flagging",
    "new to us",
    "first read",
    "shifts on prediction-market repricing",
    "the useful outside context comes from",
    "no linked article context",
    "external news context is not attached",
)


def _is_public_qa_current_market(
    item: dict[str, Any],
    *,
    now: datetime | None = None,
) -> bool:
    """Mirror publisher admission versus lifecycle-retention deadline policy."""
    lifecycle_action = str(
        item.get("lifecycleAction") or item.get("lifecycle_action") or ""
    ).strip()
    lifecycle_retained = bool(
        item.get("lifecycleRetained")
        or item.get("lifecycle_retained")
        or (lifecycle_action and lifecycle_action != "publish_new")
    )
    gate = is_public_market_retainable if lifecycle_retained else is_public_current_market
    return gate(item, allow_near_settled=True, now=now)

OWNER_CORE_RULE_SOURCE = "docs/OWNER_CORE.md"
OWNER_REQUIRED_COMPONENT_SCORE = 9.0
# Fast public movement surfaces (lead/breaking/trending/signals) assert that a
# market is moving now. This threshold is deliberately not widened for retained
# long-window inventory: those rows keep their editorial shelves instead.
PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS = 2.0
STALE_EVIDENCE_OMISSION_REASON = "stale_evidence_public_movement"
CERTAIN_CONSENSUS_MIN = 80.0
CERTAIN_CONSENSUS_MAX = 99.0
CERTAIN_TICKER_MIN_WORDS = 3
CERTAIN_TICKER_MAX_WORDS = 15

_MALFORMED_PUBLIC_COPY_RE = re.compile(
    r"(?:\b(?:at|being|the|to|of|in|from)|\b\d{4})\s+(?:strengthens|weakens)$|"
    r"^(?:there\s+)?being\b|\bbeing\s+between\s+\d+",
    re.IGNORECASE,
)
_MALFORMED_CERTAIN_NEWS_RE = re.compile(
    r"\bthe price of .+ is priced\b|\bqualify\b.+\bis priced\b|"
    r"^the\s+.+\b(?:announce|approve|release|resign|retire|invade|strike|sign|meet|launch|cancel)\b.+\bis priced\b",
    re.IGNORECASE,
)
_MALFORMED_SPECIAL_SURFACE_RE = re.compile(
    r"\bremains unlikely\b|^low odds:|\bexact score\b|\bo/u\b|\bover/under\b|"
    r"\bspread:|\bbo\d\b|\bgame \d+ winner\b|\bmarket cap be between\b|"
    r"\bout as (?:president|prime minister) of\b",
    re.IGNORECASE,
)
_QUESTION_SHAPED_SPECIAL_COPY_RE = re.compile(r"^\s*will\b", re.IGNORECASE)
_DANGLING_SPECIAL_TICKER_RE = re.compile(
    r"\b(?:the|a|an|of|to|be|between|target|federal)\s*$",
    re.IGNORECASE,
)
_INCOMPLETE_SPECIAL_COPY_RE = re.compile(
    r"\b(?:stays|remains)\s+(?:a\s+)?long\s*$",
    re.IGNORECASE,
)
_SPORTS_SPECIAL_SURFACE_RE = re.compile(
    r"\b(?:mls cup|nfc championship|afc championship|league championship series|"
    r"world cup|top goalscorer|golden boot|esports|dota|lck|nfl|nba|mlb|ufc|"
    r"tennis|cricket|soccer|football)\b",
    re.IGNORECASE,
)
_MALFORMED_MATCHUP_RE = re.compile(r"\b(?:vs\.?|versus)\s+outlook\b", re.IGNORECASE)
_MECHANICAL_OUTLOOK_RE = re.compile(
    r"\boutlook\s+(?:strengthens|weakens|gains ground|loses ground)\s+after\b",
    re.IGNORECASE,
)
_MALFORMED_PUBLIC_FRAGMENTS = (
    "being the national outlook",
    "perform at the 2026 fifa outlook",
    "reach the 2026 fifa world outlook",
    "golden ball at the 2026 fifa outlook",
)
_UNSUPPORTED_CAUSAL_COPY = (
    "absorbed new information",
    "critical mass of capital",
    "genuine change in consensus",
    "real conviction behind the move",
)

_CRYPTO_PUBLIC_CONTENT_RE = re.compile(
    r"\b(?:crypto|bitcoin|btc|ethereum|eth|solana|sol|xrp|dogecoin|doge)\b",
    re.IGNORECASE,
)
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
# ``increase/decrease/raise/lower`` are contract verbs as often as movement
# verbs. "The Fed increase interest rates by 25 bps" describes the market's
# resolution condition, not a price move, so these only count as directional
# movement copy when tied to an explicit market-movement noun.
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


def _copy_direction_is_positive(text: str) -> bool:
    """Detect upward movement copy, semantically for ambiguous verbs."""
    return bool(
        _POSITIVE_MOVE_COPY_RE.search(text)
        or _AMBIGUOUS_POSITIVE_MOVE_RE.search(text)
    )


def _copy_direction_is_negative(text: str) -> bool:
    """Detect downward movement copy, semantically for ambiguous verbs."""
    return bool(
        _NEGATIVE_MOVE_COPY_RE.search(text)
        or _AMBIGUOUS_NEGATIVE_MOVE_RE.search(text)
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


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _source_key(value: Any) -> str:
    text = str(value or "").strip().lower()
    if "kalshi" in text:
        return "kalshi"
    if "poly" in text:
        return "polymarket"
    return text


def _allowed_public_source_keys() -> set[str]:
    raw = os.environ.get("PMN_PUBLIC_SOURCE_KEYS", "").strip()
    if not raw:
        return {"polymarket"}
    return {_source_key(source) for source in raw.split(",") if source.strip()}


def _valid_source_url(value: Any, source: Any) -> bool:
    url = str(value or "").strip()
    key = _source_key(source)
    if key not in _allowed_public_source_keys():
        return False
    if key == "polymarket":
        return bool(re.match(r"^https://(?:www\.)?polymarket\.com/(event|market)/[^\s]+", url, flags=re.I))
    if key == "kalshi":
        return bool(re.match(r"^https://(?:www\.)?kalshi\.com/markets/[^\s]+", url, flags=re.I))
    return False


def _as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first_present(item: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if item.get(key) is not None:
            return item.get(key)
    return None


def _copy_direction_conflicts(text: Any, delta: float) -> bool:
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
    return (delta < 0 and positive) or (delta > 0 and negative)


def _copy_evidence_conflicts(
    text: Any,
    current: float,
    previous: float,
    delta: float,
) -> bool:
    value = str(text or "")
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


def _parse_public_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _window_rows(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    rows: list[tuple[str, dict[str, Any]]] = []
    sections = payload.get("windowSections") or {}
    if isinstance(sections, dict):
        for window, values in sections.items():
            if isinstance(values, list):
                rows.extend((str(window).lower(), row) for row in values if isinstance(row, dict))
    elif isinstance(sections, list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            window = str(section.get("window") or section.get("key") or "").lower()
            values = section.get("items") or section.get("stories") or []
            if isinstance(values, list):
                rows.extend((window, row) for row in values if isinstance(row, dict))
    return rows


def _surface_items(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    if isinstance(payload.get("lead"), dict):
        out.append(("lead", payload["lead"]))
    for name in ("breaking", "trending", "assetPredictions", "certainNews", "certainTicker", "newMarkets", "signals"):
        rows = payload.get(name) or []
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    out.append((name, row))
    return out


def _is_crypto_public_item(item: dict[str, Any]) -> bool:
    """Mirror the public routing contract without importing the publisher module."""
    return is_noneditorial_crypto_market(item)


def _repo_root_for_out_dir(base: Path) -> Path:
    return base.parent if base.name == "out" else base


def evaluate_story_html_pages(base: Path, home_payload: dict[str, Any], story_payload: Any) -> dict[str, Any]:
    """OddsQ no longer renders per-story article pages."""
    return {"story_html_pages_checked": 0, "story_html_risks": [], "story_html_warnings": []}


def evaluate_story_payload(payload: Any) -> dict[str, Any]:
    """OddsQ no longer publishes a separate story-page API surface."""
    return {"stories_checked": 0, "story_page_risks": [], "story_page_warnings": []}


def evaluate_story_signal_consistency(story_payload: Any, signal_payload: Any) -> dict[str, Any]:
    """OddsQ no longer publishes a separate story-page API surface."""
    return {"story_signal_pairs_checked": 0, "story_signal_risks": []}


def _item_key(item: dict[str, Any]) -> str:
    return str(
        item.get("surfaceDedupeKey")
        or item.get("marketId")
        or item.get("market_id")
        or item.get("signalId")
        or item.get("slug")
        or item.get("headline")
        or ""
    )


def _primary_market_key(item: dict[str, Any]) -> str:
    """Identify the underlying contract across differently shaped home panels."""
    return str(
        item.get("marketId")
        or item.get("market_id")
        or item.get("sourceUrl")
        or item.get("source_url")
        or item.get("url")
        or item.get("slug")
        or ""
    ).strip().lower()


def _item_quarantine_ref(
    surface: str,
    item: dict[str, Any],
    reason: str,
    *,
    window: str | None = None,
    scope: str = "market_window",
    details: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Build a stable reference for one deterministic, item-scoped QA failure."""
    market_key = _primary_market_key(item)
    item_key = _item_key(item).strip().lower()
    identity = market_key or item_key
    if not identity:
        return None
    normalized_surface = str(surface or "unknown").strip()
    normalized_window = str(
        window
        or item.get("window")
        or item.get("storyWindow")
        or (
            normalized_surface.rsplit(".", 1)[-1]
            if normalized_surface.startswith("windowSections.")
            else ""
        )
    ).strip().lower()
    ref = {
        "ref_version": 1,
        "item_ref": "|".join((
            "public_qa_v1",
            normalized_surface.lower(),
            normalized_window,
            identity,
            str(reason or "item_scoped_public_qa"),
        )),
        "surface": normalized_surface,
        "market_key": market_key,
        "item_key": item_key,
        "window": normalized_window,
        "scope": scope if scope in {"market_window", "surface"} else "market_window",
        "reason": str(reason or "item_scoped_public_qa"),
        "headline": item.get("headline") or item.get("question") or item.get("marketQuestion"),
    }
    if details:
        ref["details"] = dict(details)
    return ref


def _has_fresh_movement_evidence(item: dict[str, Any], *, now: datetime) -> bool:
    """Mirror the publisher's fast-surface freshness rule for Top Story QA."""
    observed = _parse_public_time(
        item.get("evidenceObservedAt")
        or item.get("evidence_observed_at")
        or item.get("observedAt")
        or item.get("observed_at")
        or item.get("latestSnapshotAt")
    )
    if observed is None:
        return True
    return (now - observed).total_seconds() <= PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS * 3600


def evaluate_home_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluate final public homepage payload against PMN launch standards.

    This is deterministic and safe to run every cycle. It does not call Hermes;
    it produces the compact evidence object Hermes/operator reporting can read.
    """
    risks: list[str] = []
    warnings: list[str] = []
    items = _surface_items(payload)
    lead = payload.get("lead") if isinstance(payload.get("lead"), dict) else None
    checked_now = datetime.now(timezone.utc)
    item_quarantine_refs: list[dict[str, Any]] = []

    def quarantine(
        surface: str,
        item: dict[str, Any],
        reason: str,
        *,
        window: str | None = None,
        scope: str = "market_window",
        details: dict[str, Any] | None = None,
    ) -> None:
        ref = _item_quarantine_ref(
            surface,
            item,
            reason,
            window=window,
            scope=scope,
            details=details,
        )
        if ref is not None:
            item_quarantine_refs.append(ref)

    # Report stale-evidence quarantine diagnostics alongside ordinary QA.
    # These are subset-level removals: the sanitizer already omitted them from fast
    # surfaces before QA, so they are warnings rather than hard blockers.
    quarantine_diag = payload.get("_quarantineDiagnostics") or {}
    stale_evidence_omitted = int(quarantine_diag.get("staleEvidenceOmitted") or 0)
    stale_evidence_items = quarantine_diag.get("staleEvidenceOmissions") or []
    qa_items_omitted = int(quarantine_diag.get("qaItemsOmitted") or 0)
    qa_item_omissions = quarantine_diag.get("qaItemOmissions") or []
    if stale_evidence_omitted:
        warnings.append(
            "Stale evidence quarantined from fast movement surfaces: "
            f"{stale_evidence_omitted} row(s) omitted as {STALE_EVIDENCE_OMISSION_REASON}; "
            "valid retained stories remain in their long-window sections"
        )
    if qa_items_omitted:
        warnings.append(
            f"Item-scoped public QA quarantined {qa_items_omitted} invalid row(s); "
            "the remaining payload was revalidated"
        )
    short_window_rows = [
        row for window, row in _window_rows(payload)
        if window.lower() in {"1h", "6h", "24h"}
        and _has_fresh_movement_evidence(row, now=checked_now)
    ]
    crypto_leaks: list[str] = []
    weather_leaks: list[str] = []
    lifestyle_leaks: list[str] = []
    low_value_speculative_leaks: list[str] = []
    direct_asset_leaks: list[str] = []
    game_level_sports_leaks: list[str] = []
    for surface, item in items:
        if surface != "assetPredictions" and is_direct_asset_price_market(item):
            direct_asset_leaks.append(f"{surface}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(surface, item, "direct_asset_price_outside_asset_rail")
        if surface != "assetPredictions" and is_noneditorial_sports_contract(item):
            game_level_sports_leaks.append(f"{surface}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(surface, item, "live_or_game_level_sports_market")
        if surface != "assetPredictions" and _is_crypto_public_item(item):
            crypto_leaks.append(f"{surface}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(surface, item, "crypto_outside_asset_rail")
        if surface != "assetPredictions" and is_noneditorial_weather_market(item):
            weather_leaks.append(f"{surface}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(surface, item, "noneditorial_weather_market")
        if surface != "assetPredictions" and is_noneditorial_lifestyle_market(item):
            lifestyle_leaks.append(f"{surface}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(surface, item, "noneditorial_lifestyle_market")
        if surface != "assetPredictions" and is_low_value_speculative_market(item):
            low_value_speculative_leaks.append(
                f"{surface}:{str(item.get('headline') or item.get('question') or '')[:90]}"
            )
            quarantine(surface, item, "low_value_speculative_market")
    for window, item in _window_rows(payload):
        if is_direct_asset_price_market(item):
            direct_asset_leaks.append(f"windowSections.{window}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(f"windowSections.{window}", item, "direct_asset_price_outside_asset_rail", window=window)
        if is_noneditorial_sports_contract(item):
            game_level_sports_leaks.append(f"windowSections.{window}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(f"windowSections.{window}", item, "live_or_game_level_sports_market", window=window)
        if _is_crypto_public_item(item):
            crypto_leaks.append(f"windowSections.{window}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(f"windowSections.{window}", item, "crypto_outside_asset_rail", window=window)
        if is_noneditorial_weather_market(item):
            weather_leaks.append(f"windowSections.{window}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(f"windowSections.{window}", item, "noneditorial_weather_market", window=window)
        if is_noneditorial_lifestyle_market(item):
            lifestyle_leaks.append(f"windowSections.{window}:{str(item.get('headline') or item.get('question') or '')[:90]}")
            quarantine(f"windowSections.{window}", item, "noneditorial_lifestyle_market", window=window)
        if is_low_value_speculative_market(item):
            low_value_speculative_leaks.append(
                f"windowSections.{window}:{str(item.get('headline') or item.get('question') or '')[:90]}"
            )
            quarantine(f"windowSections.{window}", item, "low_value_speculative_market", window=window)

    if not lead:
        if short_window_rows:
            risks.append("Top Story is missing despite approved short-window inventory")
        else:
            warnings.append("No eligible 1h, 6h, or 24h story is available for Top Story")
    else:
        headline = str(lead.get("headline") or "").strip()
        lower = headline.lower()
        if not headline or headline.endswith("?") or any(marker in lower for marker in FORBIDDEN_PUBLIC_COPY):
            risks.append("Lead headline is generic or question-shaped")
            quarantine("lead", lead, "lead_copy_invalid")
        if not _valid_source_url(lead.get("sourceUrl") or lead.get("url"), lead.get("source") or lead.get("sourceKey")):
            risks.append("Lead missing valid source URL")
            quarantine("lead", lead, "lead_source_url_invalid")
        if not (lead.get("marketId") or lead.get("market_id")):
            risks.append("Lead missing marketId")
            quarantine("lead", lead, "lead_market_identity_missing")
        if not (lead.get("eventId") or lead.get("eventSlug") or lead.get("event_id") or lead.get("event_slug")):
            risks.append("Lead missing event identity")
            quarantine("lead", lead, "lead_event_identity_missing")
        if (lead.get("window") or "").lower() not in {"1h", "6h", "24h"}:
            risks.append("Lead is not from the approved 1h, 6h, or 24h window")
            quarantine("lead", lead, "lead_window_ineligible")
        prob = _as_number(lead.get("probability"))
        prev = _as_number(_first_present(lead, "previousProbability", "previous_probability"))
        delta = _as_number(_first_present(lead, "deltaPoints", "delta_points"))
        if prob is None or not (0 <= prob <= 100):
            risks.append("Lead probability missing or outside 0-100")
            quarantine("lead", lead, "lead_probability_invalid")
        if prev is None or not (0 <= prev <= 100) or delta is None or abs(delta) < 5:
            risks.append("Lead missing credible movement evidence")
            quarantine("lead", lead, "lead_credible_evidence_missing")
        if (lead.get("window") or "").lower() in {"7d", "10d", "15d", "21d", "30d"} and not (lead.get("volumeWindow") or lead.get("volume_window")):
            warnings.append("Lead is long-window but lacks explicit volumeWindow; using 24h only is degraded")

    seen: set[str] = set()
    primary_seen: set[str] = set()
    duplicate_count = 0
    missing_source = 0
    generic_copy = 0
    weak_ticker_labels = 0
    malformed_copy = 0
    malformed_samples: list[str] = []
    unsupported_causation = 0
    stale_evidence = 0
    stale_evidence_samples: list[str] = []
    gate_mismatches = 0
    special_surface_errors = 0
    special_surface_samples: list[str] = []
    for surface, item in items:
        key = _item_key(item)
        if key and key in seen and surface in {"breaking", "trending"}:
            duplicate_count += 1
            quarantine(surface, item, "duplicate_public_surface_item", scope="surface")
        if key:
            seen.add(key)
        if surface in {"lead", "certainNews", "newMarkets"}:
            primary_key = _primary_market_key(item)
            if primary_key and primary_key in primary_seen:
                duplicate_count += 1
                quarantine(surface, item, "duplicate_primary_surface_item", scope="surface")
            if primary_key:
                primary_seen.add(primary_key)
        if surface in {"lead", "breaking", "trending", "assetPredictions", "certainNews", "certainTicker", "newMarkets"}:
            if not _valid_source_url(item.get("sourceUrl") or item.get("url"), item.get("source") or item.get("sourceKey")):
                missing_source += 1
                quarantine(surface, item, "source_url_invalid")
        if surface in {"lead", "breaking", "trending", "signals"}:
            pass
        text = (
            f"{item.get('headline') or ''} {item.get('cardHeadline') or ''} "
            f"{item.get('subtitle') or ''}"
        ).lower()
        headline_text = (
            f"{item.get('headline') or ''} {item.get('cardHeadline') or ''}"
        ).lower()
        ticker = str(item.get("tickerLabel") or "").strip()
        is_malformed = bool(
            _MALFORMED_PUBLIC_COPY_RE.search(ticker)
            or _MALFORMED_CERTAIN_NEWS_RE.search(text)
            # Supporting context may quote a sibling contract verbatim (for
            # example, "O/U 4.5"). Reject that shorthand only when it leaks
            # into the public headline/card or ticker itself.
            or _MALFORMED_SPECIAL_SURFACE_RE.search(headline_text)
            or _MALFORMED_SPECIAL_SURFACE_RE.search(ticker)
            or _MALFORMED_MATCHUP_RE.search(text)
            or _MECHANICAL_OUTLOOK_RE.search(text)
            or any(marker in text for marker in _MALFORMED_PUBLIC_FRAGMENTS)
        )
        if is_malformed:
            malformed_copy += 1
            quarantine(surface, item, "malformed_public_copy")
            if len(malformed_samples) < 5:
                malformed_samples.append(
                    f"{surface}: {str(item.get('headline') or '')[:100]} | {ticker[:60]}"
                )
        if any(marker in text for marker in _UNSUPPORTED_CAUSAL_COPY):
            unsupported_causation += 1
            quarantine(surface, item, "unsupported_causal_copy")
        if any(marker in text for marker in FORBIDDEN_PUBLIC_COPY):
            generic_copy += 1
            quarantine(surface, item, "forbidden_generic_copy")
        if surface in {"certainNews", "certainTicker", "newMarkets"}:
            question = str(item.get("question") or item.get("marketQuestion") or "")
            headline = str(item.get("headline") or "").strip()
            card_headline = str(item.get("cardHeadline") or "").strip()
            public_copy = f"{headline} {card_headline} {ticker}"
            source_and_copy = f"{question} {public_copy}"
            probability = _as_number(item.get("probability"))
            # Keep QA deadline semantics identical to the public selector.
            # Some Polymarket rows expose the authoritative deadline only in
            # the question, so a missing explicit endDate is not automatically
            # a near-expiry failure.
            end_at = effective_deadline_at(item)
            remaining_ok = bool(end_at and (end_at - datetime.now(timezone.utc)).total_seconds() >= 24 * 3600)
            copy_ok = not bool(
                _MALFORMED_SPECIAL_SURFACE_RE.search(public_copy)
                or _SPORTS_SPECIAL_SURFACE_RE.search(source_and_copy)
                or any(
                    _INCOMPLETE_SPECIAL_COPY_RE.search(value)
                    for value in (headline, card_headline, ticker)
                )
            )
            headline_ok = bool(headline) and "?" not in headline
            declarative_ok = not bool(
                _QUESTION_SHAPED_SPECIAL_COPY_RE.search(headline)
                or _QUESTION_SHAPED_SPECIAL_COPY_RE.search(card_headline)
                or _QUESTION_SHAPED_SPECIAL_COPY_RE.search(ticker)
            )
            ticker_complete = bool(ticker) and not bool(_DANGLING_SPECIAL_TICKER_RE.search(ticker))
            probability_ok = True
            if surface in {"certainNews", "certainTicker"}:
                # Certain News is the high-consensus rail only. Values that
                # render as resolved (99%+) are no longer forward-looking intel.
                probability_ok = (
                    probability is not None
                    and CERTAIN_CONSENSUS_MIN <= probability < CERTAIN_CONSENSUS_MAX
                )
                ticker_words = [word for word in re.split(r"\s+", ticker) if word]
                copy_ok = (
                    copy_ok
                    and CERTAIN_TICKER_MIN_WORDS
                    <= len(ticker_words)
                    <= CERTAIN_TICKER_MAX_WORDS
                )
            if not (
                remaining_ok
                and copy_ok
                and headline_ok
                and declarative_ok
                and ticker_complete
                and probability_ok
            ):
                special_surface_errors += 1
                quarantine(surface, item, "special_surface_contract_failed")
                if len(special_surface_samples) < 5:
                    special_surface_samples.append(
                        f"{surface}: {str(item.get('headline') or '')[:90]}"
                    )
        if surface in {"lead", "breaking", "trending", "signals"}:
            ticker = str(item.get("tickerLabel") or "").strip()
            words = [w for w in re.split(r"\s+", ticker) if w]
            if not ticker or len(words) > 8 or ticker.lower() in {"market rise", "market fall"}:
                weak_ticker_labels += 1
                quarantine(surface, item, "ticker_label_invalid")
            decision = evaluate_public_qualification(item)
            if not decision.qualified:
                gate_mismatches += 1
                quarantine(
                    surface,
                    item,
                    "canonical_evidence_gate_failed",
                    details={"reason_codes": list(decision.reason_codes)},
                )
            # updatedAt is a republication clock, not source evidence. A retained
            # story is re-stamped every cycle with no new quote, so using it here
            # would let a refresh masquerade as fresh evidence.
            observed = _parse_public_time(
                item.get("evidenceObservedAt")
                or item.get("evidence_observed_at")
                or item.get("observedAt")
                or item.get("observed_at")
                or item.get("latestSnapshotAt")
            )
            if observed and (datetime.now(timezone.utc) - observed).total_seconds() > (
                PUBLIC_MOVEMENT_MAX_EVIDENCE_AGE_HOURS * 3600
            ):
                stale_evidence += 1
                quarantine(
                    surface,
                    item,
                    "stale_fast_surface_evidence",
                    scope="surface",
                )
                if len(stale_evidence_samples) < 5:
                    stale_evidence_samples.append(
                        f"{surface}:{_item_key(item) or 'unknown'}"
                    )

    window_surface_rows = [(f"windowSections.{window}", row) for window, row in _window_rows(payload)]
    movement_arithmetic_errors: list[str] = []
    movement_direction_errors: list[str] = []
    movement_copy_evidence_errors: list[str] = []
    movement_seen: set[tuple[str, str]] = set()
    movement_rows = list(window_surface_rows)
    if lead:
        movement_rows.append(("lead", lead))
    for surface, item in movement_rows:
        market_key = _primary_market_key(item) or _item_key(item)
        window = str(item.get("window") or surface.rsplit(".", 1)[-1]).lower()
        identity = (market_key, window)
        if identity in movement_seen:
            continue
        movement_seen.add(identity)
        current = _as_number(_first_present(item, "probability", "currentProbability", "current_probability"))
        previous = _as_number(_first_present(item, "previousProbability", "previous_probability"))
        delta = _as_number(_first_present(item, "deltaPoints", "delta_points"))
        if current is None and previous is None and delta is None:
            continue
        if current is None or previous is None or delta is None:
            movement_arithmetic_errors.append(f"{surface}:{market_key or 'unknown'}")
            quarantine(surface, item, "movement_evidence_incomplete", window=window)
            continue
        if abs((current - previous) - delta) > 0.15:
            movement_arithmetic_errors.append(f"{surface}:{market_key or 'unknown'}")
            quarantine(surface, item, "movement_arithmetic_inconsistent", window=window)
        copy = f"{item.get('headline') or ''} {item.get('cardHeadline') or ''}"
        if abs(delta) >= 0.05 and _copy_direction_conflicts(copy, delta):
            movement_direction_errors.append(f"{surface}:{market_key or 'unknown'}")
            quarantine(surface, item, "movement_direction_conflict", window=window)
        visible_copy = f"{copy} {item.get('subtitle') or ''}"
        if _copy_evidence_conflicts(visible_copy, current, previous, delta):
            movement_copy_evidence_errors.append(f"{surface}:{market_key or 'unknown'}")
            quarantine(surface, item, "movement_copy_evidence_conflict", window=window)

    window_market_owners: dict[str, str] = {}
    cross_window_duplicates = 0
    for window, item in _window_rows(payload):
        market_key = _primary_market_key(item)
        if not market_key:
            continue
        owner = window_market_owners.get(market_key)
        if owner and owner != window:
            cross_window_duplicates += 1
            quarantine(
                f"windowSections.{window}",
                item,
                "duplicate_cross_window_item",
                window=window,
                scope="surface",
                details={"retained_window": owner},
            )
        else:
            window_market_owners[market_key] = window
    if cross_window_duplicates:
        duplicate_count += cross_window_duplicates
        risks.append(
            f"Exact markets repeated across public window sections: {cross_window_duplicates}"
        )
    if movement_arithmetic_errors:
        risks.append(
            "Public movement evidence is internally inconsistent or incomplete: "
            f"{len(movement_arithmetic_errors)}; samples: "
            + " || ".join(movement_arithmetic_errors[:5])
        )
    if movement_direction_errors:
        risks.append(
            "Public movement wording contradicts the verified delta direction: "
            f"{len(movement_direction_errors)}; samples: "
            + " || ".join(movement_direction_errors[:5])
        )
    if movement_copy_evidence_errors:
        risks.append(
            "Public movement copy quotes a different evidence frame than its card: "
            f"{len(movement_copy_evidence_errors)}; samples: "
            + " || ".join(movement_copy_evidence_errors[:5])
        )

    lifecycle_rows = items + window_surface_rows
    invalid_lifecycle: list[str] = []
    invalid_lifecycle_details: list[dict[str, Any]] = []
    invalid_clock_order: list[str] = []
    expired_story_cards: list[str] = []
    window_identity_mismatches: list[str] = []
    story_id_window_mismatches: list[str] = []
    lifecycle_seen: set[str] = set()
    for surface, item in lifecycle_rows:
        identity = _item_key(item) or f"{surface}:{item.get('headline') or item.get('question') or ''}"
        published_at = _parse_public_time(
            item.get("publishedAt")
            or item.get("firstPublishedAt")
            or item.get("published_at")
            or item.get("first_published_at")
        )
        updated_at = _parse_public_time(
            item.get("updatedAt")
            or item.get("lastRefreshedAt")
            or item.get("updated_at")
            or item.get("last_refreshed_at")
        )
        if published_at and updated_at and updated_at < published_at:
            invalid_clock_order.append(identity)
            quarantine(surface, item, "lifecycle_clock_order_invalid")
        expires_at = _parse_public_time(item.get("expiresAt") or item.get("expires_at"))
        if expires_at and expires_at <= checked_now:
            expired_story_cards.append(identity)
            quarantine(surface, item, "story_lifecycle_expired")
        story_window = str(item.get("storyWindow") or item.get("story_window") or "").lower()
        public_window = str(item.get("window") or "").lower()
        if story_window and public_window and story_window != public_window:
            window_identity_mismatches.append(identity)
            quarantine(surface, item, "story_window_identity_mismatch")
        story_id = str(item.get("storyId") or item.get("story_id") or "").strip().lower()
        story_id_window = re.search(r"_(1h|6h|24h|7d|30d)$", story_id)
        if story_id_window and public_window and story_id_window.group(1) != public_window:
            story_id_window_mismatches.append(identity)
            quarantine(surface, item, "story_id_window_mismatch")
        if identity in lifecycle_seen:
            continue
        lifecycle_seen.add(identity)
        if not _is_public_qa_current_market(item):
            invalid_lifecycle.append(identity)
            reasons: list[str] = []
            if is_closed_or_inactive(item):
                reasons.append("source_closed_or_inactive")
            if is_past_deadline(item, safety_buffer_minutes=0):
                reasons.append("hard_deadline_reached")
            if not reasons:
                reasons.append("public_current_market_gate_failed")
            invalid_lifecycle_details.append({
                "surface": surface,
                "market_id": item.get("marketId") or item.get("market_id"),
                "title": item.get("headline") or item.get("question") or item.get("marketQuestion"),
                "source": item.get("source") or item.get("sourceKey"),
                "deadline": (effective_deadline_at(item) or "").isoformat() if effective_deadline_at(item) else None,
                "status": item.get("status") or item.get("marketStatus") or item.get("market_status"),
                "reason_codes": reasons,
            })
            quarantine(
                surface,
                item,
                "public_market_lifecycle_invalid",
                details={"reason_codes": reasons},
            )

    if duplicate_count:
        risks.append(f"Duplicate public surface items detected: {duplicate_count}")
    if crypto_leaks:
        risks.append(
            "Crypto stories leaked outside Asset Price Odds: "
            f"{len(crypto_leaks)}; samples: " + " || ".join(crypto_leaks[:5])
        )
    if weather_leaks:
        risks.append(
            "Weather markets leaked into public editorial surfaces: "
            f"{len(weather_leaks)}; samples: " + " || ".join(weather_leaks[:5])
        )
    if lifestyle_leaks:
        risks.append(
            "Relationship/wedding lifestyle markets leaked into public editorial surfaces: "
            f"{len(lifestyle_leaks)}; samples: " + " || ".join(lifestyle_leaks[:5])
        )
    if low_value_speculative_leaks:
        risks.append(
            "Low-value speculative media-wording markets leaked into public editorial surfaces: "
            f"{len(low_value_speculative_leaks)}; samples: "
            + " || ".join(low_value_speculative_leaks[:5])
        )
    if direct_asset_leaks:
        risks.append(
            "Direct asset-price markets leaked outside Asset Price Odds: "
            f"{len(direct_asset_leaks)}; samples: " + " || ".join(direct_asset_leaks[:5])
        )
    if game_level_sports_leaks:
        risks.append(
            "Live or game-level sports markets leaked into editorial surfaces: "
            f"{len(game_level_sports_leaks)}; samples: " + " || ".join(game_level_sports_leaks[:5])
        )
    if missing_source:
        risks.append(f"Public items missing valid Polymarket source URLs: {missing_source}")
    if generic_copy:
        risks.append(f"Forbidden/generic public copy detected: {generic_copy}")
    if weak_ticker_labels:
        risks.append(f"Ticker/slider labels too long or too generic: {weak_ticker_labels}")
    if malformed_copy:
        risks.append(
            f"Malformed legacy public copy detected: {malformed_copy}; samples: "
            + " || ".join(malformed_samples)
        )
    if unsupported_causation:
        risks.append(f"Unsupported causal public copy detected: {unsupported_causation}")
    if gate_mismatches:
        risks.append(f"Public movement rows fail the canonical evidence gate: {gate_mismatches}")
    if stale_evidence:
        # This stays a hard blocker. Sanitization runs before QA, so a stale row
        # surviving here means it was never quarantined out of a fast surface.
        risks.append(
            "Public movement rows use evidence older than two hours: "
            f"{stale_evidence}; samples: " + " || ".join(stale_evidence_samples)
        )
    if invalid_lifecycle:
        risks.append(f"Public surfaces contain expired, closed, or imminently expiring markets: {len(invalid_lifecycle)}")
    if invalid_clock_order:
        risks.append(f"Public items have update clocks before publication: {len(invalid_clock_order)}")
    if expired_story_cards:
        risks.append(f"Public surfaces contain cards past their lifecycle expiry: {len(expired_story_cards)}")
    if window_identity_mismatches:
        risks.append(f"Public story lifecycle window differs from its visible shelf: {len(window_identity_mismatches)}")
    if story_id_window_mismatches:
        risks.append(
            "Public story identity belongs to a different lifecycle window: "
            f"{len(story_id_window_mismatches)}"
        )
    if special_surface_errors:
        risks.append(
            f"Premium special surfaces contain weak, sports, malformed, near-expiry, or invalid consensus rows: "
            f"{special_surface_errors}; samples: " + " || ".join(special_surface_samples)
        )

    ordering_errors = 0
    ranking_contract_errors = 0
    grouped: dict[str, list[dict[str, Any]]] = {}
    for window, row in _window_rows(payload):
        grouped.setdefault(window, []).append(row)
    for grouped_window, rows in grouped.items():
        scores: list[tuple[float, float, float, str, str]] = []
        for row in rows:
            display_rank = _as_number(row.get("displayRank"))
            editorial_rank = _as_number(
                row.get("editorialQualityRank", row.get("freshnessRank"))
            )
            market_rank = _as_number(
                row.get("marketQualityRank", row.get("volumeRank"))
            )
            political_boost = _as_number(row.get("politicalBoost", 1.0))
            if (
                display_rank is None
                or editorial_rank is None
                or market_rank is None
                or political_boost not in {1.0, 1.3}
                or not (0.0 <= editorial_rank <= 50.0)
                or not (0.0 <= market_rank <= 50.0)
                or abs(display_rank - editorial_rank - market_rank) > 0.05
            ):
                ranking_contract_errors += 1
                quarantine(
                    f"windowSections.{grouped_window}",
                    row,
                    "ranking_contract_invalid",
                    window=grouped_window,
                )
                continue
            scores.append(
                (
                    display_rank,
                    market_rank,
                    editorial_rank,
                    str(row.get("rankObservedAt") or ""),
                    str(row.get("marketId") or row.get("market_id") or ""),
                )
            )
        if scores != sorted(scores, reverse=True):
            ordering_errors += 1
    if ranking_contract_errors:
        risks.append(
            "Window stories are missing or violate the market/editorial ranking contract: "
            f"{ranking_contract_errors}"
        )
    if ordering_errors:
        risks.append(f"Window sections are not ordered by market/editorial score: {ordering_errors}")
    if len(payload.get("certainNews") or []) > 3:
        risks.append("Certain News exceeds its three-item cap")
    if len(payload.get("newMarkets") or []) > 3:
        risks.append("New Markets exceeds its three-item cap")
    asset_rows = payload.get("assetPredictions") or []
    asset_coverage = payload.get("assetCoverage") if isinstance(payload.get("assetCoverage"), dict) else {}
    qualifying_asset_candidates = asset_coverage.get("qualifyingAssetCandidates")
    try:
        qualifying_asset_candidates = int(qualifying_asset_candidates)
    except (TypeError, ValueError):
        qualifying_asset_candidates = None
    no_qualifying_asset_candidates = qualifying_asset_candidates == 0
    asset_rows_quarantined = any(
        str(entry.get("surface") or "").removeprefix("payload.")
        == "assetPredictions"
        or str(entry.get("reason") or "").startswith("asset_")
        for entry in qa_item_omissions
        if isinstance(entry, dict)
    )
    if len(asset_rows) < 4:
        if no_qualifying_asset_candidates:
            warnings.append("No qualifying asset/finance movement candidates passed owner gates for the current active market set; asset rail intentionally empty")
        elif asset_rows_quarantined:
            warnings.append(
                "Asset predictions rail is underpopulated after invalid optional rows "
                "were quarantined; clean remaining rows are publishable"
            )
        else:
            risks.append("Asset predictions rail is underpopulated; owner expects BTC/ETH/SOL/XRP or other qualifying asset coverage when available")

    asset_quote_errors: list[str] = []
    for row in asset_rows:
        # Legacy hand-written test rows do not claim current-spot support. Every
        # production supplement row does, and must prove a fresh reference price
        # before the arrow is allowed to imply above/below context.
        if not (row.get("assetMonth") or row.get("spotObservedAt") or row.get("spotPrice")):
            continue
        name = str(row.get("asset") or row.get("assetLabel") or "asset")
        spot = _as_number(row.get("spotPrice"))
        observed = _parse_public_time(row.get("spotObservedAt"))
        direction = str(row.get("rangeDirection") or "").lower()
        if spot is None or spot <= 0:
            asset_quote_errors.append(f"{name}:missing spot")
            quarantine("assetPredictions", row, "asset_spot_missing")
        elif not observed or (checked_now - observed).total_seconds() > 30 * 3600:
            asset_quote_errors.append(f"{name}:stale spot")
            quarantine("assetPredictions", row, "asset_spot_stale")
        elif direction not in {"up", "down", "flat"}:
            asset_quote_errors.append(f"{name}:missing range direction")
            quarantine("assetPredictions", row, "asset_range_direction_missing")
    if asset_quote_errors:
        risks.append("Asset rail lacks fresh spot/range evidence: " + ", ".join(asset_quote_errors[:8]))

    asset_rail_score = (
        10.0
        if len(asset_rows) >= 4 and not asset_quote_errors
        else 9.0
        if no_qualifying_asset_candidates or (asset_rows_quarantined and not asset_quote_errors)
        else 7.0
        if len(asset_rows) >= 2
        else 5.5
    )
    surface_scores = {
        "lead": 0.0 if not lead and short_window_rows else 9.0 if not lead else 10.0,
        "ticker": max(0.0, 10.0 - min(5.0, weak_ticker_labels * 0.5)),
        "asset_rail": asset_rail_score,
        "links": 10.0 if not missing_source else max(0.0, 10.0 - missing_source),
    }

    minimum_surface_score = min(surface_scores.values()) if surface_scores else 0.0
    if minimum_surface_score < OWNER_REQUIRED_COMPONENT_SCORE:
        risks.append(f"One or more public surfaces scored below owner 9/10 gate: minimum_surface_score={minimum_surface_score}")

    # Risks are publish blockers. Warnings remain visible degradations, but a
    # clean payload must not fail solely because QA safely quarantined rows or
    # an eligible optional surface is empty this cycle.
    score = 10.0 - min(8.0, len(risks) * 1.5) - min(1.0, len(warnings) * 0.25)
    safe_to_publish = "yes" if score >= 9.0 and not risks else "no"
    premium_scores = _premium_score_breakdown(
        score=score,
        risks=risks,
        warnings=warnings,
        surface_scores=surface_scores,
        generic_copy=generic_copy,
        duplicate_count=duplicate_count,
    )
    if premium_scores["premium_public_score"] < OWNER_REQUIRED_COMPONENT_SCORE:
        safe_to_publish = "no"
    return {
        "checked_at": _utc_now(),
        "status": "pass" if safe_to_publish == "yes" else "fail",
        "safe_to_publish": safe_to_publish,
        "score": round(score, 2),
        **premium_scores,
        "items_checked": len(items),
        "lead_headline": lead.get("headline") if lead else None,
        "risks": risks,
        "warnings": warnings,
        "surface_counts": {
            "breaking": len(payload.get("breaking") or []),
            "trending": len(payload.get("trending") or []),
            "certainNews": len(payload.get("certainNews") or []),
            "newMarkets": len(payload.get("newMarkets") or []),
            "assetPredictions": len(payload.get("assetPredictions") or []),
            "signals": len(payload.get("signals") or []),
        },
        "surface_scores": surface_scores,
        "diagnostics": {
            "crypto_leaks": crypto_leaks[:20],
            "weather_leaks": weather_leaks[:20],
            "lifestyle_leaks": lifestyle_leaks[:20],
            "low_value_speculative_leaks": low_value_speculative_leaks[:20],
            "direct_asset_leaks": direct_asset_leaks[:20],
            "game_level_sports_leaks": game_level_sports_leaks[:20],
            "invalid_lifecycle_items": invalid_lifecycle[:20],
            "invalid_lifecycle_details": invalid_lifecycle_details[:20],
            "expired_story_cards": expired_story_cards[:20],
            "special_surface_items": special_surface_samples[:20],
            # Every row-level blocker carries a stable reference. The publisher
            # may remove these exact rows and rerun the complete QA suite; risks
            # without references remain structural/global hard blockers.
            "stale_evidence_omitted": stale_evidence_omitted,
            "stale_evidence_omissions": list(stale_evidence_items)[:20],
            "stale_evidence_omission_reason": STALE_EVIDENCE_OMISSION_REASON,
            "qa_items_omitted": qa_items_omitted,
            "qa_item_omissions": list(qa_item_omissions)[:20],
            "quarantinable_items": list({
                str(ref.get("item_ref") or ""): ref
                for ref in item_quarantine_refs
                if ref.get("item_ref")
            }.values()),
            "item_failure_count": len({
                str(ref.get("item_ref") or "")
                for ref in item_quarantine_refs
                if ref.get("item_ref")
            }),
            "structural_failure_policy": (
                "Risks remaining after all referenced rows are removed and the payload "
                "is re-sanitized remain whole-edition blockers."
            ),
        },
        "owner_core_gate": {
            "rule_source": OWNER_CORE_RULE_SOURCE,
            "required_component_score": OWNER_REQUIRED_COMPONENT_SCORE,
            "image_generation_allowed": False,
            "standard": "Owner's words outrank wrappers; public surfaces should be 9/10+ and image generation stays off until explicitly re-enabled.",
        },
    }


def _premium_score_breakdown(
    *,
    score: float,
    risks: list[str],
    warnings: list[str],
    surface_scores: dict[str, float],
    generic_copy: int = 0,
    duplicate_count: int = 0,
) -> dict[str, float]:
    """Separate uptime/static health from premium editorial quality."""
    links = float(surface_scores.get("links", 0.0))
    source_grounding = links
    editorial_specificity = max(0.0, 10.0 - min(8.0, generic_copy * 2.0))
    dedupe = max(0.0, 10.0 - min(8.0, duplicate_count * 2.0))
    asset_rail = float(surface_scores.get("asset_rail", 0.0))
    premium_public_score = min(
        float(score),
        source_grounding,
        editorial_specificity,
        dedupe,
        asset_rail,
    )
    return {
        "uptime_score": 10.0,
        "data_pipeline_score": 10.0,
        "source_grounding_score": round(source_grounding, 2),
        "editorial_specificity_score": round(editorial_specificity, 2),
        "dedupe_score": round(dedupe, 2),
        "asset_rail_score": round(asset_rail, 2),
        "premium_public_score": round(max(0.0, premium_public_score), 2),
    }


def _apply_cycle_contract_checks(report: dict[str, Any], base: Path) -> None:
    """Merge logic-integration checks from latest cycle into public QA."""
    latest_cycle = base / "jobs" / "latest_cycle.json"
    if not latest_cycle.exists():
        return
    home_payload = base / "frontend" / "v2" / "home.json"
    if home_payload.exists() and latest_cycle.stat().st_mtime < home_payload.stat().st_mtime:
        # run_once executes public QA before saving the new latest_cycle.json.
        # Do not score the freshly generated homepage against stale telemetry.
        return
    try:
        cycle = json.loads(latest_cycle.read_text(encoding="utf-8"))
    except Exception as exc:
        report.setdefault("warnings", []).append(f"Could not read latest cycle for logic-audit checks: {exc}")
        return
    results = cycle.get("results") if isinstance(cycle, dict) else {}
    if not isinstance(results, dict):
        return
    publish = results.get("publish_frontend") or {}
    token_roi = results.get("token_roi") or {}
    curate = results.get("curate") or {}
    if isinstance(publish, dict):
        budget = publish.get("budget") or {}
        writer_mode = str(publish.get("writer_mode") or "")
        generated = int((budget.get("story_generations") or 0) if isinstance(budget, dict) else 0)
        rewritten = int((budget.get("story_rewrites") or 0) if isinstance(budget, dict) else 0)
        calls = int((token_roi.get("calls") or 0) if isinstance(token_roi, dict) else 0)
        if writer_mode == "hermes_cli" and (generated or rewritten) and calls == 0:
            report.setdefault("risks", []).append(
                "Token ROI instrumentation inconsistent: writer_mode=hermes_cli and story generation/rewrite budget was used, but token_roi.calls=0"
            )
    if isinstance(curate, dict) and curate.get("ranker_used") is False:
        report.setdefault("warnings", []).append("Learning ranker was not used in the latest cycle; ranking is deterministic/fallback.")


def _finalize_report_status(report: dict[str, Any]) -> None:
    risks = list(report.get("risks") or [])
    warnings = list(report.get("warnings") or [])
    report["score"] = round(10.0 - min(8.0, len(risks) * 1.5) - min(1.5, len(warnings) * 0.5), 2)
    report["safe_to_publish"] = "yes" if report["score"] >= 9.0 and not risks else "no"
    report["status"] = "pass" if report["safe_to_publish"] == "yes" else "fail"
    surface_scores = report.get("surface_scores") if isinstance(report.get("surface_scores"), dict) else {}
    report.update(_premium_score_breakdown(
        score=float(report.get("score") or 0.0),
        risks=risks,
        warnings=warnings,
        surface_scores=surface_scores,
    ))
    if report.get("premium_public_score", 0.0) < OWNER_REQUIRED_COMPONENT_SCORE:
        report["safe_to_publish"] = "no"
        report["status"] = "fail"


def run_public_qa(out_dir: str | Path | None = None, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    base = Path(out_dir) if out_dir is not None else get_out_dir()
    if payload is None:
        home = base / "frontend" / "v2" / "home.json"
        if not home.exists():
            report = {
                "checked_at": _utc_now(),
                "status": "fail",
                "safe_to_publish": "no",
                "score": 0.0,
                "items_checked": 0,
                "lead_headline": None,
                "risks": [f"Missing homepage payload: {home}"],
                "warnings": [],
                "surface_counts": {},
            }
        else:
            home_payload = json.loads(home.read_text(encoding="utf-8"))
            report = evaluate_home_payload(home_payload)
            html_report = evaluate_story_html_pages(base, home_payload, {})
            report["story_html_pages_checked"] = html_report.get("story_html_pages_checked", 0)
            report.setdefault("story_html_risks", []).extend(html_report.get("story_html_risks", []))
            report.setdefault("story_html_warnings", []).extend(html_report.get("story_html_warnings", []))
            report["risks"].extend(html_report.get("story_html_risks", []))
            report["warnings"].extend(html_report.get("story_html_warnings", []))

            frontend_contract = validate_frontend_contract(out_dir=base)
            report["frontend_contract"] = frontend_contract
            report.setdefault("frontend_contract_risks", []).extend(frontend_contract.get("risks", []))
            report.setdefault("frontend_contract_warnings", []).extend(frontend_contract.get("warnings", []))
            report["risks"].extend(frontend_contract.get("risks", []))
            report["warnings"].extend(frontend_contract.get("warnings", []))

            _apply_cycle_contract_checks(report, base)
            _finalize_report_status(report)
    else:
        report = evaluate_home_payload(payload)

    dest = base / "operator"
    dest.mkdir(parents=True, exist_ok=True)
    latest = dest / "public_qa_latest.json"
    stamp = _utc_now().replace(":", "").replace("-", "").replace(".", "")
    timestamped = dest / f"public_qa_{stamp}.json"
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    latest.write_text(text, encoding="utf-8")
    timestamped.write_text(text, encoding="utf-8")
    return report
