"""Style constants and writing rules for PMN reporter output."""

from __future__ import annotations

TONE: str = "financial news, concise, specific"

GOOD_HEADLINE_PATTERNS: list[str] = [
    "Hormuz traffic normalization priced at 34% on $2.1M flow",
    "Putin exit by 2027 priced at 12%",
    "US-Iran peace deal odds fall 8 points to 18%",
    "Colombia election market gives Petro 61%",
    "Crude oil $85 tail risk priced at 22% by Wednesday",
]

BAD_HEADLINE_PATTERNS: list[str] = [
    "Traders price a juicy board opening (insiders know)",
    "Market-implied probability is not certainty — caused by unknown factors",
    "This will happen because of secret sources say",
    "PMN is flagging narrative intel for your attention",
]

MUST_INCLUDE_FIELDS: list[str] = ["probability", "volume"]

MUST_NOT_CLAIM: list[str] = [
    "insider information",
    "certain outcome",
    "caused by",
]

AVOID_PHRASES: list[str] = [
    "traders price a",
    "board opens",
    "narrative intel",
    "juicy",
    "pmn is flagging",
    "insiders know",
    "market-implied probability is not certainty",
    "market implied probability is not certainty",
]
