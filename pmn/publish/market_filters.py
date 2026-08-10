"""Public-surface freshness filters for PMN market rows.

These helpers keep the website from carrying expired, closed, or effectively
resolved prediction-market contracts after the raw DB still remembers them.
They are deliberately conservative: PMN can keep old rows internally, but the
public website should prefer current, tradable uncertainty.
"""

from __future__ import annotations

import calendar
import json
import os
import re
from datetime import datetime, timezone, date, time, timedelta
from typing import Any

_MONTHS = {name.lower(): idx for idx, name in enumerate(calendar.month_name) if name}
_MONTHS.update({name.lower(): idx for idx, name in enumerate(calendar.month_abbr) if name})


_DISABLED_MARKET_FLAGS = {
    "closed",
    "archived",
    "resolved",
    "settled",
    "ended",
}

# These contracts belong on the dedicated asset rail, not editorial shelves.
# Keep the matcher broad enough to catch rendered rows whose source question is
# only present in raw_json, while allowing public-interest policy/regulation
# questions that mention an asset as context.
_ASSET_PRICE_MARKER_RE = re.compile(
    r"\b(?:price|priced|price\s+target|target|range|above|below|over|under|"
    r"between|reach|reaches|hit|touch|market\s+cap|largest\s+company|"
    r"share\s+price|index)\b|"
    r"\b(?:dip|drop|rise|fall|gain|close|finish|trade|trading)\b"
    r".{0,24}(?:\$\s*[0-9]|\b[0-9]{2,}\b|price|target)\b",
    flags=re.I,
)
_ASSET_SUBJECT_RE = re.compile(
    r"\b(?:bitcoin|btc|ethereum|ether|eth|solana|xrp|ripple|dogecoin|doge|"
    r"bnb|crypto|cryptocurrency|nasdaq|nasdaq-100|sensex|s&p(?:\s+500)?|spx|"
    r"dow(?:\s+jones)?|djia|ftse|dax|nikkei|stock\s+market|stocks?|equities?|"
    r"shares?|oil|crude|wti|brent|gold|silver|natural\s+gas|nvidia|tesla|"
    r"apple|amazon|microsoft|meta|google|alphabet|openai|anthropic)\b",
    flags=re.I,
)
_ASSET_POLICY_EXCEPTION_RE = re.compile(
    r"\b(?:etf|approval|approve|sec|regulat(?:e|ion|or)|legislation|law|policy|"
    r"congress|government|ban|tax|tariff|sanction|bill|hearing|vote|election)\b",
    flags=re.I,
)
_LOW_VALUE_SPECULATIVE_RE = re.compile(
    r"\b(?:mention|mentions|mentioned|say|says|said|talk about|use|uses|feature|"
    r"features|include|includes)\b.{0,100}\b(?:youtube|video|post|tweet|stream|"
    r"podcast|interview|word|phrase|bliz(?:z|s)ter)\b|"
    r"\bwhat\s+will\s+[^?]{0,100}\b(?:say|mention|use|post|tweet)\b",
    flags=re.I,
)
_LOW_VALUE_MEDIA_METRIC_RE = re.compile(
    r"\b(?:youtube|video|channel|post|stream)\b.{0,100}"
    r"\b(?:views?|view\s*count|subscribers?|subscriptions?|likes?|impressions?)\b|"
    r"\b(?:views?|view\s*count|subscribers?|likes?)\b.{0,100}"
    r"\b(?:youtube|video|channel|post|stream)\b|"
    r"\b(?:how\s+many|more\s+than|less\s+than|between)\b.{0,80}"
    r"\b(?:views?|subscribers?|likes?)\b",
    flags=re.I,
)
_LOW_VALUE_COLLECTIBLE_RE = re.compile(
    r"\b(?:pokemon|pok[eé]mon|gengar|charizard|sports?|trading|collectible)\b"
    r".{0,80}\b(?:card|cards|collectible|auction|sale\s+price|sell\s+for)\b|"
    r"\b(?:card|cards|collectible)\b.{0,80}"
    r"\b(?:pokemon|pok[eé]mon|gengar|charizard|auction|sale\s+price)\b",
    flags=re.I,
)
_LOW_VALUE_ENTERTAINMENT_SCORE_RE = re.compile(
    r"\b(?:rotten\s+tomatoes|metacritic|cinemascore|audience\s+score|"
    r"critic\s+score|review\s+score)\b",
    flags=re.I,
)
_LOW_VALUE_MUSIC_METRIC_RE = re.compile(
    r"\b(?:album|single|song|record)\b.{0,100}"
    r"\b(?:units?|copies|streams?|first[-\s]week\s+sales|sales\s+total)\b|"
    r"\b(?:units?|copies|streams?)\b.{0,80}\b(?:album|single|song|record)\b",
    flags=re.I,
)

# These categories are not editorial news for OddsQ's main story surfaces.
# Crypto may still populate the dedicated Asset Price Odds rail; the shared
# gate below only removes it from editorial selection and publication.
_WEATHER_CATEGORY_RE = re.compile(
    r"\b(?:WEATHER|METEOROLOGY|METEOROLOGICAL)\b",
    flags=re.I,
)
_WEATHER_MARKET_RE = re.compile(
    r"\b(?:weather|temperature|forecast|rainfall|precipitation|snowfall|"
    r"heatwave|heat\s+wave|cold\s+snap|wind\s+speed|humidity|hurricane|"
    r"typhoon|tropical\s+storm|tornado|cyclone|blizzard)\b",
    flags=re.I,
)
_LIFESTYLE_RELATIONSHIP_RE = re.compile(
    r"\b(?:wedding|wed|marry|married|engagement|engaged|divorce|divorced|"
    r"dating|girlfriend|boyfriend|romance|relationship|spouse|bride|groom|"
    r"honeymoon)\b",
    flags=re.I,
)

# OddsQ publishes long-horizon sports intelligence, not live game odds.  The
# source category is imperfect (Kalshi frequently labels game contracts WORLD),
# so the guard uses both source metadata and proposition/contract identifiers.
# Tournament and award futures remain eligible when they are genuinely about a
# future outcome rather than a match that is being played or has already ended.
_SPORTS_LEAGUE_SLUG_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:mlb|nba|nfl|nhl|mls|wnba|ncaab|ncaaf|epl|ufc|f1|pga|atp|wta|ipl|lck|lpl|cs2|dota2|valorant)-",
    flags=re.I,
)
_SPORTS_GAME_IDENTIFIER_RE = re.compile(
    r"\bkx[a-z0-9]*(?:game|match|total|spread|score|teamtotal)\b|"
    r"\b(?:total\s+(?:runs|goals|points)|spread|final\s+score|"
    r"(?:best\s+of|bo)\s*\d+|innings?|sets?|quarters?|first\s+half|second\s+half)\b",
    flags=re.I,
)
_FUTURE_SPORTS_EDITORIAL_RE = re.compile(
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
_FUTURE_SPORTS_TRANSFER_RE = re.compile(
    r"\b(?:join|joins|joining|sign|signs|signing|re-sign|re-signs|re-signing|"
    r"transfer|transfers|transferring|move|moves|moving|leave|leaves|leaving|"
    r"stay|stays|staying|remain|remains|remaining|play|plays|playing)\b"
    r".{0,80}\b(?:club|team|fc|united|city|"
    r"arsenal|chelsea|liverpool|barcelona|madrid|bayern|juventus|inter|milan)\b|"
    r"\b(?:next|new)\s+(?:club|team)\b|"
    r"\bcontract\s+(?:extension|renewal|renewed|expires?|expiry)\b",
    flags=re.I,
)
_SPORTS_MATCHUP_RE = re.compile(
    r"\b(?:vs\.?|versus)\b|\b(?:match|game)\s+(?:winner|total|spread|score)\b|"
    r"\b(?:today|tonight|tomorrow)'?s?\s+(?:match|game)\b",
    flags=re.I,
)

_EXPLICIT_DEADLINE_FIELDS = (
    "endDate", "end_date", "endDateIso", "end_date_iso", "closeTime", "close_time",
    "market_end_date", "marketEndDate", "expiration", "expiry", "expiresAt", "expires_at",
    "resolutionDate", "resolution_date",
)

DEFAULT_PUBLIC_EXPIRY_BUFFER_MINUTES = 60


def _as_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _raw_dict(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("raw_json") or row.get("raw") or row.get("marketRaw")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _row_text(row: dict[str, Any]) -> str:
    raw = _raw_dict(row)
    authoritative = [
        row.get("question"), row.get("marketQuestion"), row.get("sourceContract"),
        raw.get("question"), raw.get("title"), raw.get("eventTitle"),
        row.get("event_title"), row.get("eventTitle"), row.get("headline"), row.get("subtitle"),
    ]
    # Current question text outranks legacy slugs. Polymarket occasionally
    # reuses a token/slug after extending a contract, so an old year embedded
    # in the slug must not expire a clearly current question.
    if any(str(part or "").strip() for part in authoritative):
        return " ".join(str(part or "") for part in authoritative)
    fallback = [
        row.get("slug"), row.get("eventSlug"),
        row.get("market_slug"), row.get("marketSlug"), row.get("source_url"), row.get("sourceUrl"),
        raw.get("slug"),
    ]
    return " ".join(str(part or "") for part in fallback)


def _row_category_text(row: dict[str, Any]) -> str:
    raw = _raw_dict(row)
    return " ".join(
        str(value or "")
        for value in (
            row.get("category"),
            row.get("categoryName"),
            raw.get("category"),
            raw.get("categoryName"),
        )
        if str(value or "").strip()
    )


def is_noneditorial_crypto_market(row: dict[str, Any]) -> bool:
    """Return true for rows classified as crypto.

    This is deliberately category-based: a direct price-pattern matcher is
    insufficient for contracts such as ``Bitcoin Up or Down on August 7?``.
    The dedicated asset rail remains separate from this editorial gate.
    """
    if not re.search(r"\bCRYPTO(?:CURRENCY)?\b", _row_category_text(row), flags=re.I):
        return False
    # Regulatory, government, policy, and ETF decisions are public-interest
    # events rather than crypto price boards.
    return not bool(_ASSET_POLICY_EXCEPTION_RE.search(_row_text(row)))


def is_noneditorial_weather_market(row: dict[str, Any]) -> bool:
    """Return true for weather and meteorological contracts."""
    return bool(
        _WEATHER_CATEGORY_RE.search(_row_category_text(row))
        or _WEATHER_MARKET_RE.search(_row_text(row))
    )


def is_noneditorial_lifestyle_market(row: dict[str, Any]) -> bool:
    """Return true for relationship/wedding lifestyle contracts."""
    return bool(_LIFESTYLE_RELATIONSHIP_RE.search(_row_text(row)))


def is_noneditorial_public_market(row: dict[str, Any]) -> bool:
    """Return true for markets excluded from editorial public surfaces."""
    return bool(
        is_noneditorial_crypto_market(row)
        or is_noneditorial_weather_market(row)
        or is_noneditorial_lifestyle_market(row)
    )


def is_direct_asset_price_market(row: dict[str, Any]) -> bool:
    """Return true for direct price/index/asset contracts.

    This is a routing filter only.  Policy, regulation, government, and ETF
    contracts remain eligible even when their text names Bitcoin, a company,
    or an index as context.
    """
    raw = _raw_dict(row)
    authoritative = (
        row.get("question"), row.get("marketQuestion"), row.get("sourceContract"),
        raw.get("question"), raw.get("title"), raw.get("eventTitle"),
        row.get("event_title"), row.get("eventTitle"),
    )
    source_text = " ".join(str(value or "") for value in authoritative if str(value or "").strip())
    text = source_text or " ".join(
        str(value or "")
        for value in (
            row.get("headline"), row.get("cardHeadline"), row.get("storyHeadline"),
            row.get("eventTitle"), row.get("slug"), row.get("marketId"),
            raw.get("ticker"), raw.get("series_ticker"), raw.get("category"),
        )
    )
    if not _ASSET_SUBJECT_RE.search(text):
        return False
    if _ASSET_POLICY_EXCEPTION_RE.search(text) and not re.search(
        r"\b(?:price\s+target|above|below|over|under|reach|hit|touch|dip|drop|"
        r"range|market\s+cap|share\s+price|index\s+(?:above|below|at))\b",
        text,
        flags=re.I,
    ):
        return False
    return bool(_ASSET_PRICE_MARKER_RE.search(text))


def is_low_value_speculative_market(row: dict[str, Any]) -> bool:
    """Reject media/collectible metrics that do not provide durable intelligence."""
    text = _row_text(row)
    return bool(
        _LOW_VALUE_SPECULATIVE_RE.search(text)
        or _LOW_VALUE_MEDIA_METRIC_RE.search(text)
        or _LOW_VALUE_COLLECTIBLE_RE.search(text)
        or _LOW_VALUE_ENTERTAINMENT_SCORE_RE.search(text)
        or _LOW_VALUE_MUSIC_METRIC_RE.search(text)
    )


def editorial_exclusion_reason(row: dict[str, Any]) -> str | None:
    """Return the shared reason a market cannot enter editorial surfaces."""
    if is_direct_asset_price_market(row):
        return "direct_asset_price_market"
    if is_noneditorial_crypto_market(row):
        return "crypto_outside_policy_or_etf"
    if is_noneditorial_weather_market(row):
        return "weather_market"
    if is_noneditorial_lifestyle_market(row):
        return "lifestyle_relationship_market"
    if is_noneditorial_sports_contract(row):
        return "live_or_game_level_sports_market"
    if is_low_value_speculative_market(row):
        return "low_value_speculative_market"
    return None


def is_editorial_public_market(row: dict[str, Any]) -> bool:
    """Return true only for markets allowed across all editorial channels."""
    return editorial_exclusion_reason(row) is None


def is_noneditorial_sports_contract(row: dict[str, Any]) -> bool:
    """Return true for game-level sports contracts that never belong in OddsQ.

    This is intentionally source-neutral.  It catches a Kalshi baseball total
    even when Kalshi supplies a generic WORLD category, while allowing genuine
    long-horizon award and championship futures such as the Ballon d'Or.
    """
    raw = _raw_dict(row)
    category = " ".join(
        str(value or "")
        for value in (row.get("category"), raw.get("category"), raw.get("categoryName"))
    ).upper()
    text = " ".join(
        (
            _row_text(row),
            str(row.get("market_id") or row.get("marketId") or ""),
            str(row.get("slug") or row.get("market_slug") or row.get("marketSlug") or ""),
            str(raw.get("ticker") or raw.get("series_ticker") or ""),
        )
    )
    is_sports = "SPORT" in category or bool(_SPORTS_LEAGUE_SLUG_RE.search(text))
    has_game_identifier = bool(_SPORTS_GAME_IDENTIFIER_RE.search(text))
    has_matchup = is_sports and bool(_SPORTS_MATCHUP_RE.search(text))
    # Game-level identifiers always win over broad future phrases. A World Cup
    # match must not pass merely because the tournament itself is a valid future.
    if has_game_identifier or has_matchup:
        return True
    if _FUTURE_SPORTS_EDITORIAL_RE.search(text) or _FUTURE_SPORTS_TRANSFER_RE.search(text):
        return False
    # A `vs` proposition alone can describe politics or litigation, so it is
    # only relevant after source metadata or a venue game identifier identifies
    # sport.  Any ordinary sports contract is excluded unless it matched the
    # long-horizon future pattern above.
    return bool(is_sports)


def _deadline_text(row: dict[str, Any]) -> str:
    """Return one source proposition, never generated display copy.

    Concatenating a generated headline with the source question can create a
    false earlier date (for example, ``by July`` in a range label versus ``in
    July 2026`` in the contract). Deadline inference therefore reads the first
    authoritative proposition and uses slugs only when no proposition exists.
    """
    raw = _raw_dict(row)
    for value in (
        row.get("question"), row.get("marketQuestion"), row.get("sourceContract"),
        raw.get("question"), raw.get("title"),
    ):
        text = str(value or "").strip()
        if text:
            return text
    return _row_text(row)


def _parse_iso_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"20\d{2}-\d{1,2}-\d{1,2}", text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).astimezone(timezone.utc).date()
    except Exception:
        pass
    match = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    return None


def _parse_explicit_deadline(value: Any) -> datetime | None:
    """Parse an authoritative market deadline without discarding its time.

    Date-only values remain valid through the end of that UTC date. Timestamped
    Polymarket values are compared exactly so a same-day completed event cannot
    survive until midnight.
    """
    text_value = str(value or "").strip()
    if not text_value:
        return None
    if re.fullmatch(r"20\d{2}-\d{1,2}-\d{1,2}", text_value):
        parsed_date = _parse_iso_date(text_value)
        return datetime.combine(parsed_date, time.max, tzinfo=timezone.utc) if parsed_date else None
    normalized = text_value[:-1] + "+00:00" if text_value.endswith("Z") else text_value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def explicit_deadline_at(row: dict[str, Any]) -> datetime | None:
    raw = _raw_dict(row)
    for key in _EXPLICIT_DEADLINE_FIELDS:
        value = row.get(key)
        if value in (None, ""):
            value = raw.get(key)
        parsed = _parse_explicit_deadline(value)
        if parsed:
            return parsed
    return None


def _month_day_deadline(month: str, day_text: str | None, year_text: str | None, *, end_of_month: bool = False) -> date | None:
    month_num = _MONTHS.get(str(month or "").lower())
    if not month_num:
        return None
    today = datetime.now(timezone.utc).date()
    year = int(year_text) if year_text else today.year
    if end_of_month:
        day = calendar.monthrange(year, month_num)[1]
    else:
        day = int(day_text or 1)
    try:
        return date(year, month_num, day)
    except ValueError:
        return None


def _textual_deadline(row: dict[str, Any]) -> date | None:
    """Infer the proposition's own deadline from authoritative public text."""
    text = _deadline_text(row)

    # Sports and short-dated markets frequently put an ISO date directly in
    # the question/slug while Gamma still reports active=true after the event.
    iso_date = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text)
    if iso_date:
        try:
            return date(int(iso_date.group(1)), int(iso_date.group(2)), int(iso_date.group(3)))
        except ValueError:
            pass

    # before/by 2027 means the contract stops being current once 2027 begins.
    year_match = re.search(r"\b(?:before|by|through|until)\s+(20\d{2})\b", text, flags=re.I)
    if year_match:
        try:
            return date(int(year_match.group(1)), 1, 1)
        except ValueError:
            pass

    end_month = re.search(r"\b(?:end of|by end of)\s+([A-Za-z]+)(?:\s+(20\d{2}))?\b", text, flags=re.I)
    if end_month:
        parsed = _month_day_deadline(end_month.group(1), None, end_month.group(2), end_of_month=True)
        if parsed:
            return parsed

    month_day = re.search(
        r"\b(?:by|before|on|through|until|as of)\s+([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?\b",
        text,
        flags=re.I,
    )
    if month_day:
        parsed = _month_day_deadline(month_day.group(1), month_day.group(2), month_day.group(3))
        if parsed:
            return parsed

    # Phrases like "before July" or "by June" without a day.
    month_only = re.search(r"\b(?:by|before|through|until)\s+([A-Za-z]+)(?:\s+(20\d{2}))?\b", text, flags=re.I)
    if month_only and month_only.group(1).lower() in _MONTHS:
        parsed = _month_day_deadline(month_only.group(1), "1", month_only.group(2))
        if parsed:
            return parsed

    # Explicit calendar periods such as "in November 2025" expire at the end
    # of that month. This runs against authoritative question text, not a
    # potentially stale legacy slug.
    in_month = re.search(r"\bin\s+([A-Za-z]+)\s+(20\d{2})\b", text, flags=re.I)
    if in_month and in_month.group(1).lower() in _MONTHS:
        parsed = _month_day_deadline(in_month.group(1), None, in_month.group(2), end_of_month=True)
        if parsed:
            return parsed

    return None


def inferred_deadline(row: dict[str, Any]) -> date | None:
    """Infer a contract deadline from raw fields or the public question text."""
    raw = _raw_dict(row)
    for key in _EXPLICIT_DEADLINE_FIELDS:
        parsed = _parse_iso_date(raw.get(key) or row.get(key))
        if parsed:
            return parsed
    return _textual_deadline(row)


def effective_deadline_at(row: dict[str, Any]) -> datetime | None:
    """Return the exact venue deadline or an earlier proposition deadline.

    Event-level venue timestamps can outlive a dated branch in the question.
    A clearly earlier proposition date therefore wins, while a same-day venue
    timestamp keeps its exact time and date-only venue values keep end-of-day
    semantics.
    """
    exact = explicit_deadline_at(row)
    textual = _textual_deadline(row)
    if exact and textual and textual.month == exact.month and textual.year != exact.year:
        try:
            textual = textual.replace(year=exact.year)
        except ValueError:
            pass
    if exact:
        if textual and textual < exact.date():
            return datetime.combine(textual, time.min, tzinfo=timezone.utc)
        return exact
    return datetime.combine(textual, time.max, tzinfo=timezone.utc) if textual else None


def is_near_settled(row: dict[str, Any], threshold: float = 5.0) -> bool:
    """True for rows that no longer represent useful live uncertainty.

    Public PMN filters high-confidence/completed-looking contracts at 95%+.
    Low-probability asset target boards can still be useful tail-risk signals, so
    the lower bound stays tighter at 1% unless the market is explicitly closed.
    """
    prob = _as_float(
        row.get("probability")
        if row.get("probability") is not None
        else row.get("current_probability")
    )
    if prob is None:
        return False
    return prob <= 1.0 or prob >= 100.0 - threshold


def is_closed_or_inactive(row: dict[str, Any]) -> bool:
    """Read closed/inactive flags from row and raw Polymarket payloads."""
    raw = _raw_dict(row)
    merged = {**raw, **row}
    for key in _DISABLED_MARKET_FLAGS:
        value = merged.get(key)
        if isinstance(value, bool) and value:
            return True
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 1:
            return True
        if isinstance(value, str) and value.strip().lower() in {"true", "1", "yes", "closed", "resolved", "settled"}:
            return True
    for key in (
        "active", "acceptingOrders", "accepting_orders",
        "enableOrderBook", "enable_order_book", "isOpen", "is_open",
    ):
        value = merged.get(key)
        if isinstance(value, bool) and value is False:
            return True
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
            return True
        if isinstance(value, str) and value.strip().lower() in {"false", "0", "no"}:
            return True
    status = str(row.get("status") or row.get("market_status") or raw.get("status") or "").lower()
    if status in {"closed", "archived", "resolved", "settled", "inactive"}:
        return True
    return False


def is_past_deadline(
    row: dict[str, Any],
    *,
    today: date | None = None,
    now: datetime | None = None,
    safety_buffer_minutes: int | None = None,
) -> bool:
    if now is None:
        if today is not None:
            now = datetime.combine(today, time.min, tzinfo=timezone.utc)
        else:
            now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    if safety_buffer_minutes is None:
        # Explicit test dates retain historical date semantics. Production uses
        # a buffer because a full Kimi-backed cycle can take 30-40 minutes.
        safety_buffer_minutes = 0 if today is not None else int(
            os.environ.get("PMN_PUBLIC_EXPIRY_BUFFER_MINUTES", DEFAULT_PUBLIC_EXPIRY_BUFFER_MINUTES)
        )

    exact_deadline = explicit_deadline_at(row)
    textual_deadline = _textual_deadline(row)
    if (
        exact_deadline
        and textual_deadline
        and textual_deadline.month == exact_deadline.month
        and textual_deadline.year != exact_deadline.year
    ):
        try:
            textual_deadline = textual_deadline.replace(year=exact_deadline.year)
        except ValueError:
            pass
    if exact_deadline and not (
        textual_deadline and textual_deadline < exact_deadline.date()
    ):
        return exact_deadline <= now + timedelta(minutes=max(0, safety_buffer_minutes))

    deadline = textual_deadline
    if not deadline:
        return False
    # Date-only branch contracts are not safe to admit on their named day.
    # Timestamped venue deadlines above remain valid until the exact instant.
    return deadline <= now.date()


def is_public_current_market(
    row: dict[str, Any],
    *,
    allow_near_settled: bool = False,
    now: datetime | None = None,
    safety_buffer_minutes: int | None = None,
) -> bool:
    """Return False for rows PMN should not expose on public current surfaces."""
    if is_closed_or_inactive(row):
        return False
    if is_past_deadline(row, now=now, safety_buffer_minutes=safety_buffer_minutes):
        return False
    if is_noneditorial_sports_contract(row):
        return False
    if not allow_near_settled and is_near_settled(row):
        return False
    return True


def is_public_market_admissible(
    row: dict[str, Any],
    *,
    allow_near_settled: bool = False,
    now: datetime | None = None,
    safety_buffer_minutes: int | None = None,
) -> bool:
    """Gate a new public card before the next cycle can make it stale."""
    return is_public_current_market(
        row,
        allow_near_settled=allow_near_settled,
        now=now,
        safety_buffer_minutes=safety_buffer_minutes,
    )


def is_public_market_retainable(
    row: dict[str, Any],
    *,
    allow_near_settled: bool = False,
    now: datetime | None = None,
) -> bool:
    """Keep an admitted card until its exact venue/proposition deadline."""
    return is_public_current_market(
        row,
        allow_near_settled=allow_near_settled,
        now=now,
        safety_buffer_minutes=0,
    )
