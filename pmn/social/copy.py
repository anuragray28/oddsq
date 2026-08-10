"""Social copy writer: formats evidence into final Telegram/X text.

This replaces the original formatters.py. It reuses website headlines
and adds only small social modifiers.
"""

from __future__ import annotations

import re
from typing import Any


def _fmt_prob(value: Any) -> str:
    if value is None:
        return "N/A"
    try:
        p = float(value)
        return f"{p:.0f}%"
    except (TypeError, ValueError):
        return str(value)


def _fmt_delta(value: Any) -> str:
    if value is None:
        return ""
    try:
        d = float(value)
        sign = "+" if d > 0 else ""
        return f"{sign}{d:.0f}pts"
    except (TypeError, ValueError):
        return str(value)


def _fmt_window(value: Any) -> str:
    if not value:
        return ""
    w = str(value).lower()
    mapping = {
        "1h": "in the last 1h",
        "6h": "in the last 6h",
        "24h": "over 24h",
        "7d": "over 7d",
        "30d": "over 30d",
        "1d": "over 24h",
    }
    return mapping.get(w, f"over {w}")


def _fmt_money(value: float) -> str:
    if value >= 1_000_000:
        return f"{value/1_000_000:.1f}M".replace(".0M", "M")
    if value >= 1_000:
        return f"{value/1_000:.0f}K"
    return f"{value:.0f}"


def build_telegram_text(evidence: dict[str, Any]) -> str:
    """Use the canonical two-line Telegram formatter."""
    from .platform_copy import build_telegram_text as build_canonical_telegram_text

    return build_canonical_telegram_text(evidence)


# ---------------------------------------------------------------------------
# Badge thresholds (must match platform_copy.py)
# ---------------------------------------------------------------------------

_BREAKING_DELTA_THRESHOLD = 25
_SHARP_DELTA_THRESHOLD = 15
# Second lines are reserved for unusually high activity, not merely decent flow.
_HIGH_VOLUME_THRESHOLD = 1_000_000
_VERY_HIGH_VOLUME_THRESHOLD = 5_000_000
_HIGH_LIQUIDITY_THRESHOLD = 1_000_000


def _decide_badges(evidence: dict[str, Any]) -> list[str]:
    badges = []
    mov = evidence.get("movement", {})
    delta = mov.get("delta_points")
    vol = mov.get("volume")
    liq = mov.get("liquidity")
    topic = evidence.get("topic", "")
    window = mov.get("window", "")

    if delta is not None and abs(float(delta)) >= _BREAKING_DELTA_THRESHOLD:
        badges.append("breaking")
    elif delta is not None and abs(float(delta)) >= _SHARP_DELTA_THRESHOLD:
        badges.append("sharp_move")

    if vol is not None and float(vol) >= _VERY_HIGH_VOLUME_THRESHOLD:
        badges.append("very_high_volume")
    elif vol is not None and float(vol) >= _HIGH_VOLUME_THRESHOLD:
        badges.append("high_volume")

    if liq is not None and float(liq) >= _HIGH_LIQUIDITY_THRESHOLD:
        badges.append("high_liquidity")

    return badges


def x_weighted_length(text: str) -> int:
    """Return a conservative X-compatible weighted character count."""
    url_pattern = re.compile(r"https?://\S+")
    total = 0
    cursor = 0
    for match in url_pattern.finditer(str(text)):
        total += sum(2 if ord(char) > 0x10FF else 1 for char in text[cursor:match.start()])
        total += 23
        cursor = match.end()
    total += sum(2 if ord(char) > 0x10FF else 1 for char in text[cursor:])
    return total


def validate_x_text(text: str) -> dict[str, Any]:
    """Validate legacy/manual X copy without enabling the posting pipeline."""
    errors: list[str] = []
    weighted = x_weighted_length(text)
    if weighted > 280:
        errors.append(f"X copy is {weighted} weighted chars; maximum is 280.")
    normalized = " ".join(str(text).lower().split())
    sentences = [part.strip() for part in re.split(r"[.!?]+", normalized) if part.strip()]
    if len(sentences) != len(set(sentences)):
        errors.append("X copy repeats the same sentence.")
    if not normalized:
        errors.append("X copy is empty.")
    return {"valid": not errors, "errors": errors, "weighted_length": weighted}


def build_x_text(evidence: dict[str, Any] | None = None, **legacy: Any) -> str:
    """Build X copy from the current evidence packet or the legacy keyword API.

    Production uses the evidence-packet path. The keyword path remains for
    manual tools and older integrations, but does not post anything itself.
    """
    if isinstance(evidence, dict) and not legacy:
        return build_telegram_text(evidence)

    values = dict(legacy)
    if isinstance(evidence, dict):
        values = {**evidence, **values}
    headline = _clean_headline(str(values.get("headline") or "Market update"))
    probability = values.get("probability")
    delta = values.get("delta_points")
    volume = values.get("volume_24h")
    story_url = str(values.get("story_url") or "").strip()

    parts = [headline]
    if probability is not None:
        parts.append(f"{_fmt_prob(probability)} probability")
    if delta is not None:
        delta_number = float(delta)
        parts.append(f"{abs(delta_number):.0f} points {'up' if delta_number >= 0 else 'down'}")
    if volume is not None:
        parts.append(f"${float(volume):,.0f} volume")
    parts.append("Market-implied probability is not certainty.")
    if re.match(r"^https?://[^\s]+$", story_url):
        parts.append(story_url)

    text = "\n".join(parts)
    while x_weighted_length(text) > 280 and len(headline) > 24:
        headline = headline[:-8].rstrip() + "..."
        parts[0] = headline
        text = "\n".join(parts)
    return text


def _clean_headline(text: str) -> str:
    """Keep Telegram body plain: no links or PMN/OddsQ/site branding."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\b(?:OddsQ|PMN|Prediction Market News)\b[:\s-]*", "", text, flags=re.IGNORECASE)
    return " ".join(text.split())


def build_linkedin_text(evidence: dict[str, Any]) -> str:
    """LinkedIn text is a later decision. For now, same as X/Telegram."""
    return build_telegram_text(evidence)


def _join_social_parts(headline: str, window: str) -> str:
    """Append window/source without duplicating wording from the headline."""
    base = " ".join(str(headline).split())
    lower = base.lower()
    parts = [base]
    if window and window.lower() not in lower:
        parts.append(window)
    text = " ".join(parts).strip()
    if "on polymarket" not in text.lower():
        text = f"{text} on Polymarket"
    return text
