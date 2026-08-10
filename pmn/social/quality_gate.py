"""Quality gate: repair broken packages, block duplicates, score readiness.

QA is not a second editorial filter. If the article qualified for the website,
the job is to repair the social package and post it. QA blocks only broken,
unsafe, or duplicate packages.
"""

from __future__ import annotations

import re
from typing import Any

from .platform_copy import _extract_venue, canonical_story_url
from .source import source_key, valid_source_url


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_quality_gate(
    evidence: dict[str, Any],
    post_result: dict[str, Any],
    *,
    recent_dedupe_keys: set[str],
    recent_content_hashes: set[str],
    cooldown_hours: int = 24,
) -> dict[str, Any]:
    """Run the full quality gate on a social post package.

    Returns:
        {
            "status": "ready" | "needs_repair" | "duplicate_or_superseded",
            "quality_score": float (0-10),
            "hard_repairs": list[str],
            "soft_warnings": list[str],
            "dedupe_key": str,
        }
    """
    hard_repairs: list[str] = []
    soft_warnings: list[str] = []

    telegram_text = post_result.get("telegram_text", "")
    story_url = evidence.get("context", {}).get("story_url", "")

    # 1. Duplicate check comes first. Duplicate packages should be blocked even
    # if they would otherwise need repair.
    dedupe_key = _build_dedupe_key(evidence)
    content_hash = evidence.get("content_hash", "")

    if dedupe_key in recent_dedupe_keys:
        return {
            "status": "duplicate_or_superseded",
            "quality_score": 0.0,
            "hard_repairs": ["duplicate dedupe_key in cooldown window"],
            "soft_warnings": [],
            "dedupe_key": dedupe_key,
        }

    if content_hash in recent_content_hashes:
        return {
            "status": "duplicate_or_superseded",
            "quality_score": 0.0,
            "hard_repairs": ["duplicate content_hash in cooldown window"],
            "soft_warnings": [],
            "dedupe_key": dedupe_key,
        }

    # 2. Hard repair: numbers mismatch
    if not _numbers_match(evidence, post_result):
        hard_repairs.append("numbers in copy do not match evidence packet")
    if not _headline_percentages_supported(evidence):
        hard_repairs.append("unsupported percentage in website headline")

    # 3. Hard repair: missing required URLs
    source_url = evidence.get("market", {}).get("source_url", "")
    market = evidence.get("market", {})
    resolved_source = source_key(
        market_id=market.get("market_id"),
        source_url=source_url,
    )
    declared_source = source_key(market.get("source")) or resolved_source
    if resolved_source in {"polymarket", "kalshi"} and declared_source != resolved_source:
        hard_repairs.append("source label does not match stable market identity")
    if not source_url:
        hard_repairs.append(f"missing {str(_extract_venue(evidence) or 'venue')} source URL")
    elif not valid_source_url(
        source_url,
        source=market.get("source"),
        market_id=market.get("market_id"),
    ):
        hard_repairs.append("source URL host does not match stable market identity")
    # Telegram is intentionally a headline-only surface. Local OddsQ story
    # pages were retired, so a missing story URL must not block Telegram.
    # Keep the URL requirement for any future package that does not include
    # the Telegram-only contract.
    if not canonical_story_url(story_url) and not str(telegram_text).strip():
        hard_repairs.append("missing or invalid OddsQ story URL")

    # 4. Hard repair: enforce the concise window/source + factual move contract.
    if len(telegram_text) > 280:
        hard_repairs.append("X text exceeds 280 characters")
    lines = [line.strip() for line in str(telegram_text).splitlines() if line.strip()]
    if len(lines) != 2:
        hard_repairs.append("Telegram copy must contain exactly two non-empty lines")
    if re.search(r"https?://|www\.", str(telegram_text), flags=re.IGNORECASE):
        hard_repairs.append("Telegram copy must not contain a URL")
    expected_venue = re.escape(_extract_venue(evidence))
    new_contract = bool(lines) and bool(
        re.fullmatch(
            rf"(?:1H|6H|24H|7D|30D) {expected_venue}:",
            lines[0],
            flags=re.IGNORECASE,
        )
    )
    legacy_contract = bool(lines) and _first_line_preserves_headline(evidence, lines[0])
    if not new_contract and not legacy_contract:
        hard_repairs.append("Telegram first line must identify the source window and venue")
    if new_contract and len(lines) == 2 and not lines[-1].endswith("."):
        hard_repairs.append("Telegram factual line must end with a sentence stop")
    if legacy_contract:
        expected_suffix = f"on {str(_extract_venue(evidence) or 'the prediction market').lower()}"
        if not lines[-1].lower().endswith(expected_suffix):
            hard_repairs.append(f"Legacy Telegram copy must end with {expected_suffix.title()}")

    # 5. Hard repair: unclear subject
    if not _has_clear_subject(evidence, post_result):
        hard_repairs.append("subject is unclear or headline too short")

    # 6. Hard repair: forbidden certainty language
    certainty_issues = _check_certainty_language(telegram_text)
    if certainty_issues:
        hard_repairs.extend(certainty_issues)

    # 7. Hard repair: missing probability when movement claims it
    curr = evidence.get("movement", {}).get("current_probability")
    if curr is None:
        hard_repairs.append("missing current probability")

    # 8. Soft warnings
    topic = evidence.get("topic", "")
    if topic in ("entertainment", "culture", "low_value"):
        soft_warnings.append("category is entertainment/culture — qualified for website, posting anyway")

    vol = evidence.get("movement", {}).get("volume")
    if vol is not None and vol < 50_000:
        soft_warnings.append("volume is barely above threshold")

    window = evidence.get("movement", {}).get("window", "")
    if window in ("7d", "30d"):
        soft_warnings.append("long-window move — ensure calmer language")

    # 9. Score
    quality_score = _score(evidence, post_result, hard_repairs, soft_warnings)

    # 10. Decide status
    if hard_repairs:
        status = "needs_repair"
    else:
        status = "ready"

    return {
        "status": status,
        "quality_score": quality_score,
        "hard_repairs": hard_repairs,
        "soft_warnings": soft_warnings,
        "dedupe_key": dedupe_key,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_FORBIDDEN_PHRASES = [
    "insider",
    "smart money",
    "guaranteed",
    "sure sign",
    "this proves",
    "sources say",
    "market shocks the world",
    "secret",
    "leaked",
    "insider trading",
]


def _check_certainty_language(text: str) -> list[str]:
    """Check for forbidden certainty phrases."""
    issues = []
    lowered = str(text).lower()
    for phrase in _FORBIDDEN_PHRASES:
        if phrase in lowered:
            issues.append(f"forbidden phrase: '{phrase}'")
    return issues


def _numbers_match(evidence: dict[str, Any], post_result: dict[str, Any]) -> bool:
    """Verify that telegram_text contains the key numbers from evidence."""
    telegram_text = post_result.get("telegram_text", "")
    mov = evidence.get("movement", {})

    prev = mov.get("previous_probability")
    curr = mov.get("current_probability")
    delta = mov.get("delta_points")

    # Extract numbers from telegram_text
    found_numbers = set(re.findall(r"\d+", telegram_text))

    checks = []
    if prev is not None:
        checks.append(str(int(float(prev))))
    if curr is not None:
        checks.append(str(int(float(curr))))
    if delta is not None:
        checks.append(str(int(abs(float(delta)))))

    # At least one of the key numbers must appear
    if checks:
        return any(c in found_numbers for c in checks)
    return True


def _headline_percentages_supported(evidence: dict[str, Any]) -> bool:
    headline = str(evidence.get("context", {}).get("homepage_headline") or "")
    percentage_matches = list(re.finditer(r"(\d+(?:\.\d+)?)\s*%", headline))
    if not percentage_matches:
        return True
    movement = evidence.get("movement", {})
    allowed: list[float] = []
    for value in (
        movement.get("previous_probability"),
        movement.get("current_probability"),
        *(evidence.get("context", {}).get("supported_probabilities") or []),
    ):
        try:
            allowed.append(float(value))
        except (TypeError, ValueError):
            continue
    current = movement.get("current_probability")
    for match in percentage_matches:
        value = float(match.group(1))
        if any(abs(value - candidate) <= 1.0 for candidate in allowed):
            continue
        if _is_consistent_majority_benchmark(headline, match, value, current):
            continue
        return False
    return True


def _is_consistent_majority_benchmark(
    headline: str,
    match: re.Match[str],
    value: float,
    current_probability: Any,
) -> bool:
    """Allow a literal 50% majority benchmark only when its direction is true."""
    if abs(value - 50.0) > 0.01:
        return False
    try:
        current = float(current_probability)
    except (TypeError, ValueError):
        return False
    context = headline[max(0, match.start() - 32):match.end() + 8].lower()
    if re.search(r"\b(?:below|under|short of)\s+50\s*%", context):
        return current < 50.0
    if re.search(r"\b(?:above|over|at least)\s+50\s*%", context):
        return current >= 50.0
    return False


def _extract_headline(evidence: dict[str, Any]) -> str:
    ctx = evidence.get("context", {})
    return ctx.get("homepage_headline", "")


def _first_line_preserves_headline(evidence: dict[str, Any], first_line: str) -> bool:
    """Accept historical queued rows while new writes use the window-first form."""
    expected = " ".join(str(_extract_headline(evidence) or "").split())
    actual = " ".join(str(first_line or "").split())
    if actual.startswith("🚨 "):
        actual = actual[2:].strip()
    return bool(expected) and actual == expected


def _has_clear_subject(evidence: dict[str, Any], post_result: dict[str, Any]) -> bool:
    """Allow either a strong homepage headline or a sufficiently clear post body."""
    headline = str(_extract_headline(evidence) or "").strip()
    if len(headline) >= 10:
        return True

    question = str(evidence.get("market", {}).get("question", "")).strip()
    if len(question) >= 10:
        return True

    telegram_text = str(post_result.get("telegram_text", "")).strip()
    return len(telegram_text) >= 25


def _build_dedupe_key(evidence: dict[str, Any]) -> str:
    """Build a deduplication key from the evidence packet."""
    topic = evidence.get("topic", "")
    mkt = evidence.get("market", {})
    event_id = str(mkt.get("event_id", ""))
    market_id = str(mkt.get("market_id", ""))
    headline = str(evidence.get("context", {}).get("homepage_headline", "")).lower()
    question = str(mkt.get("question", "")).lower()
    base_text = headline or question

    # Extract direction from question if possible
    direction = ""
    if "below" in base_text or "under" in base_text or "<" in base_text:
        direction = "below"
    elif "above" in base_text or "over" in base_text or ">" in base_text:
        direction = "above"

    # Try to extract a keyword from the question
    keywords = []
    for word in base_text.split():
        w = word.strip("?.,!;")
        if len(w) > 3 and w not in ("will", "the", "and", "for", "from", "with", "that", "this", "before", "after"):
            keywords.append(w)
            if len(keywords) >= 3:
                break

    keyword_part = "-".join(keywords[:3])
    target = ""
    return f"{topic}:{event_id}:{market_id}:{direction}:{target}:{keyword_part}"[:120]


def _score(
    evidence: dict[str, Any],
    post_result: dict[str, Any],
    hard_repairs: list[str],
    soft_warnings: list[str],
) -> float:
    """Calculate a 0-10 quality score."""
    score = 10.0

    # Hard repairs are expensive
    score -= len(hard_repairs) * 2.0

    # Soft warnings are minor
    score -= len(soft_warnings) * 0.3

    # Bonus for having a story URL
    if evidence.get("context", {}).get("story_url"):
        score += 0.5

    # Bonus for clear headline
    headline = _extract_headline(evidence)
    if headline and len(headline) > 20:
        score += 0.5

    # Penalty for very short telegram text
    telegram_text = post_result.get("telegram_text", "")
    if len(telegram_text) < 30:
        score -= 1.0

    return max(0.0, min(10.0, score))
