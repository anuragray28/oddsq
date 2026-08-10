"""Conservative per-cycle AI budget gates.

The budget layer is intentionally small: it gives the orchestrator a clear
answer about whether a costly writer/image operation should run this cycle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CycleBudget:
    """Small deterministic per-cycle spend guard."""

    max_story_generations: int = 4
    max_story_rewrites: int = 2
    story_generations: int = 0
    story_rewrites: int = 0
    denials: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_config(cls, config: dict[str, Any] | None = None) -> "CycleBudget":
        cfg = config or {}
        return cls(
            max_story_generations=int(cfg.get("max_story_generations_per_cycle", 4)),
            max_story_rewrites=int(cfg.get("max_story_rewrites_per_cycle", 2)),
        )

    def allow_story_generation(self, action: str, story_id: str | None = None) -> bool:
        """Return True if this cycle can spend a story generation slot."""
        if action == "update_existing":
            if self.story_rewrites >= self.max_story_rewrites:
                self.denials.append({"type": "story_rewrite", "story_id": story_id, "reason": "cycle_budget_exhausted"})
                return False
            self.story_rewrites += 1
            return True

        if action == "publish_new":
            self.story_generations += 1
            return True

        if self.story_generations >= self.max_story_generations:
            self.denials.append({"type": "story_generation", "story_id": story_id, "reason": "cycle_budget_exhausted"})
            return False
        self.story_generations += 1
        return True

    def summary(self) -> dict[str, Any]:
        return {
            "story_generations": self.story_generations,
            "story_rewrites": self.story_rewrites,
            "max_story_generations": self.max_story_generations,
            "max_story_rewrites": self.max_story_rewrites,
            "denials": self.denials,
        }
