"""Generate structured visual card specs for social posts.

Gen 2: separate social card spec from article image.
"""

from typing import Any

from ..storage.db import make_id, utc_now


def build_visual_spec(signal: dict[str, Any], story: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a visual spec dict for card rendering or image generation."""
    headline = story.get("headline") if story else signal.get("headline", "")
    prob = signal.get("current_probability")
    prev = signal.get("previous_probability")
    delta = signal.get("delta_points") or 0
    window = signal.get("window", "")
    source = signal.get("source", "")

    return {
        "image_id": make_id("img", signal.get("signal_id", "unk")[-16:]),
        "style": "pmn_branded_news_card",
        "headline": headline,
        "subject": signal.get("question", "probability board"),
        "chart": {
            "type": "delta_card",
            "current_probability": prob,
            "previous_probability": prev,
            "delta_points": delta,
            "window": window,
        },
        "source": source,
        "palette": "terminal_newsroom",
        "restrictions": [
            "no photorealistic fake event imagery",
            "no platform logos",
            "no invented news scene",
            "no text baked into image",
        ],
        "created_at": utc_now(),
    }


def build_social_visual_spec(
    signal: dict[str, Any],
    story: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a social-specific visual spec that's more engaging and shareable."""
    headline = story.get("headline") if story else signal.get("headline", "")
    prob = signal.get("current_probability")
    delta = signal.get("delta_points") or 0
    window = signal.get("window", "")
    source = signal.get("source", "")
    category = signal.get("category", "")

    return {
        "image_id": make_id("soc", signal.get("signal_id", "unk")[-16:]),
        "style": "pmn_social_card",
        "headline": headline,
        "subject": signal.get("question", "probability board"),
        "chart": {
            "type": "social_delta_card",
            "current_probability": prob,
            "delta_points": delta,
            "window": window,
            "show_numbers": True,
        },
        "source": source,
        "category": category,
        "palette": "terminal_newsroom_social",
        "restrictions": [
            "no photorealistic fake event imagery",
            "no platform logos",
            "no invented news scene",
            "must be readable at small sizes",
        ],
        "created_at": utc_now(),
    }
