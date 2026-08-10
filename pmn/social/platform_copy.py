"""Package approved website intelligence into bounded Telegram copy."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlparse


ODDSQ_BASE_URL = "https://oddsq.com/"
TELEGRAM_COPY_LIMIT = 280


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_telegram_text(evidence: dict[str, Any]) -> str:
    """Build a concise, factual two-line Telegram broadcast.

    Telegram has a distinct reading context from the site.  The first line
    anchors the observation window and source; the second turns the canonical
    market question into a direct probability sentence.  No extra AI request
    is made and the exact verified probability pair remains visible.
    """
    current = _extract_current_probability(evidence)
    previous = _extract_previous_probability(evidence)
    window = _extract_window(evidence)
    venue = _venue_label(_extract_venue(evidence))
    header = f"{_window_label(window)} {venue}:"
    subject = _probability_subject(evidence)
    outcome = re.sub(r"^Chances of\s+", "", subject, flags=re.IGNORECASE)

    if previous is not None and current is not None:
        delta = current - previous
        if previous < 50 <= current:
            line = f"The market moved in favor of {outcome}, from {previous:.0f}% to {current:.0f}%."
        elif previous >= 50 > current:
            line = f"The market turned against {outcome}, falling from {previous:.0f}% to {current:.0f}%."
        elif delta >= 20:
            line = f"Odds on {outcome} surged from {previous:.0f}% to {current:.0f}%."
        elif delta > 0:
            line = f"{outcome[:1].upper() + outcome[1:]} strengthened from {previous:.0f}% to {current:.0f}%."
        elif delta <= -20:
            line = f"Odds on {outcome} plunged from {previous:.0f}% to {current:.0f}%."
        elif delta < 0:
            line = f"{outcome[:1].upper() + outcome[1:]} weakened from {previous:.0f}% to {current:.0f}%."
        else:
            line = f"{outcome[:1].upper() + outcome[1:]} held at {current:.0f}%."
        return f"{header}\n{line}"
    if current is not None:
        return f"{header}\n{subject} is now priced at {current:.0f}%."
    return f"{header}\n{_extract_homepage_headline(evidence)}"


def build_post_result(evidence: dict[str, Any]) -> dict[str, Any]:
    """Build the complete social post package for the ledger."""
    telegram_text = build_telegram_text(evidence)
    badges = _decide_badges(evidence)
    return {
        "telegram_text": telegram_text,
        "source": _extract_venue(evidence),
        "badges_used": badges,
        "scheduled_send_at": None,  # filled by scheduler
        "character_count": len(telegram_text),
        "within_x_limit": len(telegram_text) <= 280,
    }


# ---------------------------------------------------------------------------
# Badge logic
# ---------------------------------------------------------------------------

_BREAKING_DELTA_THRESHOLD = 25
_SHARP_DELTA_THRESHOLD = 15
# Second lines are reserved for unusually high activity, not merely decent flow.
_HIGH_VOLUME_THRESHOLD = 1_000_000
_VERY_HIGH_VOLUME_THRESHOLD = 5_000_000
_HIGH_LIQUIDITY_THRESHOLD = 1_000_000


def _decide_badges(evidence: dict[str, Any]) -> list[str]:
    """Return list of badges based on evidence thresholds."""
    badges: list[str] = []
    delta = _extract_delta_points(evidence)
    vol = _extract_volume(evidence)
    liq = _extract_liquidity(evidence)
    topic = evidence.get("topic", "")
    window = _extract_window(evidence)

    if delta is not None and abs(delta) >= _BREAKING_DELTA_THRESHOLD:
        badges.append("breaking")
    elif delta is not None and abs(delta) >= _SHARP_DELTA_THRESHOLD:
        badges.append("sharp_move")

    if vol is not None and vol >= _VERY_HIGH_VOLUME_THRESHOLD:
        badges.append("very_high_volume")
    elif vol is not None and vol >= _HIGH_VOLUME_THRESHOLD:
        badges.append("high_volume")

    if liq is not None and liq >= _HIGH_LIQUIDITY_THRESHOLD:
        badges.append("high_liquidity")

    return badges


# ---------------------------------------------------------------------------
# Extractors
# ---------------------------------------------------------------------------

def _extract_homepage_headline(evidence: dict[str, Any]) -> str:
    ctx = evidence.get("context", {})
    headline = ctx.get("homepage_headline", "")
    if not headline:
        mkt = evidence.get("market", {})
        headline = mkt.get("question", "Market update")
    return _clean_headline(str(headline).strip())


def _clean_headline(text: str) -> str:
    """Keep Telegram body plain: no links or PMN/OddsQ/site branding."""
    import re

    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\b(?:OddsQ|PMN|Prediction Market News)\b[:\s-]*", "", text, flags=re.IGNORECASE)
    return " ".join(text.split())


def _extract_window(evidence: dict[str, Any]) -> str:
    mov = evidence.get("movement", {})
    return str(mov.get("window", "")).lower()


def _window_label(window: str) -> str:
    return {
        "1h": "1H",
        "6h": "6H",
        "24h": "24H",
        "7d": "7D",
        "30d": "30D",
    }.get(window.lower(), window.upper() or "MARKET")


def _extract_delta_points(evidence: dict[str, Any]) -> float | None:
    mov = evidence.get("movement", {})
    val = mov.get("delta_points")
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _extract_current_probability(evidence: dict[str, Any]) -> float | None:
    value = evidence.get("movement", {}).get("current_probability")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _extract_previous_probability(evidence: dict[str, Any]) -> float | None:
    value = evidence.get("movement", {}).get("previous_probability")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _extract_venue(evidence: dict[str, Any]) -> str:
    value = evidence.get("market", {}).get("source") or evidence.get("venues") or "Polymarket"
    if isinstance(value, (list, tuple, set)):
        names = [str(item).strip() for item in value if str(item).strip()]
        return " + ".join(names) or "Prediction markets"
    return str(value).strip() or "Prediction markets"


def _venue_label(value: str) -> str:
    """Return stable public casing for source-aware broadcast headers."""
    normalized = str(value or "").strip().lower()
    if normalized == "polymarket":
        return "Polymarket"
    if normalized == "kalshi":
        return "Kalshi"
    if normalized in {"prediction market", "prediction markets"}:
        return "Prediction markets"
    return str(value or "Prediction markets").strip()


def _extract_volume(evidence: dict[str, Any]) -> float | None:
    mov = evidence.get("movement", {})
    val = mov.get("volume")
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _extract_liquidity(evidence: dict[str, Any]) -> float | None:
    mov = evidence.get("movement", {})
    val = mov.get("liquidity")
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


_QUESTION_VERB_PATTERN = re.compile(
    r"^(?P<subject>.+?)\s+(?P<verb>win|lose|beat|reach|hit|hold|visit|become|remain|approve|pass|sign|launch|release|end|happen|occur|close|trade|fall|rise|drop|exceed|stay|return|join|leave|survive|enter|extend|continue|agree|normalize|go|be)\b(?P<tail>.*)$",
    flags=re.IGNORECASE,
)
_TO_VERB_PATTERN = re.compile(
    r"^(?P<subject>.+?)\s+to\s+(?P<verb>win|lose|beat|reach|hit|hold|visit|become|remain|approve|pass|sign|launch|release|end|happen|occur|close|trade|fall|rise|drop|exceed|stay|return|join|leave|survive|enter|extend|continue|agree|normalize|go|be)\b(?P<tail>.*)$",
    flags=re.IGNORECASE,
)
_BARE_OUTCOME_PATTERN = re.compile(
    r"^(?P<subject>.+?)\s+(?P<tail>above|below|over|under|at least|at most|more than|less than)\b(?P<rest>.*)$",
    flags=re.IGNORECASE,
)


def _probability_subject(evidence: dict[str, Any]) -> str:
    """Render the actual market question as a readable probability subject."""
    question = str(evidence.get("market", {}).get("question") or "").strip()
    question = re.sub(r"\s+", " ", question).strip(" ?.!\t\n")
    if question.lower().startswith("will "):
        question = question[5:].strip()

    # Polymarket sometimes phrases a US action as "US announces end of ...".
    # Preserve that exact event, but make it a readable probability subject.
    us_announcement = re.match(r"^US announces end of (?P<tail>.+)$", question, flags=re.IGNORECASE)
    if us_announcement:
        return f"Chances of the US announcing an end to {us_announcement.group('tail')}"

    # Some contracts use compressed exchange-style labels instead of a full
    # question, for example "US x Iran Effective Ceasefire by August 31".
    # Render that exact outcome as a sentence rather than falling back to an
    # unrelated editorial headline.
    ceasefire = re.match(
        r"^(?P<parties>.+?)\s+effective\s+ceasefire\s+by\s+(?P<deadline>.+)$",
        question,
        flags=re.IGNORECASE,
    )
    if ceasefire:
        parties = re.sub(r"\s+[xX]\s+", "-", ceasefire.group("parties")).strip()
        return f"Chances of an effective {parties} ceasefire by {ceasefire.group('deadline').strip()}"

    for pattern in (_QUESTION_VERB_PATTERN, _TO_VERB_PATTERN):
        match = pattern.match(question)
        if match:
            subject = match.group("subject").strip()
            tail = match.group("tail")
            return f"Chances of {subject} {_present_participle(match.group('verb'))}{tail}"

    match = _BARE_OUTCOME_PATTERN.match(question)
    if match:
        return f"Chances of {match.group('subject').strip()} being {match.group('tail')}{match.group('rest')}"

    # Probability broadcasts must remain self-contained. A source-question
    # fallback is less elegant than a curated headline, but it is factual and
    # cannot turn a question into an ungrammatical editorial claim.
    return f"Chances of {question}" if question else "The market"


def _present_participle(verb: str) -> str:
    normalized = verb.lower()
    irregular = {
        "be": "being",
        "go": "going",
        "lose": "losing",
        "lie": "lying",
        "win": "winning",
        "beat": "beating",
        "run": "running",
    }
    if normalized in irregular:
        return irregular[normalized]
    if normalized.endswith("ie"):
        return f"{normalized[:-2]}ying"
    if normalized.endswith("e") and not normalized.endswith(("ee", "ye", "oe")):
        return f"{normalized[:-1]}ing"
    return f"{normalized}ing"


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------

def _fmt_window(window: str) -> str:
    """Convert raw window to social wording."""
    mapping = {
        "1h": "in the last 1h",
        "6h": "in the last 6h",
        "24h": "over 24h",
        "7d": "over 7d",
        "30d": "over 30d",
        "1d": "over 24h",
    }
    if not window:
        return ""
    return mapping.get(window, f"over {window}")


def _fmt_money(value: float) -> str:
    """Format a dollar amount compactly."""
    if value >= 1_000_000:
        return f"{value/1_000_000:.1f}M".replace(".0M", "M")
    if value >= 1_000:
        return f"{value/1_000:.0f}K"
    return f"{value:.0f}"


def _join_social_parts(headline: str, window: str, venue: str = "Polymarket") -> str:
    """Append window/source without duplicating wording from the headline."""
    base = " ".join(str(headline).split())
    lower = base.lower()

    parts = [base]
    if window and window.lower() not in lower:
        parts.append(window)

    text = " ".join(parts).strip()
    suffix = f"on {venue}"
    if suffix.lower() not in text.lower():
        text = f"{text} {suffix}"
    return text


def canonical_story_url(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        parsed = urlparse(raw)
        if parsed.hostname not in {"oddsq.com", "www.oddsq.com"}:
            return ""
        return f"https://oddsq.com{parsed.path}" + (f"?{parsed.query}" if parsed.query else "")
    normalized = raw.lstrip("/")
    if not normalized.startswith("stories/"):
        return ""
    return urljoin(ODDSQ_BASE_URL, normalized)


def _telegram_evidence_line(
    *,
    current: float | None,
    previous: float | None,
    headline: str,
    venue: str = "Polymarket",
) -> str:
    if _headline_has_probability_pair(headline, previous, current):
        return f"On {venue}"
    if previous is not None and current is not None:
        verb = "rose" if current > previous else "fell" if current < previous else "held"
        return f"Odds {verb} from {previous:.0f}% to {current:.0f}% on {venue}"
    if current is not None:
        return f"The market now prices the outcome at {current:.0f}% on {venue}"
    return f"Latest verified market update on {venue}"


def _headline_has_probability_pair(
    headline: str,
    previous: float | None,
    current: float | None,
) -> bool:
    """Avoid repeating exact movement numbers already present in line one."""
    if previous is None or current is None:
        return False
    values = [float(value) for value in re.findall(r"(\d+(?:\.\d+)?)\s*%", headline)]
    return any(abs(value - previous) <= 1.0 for value in values) and any(
        abs(value - current) <= 1.0 for value in values
    )
