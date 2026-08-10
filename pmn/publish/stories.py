"""Generate premium PMN story HTML pages and share-card SVGs."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from .atomic import write_atomic


SOURCE_META = {
    "polymarket": {
        "label": "Polymarket",
        "logo": "../assets/source-logos/polymarket.ico",
        "color": "#2E5CFF",
    },
    "kalshi": {
        "label": "Kalshi",
        "logo": "../assets/source-logos/kalshi.ico",
        "color": "#111827",
    },
    "galaxy": {
        "label": "Galaxy Research",
        "logo": "../assets/source-logos/galaxy.ico",
        "color": "#10b981",
    },
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _stories_dir() -> Path:
    env = os.environ.get("PMN_STORIES_DIR", "")
    if env:
        return Path(env)
    return _repo_root() / "stories"


def _cards_dir() -> Path:
    env = os.environ.get("PMN_CARDS_DIR", "")
    if env:
        return Path(env)
    return _repo_root() / "out" / "social" / "cards"


def _public_base_url() -> str:
    """Return the configured public base URL, or relative-root URLs by default."""
    return os.environ.get("PMN_PUBLIC_BASE_URL", "").rstrip("/")


def _esc(text: Any) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _safe_name(value: Any) -> str:
    raw = str(value or "story").strip().lower()
    raw = re.sub(r"[^a-z0-9._-]+", "-", raw).strip("-")
    return raw[:160] or "story"


def _source_meta(source: Any) -> dict[str, str]:
    lower = str(source or "").lower()
    for key, meta in SOURCE_META.items():
        if key in lower:
            return meta
    return {"label": str(source or "Market"), "logo": "", "color": "#64748b"}


def _money(value: Any) -> str:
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


def _pct(value: Any) -> str:
    try:
        return f"{float(value):.0f}%"
    except (TypeError, ValueError):
        return "N/A"


def _delta(value: Any) -> str:
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        n = 0.0
    if abs(n) < 0.05:
        return "NEW"
    sign = "+" if n > 0 else ""
    return f"{sign}{n:.1f} pts"


def _normalize_story(story: dict[str, Any]) -> dict[str, Any]:
    """Accept both DB reporter rows and frontend camelCase signal rows."""
    out = dict(story)
    aliases = {
        "previous_probability": "previousProbability",
        "delta_points": "deltaPoints",
        "volume_24h": "volumeRaw",
        "source_url": "sourceUrl",
        "trigger_type": "triggerType",
        "cluster_key": "clusterKey",
        "editorial_score": "editorialScore",
        "what_moved": "whatMoved",
        "why_it_matters": "whyItMatters",
        "market_context": "marketContext",
        "external_context": "externalContext",
        "research_brief": "researchBrief",
        "pmn_read": "pmnRead",
        "related_markets": "relatedMarkets",
        "source_links": "sourceLinks",
        "last_updated_at": "lastUpdatedAt",
    }
    for snake, camel in aliases.items():
        if out.get(snake) is None and out.get(camel) is not None:
            out[snake] = out.get(camel)
    if out.get("question") is None and out.get("marketQuestion") is not None:
        out["question"] = out.get("marketQuestion")
    if out.get("source_url") is None and out.get("url") is not None:
        out["source_url"] = out.get("url")
    if out.get("source_url") is None and isinstance(out.get("source_links"), list):
        for link in out.get("source_links") or []:
            if isinstance(link, dict) and link.get("url"):
                out["source_url"] = link.get("url")
                break
    if out.get("storyHeadline") and not _is_weak_copy(out.get("storyHeadline")):
        out["headline"] = out.get("storyHeadline")
    if out.get("headline") is None and out.get("cardHeadline") is not None:
        out["headline"] = out.get("cardHeadline")
    if out.get("cardHeadline") and _is_mechanical_headline(out.get("headline")):
        out["headline"] = out.get("cardHeadline")
    repaired_headline = _headline_from_contract(out)
    if repaired_headline and _needs_branch_headline(out.get("headline")):
        out["headline"] = repaired_headline
    if str(out.get("headline") or "").strip().endswith("?"):
        out["headline"] = f"{str(out.get('headline')).strip().rstrip('?')} odds {_headline_move_word(out)}"
    if out.get("body") is None:
        out["body"] = _article_body(out)
    if out.get("storyLede") and not _is_weak_copy(out.get("storyLede")):
        out["subtitle"] = out.get("storyLede")
    if out.get("subtitle") is None or _is_weak_copy(out.get("subtitle")):
        out["subtitle"] = _story_lede(out)
    for key in ("headline", "subtitle", "body", "what_moved", "why_it_matters", "market_context", "research_brief", "pmn_read"):
        if out.get(key) is not None:
            out[key] = _polish_story_text(out.get(key))
    return out


def _polish_story_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\b([A-Za-z][A-Za-z0-9&.'-]*)\s+\1\b", r"\1", text, flags=re.I)
    text = re.sub(r"\bodds\s+reprices\b", "odds reprice", text, flags=re.I)
    text = re.sub(r"\bodds\s+slides\b", "odds slide", text, flags=re.I)
    text = re.sub(r"\bodds\s+jumps\b", "odds jump", text, flags=re.I)
    text = re.sub(r"\bodds\s+collapses\b", "odds collapse", text, flags=re.I)
    text = re.sub(r"\bodds\s+surges\b", "odds surge", text, flags=re.I)
    text = re.sub(r"\bodds\s+rises\b", "odds rise", text, flags=re.I)
    text = re.sub(r"\bodds\s+falls\b", "odds fall", text, flags=re.I)
    return text


def _is_weak_copy(text: Any) -> bool:
    lower = str(text or "").lower()
    return (
        not lower
        or "live editorial signal" in lower
        or "cluster can become headline-relevant" in lower
        or "market-implied probability is not certainty" in lower
        or "source market implies" in lower
    )


def _is_mechanical_headline(text: Any) -> bool:
    lower = re.sub(r"\s+", " ", str(text or "")).strip().lower()
    return bool(re.search(r"\b(?:step down from|being top) odds\b", lower))


def _needs_branch_headline(text: Any) -> bool:
    lower = str(text or "").lower()
    generic_markers = [
        "who will leave",
        "who will advance",
        "which countries",
        "election odds",
        "shifts on prediction-market repricing",
        "draws fresh prediction-market interest",
    ]
    return not lower or any(marker in lower for marker in generic_markers)


def _headline_move_word(story: dict[str, Any]) -> str:
    try:
        delta = float(story.get("delta_points") or 0)
    except (TypeError, ValueError):
        delta = 0.0
    magnitude = abs(delta)
    if delta > 0:
        if magnitude >= 25:
            return "surge"
        if magnitude >= 10:
            return "jump"
        return "rise"
    if magnitude >= 25:
        return "collapse"
    if magnitude >= 10:
        return "slide"
    return "fall"


def _headline_from_contract(story: dict[str, Any]) -> str:
    question = str(story.get("question") or story.get("marketQuestion") or "").strip()
    branch = str(story.get("branchLabel") or "").strip()
    move = _headline_move_word(story)
    if not question:
        return ""
    if match := re.match(r"Will\s+Donald Trump visit\s+(.+?)\s+in\b", question, re.I):
        return f"{match.group(1).strip()} visit odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+advance from\b", question, re.I):
        return f"{match.group(1).strip()} primary odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+be acquired\b", question, re.I):
        return f"{match.group(1).strip()} acquisition odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+close .+ acquisition\b", question, re.I):
        return f"{match.group(1).strip()} deal odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+not\s+IPO\b", question, re.I):
        return f"{match.group(1).strip()} no-IPO odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+IPO\b", question, re.I):
        return f"{match.group(1).strip()} IPO odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+be the largest company.*market cap\b", question, re.I):
        return f"{match.group(1).strip()} market-cap lead odds {move} after market repricing"
    if match := re.match(r"Will\s+(.+?)\s+be the (?:Democratic|Republican)\s+nominee\b", question, re.I):
        return f"{match.group(1).strip()} nomination odds {move} after market repricing"
    clean_question = question.rstrip("?")
    leave_match = re.match(r"Will\s+(.+?)\s+leave\s+the\s+Trump\s+administration\s+before\s+2027", clean_question, re.I)
    if leave_match:
        return f"{leave_match.group(1)} exit odds {move} after market repricing"
    win_match = re.match(r"Will\s+(.+?)\s+win\s+(.+)", clean_question, re.I)
    if win_match:
        return f"{win_match.group(1)} win odds {move} after market repricing"
    nominee_match = re.match(r"Will\s+(.+?)\s+be\s+the\s+(.+?)\s+nominee\s+for\s+(.+)", clean_question, re.I)
    if nominee_match:
        return f"{nominee_match.group(1)} nomination odds {move} after market repricing"
    ipo_match = re.search(r"Will\s+(.+?)\s+(IPO|go public)", clean_question, re.I)
    if ipo_match:
        return f"{ipo_match.group(1)} IPO odds {move} after market repricing"
    if branch and branch.lower() not in {"yes", "no"}:
        return f"{branch} odds {move} after market repricing"
    return ""


def _movement_sentence(story: dict[str, Any]) -> str:
    window = str(story.get("window") or "latest")
    prev = story.get("previous_probability")
    prob = story.get("probability")
    delta = story.get("delta_points")
    if prev is not None and delta is not None:
        direction = "rose" if float(delta or 0) > 0 else "fell"
        return f"Over the {window} window, the contract {direction} from {_pct(prev)} to {_pct(prob)} ({_delta(delta)})."
    return f"The latest public market read sits at {_pct(prob)}."


def _branch_text(story: dict[str, Any]) -> str:
    for key in ("branchLabel", "shortLabel", "eventLabel", "question", "headline"):
        value = str(story.get(key) or "").strip()
        if value and not _is_weak_copy(value):
            return value
    return "this contract"


def _move_noun(story: dict[str, Any]) -> str:
    try:
        delta = float(story.get("delta_points") or 0)
    except (TypeError, ValueError):
        delta = 0.0
    if abs(delta) < 0.05:
        return "first tracked read"
    if delta > 0:
        return "repricing higher" if abs(delta) < 12 else "sharp repricing higher"
    return "repricing lower" if abs(delta) < 12 else "sharp repricing lower"


def _volume_value(story: dict[str, Any]) -> str:
    return _money(story.get("volume_24h") or story.get("volumeRaw"))


def _story_lede(story: dict[str, Any]) -> str:
    branch = _branch_text(story)
    volume = _volume_value(story)
    window = str(story.get("window") or "latest")
    return f"{branch} is showing a {window} {_move_noun(story)} with {volume} in visible volume."


def _article_body(story: dict[str, Any]) -> str:
    question = story.get("question") or story.get("headline") or "this market"
    volume = _money(story.get("volume_24h"))
    source = _source_meta(story.get("source"))["label"]
    window = str(story.get("window") or "latest")
    return (
        f"OddsQ is not treating the {source} price as a forecast carved in stone. The signal is the repricing itself: "
        f"a defined contract moved inside the {window} window while showing {volume} in visible volume. "
        f"The source contract is: {question}"
    )


def _what_moved(story: dict[str, Any]) -> str:
    custom = story.get("what_moved")
    if custom and not _is_weak_copy(custom):
        return str(custom)
    branch = _branch_text(story)
    volume = _volume_value(story)
    window = str(story.get("window") or "latest")
    return f"{branch} moved inside the {window} window with {volume} in visible volume. {_movement_sentence(story)}"


def _why_it_matters(story: dict[str, Any]) -> str:
    custom = story.get("why_it_matters") or story.get("whyItMatters")
    if custom and not _is_weak_copy(custom):
        return str(custom)
    text = f"{story.get('headline') or ''} {story.get('question') or ''} {story.get('category') or ''}".lower()
    if any(token in text for token in ("election", "primary", "senate", "governor", "mayor", "trump", "biden")):
        return "Political contracts can move before campaigns, endorsements, legal events, or polling narratives become fully absorbed by mainstream coverage."
    if any(token in text for token in ("iran", "israel", "china", "taiwan", "russia", "war", "strike", "ceasefire")):
        return "World-event contracts are useful because they compress fast-moving geopolitical expectations into a price that can shift before the public story is settled."
    if any(token in text for token in ("bitcoin", "btc", "ethereum", "eth", "solana", "oil", "crude", "stock", "ipo", "market cap")):
        return "Asset-linked markets translate trader positioning into a probability view around a concrete price, listing, or valuation outcome."
    return "The move matters because it turns a fuzzy public narrative into a measurable probability shift with money attached."


def _pmn_read(story: dict[str, Any]) -> str:
    custom = story.get("pmn_read")
    if custom and not _is_weak_copy(custom):
        return str(custom)
    try:
        delta = float(story.get("delta_points") or 0)
    except (TypeError, ValueError):
        delta = 0.0
    direction = "toward" if delta > 0 else "away from" if delta < 0 else "around"
    branch = _branch_text(story)
    return (
        f"OddsQ reads this as traders moving {direction} {branch}, not as confirmation that the outcome will happen. "
        "The useful edge is the timing: the market repriced before the broader narrative may have fully adjusted."
    )


def _outside_context(story: dict[str, Any]) -> str:
    links = story.get("external_context") or story.get("externalContext") or story.get("contextLinks") or []
    brief = str(story.get("research_brief") or story.get("researchBrief") or "").strip()
    blocks: list[str] = [f"<p>{_esc(brief)}</p>"] if brief else []
    if isinstance(links, list) and links:
        for link in links[:4]:
            if isinstance(link, dict):
                source = _esc(link.get("source") or "Source")
                summary = str(link.get("summary") or "").strip()
                title = str(link.get("title") or link.get("url") or "External context").strip()
                text = summary or title
                blocks.append(f"<p><strong>{source}:</strong> {_esc(text)}</p>")
        if blocks:
            return "".join(blocks)
    return "<p>External news context is not attached to this memo yet. The memo is currently driven by source-market movement, volume, and contract structure.</p>"


def _clean_context_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )
    return re.sub(r"\s+", " ", text).strip()


def _news_context(story: dict[str, Any]) -> str:
    body = _clean_context_text(story.get("body") or "")
    if not body:
        return ""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    return "".join(f"<p>{_esc(part)}</p>" for part in paragraphs)


def _market_context(story: dict[str, Any]) -> str:
    custom = story.get("market_context")
    if custom and not _is_weak_copy(custom):
        return str(custom)
    return _article_body(story)


def _related_markets(story: dict[str, Any]) -> str:
    rows = story.get("related_markets") or story.get("relatedMarkets") or []
    if not isinstance(rows, list) or not rows:
        return ""
    items = []
    for row in rows[:5]:
        if not isinstance(row, dict):
            continue
        question = _esc(row.get("question") or "Related market")
        prob = _esc(_pct(row.get("probability")))
        volume = _esc(_money(row.get("volume_24h")))
        items.append(f"<li><span>{question}</span><b>{prob}</b><em>{volume}</em></li>")
    if not items:
        return ""
    return f"""
        <section class="memo-note memo-related">
          <h2>Related Markets</h2>
          <ul>{''.join(items)}</ul>
        </section>
    """


def _source_button(source_url: str, source_meta: dict[str, str]) -> str:
    logo = source_meta.get("logo") or ""
    icon = f'<img src="{_esc(logo)}" alt="" loading="lazy">' if logo else ""
    disabled = "" if source_url and source_url != "#" else " disabled"
    href = _esc(source_url or "#")
    return (
        f'<a class="memo-source-button{disabled}" href="{href}" target="_blank" rel="noopener">'
        f'{icon}<span>Open on {_esc(source_meta["label"])}</span><b>-></b></a>'
    )


def _resolve_source_url(story: dict[str, Any]) -> str:
    def valid_url(value: Any) -> str:
        url = str(value or "").strip()
        if url.startswith("http://") or url.startswith("https://"):
            return url
        return ""

    candidates = [
        story.get("source_url"),
        story.get("sourceUrl"),
        story.get("url"),
    ]
    links = story.get("source_links") or story.get("sourceLinks") or []
    if isinstance(links, list):
        for link in links:
            if isinstance(link, dict):
                candidates.append(link.get("url"))
    for candidate in candidates:
        if resolved := valid_url(candidate):
            return resolved

    source_label = str(story.get("source") or "").lower()
    if "polymarket" in source_label:
        for key in ("event_slug", "eventSlug", "market_slug", "marketSlug", "slug"):
            slug = str(story.get(key) or "").strip()
            if slug and not slug.startswith("http"):
                if slug.startswith("poly-"):
                    slug = slug[5:]
                return f"https://polymarket.com/event/{slug}"
    return "#"


def _story_image(story: dict[str, Any]) -> tuple[str, str]:
    explicit = str(story.get("image_url") or story.get("imageUrl") or "").strip()
    if explicit:
        story_src = f"../{explicit}" if explicit.startswith("out/") else explicit
        return story_src, str(story.get("image_alt") or story.get("imageAlt") or "Prediction Market Intel story image")
    slug = _safe_name(story.get("slug") or story.get("story_id"))
    generated = _cards_dir().parent / "images" / f"{slug}.png"
    if generated.exists():
        return f"../out/social/images/{slug}.png", str(story.get("headline") or "Prediction Market Intel story image")
    text = (
        f"{story.get('headline') or ''} {story.get('question') or ''} "
        f"{story.get('category') or ''} {story.get('cluster_key') or story.get('clusterKey') or ''}"
    ).lower()
    rules = [
        (("tennessee",), "../assets/article-images/tennessee-capitol.svg", "Tennessee political market illustration"),
        (("congress", "senate"), "../assets/article-images/us-capitol.svg", "United States political market illustration"),
        (("stephen miller", "trump", "white house"), "../assets/article-images/white-house-briefing.svg", "White House market illustration"),
        (("bernie", "endorsement", "campaign"), "../assets/article-images/campaign-stage.svg", "Campaign market illustration"),
        (("iran", "hormuz", "hezbollah", "israel", "npt", "geopolit"), "../assets/article-images/geopolitics-map.svg", "Geopolitical market illustration"),
        (("bitcoin", "btc", "ethereum", "eth", "solana", "xrp", "crypto", "hype"), "../assets/article-images/bitcoin-market.svg", "Crypto market illustration"),
        (("fed", "rate", "recession", "inflation", "oil", "crude", "economy"), "../assets/article-images/fed-economy.svg", "Macro market illustration"),
    ]
    for keywords, path, alt in rules:
        if any(keyword in text for keyword in keywords):
            return path, alt
    return "../assets/article-images/market-board.svg", "Prediction market board illustration"


def _image_attribution(story: dict[str, Any]) -> str:
    credit = story.get("image_credit") or story.get("imageCredit")
    source_url = story.get("image_source_url") or story.get("imageSourceUrl")
    license_name = story.get("image_license") or story.get("imageLicense")
    license_url = story.get("image_license_url") or story.get("imageLicenseUrl")
    caption = story.get("image_caption") or story.get("imageCaption")
    if not any([credit, source_url, license_name, license_url, caption]):
        return ""
    parts = []
    if caption:
        parts.append(_esc(caption))
    if credit:
        if source_url:
            parts.append(f'Image: <a href="{_esc(source_url)}" target="_blank" rel="noopener">{_esc(credit)}</a>')
        else:
            parts.append(f"Image: {_esc(credit)}")
    if license_name:
        if license_url:
            parts.append(f'<a href="{_esc(license_url)}" target="_blank" rel="noopener">{_esc(license_name)}</a>')
        else:
            parts.append(_esc(license_name))
    return f'<p class="memo-image-credit">{" · ".join(parts)}</p>'


def _article_sources(story: dict[str, Any]) -> str:
    links = story.get("external_context") or story.get("externalContext") or []
    if not isinstance(links, list) or not links:
        return ""
    items: list[str] = []
    for link in links[:6]:
        if not isinstance(link, dict):
            continue
        title = _esc(link.get("title") or link.get("url") or "Related article")
        url = _esc(link.get("url") or "#")
        source = _esc(link.get("source") or "Source")
        published = str(link.get("published_at") or "").strip()
        date_html = f"<em>{_esc(published)}</em>" if published else ""
        summary = _esc(str(link.get("summary") or "").strip())
        summary_html = f"<small>{summary}</small>" if summary and summary.lower() not in title.lower() else ""
        items.append(
            f'<li><a href="{url}" target="_blank" rel="noopener">{title}</a><span>{source}</span>{date_html}{summary_html}</li>'
        )
    if not items:
        return ""
    return f"""
        <section class="memo-note memo-source-list">
          <h2>Article Sources</h2>
          <ul>{''.join(items)}</ul>
        </section>
    """


def _cluster_label(value: Any) -> str:
    labels = {
        "commodities:oil": "Oil / Energy",
        "commodities:gold": "Gold / Metals",
        "commodities:gas": "Natural gas",
        "geo:iran-peace": "Iran peace risk",
        "geo:hormuz": "Hormuz shipping risk",
        "geo:iran": "Iran risk",
        "geo:israel-hezbollah": "Israel-Hezbollah peace risk",
        "politics:russia-succession": "Russia succession",
        "politics:colombia-election": "Colombia election",
        "politics:seoul-mayor": "Seoul mayor race",
        "politics:indonesia-legal-risk": "Indonesia legal risk",
        "politics:uk-by-election": "UK by-election",
        "macro:fed": "Fed policy",
        "crypto:bitcoin": "Bitcoin",
        "tech:ai": "AI policy and markets",
        "sports": "Sports",
        "weird": "Low-quality markets",
    }
    if value in labels:
        return labels[value]
    raw = str(value or "market").replace(":", " / ").replace("-", " ")
    return " ".join(part.capitalize() for part in raw.split()[:5])


def _trigger_label(value: Any) -> str:
    labels = {
        "new_high_volume_market": "New liquid board",
        "major_repricing": "Major repricing",
        "absolute_delta": "24h move",
        "velocity_delta": "Velocity move",
        "threshold_crossing": "Threshold crossing",
    }
    return labels.get(str(value or ""), str(value or "Signal").replace("_", " ").title())


def _impact_line(story: dict[str, Any]) -> str:
    prob = _pct(story.get("probability"))
    volume = _money(story.get("volume_24h"))
    category = str(story.get("category") or "market").upper()
    question = str(story.get("question") or "").lower()
    if "iran" in question and "peace" in question:
        return f"Traders are putting {prob} odds on a rapid US-Iran breakthrough after {volume} in visible activity."
    if "hormuz" in question:
        return "The market is pricing whether a major shipping-risk story cools down or stays in the news cycle."
    if "putin" in question:
        return "Russia succession risk remains a low-probability contract, but the market gives it a visible price."
    if "election" in question:
        return "The market is turning early candidate expectations into a live price before the campaign narrative settles."
    if story.get("trigger_type") == "new_high_volume_market":
        return f"A fresh {category.lower()} market has already drawn {volume} in 24h activity."
    return f"That makes this a measurable {category.lower()} signal, not just a static market listing."


def _history_panel(story: dict[str, Any]) -> str:
    series = story.get("series") or []
    if not isinstance(series, list) or len(series) < 4:
        return ""
    values = [float(x) for x in series if x is not None]
    if len(values) < 4:
        return ""
    width, height, pad = 520, 180, 18
    low, high = min(values), max(values)
    points = []
    for idx, val in enumerate(values):
        x = pad + idx * (width - 2 * pad) / max(1, len(values) - 1)
        y = height - pad - ((val - low) / (high - low or 1)) * (height - 2 * pad)
        points.append(f"{x:.1f},{y:.1f}")
    color = "#10b981" if values[-1] >= values[0] else "#ef4444"
    return f"""
    <section class="story-history">
      <h2>Probability History</h2>
      <svg viewBox="0 0 {width} {height}" role="img" aria-label="Real probability history">
        <line x1="{pad}" y1="{height - pad}" x2="{width - pad}" y2="{height - pad}" />
        <polyline points="{' '.join(points)}" />
        <circle cx="{points[-1].split(',')[0]}" cy="{points[-1].split(',')[1]}" r="5" />
      </svg>
      <p>Real source-provided observations only. Latest point: {_pct(values[-1])}.</p>
    </section>
    """


def _wrap_text(text: str, limit: int = 34, max_lines: int = 4) -> list[str]:
    words = str(text or "").split()
    lines: list[str] = []
    line: list[str] = []
    for word in words:
        candidate = " ".join(line + [word])
        if len(candidate) <= limit or not line:
            line.append(word)
            continue
        lines.append(" ".join(line))
        line = [word]
        if len(lines) >= max_lines:
            break
    if line and len(lines) < max_lines:
        lines.append(" ".join(line))
    if len(lines) == max_lines and len(" ".join(words)) > len(" ".join(lines)):
        lines[-1] = re.sub(r"\W*$", "", lines[-1]) + "..."
    return lines or ["OddsQ signal"]


def render_share_card_svg(story: dict[str, Any]) -> str:
    meta = _source_meta(story.get("source"))
    headline = str(story.get("headline") or "OddsQ signal")
    lines = _wrap_text(headline)
    prob = _pct(story.get("probability"))
    delta = _delta(story.get("delta_points"))
    volume = _money(story.get("volume_24h"))
    source = meta["label"]
    accent = meta["color"]
    line_nodes = "\n".join(
        f'<text x="72" y="{174 + i * 58}" class="headline">{_esc(line)}</text>'
        for i, line in enumerate(lines)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" viewBox="0 0 1200 675">
  <defs>
    <linearGradient id="bg" x1="0" x2="1" y1="0" y2="1">
      <stop offset="0" stop-color="#08111f"/>
      <stop offset="0.55" stop-color="#0b1220"/>
      <stop offset="1" stop-color="#101827"/>
    </linearGradient>
    <style>
      .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-weight: 800; }}
      .headline {{ font-family: Inter, Arial, sans-serif; font-weight: 900; font-size: 48px; fill: #f8fafc; }}
      .label {{ fill: #94a3b8; font-size: 20px; letter-spacing: 3px; text-transform: uppercase; }}
      .num {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-weight: 900; fill: #f8fafc; }}
    </style>
  </defs>
  <rect width="1200" height="675" fill="url(#bg)"/>
  <path d="M0 96H1200M0 579H1200M88 0V675M930 0V675" stroke="#1e293b" stroke-width="2"/>
  <rect x="72" y="54" width="116" height="40" rx="3" fill="{accent}"/>
  <text x="130" y="81" text-anchor="middle" class="mono" font-size="18" fill="#fff">PMI</text>
  <text x="212" y="80" class="mono label">OddsQ</text>
  {line_nodes}
  <text x="72" y="520" class="mono label">Market-implied probability</text>
  <text x="72" y="604" class="num" font-size="76">{prob}</text>
  <text x="320" y="594" class="mono" font-size="34" fill="{accent}">{_esc(delta)}</text>
  <text x="930" y="170" class="mono label">Source</text>
  <text x="930" y="222" class="num" font-size="34">{_esc(source)}</text>
  <text x="930" y="306" class="mono label">24h volume</text>
  <text x="930" y="358" class="num" font-size="38">{_esc(volume)}</text>
  <text x="930" y="528" class="mono label">Caveat</text>
  <text x="930" y="570" class="mono" font-size="18" fill="#cbd5e1">Not certainty</text>
</svg>"""


def publish_share_card(story: dict[str, Any], out_dir: str | Path | None = None) -> Path:
    slug = _safe_name(story.get("slug") or story.get("story_id"))
    dest = Path(out_dir) if out_dir else _cards_dir()
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{slug}.svg"
    write_atomic(path, render_share_card_svg(story))
    return path


def render_story_html(story: dict[str, Any]) -> str:
    """Render a story dict into an OddsQ HTML article page."""
    story = _normalize_story(story)
    slug = _safe_name(story.get("slug") or story.get("story_id"))
    headline = story.get("headline", "OddsQ signal")
    subtitle = story.get("subtitle", "")
    caveat = story.get("caveat")
    if _is_weak_copy(caveat):
        caveat = "Prices can move quickly; OddsQ reads this as live market evidence, not as trading advice or a settled outcome."
    source_url = _resolve_source_url(story)
    source_meta = _source_meta(story.get("source"))
    public_base = _public_base_url()
    story_url = f"{public_base}/stories/{slug}.html"
    share_card_url = f"{public_base}/out/social/cards/{slug}.svg"
    source_logo = source_meta["logo"]
    story_image, story_image_alt = _story_image(story)
    source_badge = (
        f'<img src="{_esc(source_logo)}" alt="" loading="lazy"><span>{_esc(source_meta["label"])}</span>'
        if source_logo else f'<span>{_esc(source_meta["label"])}</span>'
    )
    movement = _movement_sentence(story)
    source_button = _source_button(source_url, source_meta)
    window = str(story.get("window") or "latest")

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(headline)} | OddsQ</title>
  <meta name="description" content="{_esc(subtitle or caveat)}">
  <meta property="og:title" content="{_esc(headline)}">
  <meta property="og:description" content="{_esc(subtitle or caveat)}">
  <meta property="og:image" content="{_esc(share_card_url)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{_esc(headline)}">
  <meta name="twitter:description" content="{_esc(subtitle or caveat)}">
  <meta name="twitter:image" content="{_esc(share_card_url)}">
  <link rel="stylesheet" href="../assets/styles.css?v=20260606-story-memo">
  <style>
    .memo-page {{ background: #f7f3ec; color: #14120f; }}
    .memo-page[data-theme="dark"], .memo-page body[data-theme="dark"] {{ background: #11100d; color: #f4efe6; }}
    .memo-topbar {{ max-width: 1220px; margin: 0 auto; padding: 22px 24px; display: flex; align-items: center; justify-content: space-between; gap: 18px; border-bottom: 1px solid rgba(20,18,15,.12); }}
    .memo-brand {{ color: inherit; text-decoration: none; display: flex; align-items: baseline; gap: 16px; }}
    .memo-brand strong {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; font-size: 42px; line-height: .9; letter-spacing: -0.08em; font-weight: 800; }}
    .memo-brand span {{ display: grid; gap: 2px; font: 600 13px/1.2 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-brand em {{ font-style: normal; color: #6d6459; font-weight: 400; }}
    .memo-shell {{ max-width: 1260px; margin: 0 auto; padding: 30px 24px 72px; }}
    .memo-hero {{ display: grid; grid-template-columns: minmax(0, 1fr) 410px; gap: 38px; align-items: start; }}
    .memo-kicker {{ display: flex; gap: 10px; align-items: center; color: #6d6459; font: 700 12px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; text-transform: uppercase; letter-spacing: .12em; flex-wrap: wrap; }}
    .memo-title {{ margin: 18px 0 18px; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; font-size: clamp(36px, 4.6vw, 64px); font-weight: 780; line-height: 1.01; letter-spacing: -.06em; max-width: 840px; }}
    .memo-lede {{ margin: 0; max-width: 780px; color: #3b352e; font: 400 clamp(18px, 2vw, 22px)/1.48 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-proof {{ margin-top: 26px; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border: 1px solid rgba(20,18,15,.12); background: rgba(255,255,255,.56); }}
    .memo-proof div {{ padding: 16px; border-right: 1px solid rgba(20,18,15,.1); }}
    .memo-proof div:last-child {{ border-right: 0; }}
    .memo-proof span {{ display: block; color: #746b60; font: 700 11px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; text-transform: uppercase; letter-spacing: .12em; }}
    .memo-proof b {{ display: block; margin-top: 9px; font: 700 25px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; letter-spacing: -.04em; }}
    .memo-sidebar {{ position: sticky; top: 24px; display: grid; gap: 16px; }}
    .memo-media-card, .memo-card, .memo-note {{ border: 1px solid rgba(20,18,15,.14); background: #fffaf2; box-shadow: 0 20px 60px rgba(53,40,22,.08); }}
    .memo-media-card {{ overflow: hidden; }}
    .memo-story-image {{ display: block; width: 100%; aspect-ratio: 16 / 11; object-fit: cover; background: #e9e1d6; }}
    .memo-image-credit {{ margin: 0; color: #746b60; font: 500 11px/1.35 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-image-credit a {{ color: inherit; text-decoration: underline; text-underline-offset: 2px; }}
    .memo-media-meta {{ padding: 14px 16px 16px; display: grid; gap: 10px; }}
    .memo-source-pill {{ display: inline-flex; align-items: center; gap: 9px; font: 700 12px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-source-pill img {{ width: 22px; height: 22px; border-radius: 50%; }}
    .memo-trigger {{ display: inline-flex; align-items: center; gap: 8px; color: #5c5348; font: 700 12px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; text-transform: uppercase; letter-spacing: .11em; }}
    .memo-card-main {{ padding: 24px 18px 18px; }}
    .memo-card-main span {{ display: block; color: #746b60; font: 700 11px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; text-transform: uppercase; letter-spacing: .12em; }}
    .memo-card-main b {{ display: block; margin-top: 10px; font: 800 64px/.9 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; letter-spacing: -.07em; }}
    .memo-card dl {{ margin: 0; border-top: 1px solid rgba(20,18,15,.1); }}
    .memo-card div.stat-line {{ display: flex; justify-content: space-between; gap: 16px; padding: 13px 18px; background: transparent; border: 0; border-bottom: 1px solid rgba(20,18,15,.08); border-radius: 0; font: 500 14px/1.2 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-card div.stat-line dt {{ color: #746b60; }}
    .memo-card div.stat-line dd {{ margin: 0; font-weight: 800; color: #14120f; }}
    .memo-source-button {{ margin: 16px; min-height: 50px; display: flex; align-items: center; justify-content: center; gap: 10px; border: 1px solid #2d6bd4; border-radius: 8px; color: #fff; background: linear-gradient(145deg, #0b4db9, #052b73); text-decoration: none; font: 800 14px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; box-shadow: inset 0 1px 0 rgba(255,255,255,.15), 0 14px 28px rgba(0,43,122,.3); }}
    .memo-source-button.disabled {{ opacity: .45; pointer-events: none; filter: grayscale(1); }}
    .memo-source-button img {{ width: 16px; height: 16px; border-radius: 50%; background: #fff; }}
    .memo-source-button b {{ font-size: 16px; }}
    .memo-content {{ max-width: 840px; margin-top: 24px; }}
    .memo-section {{ padding: 24px 0; border-top: 1px solid rgba(20,18,15,.13); }}
    .memo-section:first-child {{ padding-top: 0; border-top: 0; }}
    .memo-section h2 {{ margin: 0 0 12px; font: 800 15px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; text-transform: uppercase; letter-spacing: .1em; }}
    .memo-section p, .memo-section li {{ color: #312c26; font: 400 19px/1.62 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-section p {{ margin: 0 0 14px; }}
    .memo-question {{ padding: 18px; background: rgba(20,18,15,.045); border-left: 3px solid #14120f; font: 600 16px/1.45 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-caveat {{ margin: 0; padding: 18px 0 0; border-top: 1px solid rgba(20,18,15,.13); color: #5f574d; font: 500 14px/1.55 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-note {{ padding: 20px; background: rgba(255,255,255,.45); }}
    .memo-note h2 {{ margin: 0 0 10px; font: 800 13px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; text-transform: uppercase; letter-spacing: .11em; }}
    .memo-note p {{ margin: 0; color: #4b443c; font: 400 14px/1.5 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-note img {{ width: 100%; display: block; border: 1px solid rgba(20,18,15,.1); }}
    .memo-related ul {{ list-style: none; padding: 0; margin: 0; display: grid; gap: 12px; }}
    .memo-related li {{ display: grid; gap: 5px; padding-top: 12px; border-top: 1px solid rgba(20,18,15,.1); }}
    .memo-related li:first-child {{ padding-top: 0; border-top: 0; }}
    .memo-related span {{ font: 600 13px/1.35 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-related b {{ font: 800 18px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-related em {{ color: #746b60; font: 500 12px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; font-style: normal; }}
    .memo-source-list ul {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }}
    .memo-source-list li {{ display: grid; gap: 4px; padding-top: 12px; border-top: 1px solid rgba(20,18,15,.1); }}
    .memo-source-list li:first-child {{ border-top: 0; padding-top: 0; }}
    .memo-source-list a {{ color: inherit; text-decoration: none; font: 700 14px/1.35 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    .memo-source-list span, .memo-source-list em, .memo-source-list small {{ color: #746b60; font: 500 12px/1.35 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; font-style: normal; }}
    .memo-share {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .memo-share a {{ border: 1px solid rgba(20,18,15,.14); background: rgba(255,255,255,.6); padding: 11px 14px; color: inherit; text-decoration: none; font: 800 13px/1 -apple-system, BlinkMacSystemFont, 'Segoe UI Variable', 'Segoe UI', sans-serif; }}
    body[data-theme="dark"] .memo-page, body[data-theme="dark"].memo-page {{ background: #11100d; color: #f4efe6; }}
    body[data-theme="dark"] .memo-brand em, body[data-theme="dark"] .memo-kicker, body[data-theme="dark"] .memo-proof span, body[data-theme="dark"] .memo-card-main span, body[data-theme="dark"] .memo-card div.stat-line dt {{ color: #b7aa99; }}
    body[data-theme="dark"] .memo-lede, body[data-theme="dark"] .memo-section p, body[data-theme="dark"] .memo-section li, body[data-theme="dark"] .memo-note p {{ color: #e0d6c7; }}
    body[data-theme="dark"] .memo-card, body[data-theme="dark"] .memo-media-card, body[data-theme="dark"] .memo-note {{ background: #181612; border-color: rgba(244,239,230,.16); }}
    body[data-theme="dark"] .memo-card div.stat-line dd {{ color: #f4efe6; }}
    body[data-theme="dark"] .memo-card div.stat-line {{ border-bottom-color: rgba(244,239,230,.12); }}
    body[data-theme="dark"] .memo-proof, body[data-theme="dark"] .memo-share a {{ background: rgba(255,255,255,.05); border-color: rgba(244,239,230,.15); }}
    body[data-theme="dark"] .memo-question {{ background: rgba(255,255,255,.06); border-left-color: #f4efe6; }}
    body[data-theme="dark"] .memo-source-button {{ background: linear-gradient(145deg, #0b4db9, #052b73); color: #fff; }}
    @media (max-width: 900px) {{
      .memo-topbar, .memo-hero {{ display: block; }}
      .memo-brand strong {{ font-size: 38px; }}
      .memo-card, .memo-sidebar {{ margin-top: 26px; position: static; }}
      .memo-proof {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .memo-proof div:nth-child(2) {{ border-right: 0; }}
    }}
  </style>
</head>
<body class="story-page memo-page">
  <script>
    document.body.dataset.theme = new URLSearchParams(location.search).get('theme') || localStorage.getItem('pmn-theme') || 'light';
  </script>
  <header class="memo-topbar">
    <a class="memo-brand" href="../" aria-label="OddsQ home"><strong>OddsQ</strong><span>Intelligence Memo<em>Probability intelligence from live markets</em></span></a>
  </header>

  <main class="memo-shell">
    <section class="memo-hero">
      <div>
        <div class="memo-kicker"><span>{_esc(str(story.get("category") or "Market"))}</span><span>{_esc(window)} window</span><span>{_esc(_cluster_label(story.get("cluster_key")))}</span></div>
        <h1 class="memo-title">{_esc(headline)}</h1>
        <p class="memo-lede">{_esc(subtitle)}</p>
        <div class="memo-proof">
          <div><span>Previous</span><b>{_esc(_pct(story.get("previous_probability")) if story.get("previous_probability") is not None else "First read")}</b></div>
          <div><span>Current</span><b>{_esc(_pct(story.get("probability")))}</b></div>
          <div><span>Move</span><b>{_esc(_delta(story.get("delta_points")))}</b></div>
          <div><span>Volume</span><b>{_esc(_volume_value(story))}</b></div>
        </div>
        <section class="memo-content">
          <article>
            <section class="memo-section">
              <h2>News Brief</h2>
              {_news_context(story)}
            </section>
            <section class="memo-section">
              <h2>Source Contract</h2>
              <p>{_esc(_what_moved(story))}</p>
              <div class="memo-question"><strong>Source contract:</strong> {_esc(story.get("question") or headline)}</div>
            </section>
            <p class="memo-caveat"><strong>Caveat:</strong> {_esc(caveat)} OddsQ is an information product, not trading advice.</p>
          </article>
        </section>
      </div>
      <aside class="memo-sidebar">
        <section class="memo-media-card">
          <img class="memo-story-image" src="{_esc(story_image)}" alt="{_esc(story_image_alt)}" loading="lazy">
          <div class="memo-media-meta">
            {_image_attribution(story)}
            <span class="memo-source-pill" style="--source-accent:{_esc(source_meta['color'])}">{source_badge}</span>
            <span class="memo-trigger">{_esc(_trigger_label(story.get("trigger_type")))}</span>
          </div>
        </section>
        <section class="memo-card">
          <div class="memo-card-main"><span>Market-implied odds</span><b>{_esc(_pct(story.get("probability")))}</b></div>
          <dl>
            <div class="stat-line"><dt>Window</dt><dd>{_esc(window)}</dd></div>
            <div class="stat-line"><dt>Move</dt><dd>{_esc(_delta(story.get("delta_points")))}</dd></div>
            <div class="stat-line"><dt>Visible volume</dt><dd>{_esc(_volume_value(story))}</dd></div>
          </dl>
          {source_button}
        </section>
        {_article_sources(story)}
        {_related_markets(story)}
      </aside>
    </section>
  </main>
</body>
</html>
"""


def publish_story_page(
    story: dict[str, Any],
    out_dir: str | Path | None = None,
    *,
    cards_out_dir: str | Path | None = None,
) -> Path | None:
    story = _normalize_story(story)
    slug = _safe_name(story.get("slug") or story.get("story_id"))
    dest = Path(out_dir) if out_dir else _stories_dir()
    dest.mkdir(parents=True, exist_ok=True)
    html_path = dest / f"{slug}.html"
    write_atomic(html_path, render_story_html(story))
    publish_share_card(story, cards_out_dir)
    return html_path


def publish_all_story_pages(
    stories: list[dict[str, Any]],
    out_dir: str | Path | None = None,
    *,
    prune: bool = False,
    cards_out_dir: str | Path | None = None,
) -> list[Path]:
    # OddsQ publishes the homepage and View All desks only. Story-detail pages
    # were removed from the public contract and must not consume generation or
    # filesystem work during a cycle.
    return []
