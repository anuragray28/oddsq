"""Typed story object schema.

Plain dicts with validation, not Pydantic (no external deps).
"""

from __future__ import annotations

from typing import Any


class Story:
    """Canonical PMN story object."""

    REQUIRED_FIELDS = (
        "story_id",
        "signal_id",
        "market_id",
        "headline",
        "subtitle",
        "probability",
        "delta_points",
        "caveat",
        "source_url",
    )

    def __init__(self, data: dict[str, Any]):
        self.data = dict(data)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.data)

    def is_valid(self) -> tuple[bool, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if self.data.get(f) is None or self.data.get(f) == ""]
        ok = len(missing) == 0
        return ok, missing


class SocialDraft:
    """Canonical social post draft."""

    REQUIRED_FIELDS = ("post_id", "signal_id", "story_id", "x_text")

    def __init__(self, data: dict[str, Any]):
        self.data = dict(data)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.data)

    def is_valid(self) -> tuple[bool, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if self.data.get(f) is None or self.data.get(f) == ""]
        return len(missing) == 0, missing
