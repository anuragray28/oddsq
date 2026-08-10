"""Contextual open-license/source-image selection for PMN stories.

This module does not generate images and does not call paid image models. It
selects attributed public images from a curated exact-match registry first, then
uses Wikimedia Commons search with queries built from the actual story headline,
market question, and linked article titles/summaries. Search results must pass a
small relevance check before PMN accepts them for public story pages.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any

_COMMONS_API = "https://commons.wikimedia.org/w/api.php"
_COMMONS_FETCH_COUNT = 0
_COMMONS_CACHE: dict[str, dict[str, Any] | None] = {}


def _entry(
    *,
    url: str,
    source_url: str,
    alt: str,
    caption: str,
    credit: str,
    license: str,
    license_url: str,
    provider: str = "Wikimedia Commons",
    rights_status: str = "open_license",
) -> dict[str, Any]:
    return {
        "url": url,
        "alt": alt,
        "caption": caption,
        "credit": credit,
        "provider": provider,
        "source_url": source_url,
        "license": license,
        "license_url": license_url,
        "rights_status": rights_status,
    }


# Curated exact/contextual registry. Use only records where PMN can show source,
# credit, and license. These are safe first choices for recurring PMN subjects.
_IMAGE_REGISTRY: list[tuple[tuple[str, ...], dict[str, Any]]] = [
    (("anthropic",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Anthropic_logo.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Anthropic_logo.svg",
        alt="Anthropic logo",
        caption="Anthropic company logo from Wikimedia Commons.",
        credit="Anthropic via Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:Anthropic_logo.svg",
        rights_status="public_domain",
    )),
    (("netanyahu",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Benjamin_Netanyahu_2018.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:Benjamin_Netanyahu_2018.jpg",
        alt="Benjamin Netanyahu",
        caption="Benjamin Netanyahu context image from Wikimedia Commons.",
        credit="Avi Ohayon / Government Press Office via Wikimedia Commons",
        license="CC BY-SA 3.0",
        license_url="https://creativecommons.org/licenses/by-sa/3.0/",
    )),
    (("israel", "prime minister"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Flag_of_Israel.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Flag_of_Israel.svg",
        alt="Flag of Israel",
        caption="Israel political context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain / national flag",
        license_url="https://commons.wikimedia.org/wiki/File:Flag_of_Israel.svg",
        rights_status="public_domain",
    )),
    (("israel", "strike"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Flag_of_Israel.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Flag_of_Israel.svg",
        alt="Flag of Israel",
        caption="Israel geopolitical context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain / national flag",
        license_url="https://commons.wikimedia.org/wiki/File:Flag_of_Israel.svg",
        rights_status="public_domain",
    )),
    (("iran", "nuclear"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Flag_of_Iran.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Flag_of_Iran.svg",
        alt="Flag of Iran",
        caption="Iran context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain / national flag",
        license_url="https://commons.wikimedia.org/wiki/File:Flag_of_Iran.svg",
        rights_status="public_domain",
    )),
    (("iran", "invasion"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Flag_of_Iran.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Flag_of_Iran.svg",
        alt="Flag of Iran",
        caption="Iran context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain / national flag",
        license_url="https://commons.wikimedia.org/wiki/File:Flag_of_Iran.svg",
        rights_status="public_domain",
    )),
    (("fed", "rate"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/US_Federal_Reserve_Eccles_Building_1937.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:US_Federal_Reserve_Eccles_Building_1937.jpg",
        alt="Federal Reserve Eccles Building",
        caption="Federal Reserve Eccles Building, photographed in 1937.",
        credit="Federal Reserve via Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:US_Federal_Reserve_Eccles_Building_1937.jpg",
        rights_status="public_domain",
    )),
    (("treasury", "yield"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/US_Federal_Reserve_Eccles_Building_1937.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:US_Federal_Reserve_Eccles_Building_1937.jpg",
        alt="Federal Reserve Eccles Building",
        caption="Federal Reserve and Treasury-market context image from Wikimedia Commons.",
        credit="Federal Reserve via Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:US_Federal_Reserve_Eccles_Building_1937.jpg",
        rights_status="public_domain",
    )),
    (("spacex", "starship"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/SpaceX_Starship_SN8_launch_as_viewed_from_South_Padre_Island.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:SpaceX_Starship_SN8_launch_as_viewed_from_South_Padre_Island.jpg",
        alt="SpaceX Starship SN8 launch",
        caption="SpaceX Starship launch context image from Wikimedia Commons.",
        credit="Forest Katsch via Wikimedia Commons",
        license="CC BY-SA 4.0",
        license_url="https://creativecommons.org/licenses/by-sa/4.0/",
    )),
    (("ai", "bill"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/United_States_Capitol_west_front_edit2.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:United_States_Capitol_west_front_edit2.jpg",
        alt="United States Capitol",
        caption="U.S. legislative context image from Wikimedia Commons.",
        credit="Martin Falbisoner via Wikimedia Commons",
        license="CC BY-SA 3.0",
        license_url="https://creativecommons.org/licenses/by-sa/3.0/",
    )),
    (("trump",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Donald_Trump_official_portrait.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:Donald_Trump_official_portrait.jpg",
        alt="Donald Trump official portrait",
        caption="Donald Trump context image from Wikimedia Commons.",
        credit="White House via Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:Donald_Trump_official_portrait.jpg",
        rights_status="public_domain",
    )),
    (("openai",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Sam_Altman_TechCrunch_SF_2019_Day_2_Oct_3_(cropped).jpg",
        source_url="https://commons.wikimedia.org/wiki/File:Sam_Altman_TechCrunch_SF_2019_Day_2_Oct_3_(cropped).jpg",
        alt="Sam Altman at TechCrunch Disrupt San Francisco 2019",
        caption="OpenAI leadership context image from Wikimedia Commons.",
        credit="TechCrunch via Wikimedia Commons",
        license="CC BY 2.0",
        license_url="https://creativecommons.org/licenses/by/2.0/",
    )),
    (("georgia", "governor"), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Flag_of_Georgia_(U.S._state).svg",
        source_url="https://commons.wikimedia.org/wiki/File:Flag_of_Georgia_(U.S._state).svg",
        alt="Flag of Georgia, U.S. state",
        caption="Georgia political context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:Flag_of_Georgia_(U.S._state).svg",
        rights_status="public_domain",
    )),
    (("bitcoin",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Bitcoin.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Bitcoin.svg",
        alt="Bitcoin logo",
        caption="Bitcoin market context image.",
        credit="Wikimedia Commons",
        license="CC0 / public domain-style dedication",
        license_url="https://commons.wikimedia.org/wiki/File:Bitcoin.svg",
        rights_status="cc0",
    )),
    (("ethereum",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Ethereum_logo_2014.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Ethereum_logo_2014.svg",
        alt="Ethereum logo",
        caption="Ethereum market context image.",
        credit="Wikimedia Commons",
        license="CC BY 3.0",
        license_url="https://creativecommons.org/licenses/by/3.0/",
    )),
    (("world cup",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Soccerball.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Soccerball.svg",
        alt="Soccer ball illustration",
        caption="Football context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:Soccerball.svg",
        rights_status="public_domain",
    )),
    (("fifa",), _entry(
        url="https://commons.wikimedia.org/wiki/Special:FilePath/Soccerball.svg",
        source_url="https://commons.wikimedia.org/wiki/File:Soccerball.svg",
        alt="Soccer ball illustration",
        caption="Football context image from Wikimedia Commons.",
        credit="Wikimedia Commons",
        license="Public domain",
        license_url="https://commons.wikimedia.org/wiki/File:Soccerball.svg",
        rights_status="public_domain",
    )),
]

_STOPWORDS = {
    "will", "there", "before", "after", "above", "below", "under", "over", "reach", "hit", "dip", "drop",
    "market", "markets", "odds", "probability", "prediction", "polymarket", "current", "priced", "price",
    "surge", "surges", "jump", "jumps", "rise", "rises", "fall", "falls", "slide", "slides", "collapse", "collapses",
    "from", "into", "with", "without", "this", "that", "what", "when", "where", "whose", "which", "would",
    "december", "january", "february", "march", "april", "june", "july", "august", "september", "october", "november",
    "2025", "2026", "2027", "2028", "yes", "question", "event", "outcome", "next", "latest", "news",
}


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    return re.sub(r"\s+", " ", text).strip()


def _context_items(story: dict[str, Any], signal: dict[str, Any]) -> list[str]:
    items: list[str] = []
    for source in (story, signal):
        for key in ("headline", "question", "title", "category", "cluster_key", "clusterKey", "eventTitle", "event_title"):
            if source.get(key):
                items.append(_clean_text(source.get(key)))
        links = source.get("external_context") or source.get("externalContext") or []
        if isinstance(links, list):
            for link in links[:6]:
                if not isinstance(link, dict):
                    continue
                for key in ("title", "summary", "description", "snippet"):
                    if link.get(key):
                        items.append(_clean_text(link.get(key)))
    return [item for item in items if item]


def _text_blob(story: dict[str, Any], signal: dict[str, Any]) -> str:
    return " ".join(_context_items(story, signal))


def _terms(text: str, limit: int = 16) -> list[str]:
    tokens = []
    for token in re.split(r"[^A-Za-z0-9$]+", _clean_text(text).lower()):
        if len(token) < 4 or token in _STOPWORDS:
            continue
        if token.isdigit():
            continue
        tokens.append(token)
    out: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if token not in seen:
            out.append(token)
            seen.add(token)
        if len(out) >= limit:
            break
    return out


def _context_terms(story: dict[str, Any], signal: dict[str, Any]) -> list[str]:
    return _terms(_text_blob(story, signal), limit=24)


def _commons_fetch_allowed() -> bool:
    global _COMMONS_FETCH_COUNT
    if os.environ.get("PMN_SOURCE_IMAGE_FETCH", "1").lower() in {"0", "false", "no"}:
        return False
    try:
        max_fetches = int(os.environ.get("PMN_SOURCE_IMAGE_MAX_FETCHES", "40"))
    except ValueError:
        max_fetches = 40
    if _COMMONS_FETCH_COUNT >= max_fetches:
        return False
    _COMMONS_FETCH_COUNT += 1
    return True


def _compact_query(text: str, max_terms: int = 7) -> str:
    words = _terms(text, limit=max_terms)
    return " ".join(words)


def _image_queries(story: dict[str, Any], signal: dict[str, Any]) -> list[str]:
    """Build image queries from exact public story context before broad fallback."""
    exact: list[str] = []
    for source in (story, signal):
        for key in ("headline", "question"):
            value = _clean_text(source.get(key))
            if value:
                exact.append(value)
        links = source.get("external_context") or source.get("externalContext") or []
        if isinstance(links, list):
            for link in links[:4]:
                if isinstance(link, dict):
                    title = _clean_text(link.get("title"))
                    summary = _clean_text(link.get("summary") or link.get("description") or link.get("snippet"))
                    if title:
                        exact.append(title)
                    if summary and summary.lower() != title.lower():
                        exact.append(summary)

    text = " ".join(exact)
    lower = text.lower()
    fallback: list[str] = []
    if "netanyahu" in lower:
        fallback.append("Benjamin Netanyahu")
    if "israel" in lower and "prime minister" in lower:
        fallback.append("Israel Knesset")
    if "openai" in lower:
        fallback.extend(["OpenAI", "artificial intelligence"])
    if "spacex" in lower or "starship" in lower:
        fallback.extend(["SpaceX Starship", "SpaceX"])
    if "tesla" in lower:
        fallback.extend(["Tesla vehicle", "Tesla Gigafactory"])
    if "trump" in lower or "pardon" in lower or "white house" in lower:
        fallback.append("Donald Trump White House")
    if "fed" in lower or "federal reserve" in lower:
        fallback.append("Federal Reserve Board Building")
    if "ukraine" in lower and "russia" in lower:
        fallback.append("Ukraine Russia map")
    if "germany" in lower or "berlin" in lower or "europe" in lower or "election" in lower:
        fallback.append("election ballot Europe")
    compact = _compact_query(text)
    if compact:
        fallback.append(compact)

    out: list[str] = []
    seen: set[str] = set()
    for query in exact + fallback:
        query = re.sub(r"\s+", " ", query).strip()
        # Keep exact queries readable but not absurdly long for Commons.
        if len(query) > 120:
            query = _compact_query(query, max_terms=9)
        key = query.lower()
        if query and key not in seen:
            out.append(query)
            seen.add(key)
    return out[:8]


def _metadata_value(extmetadata: dict[str, Any], key: str) -> str:
    value = extmetadata.get(key)
    if isinstance(value, dict):
        value = value.get("value")
    return _clean_text(value)


def _safe_commons_license(short: str, url: str) -> bool:
    text = f"{short} {url}".lower()
    return any(token in text for token in ("public domain", "cc0", "cc-by", "cc by", "cc-by-sa", "cc by-sa"))


def _fetch_commons_image(query: str) -> dict[str, Any] | None:
    if query in _COMMONS_CACHE:
        return _COMMONS_CACHE[query]
    if not _commons_fetch_allowed():
        return None
    params = urllib.parse.urlencode({
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": 6,
        "gsrlimit": 10,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|mime",
        "iiurlwidth": 1200,
        "origin": "*",
    })
    request = urllib.request.Request(
        f"{_COMMONS_API}?{params}",
        headers={"User-Agent": "PMN/1.0 contextual-open-license-image-selector"},
    )
    try:
        with urllib.request.urlopen(request, timeout=4) as res:
            data = json.loads(res.read().decode("utf-8"))
    except Exception:
        _COMMONS_CACHE[query] = None
        return None

    pages = list((data.get("query") or {}).get("pages", {}).values())
    pages.sort(key=lambda page: 0 if re.search(r"\.(jpg|jpeg|png|webp)$", str(page.get("title") or ""), flags=re.I) else 1)
    for page in pages:
        imageinfo = (page.get("imageinfo") or [{}])[0]
        ext = imageinfo.get("extmetadata") or {}
        url = imageinfo.get("thumburl") or imageinfo.get("url")
        source_url = _metadata_value(ext, "ObjectURL") or imageinfo.get("descriptionurl")
        license_name = _metadata_value(ext, "LicenseShortName") or _metadata_value(ext, "UsageTerms")
        license_url = _metadata_value(ext, "LicenseUrl") or source_url
        title = str(page.get("title") or "").replace("File:", "").strip()
        if not url or not source_url or not license_name or not _safe_commons_license(license_name, license_url):
            continue
        if any(bad in title.lower() for bad in ("logo", "icon")) and not any(term in query.lower() for term in ("bitcoin", "ethereum")):
            continue
        credit = _metadata_value(ext, "Artist") or _metadata_value(ext, "Credit") or "Wikimedia Commons"
        caption = _metadata_value(ext, "ImageDescription") or f"{title} from Wikimedia Commons."
        image = _entry(
            url=str(url),
            source_url=str(source_url),
            alt=title or f"{query} image",
            caption=caption[:260],
            credit=credit[:180],
            license=license_name[:80],
            license_url=str(license_url),
            provider="Wikimedia Commons search",
            rights_status="open_license" if "public domain" not in license_name.lower() else "public_domain",
        )
        image["raw_title"] = title
        image["image_query"] = query
        _COMMONS_CACHE[query] = image
        return image
    _COMMONS_CACHE[query] = None
    return None


def score_image_relevance(image: dict[str, Any], context_terms: list[str]) -> tuple[float, list[str]]:
    """Score how well image metadata matches story/article context terms."""
    if not context_terms:
        return 0.0, []
    blob = " ".join(str(image.get(key) or "") for key in ("alt", "caption", "credit", "source_url", "raw_title")).lower()
    matched = [term for term in context_terms if term in blob]
    # A few specific words are stronger than broad category words.
    strong = [term for term in matched if term not in {"market", "story", "election", "political", "public"}]
    score = (len(matched) / max(1, min(len(context_terms), 10))) + (0.08 * len(strong))
    return round(min(score, 1.0), 3), matched[:12]


def _with_relevance(image: dict[str, Any], query: str, score: float, terms: list[str], basis: str) -> dict[str, Any]:
    out = dict(image)
    out["image_query"] = query
    out["image_relevance_score"] = score
    out["image_relevance_terms"] = terms
    out["image_context_basis"] = basis
    return out


def select_source_image(story: dict[str, Any], signal: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return an attributed, context-checked open image for a story when safe."""
    signal = signal or {}
    text = re.sub(r"\s+", " ", _text_blob(story, signal)).strip()
    primary_text = " ".join(
        _clean_text(value)
        for source in (story, signal)
        for value in (source.get("headline"), source.get("question"), source.get("title"), source.get("category"))
        if value
    )
    primary_lower = primary_text.lower()
    context_terms = _context_terms(story, signal)

    for keywords, image in _IMAGE_REGISTRY:
        if all(keyword in primary_lower for keyword in keywords):
            score, matched = score_image_relevance(image, context_terms)
            matched = matched or [kw for kw in keywords if kw in primary_lower]
            return _with_relevance(image, "curated:" + " ".join(keywords), max(score, 0.75), matched, "curated_registry")

    best: dict[str, Any] | None = None
    best_score = 0.0
    for query in _image_queries(story, signal):
        image = _fetch_commons_image(query)
        if not image:
            continue
        score, matched = score_image_relevance(image, context_terms)
        if score > best_score:
            best = _with_relevance(image, query, score, matched, "headline_question_article_search")
            best_score = score
        # A contextual result with two concrete overlapping terms is good enough.
        if score >= 0.22 and len(matched) >= 2:
            return best
    if best and best_score >= 0.3:
        return best
    return None


def apply_source_image(story: dict[str, Any], signal: dict[str, Any] | None = None) -> dict[str, Any]:
    image = select_source_image(story, signal)
    if not image:
        return {}
    return {
        "sourced_image": image,
        "image_url": image["url"],
        "image_alt": image["alt"],
        "image_caption": image["caption"],
        "image_credit": image["credit"],
        "image_provider": image["provider"],
        "image_source_url": image["source_url"],
        "image_license": image["license"],
        "image_license_url": image["license_url"],
        "image_rights_status": image["rights_status"],
        "image_query": image.get("image_query"),
        "image_relevance_score": image.get("image_relevance_score"),
        "image_relevance_terms": image.get("image_relevance_terms") or [],
        "image_context_basis": image.get("image_context_basis"),
    }
