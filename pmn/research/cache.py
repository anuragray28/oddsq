"""Lightweight research cache for PMN external context.

Stores compact news/research summaries keyed by event_slug or cluster_key.
Future research APIs (OpenAI web search, Perplexity, etc.) can plug into
fetch_research_context().
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from html import unescape
import urllib.parse
import urllib.request
from typing import Any
from xml.etree import ElementTree as ET

from ..storage.db import utc_now


DEFAULT_RESEARCH_TTL_HOURS = 6.0
DEFAULT_RESEARCH_LIMIT = 5
DEFAULT_RESEARCH_TIMEOUT_SECONDS = 4


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS research_cache (
            cache_key TEXT PRIMARY KEY,
            context_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_expires ON research_cache(expires_at)"
    )


def get_research_context(
    conn: sqlite3.Connection,
    cache_key: str,
    ttl_hours: float = DEFAULT_RESEARCH_TTL_HOURS,
) -> list[dict[str, Any]]:
    """Return cached research context if it exists and is not stale."""
    try:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT context_json FROM research_cache WHERE cache_key = ? AND expires_at > ?",
            (cache_key, utc_now()),
        ).fetchone()
    except sqlite3.OperationalError:
        return []
    if not row:
        return []
    try:
        parsed = json.loads(row["context_json"])
        if isinstance(parsed, list):
            return parsed
    except Exception:
        pass
    return []


def store_research_context(
    conn: sqlite3.Connection,
    cache_key: str,
    context: list[dict[str, Any]],
    ttl_hours: float = DEFAULT_RESEARCH_TTL_HOURS,
) -> None:
    """Store or refresh research context for a given key."""
    _ensure_table(conn)
    now = utc_now()
    # Simple TTL calculation: append hours to ISO string is crude but sufficient
    # for comparison strings. A robust version would use datetime objects.
    from datetime import datetime, timedelta, timezone
    try:
        dt = datetime.fromisoformat(now.replace("Z", "+00:00"))
        expires = (dt + timedelta(hours=ttl_hours)).isoformat().replace("+00:00", "Z")
    except Exception:
        expires = now
    conn.execute(
        """
        INSERT INTO research_cache (cache_key, context_json, created_at, expires_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            context_json = excluded.context_json,
            created_at = excluded.created_at,
            expires_at = excluded.expires_at
        """,
        (cache_key, json.dumps(context, ensure_ascii=False, default=str), now, expires),
    )


def normalize_research_item(item: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize one external article/research item for story-page use."""
    title = str(item.get("title") or item.get("headline") or "").strip()
    url = str(item.get("url") or item.get("link") or "").strip()
    source_raw = item.get("source") or item.get("publisher") or item.get("domain") or "Source"
    if isinstance(source_raw, dict):
        source = str(source_raw.get("name") or "Source").strip()
    else:
        source = str(source_raw or "Source").strip()
    summary = _clean_text(item.get("summary") or item.get("description") or item.get("snippet") or "")
    published_at = str(item.get("publishedAt") or item.get("published_at") or item.get("seendate") or "").strip()
    if not title or not url:
        return None
    return {
        "source": source[:80],
        "title": title[:240],
        "url": url,
        "summary": summary[:500],
        "published_at": published_at,
    }


def _clean_text(value: Any) -> str:
    text = unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _fetch_newsapi(query: str, api_key: str, limit: int) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({
        "q": query,
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": min(limit, 10),
        "apiKey": api_key,
    })
    with urllib.request.urlopen(f"https://newsapi.org/v2/everything?{params}", timeout=DEFAULT_RESEARCH_TIMEOUT_SECONDS) as res:
        data = json.loads(res.read().decode("utf-8"))
    return [
        normalized for item in data.get("articles", [])
        if (normalized := normalize_research_item({
            "source": item.get("source"),
            "title": item.get("title"),
            "url": item.get("url"),
            "summary": item.get("description"),
            "publishedAt": item.get("publishedAt"),
        }))
    ][:limit]


def _fetch_gdelt(query: str, limit: int) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({
        "query": query,
        "mode": "ArtList",
        "format": "json",
        "maxrecords": min(limit, 10),
        "sort": "HybridRel",
    })
    with urllib.request.urlopen(f"https://api.gdeltproject.org/api/v2/doc/doc?{params}", timeout=DEFAULT_RESEARCH_TIMEOUT_SECONDS) as res:
        data = json.loads(res.read().decode("utf-8"))
    return [
        normalized for item in data.get("articles", [])
        if (normalized := normalize_research_item({
            "source": item.get("sourceCommonName") or item.get("domain"),
            "title": item.get("title"),
            "url": item.get("url"),
            "summary": item.get("seendate"),
            "publishedAt": item.get("seendate"),
        }))
    ][:limit]


def _clean_google_title(title: str) -> tuple[str, str]:
    text = unescape(str(title or "").strip())
    if " - " not in text:
        return text, "Google News"
    headline, source = text.rsplit(" - ", 1)
    headline = headline.strip() or text
    source = source.strip() or "Google News"
    return headline, source


def _fetch_google_news_rss(query: str, limit: int) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({
        "q": query,
        "hl": "en-US",
        "gl": "US",
        "ceid": "US:en",
    })
    url = f"https://news.google.com/rss/search?{params}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PMN/1.0 (+https://polymarket.com)",
            "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=DEFAULT_RESEARCH_TIMEOUT_SECONDS) as res:
        xml_text = res.read().decode("utf-8", errors="ignore")
    root = ET.fromstring(xml_text)
    rows: list[dict[str, Any]] = []
    for item in root.findall(".//item"):
        raw_title = item.findtext("title") or ""
        headline, source = _clean_google_title(raw_title)
        normalized = normalize_research_item({
            "source": item.findtext("source") or source,
            "title": headline,
            "url": item.findtext("link"),
            "summary": item.findtext("description") or raw_title,
            "publishedAt": item.findtext("pubDate"),
        })
        if normalized:
            rows.append(normalized)
        if len(rows) >= limit:
            break
    return rows


def fetch_research_context(
    query: str,
    api_key: str | None = None,
    provider: str | None = None,
    limit: int = DEFAULT_RESEARCH_LIMIT,
) -> list[dict[str, Any]]:
    """Fetch normalized external context from a configured provider.

    Supported now:
    - NEWSAPI when PMN_NEWS_API_KEY is available.
    - Google News RSS as a no-key default.
    - GDELT as an explicit fallback when PMN_RESEARCH_PROVIDER=gdelt.

    The function fails closed and returns [] so publishing never breaks.
    """
    provider_name = (provider or os.environ.get("PMN_RESEARCH_PROVIDER") or "").strip().lower()
    key = api_key or os.environ.get("PMN_NEWS_API_KEY") or os.environ.get("NEWSAPI_KEY")
    if not query:
        return []
    try:
        if provider_name == "newsapi" and key:
            return _fetch_newsapi(query, key, limit)
        if provider_name in {"google", "googlenews", "google_news", "google-news"}:
            return _fetch_google_news_rss(query, limit)
        if provider_name == "gdelt":
            return _fetch_gdelt(query, limit)
        if key:
            rows = _fetch_newsapi(query, key, limit)
            if rows:
                return rows
        rows = _fetch_google_news_rss(query, limit)
        if rows:
            return rows
        return _fetch_gdelt(query, limit)
    except Exception:
        return []
    return []
