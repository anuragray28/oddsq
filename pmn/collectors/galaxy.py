"""Galaxy Digital research collector.

Fetches research notes/context. Returns raw payloads only.
"""

from typing import Any

from .http import fetch_json, FetchError

# Galaxy does not have a public JSON API for research headlines.
# This collector is a scaffold that can be wired to an RSS feed,
# a partner API, or a static research digest endpoint.
GALAXY_RESEARCH_RSS = "https://www.galaxy.com/research/feed/"


def fetch_research_rss():
    """Fetch Galaxy research RSS feed as text."""
    from .http import fetch_text
    return fetch_text(GALAXY_RESEARCH_RSS)


def collect_all() -> dict[str, Any]:
    """Collect raw Galaxy data.

    Returns a dict with 'rss_text' key. Expand as needed.
    """
    try:
        text = fetch_research_rss()
        return {"rss_text": text, "error": None}
    except FetchError as e:
        return {"rss_text": None, "error": str(e)}
