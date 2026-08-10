"""Manual owner-approved story image overrides for PMN.

This module is deliberately separate from generated-image queues.  It does not
call any image model and does not spend image budget.  It only lets PMN use an
owner-supplied image that has already passed Hermes/editorial QA.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_OVERRIDE_PATH = Path("data/manual_story_images.json")

_NULL_IMAGE_FIELDS = {
    "manual_image": None,
    "image_url": None,
    "image_alt": None,
    "image_caption": None,
    "image_credit": None,
    "image_provider": None,
    "image_source_url": None,
    "image_license": None,
    "image_license_url": None,
    "image_rights_status": None,
    "image_query": None,
    "image_relevance_score": None,
    "image_relevance_terms": [],
    "image_context_basis": None,
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _load_overrides(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or (_repo_root() / _OVERRIDE_PATH)
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(data, dict):
        data = data.get("images") or []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _tokens(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        out.add(text)
        out.add(text.lower())
    return out


def _story_tokens(story: dict[str, Any], signal: dict[str, Any] | None = None) -> set[str]:
    signal = signal or {}
    return _tokens(
        story.get("slug"), signal.get("slug"),
        story.get("story_id"), story.get("storyId"), signal.get("story_id"), signal.get("storyId"),
        story.get("market_id"), story.get("marketId"), signal.get("market_id"), signal.get("marketId"),
        story.get("market_slug"), story.get("marketSlug"), signal.get("market_slug"), signal.get("marketSlug"),
        story.get("event_slug"), story.get("eventSlug"), signal.get("event_slug"), signal.get("eventSlug"),
    )


def _override_tokens(row: dict[str, Any]) -> set[str]:
    keys = row.get("match") if isinstance(row.get("match"), dict) else row
    if not isinstance(keys, dict):
        keys = row
    return _tokens(
        keys.get("slug"), keys.get("story_id"), keys.get("storyId"),
        keys.get("market_id"), keys.get("marketId"),
        keys.get("market_slug"), keys.get("marketSlug"),
        keys.get("event_slug"), keys.get("eventSlug"),
    )


def select_manual_image(story: dict[str, Any], signal: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return an owner-approved manual image override for this story, if any."""
    story_keys = _story_tokens(story, signal)
    if not story_keys:
        return None
    for row in _load_overrides():
        if row.get("enabled") is False:
            continue
        if story_keys.intersection(_override_tokens(row)):
            return row
    return None


def apply_manual_image(story: dict[str, Any], signal: dict[str, Any] | None = None) -> dict[str, Any]:
    image = select_manual_image(story, signal)
    if not image:
        return {}
    url = str(image.get("image_url") or image.get("url") or "").strip()
    if not url:
        return {}
    return {
        "manual_image": image,
        "image_url": url,
        "image_alt": image.get("image_alt") or image.get("alt") or "PMN story image",
        "image_caption": image.get("image_caption") or image.get("caption") or "Owner-approved PMN editorial illustration.",
        "image_credit": image.get("image_credit") or image.get("credit") or "Owner / ChatGPT via PMN",
        "image_provider": image.get("image_provider") or image.get("provider") or "manual_chatgpt_owner_via_telegram",
        "image_source_url": image.get("image_source_url") or image.get("source_url") or url,
        "image_license": image.get("image_license") or image.get("license") or "Owner-supplied AI-generated image; approved for PMN use",
        "image_license_url": image.get("image_license_url") or image.get("license_url") or image.get("image_source_url") or image.get("source_url") or url,
        "image_rights_status": image.get("image_rights_status") or image.get("rights_status") or "owner_supplied_generated",
        "image_query": image.get("image_query") or "manual_chatgpt_owner",
        "image_relevance_score": image.get("image_relevance_score", 1.0),
        "image_relevance_terms": image.get("image_relevance_terms") or [],
        "image_context_basis": image.get("image_context_basis") or "owner_manual_qa_override",
    }


def null_manual_image_fields() -> dict[str, Any]:
    return dict(_NULL_IMAGE_FIELDS)
