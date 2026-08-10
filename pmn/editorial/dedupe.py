"""PMN duplication penalty and no-repetition engine.

Deterministic, stateless logic for penalizing signals that repeat live markets,
clusters, or narratives.
"""

from __future__ import annotations

from typing import Any


class DuplicationTracker:
    """Track live market/cluster/narrative keys and compute duplication penalties.

    This is intentionally lightweight and can be rebuilt each cycle from the
    stories table or from an in-memory cache.
    """

    def __init__(
        self,
        live_market_ids: set[str] | None = None,
        live_cluster_keys: set[str] | None = None,
        live_narrative_angles: set[str] | None = None,
    ) -> None:
        self.live_market_ids = set(live_market_ids or ())
        self.live_cluster_keys = set(live_cluster_keys or ())
        self.live_narrative_angles = set(live_narrative_angles or ())

    @classmethod
    def from_stories(cls, stories: list[dict[str, Any]]) -> "DuplicationTracker":
        """Build a tracker from live story dicts."""
        market_ids: set[str] = set()
        cluster_keys: set[str] = set()
        narrative_angles: set[str] = set()
        for st in stories:
            if st.get("market_id"):
                market_ids.add(str(st["market_id"]))
            if st.get("cluster_key"):
                cluster_keys.add(str(st["cluster_key"]))
            if st.get("narrative_angle"):
                narrative_angles.add(str(st["narrative_angle"]).lower().strip())
        return cls(market_ids, cluster_keys, narrative_angles)

    def penalty(
        self,
        market_id: str,
        cluster_key: str,
        narrative_angle: str = "",
    ) -> float:
        """Return duplication penalty 0-100.

        Same market already live: very high penalty.
        Same cluster already live: high penalty.
        Same narrative angle: moderate penalty.
        """
        score = 0.0
        if market_id and market_id in self.live_market_ids:
            score += 80.0
        if cluster_key and cluster_key in self.live_cluster_keys:
            score += 50.0
        if narrative_angle and narrative_angle.lower().strip() in self.live_narrative_angles:
            score += 30.0
        return min(100.0, score)

    def is_duplicate(
        self,
        market_id: str,
        cluster_key: str,
        narrative_angle: str = "",
        threshold: float = 30.0,
    ) -> bool:
        return self.penalty(market_id, cluster_key, narrative_angle) >= threshold


def duplication_penalty(
    market_id: str,
    cluster_key: str,
    live_market_ids: set[str],
    live_cluster_keys: set[str],
    live_narrative_angles: set[str] | None = None,
) -> float:
    """Stateless helper for duplication penalty."""
    tracker = DuplicationTracker(live_market_ids, live_cluster_keys, live_narrative_angles)
    return tracker.penalty(market_id, cluster_key)


def deduplicate_candidates(
    candidates: list[dict[str, Any]],
    tracker: DuplicationTracker,
    keep_threshold: float = 30.0,
) -> list[dict[str, Any]]:
    """Filter or mark candidates based on duplication.

    Returns candidates sorted by duplication penalty ascending, with a
    ``is_duplicate_suppressed`` flag added when penalty >= keep_threshold.
    """
    out: list[dict[str, Any]] = []
    for cand in candidates:
        market_id = str(cand.get("market_id") or "")
        cluster_key = str(cand.get("cluster_key") or "")
        narrative = str(cand.get("narrative_angle") or "")
        pen = tracker.penalty(market_id, cluster_key, narrative)
        enriched = dict(cand)
        enriched["duplication_penalty"] = pen
        enriched["is_duplicate_suppressed"] = pen >= keep_threshold
        out.append(enriched)
    return sorted(out, key=lambda x: x["duplication_penalty"])
