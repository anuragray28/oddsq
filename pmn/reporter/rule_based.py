"""Deterministic story generation from signals.

No LLM. Templates keyed by trigger_type + category.
"""

import math
import re
from typing import Any

from ..editorial.movement_policy import canonical_window
from ..storage.db import make_id, utc_now
from .schema import Story, SocialDraft


def _clean_question(value: str | None) -> str:
    """Normalize raw market questions before they become PMN copy."""
    text = re.sub(r"\s+", " ", str(value or "").strip())
    text = re.sub(r"\?+$", "", text).strip()
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


def _event_phrase(question: str | None) -> str:
    """Convert common question grammar into a readable event phrase."""
    text = _clean_question(question)
    lower = text.lower()
    if lower.startswith("will "):
        subject = text[5:].strip()
        subject = re.sub(r"\bwin\b", "winning", subject, count=1, flags=re.I)
        subject = re.sub(r"\bbe\b", "being", subject, count=1, flags=re.I)
        subject = re.sub(r"\bclose\b", "closing", subject, count=1, flags=re.I)
        subject = re.sub(r"\bcontinue\b", "continuing", subject, count=1, flags=re.I)
        subject = re.sub(r"\bhold\b", "holding", subject, count=1, flags=re.I)
        return subject
    return text


def _whole_number(value: float | int) -> int:
    """Match the browser's positive-value Math.round presentation."""
    return int(math.floor(float(value) + 0.5))


def _prob_display(value: float | None) -> str:
    return f"{_whole_number(value)}%" if value is not None else "N/A"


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


def _source_name(sig: dict[str, Any]) -> str:
    return str(sig.get("source") or "prediction markets").replace("POLYMARKET", "Polymarket")


def _caveat(probability: float | None) -> str:
    """Standard PMN probability caveat."""
    if probability is None:
        return "Market-implied probability is not certainty."
    return (
        f"The source market currently implies {_whole_number(probability)}%. "
        "Market-implied probability is not certainty -- conditions can change quickly."
    )


def _headline_event(event: str) -> str:
    """Small cleanup pass for headline subjects."""
    event = re.sub(r"\bpermanent peace deal\b", "peace deal", event, flags=re.I)
    event = re.sub(r"\btraffic returns to normal\b", "traffic normalization", event, flags=re.I)
    event = re.sub(r"\bout as President of Russia\b", "exit from the Kremlin", event, flags=re.I)
    return event.strip()


def _headline_subject(question: str | None) -> str:
    """Return a compact, declarative subject for a no-LLM headline.

    The fallback is deliberately conservative: it explains the subject and
    outcome without repeating a raw Polymarket question or pretending to know
    why a price moved. The probability pair belongs in the rendered metrics,
    subtitle, and body rather than consuming card headline space.
    """
    text = _clean_question(question)
    lower = text.lower()

    # High-frequency editorial subjects deserve stable, readable labels.
    if "mitch mcconnell" in lower and any(word in lower for word in ("resign", "retire", "step down")):
        return "Mitch McConnell resignation"
    if "mamdan" in lower and "rent" in lower:
        return "Mamdani rent-freeze"
    if "toy story 5" in lower and any(word in lower for word in ("grossing", "box office", "box-office")):
        return "Toy Story 5 box-office lead"
    if "spider-man" in lower and any(word in lower for word in ("grossing", "box office", "box-office")):
        return "Spider-Man box-office lead"
    if "iran" in lower and "nuclear" in lower:
        return "US-Iran nuclear deal"
    if "iran" in lower and any(word in lower for word in ("invade", "invasion")):
        return "US-Iran invasion risk"
    if "openai" in lower and "not ipo" in lower:
        return "OpenAI no-IPO outcome"
    if "openai" in lower and "ipo" in lower:
        return "OpenAI IPO outlook"
    if "spacex" in lower and "ipo" in lower:
        return "SpaceX IPO valuation"
    if "bitcoin" in lower or re.search(r"\bbtc\b", lower):
        return "Bitcoin price target"
    if "ethereum" in lower or re.search(r"\beth\b", lower):
        return "Ethereum price target"
    if (
        re.search(r"\b(gold|xau)\b", lower)
        and any(term in lower for term in ("price", "$", "ounce", "per oz", "xau"))
        and not any(term in lower for term in ("gold card", "golden ball", "gold medal"))
    ):
        return "Gold price target"
    if "wti" in lower or "crude oil" in lower:
        return "WTI oil price"
    if "s&p 500" in lower or "sp 500" in lower or "spx" in lower:
        return "S&P 500 target"
    if "strait of hormuz" in lower and "average daily transits" in lower:
        band = re.search(
            r"\bbetween\s+([\d,.]+)\s+and\s+([\d,.]+)\s+average daily transits\b",
            text,
            flags=re.I,
        )
        if band:
            return f"Hormuz {band.group(1)}-{band.group(2)} daily transits"

    # Common live-market question forms need noun phrases, not truncated verb
    # clauses. These labels are reused by cards, the ticker, and Telegram.
    if re.search(r"\bhighest temperature\b", lower):
        city = re.search(r"\bin\s+([A-Za-z .'-]+?)\s+on\b", text, flags=re.I)
        temperature = re.search(r"\bbe\s+([^?]+)$", text, flags=re.I)
        if city and temperature:
            return f"{city.group(1).strip()} {temperature.group(1).strip()} temperature"
    if "missed penalties" in lower and "world cup" in lower:
        count = re.search(r"\b(\d+\+?)\s+missed penalties", text, flags=re.I)
        return f"World Cup {count.group(1) if count else ''}-penalty threshold".replace("  ", " ")
    if "military action" in lower and "gulf state" in lower:
        return "Iran-Gulf military action"
    if "diplomatic meeting" in lower and "iran" in lower:
        return "US-Iran diplomatic meeting"
    if "announce" in lower and "blockade" in lower and "iran" in lower:
        return "US blockade of Iran"
    if "announce withdrawal" in lower and "mou" in lower:
        actor = "Iran" if "iran" in lower else "US" if re.search(r"\b(?:the )?u\.?s\.?\b", lower) else "Diplomatic"
        return f"{actor} MOU withdrawal"
    if "fed" in lower and "increase interest rates" in lower:
        return "Fed rate hike"
    if "fed" in lower and ("no change" in lower or "pause" in lower):
        return "Fed rate hold"
    if "elon musk" in lower and ("tweets" in lower or "# of" in lower):
        band = re.search(r"\b(\d+\s*[-–]\s*\d+)\b", text)
        return f"Elon Musk {band.group(1) if band else ''} post range".replace("  ", " ")

    # Match markets need both competitors. The generic six-word limiter used to
    # cut long tournament prefixes at the word "vs", producing headlines such
    # as "Lepchenko vs outlook...". Strip the competition prefix and preserve
    # compact names from both sides instead.
    matchup = re.split(r"\s+vs\.?\s+", text, maxsplit=1, flags=re.I)
    if len(matchup) == 2:
        left, right = matchup
        left = left.rsplit(":", 1)[-1].strip()
        right = re.split(r"\s+(?:\||—|-)\s+", right, maxsplit=1)[0].strip()
        left_words = [word for word in left.split() if word][-3:]
        right_words = [word for word in right.split() if word][:3]
        if left_words and right_words:
            return f"{' '.join(left_words)} vs {' '.join(right_words)}"

    match = re.match(r"Will\s+(.+?)\s+(?:resign|retire|step down)\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} resignation"
    match = re.match(r"Will\s+(.+?)\s+be the top grossing (?:movie|film)\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} box-office lead"
    match = re.match(r"Will\s+(.+?)\s+be the next\s+(.+?)(?:\s+in\s+\d{4}|\s+by\s+|$)", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} {match.group(2).strip()}"
    match = re.match(r"Will\s+(.+?)\s+be (?:the )?(?:Democratic|Republican) nominee\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} nomination"
    match = re.match(r"Will\s+(.+?)\s+win\b.*\bGolden Ball\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} Golden Ball"
    match = re.match(r"Will\s+(.+?)\s+be eliminated in the semifinals\b.*\bWorld Cup\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} World Cup semifinal exit"
    match = re.match(r"Will\s+(.+?)\s+be the top goalscorer\b.*\bWorld Cup\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} World Cup scoring lead"
    match = re.match(r"Will\s+(.+?)\s+reach\b.*\bWorld Cup\s+final\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} World Cup final"
    match = re.match(r"Will\s+(.+?)\s+perform\b.*\bWorld Cup\b.*\bFinal\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} World Cup performance"
    match = re.match(r"Will\s+(.+?)\s+win\b.*\bWorld Cup\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} World Cup title"
    match = re.match(r"Will\s+(.+?)\s+be the National Rally.*candidate\b", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} National Rally nomination"
    match = re.match(r"Will\s+(.+?)\s+win the\s+(.+?)(?:\s+in\s+\d{4}|\s+by\s+|$)", text, flags=re.I)
    if match:
        return f"{match.group(1).strip()} {match.group(2).strip()}"

    event = _headline_event(_event_phrase(text))
    # Remove deadline grammar because timing is rendered separately.
    event = re.split(r"\s+(?:by|before|after|during|in)\s+", event, maxsplit=1, flags=re.I)[0]
    words = [word for word in re.split(r"\s+", event) if word]
    return " ".join(words[:6]) or "Market outcome"


def _headline_time_label(window: Any) -> str:
    labels = {
        "1h": "one-hour",
        "6h": "six-hour",
        "24h": "24-hour",
        "7d": "week-long",
        "30d": "month-long",
    }
    return labels.get(str(window or "").strip().lower(), "latest")


def _headline_move_verb(delta: Any) -> str:
    try:
        value = float(delta or 0)
    except (TypeError, ValueError):
        value = 0.0
    magnitude = abs(value)
    if value >= 0:
        return "gains ground" if magnitude >= 12 else "strengthens"
    return "loses ground" if magnitude >= 12 else "weakens"


def _factual_odds_verb(delta: Any) -> str:
    """Use compact, magnitude-aware verbs for singular probability copy."""
    try:
        value = float(delta or 0)
    except (TypeError, ValueError):
        value = 0.0
    magnitude = abs(value)
    if value >= 0:
        if magnitude >= 20:
            return "jumps"
        if magnitude >= 12:
            return "climbs"
        return "rises"
    if magnitude >= 20:
        return "drops sharply"
    if magnitude >= 12:
        return "slides"
    return "falls"


def _bounded_words(text: str, limit: int) -> str:
    return " ".join(str(text or "").split()[:limit]).strip()


def _fallback_ticker_subject(subject: str) -> str:
    """Keep a short ticker subject grammatical after hard word limits."""
    words = [word for word in str(subject or "").split() if word]
    leading = {"a", "an", "the", "there", "to", "will"}
    trailing = {"a", "an", "and", "at", "be", "being", "for", "in", "of", "on", "or", "the", "to", "with"}
    while words and words[0].lower().strip(".,:;-") in leading:
        words.pop(0)
    normalized = [word.lower().strip(".,:;-") for word in words]
    if len(words) >= 4 and normalized[-3:] == ["national", "rally", "nomination"]:
        words = [*words[:3], "nomination"]
    else:
        words = words[:4]
    while words and words[-1].lower().strip(".,:;-") in trailing:
        words.pop()
    return " ".join(words) or "Market outcome"


def _fallback_surface_labels(sig: dict[str, Any]) -> tuple[str, str, str]:
    """Build coherent headline/card/ticker fields for provider-free cycles."""
    subject = _bounded_words(_headline_subject(sig.get("question") or sig.get("slug")), 8)
    if sig.get("trigger_type") == "new_high_volume_market":
        headline = f"New {subject} market starts with material early liquidity"
        ticker_subject = _fallback_ticker_subject(subject)
        ticker_words = ticker_subject.split()
        while len(ticker_words) < 2:
            ticker_words.append("market")
        return headline, headline, f"New {' '.join(ticker_words)} opens"

    window = _headline_time_label(sig.get("window"))
    delta = float(sig.get("delta_points") or 0)
    positive = delta >= 0
    window_phrases = {
        "1h": "gains ground" if positive else "loses ground",
        "6h": "strengthens" if positive else "weakens",
        "24h": "firms" if positive else "softens",
        "7d": "builds support" if positive else "gives back support",
        "30d": "gains ground" if positive else "loses ground",
    }
    phrase = window_phrases.get(str(sig.get("window") or "").lower())
    if not phrase:
        phrase = f"strengthens in {window} trading" if positive else f"weakens in {window} trading"
    current = _prob_display(sig.get("current_probability"))
    magnitude = abs(delta)
    if positive:
        move = "rise" if magnitude < 12 else "climb" if magnitude < 25 else "jump"
    else:
        move = "fall" if magnitude < 12 else "slide" if magnitude < 25 else "drop"
    # A fallback still needs the probability that gives the move meaning; a
    # bare verb such as "softens" is not useful to a reader.
    if current != "N/A":
        support = "gains support" if positive else "loses support"
        headline = f"{subject} {support}, now at {current}"
    else:
        headline = f"{subject} {phrase}"
    card = headline

    ticker_subject = _fallback_ticker_subject(subject)
    ticker_delta = float(sig.get("delta_points") or 0)
    ticker_move = "jumps" if ticker_delta >= 20 else "climbs" if ticker_delta >= 12 else "rises"
    if ticker_delta < 0:
        ticker_move = "drops" if abs(ticker_delta) >= 20 else "slides" if abs(ticker_delta) >= 12 else "falls"
    ticker = f"{ticker_subject} {ticker_move}"
    return headline, card, ticker


def _flow_phrase(value: Any) -> str:
    if not value:
        return ""
    return f" on {_money(value)} flow"


def _deadline_phrase(question: str) -> str:
    match = re.search(r"\bby\s+(.+)$", _clean_question(question), flags=re.I)
    return match.group(1).strip() if match else ""


def _context_line(question: str, category: str | None = None) -> str:
    lower = _clean_question(question).lower()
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
    if str(category or "").upper() == "POLITICS":
        return "Political markets are useful because they price deadlines and candidates before narratives settle."
    return "The price is a live read on crowd expectations around a defined future event."


def _new_market_headline(sig: dict[str, Any], event: str) -> str:
    """Specialized newsroom headlines for new liquid boards."""
    question = _clean_question(sig.get("question") or sig.get("slug") or "")
    lower = question.lower()
    prob = _prob_display(sig.get("current_probability"))
    flow = _flow_phrase(sig.get("volume_24h"))
    deadline = _deadline_phrase(question)

    if "us-iran" in lower and "peace deal" in lower:
        when = f" by {deadline}" if deadline else ""
        return f"First read: US-Iran peace deal market opens at {prob}{when}{flow}"

    if "strait of hormuz" in lower and "traffic" in lower:
        when = f" by {deadline}" if deadline else ""
        return f"First read: Hormuz traffic normalization opens at {prob}{when}{flow}"

    if "announces new iran agreement" in lower or "ceasefire extension" in lower:
        when = f" by {deadline}" if deadline else ""
        return f"First read: Iran agreement extension opens at {prob}{when}{flow}"

    if ("israel x hezbollah" in lower or "israel-hezbollah" in lower) and "peace deal" in lower:
        when = f" by {deadline}" if deadline else ""
        return f"First read: Israel-Hezbollah peace deal opens at {prob}{when}{flow}"

    if "putin out" in lower or "president of russia" in lower:
        when = f" by {deadline}" if deadline else " before 2027"
        return f"First read: Putin exit market opens at {prob}{flow}"

    if "u.s. invade iran" in lower or "us invade iran" in lower:
        when = f" by {deadline}" if deadline else ""
        return f"First read: U.S. invasion-of-Iran market opens at {prob}{when}{flow}"

    m = re.search(r"will\s+(.+?)\s+win\s+the\s+(\d{4})\s+colombian presidential election", question, flags=re.I)
    if m:
        return f"First read: Colombia market gives {m.group(1).strip()} {prob}{flow}"

    m = re.search(r"will\s+(.+?)\s+win\s+the\s+(\d{4})\s+seoul mayoral election", question, flags=re.I)
    if m:
        return f"First read: Seoul mayoral market gives {m.group(1).strip()} {prob}{flow}"

    if "joko widodo" in lower and ("arrested" in lower or "charged" in lower):
        when = f" by {deadline}" if deadline else ""
        return f"First read: Joko Widodo legal-risk market opens at {prob}{when}{flow}"

    m = re.search(r"crude oil.*?\$?(\d+)", question, flags=re.I)
    if m:
        when = f" by {deadline}" if deadline else ""
        return f"First read: crude oil ${m.group(1)} tail risk opens at {prob}{when}{flow}"

    m = re.search(r"will\s+(.+?)\s+win\s+the\s+(\d{4})\s+makerfield by-election", question, flags=re.I)
    if m:
        return f"First read: Makerfield market gives {m.group(1).strip()} {prob}{flow}"

    if re.search(r"\belection\b", lower) and "winning" in event.lower():
        return f"First read: {event} opens at {prob}{flow}"

    return f"First read: {event} opens at {prob}{flow}"


def _headline_from_signal(sig: dict[str, Any]) -> str:
    """Build a headline from signal + market metadata."""
    headline, _, _ = _fallback_surface_labels(sig)
    return headline


def _subtitle_from_signal(sig: dict[str, Any]) -> str:
    """Build a subtitle with context."""
    delta = sig.get("delta_points") or 0
    prev = sig.get("previous_probability")
    cur = sig.get("current_probability")
    window = str(sig.get("window") or "").lower()
    vol = sig.get("volume_window") or sig.get("relevant_volume") or sig.get("volume_24h")
    liq = sig.get("liquidity")
    event = _event_phrase(sig.get("question") or sig.get("slug") or "this market")
    source = _source_name(sig)
    context = _context_line(sig.get("question") or event, sig.get("category"))
    stats = []
    if cur is not None:
        stats.append(f"{cur:.0f}% implied odds")
    if vol:
        volume_label = f"{window} volume" if window in {"7d", "30d"} else "24h volume"
        stats.append(f"{_money(vol)} {volume_label}")
    if liq:
        stats.append(f"{_money(liq)} liquidity")
    return f"{context} {'; '.join(stats)}." if stats else context


def _body_from_signal(sig: dict[str, Any]) -> str:
    """Build a short body paragraph."""
    question = _clean_question(sig.get("question") or "")
    event = _event_phrase(question)
    trigger = sig.get("trigger_type", "")
    delta = sig.get("delta_points") or 0
    prev = sig.get("previous_probability")
    cur = sig.get("current_probability")
    window = sig.get("window", "")
    source = sig.get("source", "a prediction market")

    sentences = [_context_line(question, sig.get("category"))]
    if trigger == "velocity_delta":
        sentences.append(f"The move happened quickly: {abs(delta):.0f} probability points over the past hour.")
    elif trigger == "major_repricing":
        sentences.append(f"The board shifted by {abs(delta):.0f} probability points over {window}, enough to change the editorial priority of the story.")
    elif trigger == "threshold_crossing":
        t = sig.get("threshold")
        if t is not None:
            sentences.append(f"The market crossed the {t:.0f}% line, a threshold PMN treats as a change in consensus.")
        else:
            sentences.append("The market crossed a key probability threshold, a level PMN treats as a change in consensus.")
    elif trigger == "new_high_volume_market":
        sentences.append(f"The contract is new, but activity is already material: {_money(sig.get('volume_24h'))} traded over 24h with {_money(sig.get('liquidity'))} in liquidity.")
    if prev is not None and cur is not None:
        sentences.append(
            f"The market moved from {float(prev):.0f}% to {float(cur):.0f}% over the {window or 'latest'} window."
        )
    elif cur is not None:
        sentences.append(f"Current market-implied probability is {cur:.0f}%.")
    sentences.append(_caveat(cur))
    return " ".join(sentences)


def build_story(signal_row: dict[str, Any]) -> Story:
    """Convert a signal (dict or sqlite3.Row) into a Story object."""
    sig = dict(signal_row)
    story_window = canonical_window(sig) or "unknown-window"
    story_id = make_id(
        "story",
        utc_now()[:10],
        sig.get("market_id", "unk").replace(":", "-"),
        story_window,
    )
    prob = sig.get("current_probability")
    delta = sig.get("delta_points") or 0

    slug = sig.get("slug") or sig.get("market_id", "market").replace(":", "-")
    headline = _headline_from_signal(sig)
    _, card_headline, ticker_label = _fallback_surface_labels(sig)
    subtitle = _subtitle_from_signal(sig)
    body = _body_from_signal(sig)
    question = _clean_question(sig.get("question") or sig.get("slug"))
    context = _context_line(question, sig.get("category"))
    source = _source_name(sig)

    data = {
        "story_id": story_id,
        "signal_id": sig.get("signal_id"),
        "market_id": sig.get("market_id"),
        "slug": slug,
        "headline": headline,
        "cardHeadline": card_headline,
        "tickerLabel": ticker_label,
        "subtitle": subtitle,
        "lede": subtitle,
        "body": body,
        "probability": prob,
        "previous_probability": sig.get("previous_probability"),
        "delta_points": delta,
        "caveat": _caveat(prob),
        "question": question,
        "source_url": sig.get("url") or sig.get("source_url"),
        "trigger_type": sig.get("trigger_type"),
        "window": sig.get("window"),
        "volume_24h": sig.get("volume_24h"),
        "liquidity": sig.get("liquidity"),
        "editorial_score": sig.get("editorial_score"),
        "source": source,
        "category": sig.get("category"),
        "cluster_key": sig.get("cluster_key"),
        "story_url": None,
        "created_at": utc_now(),
        "status": "draft",
        # Enriched payload fields
        "why_it_matters": context,
        "what_changed": _what_changed(sig),
        "market_context": f"Source: {source}. {context}",
        "probability_block": {
            "current": prob,
            "previous": sig.get("previous_probability"),
            "delta": delta,
            "window": sig.get("window"),
        },
        "movement_windows": [sig.get("window")] if sig.get("window") else [],
        "chart_data": {
            "status": "available" if sig.get("series") else "no_history",
            "series": sig.get("series") or [],
        },
        "related_markets": [],
        "source_metadata": {
            "source_name": source,
            "source_url": sig.get("url") or sig.get("source_url"),
            "source_logo_key": _source_logo_key(source),
        },
        "image_prompt": None,
        "social_prompt": None,
        # Article sections (populated by build_article_sections for premium stories)
        "lede": "",
        "what_moved": "",
        "why_it_matters": context,
        "market_context": f"Source: {source}. {context}",
        "external_context": [],
        "pmn_read": "",
        "source_links": [],
        "last_updated_at": utc_now(),
    }
    return Story(data)


def build_raw_story(signal_row: dict[str, Any]) -> Story:
    """Build provider-free copy from verified signal facts only.

    This is the final editorial cascade tier. It deliberately avoids event
    interpretation, inferred causation, and claims about why a move matters.
    Deterministic collection and QA remain responsible for the facts.
    """
    sig = dict(signal_row)
    story = build_story(sig).to_dict()
    headline, card_headline, ticker_label = _fallback_surface_labels(sig)

    current = sig.get("current_probability")
    previous = sig.get("previous_probability")
    delta = sig.get("delta_points")
    window = str(sig.get("window") or "latest")
    volume = sig.get("volume_window")
    if volume is None:
        volume = sig.get("relevant_volume")
    if volume is None:
        volume = sig.get("volume_24h")
    liquidity = sig.get("liquidity")
    source = _source_name(sig)

    movement_parts: list[str] = []
    if previous is not None and current is not None:
        movement_parts.append(
            f"{source} moved from {_whole_number(previous)}% to {_whole_number(current)}% over {window}"
        )
    elif current is not None:
        movement_parts.append(f"{source} currently prices the outcome at {_whole_number(current)}%")
    if delta is not None:
        direction = "increase" if float(delta) >= 0 else "decrease"
        movement_parts.append(f"a {_whole_number(abs(float(delta)))} percentage-point {direction}")
    subtitle = ", ".join(movement_parts).rstrip(".") + "."

    activity: list[str] = []
    if volume is not None:
        activity.append(f"{_money(volume)} recorded volume for the {window} evidence window")
    if liquidity is not None:
        activity.append(f"{_money(liquidity)} displayed liquidity")
    body_parts = [subtitle]
    if activity:
        body_parts.append("The verified market snapshot showed " + " and ".join(activity) + ".")
    body_parts.append("These are market prices, not a verified explanation for the move or a guarantee of the outcome.")
    body = " ".join(body_parts)

    story.update({
        "headline": headline,
        "cardHeadline": card_headline,
        "tickerLabel": ticker_label,
        "subtitle": subtitle,
        "lede": subtitle,
        "body": body,
        "caveat": "Market-implied probability is not certainty.",
        "what_moved": subtitle,
        "what_changed": subtitle,
        "why_it_matters": "",
        "market_context": f"Verified source: {source}.",
        "pmn_read": "",
        "source_links": [sig.get("url") or sig.get("source_url")] if (sig.get("url") or sig.get("source_url")) else [],
        "raw_factual_only": True,
    })
    return Story(story)


def _what_changed(sig: dict[str, Any]) -> str:
    delta = sig.get("delta_points") or 0
    window = sig.get("window", "")
    trigger = sig.get("trigger_type", "")
    if abs(delta) >= 10:
        return f"A {abs(delta):.0f}-point repricing over {window}."
    if abs(delta) >= 5:
        return f"A {abs(delta):.0f}-point move over {window}."
    if trigger == "new_high_volume_market":
        return "New liquid board with material early volume."
    return "Probability shifted, but the move is modest."


def _source_logo_key(source: str) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return "market"


def build_social_draft(story: Story) -> SocialDraft:
    """Build a social draft from a story."""
    headline = story.get("headline", "")
    prob = story.get("probability")
    delta = story.get("delta_points") or 0
    direction = "up" if delta > 0 else "down"
    caveat = "Market-implied probability, not certainty."
    text = f"{headline}\n"
    if prob is not None:
        text += f"Now priced at {prob:.0f}% ({direction} {abs(delta):.0f}pts).\n"
    text += caveat

    post_id = make_id("post", utc_now()[:10], story["story_id"][-12:])
    return SocialDraft({
        "post_id": post_id,
        "signal_id": story["signal_id"],
        "story_id": story["story_id"],
        "x_text": text,
        "image_prompt": None,
        "image_path": None,
        "approval_status": "pending",
        "cluster_key": story.get("cluster_key"),
        "created_at": utc_now(),
    })
