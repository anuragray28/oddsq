# PMN deterministic topic clustering.
# Maps market text into stable cluster keys.

import re
from typing import Any

CLUSTER_RULES = [
    ("commodities:oil", ["wti", "crude", "oil", "brent", "petroleum"]),
    ("commodities:gold", ["gold", "silver", "precious metal"]),
    ("commodities:gas", ["natural gas", "lng"]),
    ("geo:iran-peace", ["us-iran permanent peace", "us-iran peace", "iran peace deal"]),
    ("geo:hormuz", ["hormuz", "strait of hormuz"]),
    ("geo:iran", ["iran", "ceasefire", "airspace"]),
    ("geo:israel-hezbollah", ["israel x hezbollah", "israel-hezbollah", "hezbollah peace"]),
    ("politics:russia-succession", ["putin out", "president of russia", "kremlin"]),
    ("politics:colombia-election", ["colombian presidential", "colombia election"]),
    ("politics:seoul-mayor", ["seoul mayoral", "oh se-hoon", "chong won-oh"]),
    ("politics:indonesia-legal-risk", ["joko widodo"]),
    ("politics:uk-by-election", ["makerfield by-election", "rebecca shepherd"]),
    ("macro:fed", ["fed", "fomc", "rate cut", "rate hike", "inflation", "cpi"]),
    ("politics:trump", ["trump"]),
    ("crypto:bitcoin", ["bitcoin", "btc"]),
    ("crypto:ethereum", ["ethereum", "eth"]),
    ("tech:ai", ["openai", "anthropic", "nvidia", "artificial intelligence"]),
]


def cluster_key(text: str, category: str | None = None) -> str:
    raw = (str(text or "") + " " + str(category or "")).lower()
    for key, keywords in CLUSTER_RULES:
        if any(_contains_keyword(raw, kw) for kw in keywords):
            return key
    if any(w in raw for w in [
        "nba", "nhl", "mlb", "ufc", "soccer", "football", "game", "match",
        "winner", "spread", "moneyline", "world cup", "golden glove",
        "golden ball", "ballon d'or",
    ]):
        return "sports"
    if any(w in raw for w in ["spencer pratt", "celebrity", "kiss", "elon tweet", "weird"]):
        return "weird"
    words = raw.split()
    return "misc:" + "-".join(words[:3]) if words else "misc:unknown"


def _contains_keyword(text: str, keyword: str) -> bool:
    """Match named entities as tokens, not accidental word fragments."""
    value = str(keyword or "").strip().lower()
    if not value:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(value)}(?![a-z0-9])", text))
