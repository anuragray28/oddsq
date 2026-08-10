"""Versioned editorial prompt contracts for OddsQ public surfaces.

The registry keeps product rules outside the writer implementation so a prompt
change is reviewable, attributable, and stored with every generated story.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable


PROMPT_SECTIONS = (
    "top_story",
    "window_story",
    "certain_news",
    "new_markets",
    "live_moves",
    "asset_odds",
    "live_sports",
    "cross_venue",
    "article_update",
    "editorial_judge",
)

CURRENT_PROMPT_FILES = {section: "v1.json" for section in PROMPT_SECTIONS}
CURRENT_PROMPT_FILES["cross_venue"] = "v2.json"

_ALIASES = {
    "hero": "top_story",
    "lead": "top_story",
    "homepage_story": "top_story",
    "window": "window_story",
    "belief_shift": "window_story",
    "certain": "certain_news",
    "new_market": "new_markets",
    "new": "new_markets",
    "live_move": "live_moves",
    "asset_rail": "asset_odds",
    "sports": "live_sports",
    "article": "article_update",
    "judge": "editorial_judge",
}

_REQUIRED_FIELDS = {
    "section",
    "version",
    "purpose",
    "reader",
    "eligible_candidates",
    "exclusion_rules",
    "input_schema",
    "output_schema",
    "headline_word_limit",
    "summary_limit",
    "tone",
    "freshness",
    "lifespan",
    "validation",
    "minimum_model",
    "quality_threshold",
    "instructions",
}


class PromptRegistryError(RuntimeError):
    """Raised when a prompt contract is absent or malformed."""


@dataclass(frozen=True)
class PromptContract:
    section: str
    version: str
    data: dict[str, Any]

    @property
    def quality_threshold(self) -> float:
        return float(self.data["quality_threshold"])

    def for_prompt(self) -> dict[str, Any]:
        """Return the public contract without file-system implementation data."""
        return dict(self.data)


def _registry_root() -> Path:
    return Path(__file__).resolve().parents[2] / "prompts" / "v5"


def normalize_prompt_section(value: Any) -> str | None:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not raw:
        return None
    normalized = _ALIASES.get(raw, raw)
    return normalized if normalized in PROMPT_SECTIONS else None


def section_for_packet(packet: dict[str, Any]) -> str:
    """Choose the editorial contract from explicit routing, then evidence type."""
    signal = packet.get("_raw_signal") if isinstance(packet.get("_raw_signal"), dict) else packet
    event = packet.get("event") if isinstance(packet.get("event"), dict) else {}
    explicit_values = (
        signal.get("editorial_section"),
        signal.get("section_assignment"),
        signal.get("public_section"),
        packet.get("editorial_section"),
    )
    for value in explicit_values:
        section = normalize_prompt_section(value)
        if section:
            return section

    event_route = normalize_prompt_section(signal.get("event_route") or event.get("route"))
    if event_route:
        return event_route
    route = normalize_prompt_section(signal.get("route"))
    if route in {"top_story", "asset_odds", "live_sports", "cross_venue"}:
        return route

    if str(signal.get("source") or "").lower() == "cross_venue":
        return "cross_venue"
    if str(signal.get("window") or signal.get("dominant_window") or "").lower() in {
        "1h", "6h", "24h", "7d", "30d"
    }:
        return "window_story"
    return route or "window_story"


@lru_cache(maxsize=len(PROMPT_SECTIONS))
def load_prompt_contract(section: str) -> PromptContract:
    normalized = normalize_prompt_section(section)
    if not normalized:
        raise PromptRegistryError(f"unknown prompt section: {section}")
    path = _registry_root() / normalized / CURRENT_PROMPT_FILES[normalized]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PromptRegistryError(f"missing prompt contract: {path}") from exc
    except json.JSONDecodeError as exc:
        raise PromptRegistryError(f"invalid prompt contract JSON: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise PromptRegistryError(f"prompt contract must be an object: {path}")
    missing = sorted(_REQUIRED_FIELDS - set(data))
    if missing:
        raise PromptRegistryError(f"prompt contract {path} missing fields: {', '.join(missing)}")
    if normalize_prompt_section(data.get("section")) != normalized:
        raise PromptRegistryError(f"prompt contract section mismatch: {path}")
    version = str(data.get("version") or "").strip()
    if not version:
        raise PromptRegistryError(f"prompt contract has empty version: {path}")
    threshold = float(data.get("quality_threshold"))
    if not 0.0 <= threshold <= 10.0:
        raise PromptRegistryError(f"prompt contract quality threshold is invalid: {path}")
    instructions = data.get("instructions")
    if not isinstance(instructions, list) or not all(str(item).strip() for item in instructions):
        raise PromptRegistryError(f"prompt contract instructions must be a non-empty list: {path}")
    return PromptContract(section=normalized, version=version, data=data)


def contract_for_packet(packet: dict[str, Any]) -> PromptContract:
    return load_prompt_contract(section_for_packet(packet))


def group_packets_by_contract(packets: Iterable[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Return stable groups so one provider request never mixes section jobs."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    order: list[tuple[str, str]] = []
    for packet in packets:
        contract = contract_for_packet(packet)
        key = (contract.section, contract.version)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(packet)
    return [grouped[key] for key in order]


def validate_prompt_registry() -> dict[str, str]:
    """Load every active contract and return section-to-version evidence."""
    return {section: load_prompt_contract(section).version for section in PROMPT_SECTIONS}
