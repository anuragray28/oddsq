"""Galaxy raw payload -> normalized market record.

Galaxy does not provide prediction markets, only research context.
This normalizer returns research notes that can be attached to stories.
"""

from typing import Any


def normalize_galaxy_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize Galaxy research payload.

    Returns a list of research-note dicts (not market records).
    """
    results = []
    rss_text = payload.get("rss_text")
    if rss_text:
        results.append({
            "source": "Galaxy",
            "kind": "research_note",
            "title": "Galaxy Research Digest",
            "body": rss_text[:2000] if len(rss_text) > 2000 else rss_text,
            "url": "https://www.galaxy.com/research/",
            "raw": payload,
        })
    return results
