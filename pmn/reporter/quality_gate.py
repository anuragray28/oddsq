"""Strict quality gate for PMN stories.

Validates numeric fidelity, bans spammy phrasing, and enforces editorial
constraints before a story is allowed to move to draft/published.
"""

from __future__ import annotations

import re
from typing import Any

from .schema import Story

BANNED_PHRASES: list[str] = [
    "traders price a",
    "board opens",
    "narrative intel",
    "juicy",
    "pmn is flagging",
    "insiders know",
]

CAUSALITY_PHRASES: list[str] = [
    "caused by",
    "because of",
    "insiders say",
    "sources say",
    "guaranteed to",
    "this will happen",
    "absorbed new information",
    "critical mass of capital",
    "genuine change in consensus",
    "real conviction behind the move",
]

GENERIC_HEADLINE_PATTERNS: list[str] = [
    "draws fresh prediction-market interest",
    "shifts on prediction-market repricing",
]

_BARE_MOVE_HEADLINE_RE = re.compile(
    r"\bodds?\s+(?:jump|jumps|surge|surges|collapse|collapses|fall|falls|slide|slides)\b",
    re.IGNORECASE,
)

_DANGLING_TICKER_RE = re.compile(
    r"(?:\b(?:at|being|the|to|of|in|from)|\b\d{4})\s+(?:strengthens|weakens)$",
    re.IGNORECASE,
)
_DANGLING_PUBLIC_COPY_RE = re.compile(
    r"\b(?:over|during|within|through|toward|towards|from|to|by|before|after|"
    r"amid|while|because|of|for|with|in|on|at)\s*[.!?]*$",
    re.IGNORECASE,
)
_REDUNDANT_PUBLIC_WINDOW_COPY_RE = re.compile(
    r"\s+(?:in|over|across|through|during|within)\s+(?:the\s+)?"
    r"(?:latest\s+|past\s+)?(?:1h|6h|24h|7d|30d)\s*[.!?]*$",
    re.IGNORECASE,
)

_MECHANICAL_OUTLOOK_RE = re.compile(
    r"\boutlook\s+(?:strengthens|weakens|gains ground|loses ground)\s+after\b",
    re.IGNORECASE,
)

_CAVEAT_RE = re.compile(
    r"(market.?implied probability is not certainty|not certainty|conditions can change|no guarantee)",
    re.IGNORECASE,
)

_NUM_RE = re.compile(r"(-?\d+\.?\d*)([KkMmBb])?")


def _extract_numeric_values(text: str) -> list[float]:
    """Extract numeric values while preserving grouped and abbreviated money."""
    text = re.sub(r"[$%]", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    factors = {"k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}
    values: list[float] = []
    for match in _NUM_RE.finditer(text):
        number = float(match.group(1))
        factor = factors.get(str(match.group(2) or "").lower(), 1.0)
        values.append(number * factor)
    return values


def _contains_numeric_value(values: list[float], expected: float, *, money: bool) -> bool:
    """Accept normal newsroom rounding without accepting materially different facts."""
    tolerance = max(1.0, abs(expected) * 0.01) if money else 0.51
    return any(abs(value - expected) <= tolerance for value in values)


def _headline_words(headline: str) -> set[str]:
    """Normalized word set for similarity checks."""
    lowered = headline.lower()
    lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return set(w for w in lowered.split() if len(w) > 2)


class QualityGate:
    """Editorial quality gate with deterministic checks."""

    def check_numeric_preservation(
        self,
        packet: dict[str, Any],
        story: Story,
    ) -> bool:
        """Verify that key numeric values from the packet appear in the story."""
        prob = packet.get("probability", {})
        att = packet.get("attention", {})
        movement = packet.get("movement", {}) if isinstance(packet.get("movement"), dict) else {}
        raw_signal = packet.get("_raw_signal", {}) if isinstance(packet.get("_raw_signal"), dict) else {}

        def first_value(*values: Any) -> Any:
            for value in values:
                if value is not None:
                    return value
            return None

        delta_value = first_value(movement.get("delta_points"), raw_signal.get("delta_points"), prob.get("delta_24h"))
        try:
            delta_value = abs(float(delta_value)) if delta_value is not None else None
        except (TypeError, ValueError):
            delta_value = None

        critical_numbers: list[tuple[Any, bool]] = [
            (first_value(movement.get("current_probability"), raw_signal.get("current_probability"), prob.get("current")), False),
            (first_value(movement.get("previous_probability"), raw_signal.get("previous_probability"), prob.get("previous_24h")), False),
            (delta_value, False),
            (first_value(movement.get("volume_window"), raw_signal.get("volume_window"), att.get("volume_24h")), True),
            (first_value(movement.get("liquidity"), raw_signal.get("liquidity"), att.get("liquidity")), True),
        ]

        story_text = " ".join([
            str(story.get("headline", "")),
            str(story.get("subtitle", "")),
            str(story.get("body", "")),
        ])
        story_nums = _extract_numeric_values(story_text)

        for val, is_money in critical_numbers:
            if val is None:
                continue
            try:
                expected = float(val)
            except (TypeError, ValueError):
                return False
            if not _contains_numeric_value(story_nums, expected, money=is_money):
                return False
        return True

    def check_banned_phrases(self, story: Story) -> list[str]:
        """Return any banned phrases found in the story."""
        text = " ".join([
            str(story.get("headline", "")),
            str(story.get("subtitle", "")),
            str(story.get("body", "")),
        ]).lower()
        found = [p for p in BANNED_PHRASES if p.lower() in text]
        return found

    def check_unsupported_causality(self, story: Story) -> list[str]:
        """Return unsupported causality phrases found in the story."""
        text = " ".join([
            str(story.get("headline", "")),
            str(story.get("subtitle", "")),
            str(story.get("body", "")),
        ]).lower()
        found = [p for p in CAUSALITY_PHRASES if p.lower() in text]
        return found

    def check_headline_repetition(
        self,
        story: Story,
        recent_headlines: list[str],
    ) -> bool:
        """Return True if the headline is too similar to a recent headline."""
        headline = str(story.get("headline", ""))
        if not headline:
            return False
        words = _headline_words(headline)
        if not words:
            return False
        for recent in recent_headlines:
            recent_words = _headline_words(recent)
            if not recent_words:
                continue
            intersection = words & recent_words
            union = words | recent_words
            if not union:
                continue
            jaccard = len(intersection) / len(union)
            if jaccard >= 0.75:
                return True
            # Also reject if >80% of words overlap (subset match)
            if len(words) >= 3 and len(intersection) / len(words) >= 0.8:
                return True
        return False

    def check_generic_headline(self, story: Story) -> list[str]:
        """Return generic template phrases found in the headline."""
        headline = str(story.get("headline", "")).lower()
        found = [p for p in GENERIC_HEADLINE_PATTERNS if p.lower() in headline]
        return found

    def check_caveat_spam(self, story: Story) -> int:
        """Count how many times caveat language appears in the story."""
        text = " ".join([
            str(story.get("headline", "")),
            str(story.get("subtitle", "")),
            str(story.get("body", "")),
        ])
        return len(_CAVEAT_RE.findall(text))

    def evaluate(
        self,
        story: Story,
        packet: dict[str, Any] | None = None,
        recent_headlines: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run all quality checks and return a structured result.

        Returns:
            {"passed": bool, "score": float, "failures": list[str], "warnings": list[str]}
        """
        failures: list[str] = []
        warnings: list[str] = []
        score = 1.0

        # Banned phrases
        banned = self.check_banned_phrases(story)
        if banned:
            failures.append(f"Banned phrases found: {banned}")
            score -= 0.25 * len(banned)

        # Unsupported causality
        causal = self.check_unsupported_causality(story)
        if causal:
            failures.append(f"Unsupported causality: {causal}")
            score -= 0.3 * len(causal)

        # Headline repetition
        if recent_headlines:
            is_repetitive = self.check_headline_repetition(story, recent_headlines)
            if is_repetitive:
                failures.append("Headline too similar to recent headline")
                score -= 0.4

        # Caveat spam
        caveat_count = self.check_caveat_spam(story)
        if caveat_count > 2:
            failures.append(f"Caveat appears {caveat_count} times (max 2)")
            score -= 0.15 * (caveat_count - 2)

        # Numeric preservation (if packet provided)
        if packet is not None:
            numeric_ok = self.check_numeric_preservation(packet, story)
            if not numeric_ok:
                failures.append("Numeric preservation failed: key numbers missing from story")
                score -= 0.35

        # Generic headline templates
        generic = self.check_generic_headline(story)
        if generic:
            failures.append(f"Generic headline template: {generic}")
            score -= 0.3

        headline = str(story.get("headline", "")).strip()
        if _MECHANICAL_OUTLOOK_RE.search(headline):
            failures.append("Headline uses the mechanical outlook-after-repricing template")
            score -= 0.3
        headline_words = headline.rstrip("?.").split()
        if packet is not None:
            market = packet.get("market") if isinstance(packet.get("market"), dict) else {}
            question = str(market.get("question") or packet.get("question") or "").lower()
            story_copy = " ".join([
                str(story.get("headline", "")),
                str(story.get("cardHeadline") or story.get("card_headline") or ""),
                str(story.get("tickerLabel") or story.get("ticker_label") or ""),
            ]).lower()
            if "golden ball" in question and "gold price" in story_copy:
                failures.append("Headline misclassifies a Golden Ball market as commodity gold")
                score -= 0.5
        if headline.endswith("?") or re.match(r"^Will\b", headline, flags=re.I):
            failures.append("Headline must be a declarative newsroom statement")
            score -= 0.25
        if len(headline_words) < 7 or len(headline_words) > 17 or len(headline) > 115:
            failures.append("Headline violates the 7-17 word / 115 character surface contract")
            score -= 0.2
        if _BARE_MOVE_HEADLINE_RE.search(headline) and len(headline_words) <= 8:
            failures.append("Headline uses a bare generic odds-move template")
            score -= 0.2
        ticker = str(story.get("tickerLabel") or story.get("ticker_label") or "").strip()
        if ticker and _DANGLING_TICKER_RE.search(ticker):
            failures.append("Ticker ends with truncated or dangling grammar")
            score -= 0.25
        for field in ("headline", "cardHeadline", "tickerLabel", "subtitle"):
            copy = str(story.get(field) or "").strip()
            if copy and (
                _DANGLING_PUBLIC_COPY_RE.search(copy)
                or _REDUNDANT_PUBLIC_WINDOW_COPY_RE.search(copy)
            ):
                failures.append(f"{field} ends with a dangling or redundant window phrase")
                score -= 0.25

        # Warnings for weak language
        if re.search(r"\b(maybe|possibly|perhaps|might|could be|some say)\b", headline, re.I):
            warnings.append("Headline uses weak hedge words")

        score = max(0.0, min(1.0, score))
        passed = len(failures) == 0

        return {
            "passed": passed,
            "score": round(score, 4),
            "failures": failures,
            "warnings": warnings,
        }
