"""Contextual bandit stub for headline / copy variant selection."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any


class BanditSelector:
    """Epsilon-greedy bandit with incremental mean updates and persistent JSONL logging."""

    def __init__(
        self,
        actions: list[str] | None = None,
        epsilon: float = 0.1,
        log_path: str = "out/bandit_log.jsonl",
    ):
        self.actions = list(actions) if actions else []
        self.epsilon = float(epsilon)
        self.log_path = Path(log_path)
        self.counts: dict[str, int] = {a: 0 for a in self.actions}
        self.values: dict[str, float] = {a: 0.0 for a in self.actions}
        self._ensure_log_dir()

    def _ensure_log_dir(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def select(self, context: Any = None) -> str:
        """Choose an action.  Explores randomly with probability ``epsilon``."""
        if not self.actions:
            return ""

        if random.random() < self.epsilon:
            action = random.choice(self.actions)
            is_explore = True
        else:
            max_val = max(self.values.values())
            best = [a for a in self.actions if self.values[a] == max_val]
            action = random.choice(best)
            is_explore = False

        self._log({
            "event": "select",
            "action": action,
            "context": context,
            "is_explore": is_explore,
            "values": self.values.copy(),
        })
        return action

    def update(self, action: str, reward: float) -> None:
        """Update the estimated value for an action after observing a reward."""
        if action not in self.actions:
            return
        self.counts[action] = self.counts.get(action, 0) + 1
        n = self.counts[action]
        self.values[action] = self.values[action] + (reward - self.values[action]) / n
        self._log({
            "event": "update",
            "action": action,
            "reward": reward,
            "counts": self.counts.copy(),
            "values": self.values.copy(),
        })

    def _log(self, record: dict[str, Any]) -> None:
        """Append a JSON line to the bandit log.  Failures are swallowed."""
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except Exception:
            pass
