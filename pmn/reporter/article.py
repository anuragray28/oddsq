"""Premium article packet builder for PMN story pages.

Builds structured editorial sections for Top Story and Biggest Belief Shifts.
Deterministic, no LLM. Keeps the story page payload rich enough that the
frontend can render a premium intelligence memo without backend help.
"""

from __future__ import annotations

import re
import sqlite3
import os
from typing import Any

from ..research.cache import fetch_research_context, get_research_context, store_research_context
from ..media.manual_images import apply_manual_image
from ..media.source_images import apply_source_image
from ..storage.db import utc_now

_RESEARCH_FETCH_COUNT = 0
_RELATED_MARKETS_CACHE: dict[tuple[str, str], list[dict[str, Any]]] = {}


def _money(value: float | int | None) -> str:
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return "n/a"
    if n >= 1_000_000_000:
        return f"${n / 1_000_000_000:.1f}B"
    if n >= 1_000_000:
        return f"${n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"${n / 1_000:.0f}K"
    return f"${n:.0f}"


def _prob_display(value: float | None) -> str:
    return f"{value:.0f}%" if value is not None else "N/A"


def _event_phrase(question: str | None) -> str:
    text = re.sub(r"\s+", " ", str(question or "").strip())
    text = re.sub(r"\?+$", "", text).strip()
    lower = text.lower()
    if lower.startswith("will "):
        subject = text[5:].strip()
        subject = re.sub(r"\bwin\b", "winning", subject, count=1, flags=re.I)
        subject = re.sub(r"\bbe\b", "being", subject, count=1, flags=re.I)
        return subject
    return text


def _clean_question(value: str | None) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    text = re.sub(r"\?+$", "", text).strip()
    return text


def _normalized_signal(story: dict[str, Any], signal: dict[str, Any]) -> dict[str, Any]:
    """Allow article packets to be built from either signal rows or story rows."""
    out = dict(signal or {})
    fallbacks = {
        "current_probability": ("probability",),
        "previous_probability": ("previousProbability",),
        "delta_points": ("deltaPoints",),
        "volume_24h": ("volumeRaw",),
        "source_url": ("sourceUrl", "url"),
        "trigger_type": ("triggerType",),
        "cluster_key": ("clusterKey",),
        "event_slug": ("eventSlug", "slug"),
        "market_id": ("marketId",),
    }
    for key, aliases in fallbacks.items():
        if out.get(key) is not None:
            continue
        for alias in aliases:
            if out.get(alias) is not None:
                out[key] = out.get(alias)
                break
        if out.get(key) is None and story.get(key) is not None:
            out[key] = story.get(key)
        if out.get(key) is None:
            for alias in aliases:
                if story.get(alias) is not None:
                    out[key] = story.get(alias)
                    break
    for key in ("question", "category", "window"):
        if out.get(key) is None and story.get(key) is not None:
            out[key] = story.get(key)
    return out


def _build_lede(signal: dict[str, Any]) -> str:
    """One strong paragraph: what changed and why the reader should care."""
    question = _clean_question(signal.get("question"))
    event = _event_phrase(question)
    prob = signal.get("current_probability")
    prev = signal.get("previous_probability")
    delta = signal.get("delta_points") or 0
    window = signal.get("window", "")
    volume = signal.get("volume_24h")
    direction = "rose" if delta > 0 else "fell" if delta < 0 else "shifted"

    sentences = []
    if prev is not None and prob is not None and abs(delta) > 0:
        sentences.append(
            f"{event} {direction} from {_prob_display(prev)} to {_prob_display(prob)} over the {window} window."
        )
    elif prob is not None:
        sentences.append(f"{event} is currently priced at {_prob_display(prob)}.")
    else:
        sentences.append(f"{event} is drawing new prediction-market attention.")

    if volume:
        sentences.append(f"{_money(volume)} in 24-hour volume underpins the repricing.")

    return " ".join(sentences)


def _build_what_moved(signal: dict[str, Any]) -> str:
    """Plain-English explanation of the exact contract and branch."""
    question = _clean_question(signal.get("question"))
    prob = signal.get("current_probability")
    prev = signal.get("previous_probability")
    delta = signal.get("delta_points") or 0
    window = signal.get("window", "")
    direction = "higher" if delta > 0 else "lower" if delta < 0 else ""

    parts = [f"The market asks: \"{question}.\""]
    if prev is not None and prob is not None and abs(delta) > 0:
        parts.append(
            f"Over the {window} window, traders repriced the outcome "
            f"from {_prob_display(prev)} to {_prob_display(prob)}, "
            f"a {abs(delta):.0f}-point move {direction}."
        )
    elif prob is not None:
        parts.append(f"The current market-implied probability is {_prob_display(prob)}.")
    return " ".join(parts)


def _build_why_it_matters(signal: dict[str, Any]) -> str:
    """Real-world narrative context."""
    question = _clean_question(signal.get("question"))
    lower = question.lower()
    category = str(signal.get("category") or "").upper()

    if "iran" in lower and "peace" in lower:
        return "A low price signals traders still see a rapid diplomatic breakthrough as a long shot."
    if "hormuz" in lower:
        return "Shipping-risk contracts are a direct read on whether regional tension is expected to disrupt trade routes."
    if "putin" in lower or "russia" in lower:
        return "Political-continuity markets turn leadership-risk rumors into a visible price."
    if "colombian presidential" in lower:
        return "Election pricing is concentrating around an early favorite before conventional polling has a stable consensus."
    if "seoul mayoral" in lower:
        return "Local-election markets are assigning odds before the race becomes a broader national story."
    if "crude oil" in lower or "oil" in lower:
        return "Oil-tail contracts translate geopolitical and supply fears into a single risk price."
    if "hezbollah" in lower:
        return "Cross-border peace markets remain long-shot, but liquid attention can expose changing expectations early."
    if "ipo" in lower:
        return "IPO timing markets reflect real capital-market expectations around listing windows and valuation appetite."
    if "fed" in lower or "rate" in lower:
        return "Fed-policy markets price the gap between official guidance and what traders with money at stake actually believe."
    if category == "POLITICS":
        return "Political markets are useful because they price deadlines and candidates before narratives settle."
    if category in {"MACRO", "CRYPTO"}:
        return "Market-implied odds can reveal changing expectations around prices, policy, and liquidity-sensitive events."
    if category == "TECH":
        return "Tech contracts can show whether a product, policy, or company narrative is strengthening before broader market consensus settles."
    event = _event_phrase(question)
    if event and event.lower() != "this market":
        return f"The contract turns {event} into an observable price, making it easier to see whether real money is moving before the story reaches consensus coverage."
    return "The contract converts a public uncertainty into observable odds, so PMN can separate genuine repricing from noise."

def _build_market_context(signal: dict[str, Any]) -> str:
    """How to read this as market-implied probability, not certainty."""
    delta = signal.get("delta_points") or 0
    window = signal.get("window", "")
    volume = signal.get("volume_window")
    if volume is None:
        volume = signal.get("relevant_volume")
    if volume is None:
        volume = signal.get("volume_24h")
    abs_delta = abs(delta)

    character = "a sudden shock"
    if window in {"30d", "21d", "15d", "10d", "7d"}:
        character = "a sustained repricing"
    elif window in {"3d", "24h", "12h"}:
        character = "a developing move"
    elif window in {"1h", "3h", "4h", "6h"}:
        character = "a fast repricing"
    if signal.get("trigger_type") == "reversal":
        character = "a reversal"

    parts = [
        f"This is {character} over the {window} window. "
        f"The number you see is not a forecast — it is the price at which traders are willing to buy and sell risk right now."
    ]
    volume_label = window or "reported"
    parts.append(
        f"Recorded {volume_label} volume is {_money(volume) if volume else 'unavailable'}; "
        "volume measures activity, not the cause of the move."
    )

    if abs_delta >= 20:
        parts.append("The move is large in percentage-point terms; this record establishes the repricing, not its cause.")
    elif abs_delta >= 10:
        parts.append("The double-digit change is material in this window; no cause is inferred without external evidence.")
    elif abs_delta >= 5:
        parts.append("The movement clears the configured publication threshold; its direction and size are the verified facts.")
    return " ".join(parts)


def _build_pmn_read(signal: dict[str, Any]) -> str:
    """Careful PMN interpretation."""
    prob = signal.get("current_probability")
    question = _clean_question(signal.get("question"))
    if prob is not None and prob >= 80:
        return (
            f"PMN reads the move as strong pricing conviction around {question}, not as certainty. "
            "The useful read is that traders are clustering near one side of the contract while the real-world event can still change."
        )
    if prob is not None and prob <= 20:
        return (
            f"PMN reads the move as market skepticism around {question}, not as impossibility. "
            "Low-probability contracts still matter when the timing, volume, or outside catalyst starts to shift."
        )
    return (
        f"PMN reads the move as a live signal and pressure point around {question}. "
        "The probability, visible volume, and time window together say more than the direction alone."
    )


def _research_query(signal: dict[str, Any]) -> str:
    question = _clean_question(signal.get("question"))
    event = _event_phrase(question)
    category = str(signal.get("category") or "").lower()
    words = [
        word for word in re.split(r"[^A-Za-z0-9$]+", event)
        if len(word) > 2 and word.lower() not in {
            "will", "the", "and", "for", "before", "after", "with", "from", "that", "this", "market",
            "odds", "probability", "2025", "2026", "2027", "2028", "december", "january",
        }
    ]
    compact = " ".join(words[:8])
    lower = question.lower()
    if "fdv" in lower or "token" in lower or "airdrop" in lower:
        return f"{compact} crypto news"
    if "fight" in lower or "ufc" in lower:
        return f"{compact} UFC news"
    if category in {"politics", "world"}:
        return f"{compact} latest news"
    if category in {"tech", "macro", "crypto"}:
        return f"{compact} market news"
    return compact or question


def _research_queries(signal: dict[str, Any]) -> list[str]:
    """Return a small ordered query set for niche stories.

    The first query stays narrow. Later queries widen only enough to find real
    coverage for the neutral story brief without turning the research step into
    a noisy web crawl.
    """
    question = _clean_question(signal.get("question"))
    primary = _research_query(signal)
    lower = question.lower()
    words = [
        word for word in re.split(r"[^A-Za-z0-9$]+", question)
        if len(word) > 2 and word.lower() not in {
            "will", "the", "and", "for", "before", "after", "with", "from", "that", "this",
            "above", "below", "over", "under", "one", "day", "days", "year", "years",
            "2025", "2026", "2027", "2028", "december", "january",
        }
    ]
    compact = " ".join(words[:8])
    queries = [primary]
    if "fdv" in lower or "token" in lower or "airdrop" in lower:
        token_name = words[0] if words else compact
        queries.extend([
            f"{token_name} token FDV launch crypto",
            f"{token_name} token launch crypto",
            f"{compact} crypto",
            f"{compact} token launch",
        ])
    elif "fight" in lower or "ufc" in lower:
        queries.extend([
            f"{compact} fight news",
            f"{compact} UFC",
            f"{compact} MMA",
        ])
    else:
        queries.extend([
            f"{compact} latest",
            f"{compact} news",
        ])
    out: list[str] = []
    seen: set[str] = set()
    for query in queries:
        query = re.sub(r"\s+", " ", str(query or "").strip())
        key = query.lower()
        if query and key not in seen:
            out.append(query)
            seen.add(key)
    return out[:4]


def _article_sentence(value: Any, source: Any = None) -> str:
    text = _clean_question(str(value or ""))
    source_text = _clean_question(str(source or ""))
    if source_text:
        text = re.sub(rf"\s+-?\s*{re.escape(source_text)}\s*$", "", text, flags=re.I)
    known_sources = (
        "Google News", "Yahoo News", "Yahoo Finance", "Reuters", "Bloomberg", "CNBC", "BBC", "CBS News", "NBC News",
        "ABC News", "AP News", "The Associated Press", "The New York Times", "Politico", "Axios", "TechCrunch",
        "Haaretz", "KING5.com", "Cryptonews.net",
    )
    for name in known_sources:
        text = re.sub(rf"\s+-?\s*{re.escape(name)}\s*$", "", text, flags=re.I)
    text = re.sub(r"\b(Google News|Yahoo News)\b", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" .;:-")
    return text


def _bet_clause(question: str) -> str:
    q = _clean_question(question).rstrip("?")
    if match := re.match(r"Will\s+(.+?)\s+be(?:come)?\s+(.+)$", q, flags=re.I):
        return f"{match.group(1).strip()} will be {match.group(2).strip()}"
    if match := re.match(r"Will\s+(.+?)\s+IPO\b(.*)$", q, flags=re.I):
        return f"{match.group(1).strip()} will IPO{match.group(2)}".strip()
    if match := re.match(r"Will\s+(.+?)\s+fully reusable\b(.*)$", q, flags=re.I):
        return f"{match.group(1).strip()} will be fully reusable{match.group(2)}".strip()
    if match := re.match(r"Will\s+(.+?)\s+(sell|pardon|strike|visit|win|dip|hit|reach|launch|enact|invade|sign|approve|raise|cut)\b(.*)$", q, flags=re.I):
        return f"{match.group(1).strip()} will {match.group(2).lower()}{match.group(3)}".strip()
    if match := re.match(r"Will\s+(.+)$", q, flags=re.I):
        return match.group(1).strip()
    if match := re.match(r"(.+?)\s+being\s+(.+)$", q, flags=re.I):
        return f"{match.group(1).strip()} will be {match.group(2).strip()}"
    if match := re.match(r"(.+?)\s+fully reusable\b(.*)$", q, flags=re.I):
        return f"{match.group(1).strip()} will be fully reusable{match.group(2)}".strip()
    if match := re.match(r"U\.S\.\s+enacts\s+(.+)$", q, flags=re.I):
        return f"the U.S. will enact {match.group(1).strip()}"
    if match := re.match(r"US-Iran nuclear deal\s+(.+)$", q, flags=re.I):
        return f"a US-Iran nuclear deal happens {match.group(1).strip()}"
    return _event_phrase(q)


def _article_theme(signal: dict[str, Any], combined_lower: str) -> str:
    question_lower = _clean_question(signal.get("question")).lower()
    # Category order matters: geopolitical "deal" stories must not inherit
    # company/valuation language just because the word deal appears.
    if any(word in question_lower for word in ("iran", "israel", "china", "russia", "ukraine", "taiwan", "war", "strike", "ceasefire", "nuclear", "hormuz")):
        return "official positioning, escalation risk, coalition pressure, and the next diplomatic or security catalyst"
    if any(word in combined_lower for word in ("election", "primary", "governor", "senate", "mayor", "presidential", "prime minister")):
        return "candidate positioning, coalition math, campaign timing, and the next electoral catalyst"
    if any(word in combined_lower for word in ("bitcoin", "ethereum", "btc", "eth", "solana", "xrp", "crypto")):
        return "price levels, risk appetite, liquidity, and the next crypto-market catalyst"
    if any(word in combined_lower for word in ("ipo", "market cap", "acquisition", "valuation")):
        return "listing timing, valuation expectations, investor appetite, and company-specific catalysts"
    if any(word in combined_lower for word in ("fed", "rate", "treasury", "inflation", "yield")):
        return "policy expectations, yield moves, inflation data, and the next macro catalyst"
    return "the real-world event behind the contract and the timing of the next public catalyst"


def _research_brief(signal: dict[str, Any], external_context: list[dict[str, Any]]) -> str:
    if not external_context:
        return ""
    question = _clean_question(signal.get("question"))
    bet = _bet_clause(question)
    snippets: list[str] = []
    for item in external_context[:5]:
        source = item.get("source")
        title = _article_sentence(item.get("title"), source)
        summary = _article_sentence(item.get("summary") or item.get("description") or item.get("snippet"), source)
        candidate = summary if summary and summary.lower() not in title.lower() else title
        if candidate and candidate.lower() not in {s.lower() for s in snippets}:
            snippets.append(candidate)
    if not snippets:
        return ""
    combined_lower = f"{question} {' '.join(snippets)}".lower()
    theme = _article_theme(signal, combined_lower)
    clipped = [s.rstrip(".") for s in snippets[:3] if s]
    article_summary = "; ".join(clipped)
    if len(article_summary) > 420:
        article_summary = article_summary[:417].rsplit(" ", 1)[0] + "..."
    return (
        f"The bet is whether {bet}. "
        f"The linked coverage is about {theme}: {article_summary}. "
        f"For the prediction market, that outside context matters only because traders are pricing the contract at the same time; "
        f"the market move is the signal, while the articles explain the public backdrop around {question}."
    )


def _research_fetch_allowed() -> bool:
    global _RESEARCH_FETCH_COUNT
    if os.environ.get("PMN_RESEARCH_FETCH", "").lower() not in {"1", "true", "yes"}:
        return False
    try:
        max_fetches = int(os.environ.get("PMN_RESEARCH_MAX_FETCHES", "32"))
    except ValueError:
        max_fetches = 32
    if _RESEARCH_FETCH_COUNT >= max_fetches:
        return False
    _RESEARCH_FETCH_COUNT += 1
    return True


def _resolved_source_url(signal: dict[str, Any], story: dict[str, Any]) -> str:
    for key in ("url", "source_url", "sourceUrl"):
        value = signal.get(key) or story.get(key)
        url = str(value or "").strip()
        if url.startswith("http://") or url.startswith("https://"):
            return url
    for key in ("event_slug", "eventSlug", "slug"):
        value = signal.get(key) or story.get(key)
        slug = str(value or "").strip()
        if slug and not slug.startswith("http"):
            if slug.startswith("poly-"):
                slug = slug[5:]
            return f"https://polymarket.com/event/{slug}"
    return ""


def _cluster_terms(cluster_key: str | None, category: str | None) -> list[str]:
    text = " ".join(part for part in [str(cluster_key or ""), str(category or "")] if part).lower()
    tokens = [
        token for token in re.split(r"[^a-z0-9$]+", text)
        if len(token) >= 4 and token not in {
            "core", "world", "tech", "macro", "crypto", "politics", "finance",
            "sports", "culture", "event", "market", "story", "price", "odds",
        }
    ]
    out: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if token not in seen:
            out.append(token)
            seen.add(token)
    return out[:6]


def _build_related_markets(
    conn: sqlite3.Connection | None,
    cluster_key: str | None,
    category: str | None,
    exclude_market_id: str | None,
) -> list[dict[str, Any]]:
    """Return up to 5 related markets from the same cluster."""
    if not conn or not cluster_key:
        return []
    category_text = str(category or "").strip()
    cache_key = (cluster_key.lower(), category_text.lower())
    cached = _RELATED_MARKETS_CACHE.get(cache_key)
    if cached is not None:
        return [row for row in cached if row.get("market_id") != exclude_market_id][:5]
    try:
        params: list[Any] = []
        where = ["m.status = 'active'"]
        if category_text:
            where.append("lower(COALESCE(m.category, '')) = ?")
            params.append(category_text.lower())

        rows = conn.execute(
            """
            SELECT m.market_id, m.question, m.category,
                   current.probability, current.volume_24h
            FROM markets m
            LEFT JOIN market_current_state current ON current.market_id = m.market_id
            WHERE """
            + " AND ".join(where) +
            """
            ORDER BY COALESCE(current.volume_24h, 0) DESC,
                     COALESCE(current.probability, 0) DESC
            LIMIT 80
            """
        , params).fetchall()
        terms = _cluster_terms(cluster_key, category_text)
        related: list[dict[str, Any]] = []
        for r in rows:
            haystack = " ".join([
                str(r["question"] or ""),
                str(r["category"] or ""),
            ]).lower()
            if terms and not any(term in haystack for term in terms):
                continue
            related.append({
                "market_id": r["market_id"],
                "question": r["question"],
                "probability": r["probability"],
                "volume_24h": r["volume_24h"],
            })
            if len(related) >= 12:
                break
        _RELATED_MARKETS_CACHE[cache_key] = related
        return [row for row in related if row.get("market_id") != exclude_market_id][:5]
    except Exception:
        return []


def _move_word(delta: Any) -> str:
    try:
        value = float(delta or 0)
    except (TypeError, ValueError):
        value = 0.0
    magnitude = abs(value)
    if value > 0:
        return "surge" if magnitude >= 25 else "jump" if magnitude >= 10 else "rise"
    return "collapse" if magnitude >= 25 else "slide" if magnitude >= 10 else "fall"


def _move_phrase(signal: dict[str, Any]) -> str:
    prev = signal.get("previous_probability")
    prob = signal.get("current_probability")
    try:
        prev_text = _prob_display(float(prev))
        prob_text = _prob_display(float(prob))
    except (TypeError, ValueError):
        try:
            prob_text = _prob_display(float(prob))
        except (TypeError, ValueError):
            return ""
        return f"to {prob_text}"
    return f"from {prev_text} to {prob_text}"


def _component_headline(base: str, move: str, signal: dict[str, Any]) -> str:
    base = re.sub(r"\bnuclear-deal\b", "nuclear deal", str(base or "Market odds"), flags=re.I).strip()
    phrase = _move_phrase(signal)
    return f"{base} {move} {phrase}".replace("  ", " ").strip() if phrase else f"{base} {move}".strip()


def _context_first_headline(signal: dict[str, Any], external_context: list[dict[str, Any]]) -> str:
    """Build a headline after research/context is known.

    This is the deterministic fallback for the owner's Hermes-first rule:
    understand the contract and surrounding context before finalizing the public
    headline. A real Hermes call can replace this later, but the ordering remains.
    """
    question = _clean_question(signal.get("question"))
    lower = question.lower()
    move = _move_word(signal.get("delta_points"))
    if "fed" in lower and ("rate" in lower or "policy" in lower):
        if "hike" in lower or "raise" in lower:
            return _component_headline("Fed rate-hike odds", move, signal)
        if "cut" in lower:
            return _component_headline("Fed rate-cut odds", move, signal)
        return _component_headline("Fed policy-rate odds", move, signal)
    if "iran" in lower and "nuclear" in lower:
        return _component_headline("US-Iran nuclear deal odds", move, signal)
    if "iran" in lower and ("invade" in lower or "invasion" in lower):
        return _component_headline("U.S. invasion of Iran odds", move, signal)
    if "openai" in lower and "not ipo" in lower:
        return _component_headline("OpenAI no-IPO odds", move, signal)
    if "openai" in lower and "ipo" in lower:
        if "market cap" in lower or "$" in lower:
            return _component_headline("OpenAI IPO valuation odds", move, signal)
        return _component_headline("OpenAI IPO odds", move, signal)
    if "spacex" in lower and "ipo" in lower:
        return _component_headline("SpaceX IPO valuation odds", move, signal)
    if "bitcoin" in lower or "btc" in lower:
        target = re.search(r"\$[0-9][0-9,]*(?:\.\d+)?[KkMmBb]?", question)
        if any(word in lower for word in ("dip", "below", "under")):
            return _component_headline(f"BTC {target.group(0) if target else ''} downside risk", move, signal)
        return _component_headline(f"BTC {target.group(0) if target else ''} upside odds", move, signal)
    if "ethereum" in lower or re.search(r"\beth\b", lower):
        target = re.search(r"\$[0-9][0-9,]*(?:\.\d+)?[KkMmBb]?", question)
        if any(word in lower for word in ("dip", "below", "under")):
            return _component_headline(f"ETH {target.group(0) if target else ''} downside risk", move, signal)
        return _component_headline(f"ETH {target.group(0) if target else ''} upside odds", move, signal)
    if match := re.match(r"Will\s+(.+?)\s+win the\s+20\d{2}\s+(.+? Governor)\s+((?:Democratic|Republican)\s+)?primary election", question, re.I):
        subject = match.group(1).strip()
        race = match.group(2).strip().replace("Governor", "governor")
        party = (match.group(3) or "").strip()
        return _component_headline(f"{subject} {race} {party} primary odds", move, signal)
    if match := re.match(r"Will\s+(.+?)\s+visit\s+(.+?)\s+in\b", question, re.I):
        return _component_headline(f"{match.group(1).strip()} {match.group(2).strip()} visit odds", move, signal)
    event = _event_phrase(question)
    words = [w for w in re.split(r"\s+", event) if w.lower() not in {"the", "a", "an", "by", "before", "after", "in", "on"}]
    return _component_headline(f"{' '.join(words[:5]) or 'Market'} odds", move, signal)


def _headline_is_editorially_ready(value: Any) -> bool:
    """Keep a validated writer headline instead of overwriting it mechanically."""
    headline = re.sub(r"\s+", " ", str(value or "")).strip()
    words = headline.rstrip("?.").split()
    lower = headline.lower()
    if not headline or headline.endswith("?") or re.match(r"^will\b", headline, flags=re.I):
        return False
    if len(words) < 7 or len(words) > 17 or len(headline) > 115:
        return False
    if any(phrase in lower for phrase in (
        "draws fresh prediction-market interest",
        "shifts on prediction-market repricing",
        "reprices on prediction markets",
    )):
        return False
    return not bool(re.search(r"\bodds?\s+(?:jump|jumps|surge|surges|collapse|collapses|fall|falls|slide|slides)\b", lower))


def apply_article_context_editorial_pass(story: dict[str, Any], article: dict[str, Any]) -> dict[str, Any]:
    """OddsQ no longer builds article sections. Return the story unchanged."""
    return dict(story)


def build_article_sections(
    story: dict[str, Any],
    signal: dict[str, Any],
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """OddsQ no longer builds article sections."""
    return {}
