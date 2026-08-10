"""Core data types for the PMN intelligence engine.

These types form the contract between Sense, Synthesize, Report, and Learn.
They are plain dataclasses so the engine stays inspectable and cheap.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class FreshnessLabel(str, Enum):
    BREAKING_NOW = "breaking_now"
    FRESH = "fresh"
    DEVELOPING = "developing"
    SLOW_BURN = "slow_burn"
    AGING = "aging"
    STALE = "stale"


class Route(str, Enum):
    IGNORE = "ignore"
    TRACK_ONLY = "track_only"
    LIVE_MOVE = "live_move"
    BRIEF = "brief"
    HOMEPAGE = "homepage"
    HERO = "hero"
    API_ONLY = "api_only"


class StoryType(str, Enum):
    BREAKING_MOVE = "breaking_move"
    LIVE_REPRICING = "live_repricing"
    SUSTAINED_BELIEF_SHIFT = "sustained_belief_shift"
    REVERSAL = "reversal"
    THRESHOLD_CROSSING = "threshold_crossing"
    FIRST_LIQUID_BOARD = "first_liquid_board"
    API_EDGE_ALERT = "api_edge_alert"
    SOCIAL_POST = "social_post"


@dataclass
class LayeredScores:
    """All editorial scores computed for a single signal/candidate.

    Each score is 0-100 except duplication_penalty which is subtracted.
    """

    attention: float = 0.0
    narrative: float = 0.0
    conviction: float = 0.0
    motion: float = 0.0
    freshness: float = 0.0
    brand_fit: float = 0.0
    duplication_penalty: float = 0.0

    # Composite scores for different surfaces
    edge: float = field(init=False)
    hero: float = field(init=False)
    homepage: float = field(init=False)
    brief: float = field(init=False)
    live_move: float = field(init=False)
    api: float = field(init=False)

    # Weights exposed so callers can tune or explain
    HERO_WEIGHTS = {
        "attention": 0.28,
        "narrative": 0.18,
        "conviction": 0.18,
        "motion": 0.16,
        "freshness": 0.10,
        "brand_fit": 0.10,
    }
    HOMEPAGE_WEIGHTS = {
        "attention": 0.24,
        "narrative": 0.20,
        "conviction": 0.18,
        "motion": 0.16,
        "freshness": 0.10,
        "brand_fit": 0.12,
    }
    BRIEF_WEIGHTS = {
        "attention": 0.22,
        "narrative": 0.20,
        "conviction": 0.16,
        "motion": 0.18,
        "freshness": 0.08,
        "brand_fit": 0.16,
    }
    LIVE_MOVE_WEIGHTS = {
        "attention": 0.12,
        "narrative": 0.10,
        "conviction": 0.22,
        "motion": 0.32,
        "freshness": 0.18,
        "brand_fit": 0.06,
    }
    API_WEIGHTS = {
        "attention": 0.16,
        "narrative": 0.10,
        "conviction": 0.26,
        "motion": 0.26,
        "freshness": 0.18,
        "brand_fit": 0.04,
    }

    def __post_init__(self) -> None:
        self.edge = self._weighted({k: 1.0 for k in self.HERO_WEIGHTS})
        self.hero = self._weighted(self.HERO_WEIGHTS)
        self.homepage = self._weighted(self.HOMEPAGE_WEIGHTS)
        self.brief = self._weighted(self.BRIEF_WEIGHTS)
        self.live_move = self._weighted(self.LIVE_MOVE_WEIGHTS)
        self.api = self._weighted(self.API_WEIGHTS)

    def _weighted(self, weights: dict[str, float]) -> float:
        base = (
            weights.get("attention", 0.0) * max(0.0, self.attention)
            + weights.get("narrative", 0.0) * max(0.0, self.narrative)
            + weights.get("conviction", 0.0) * max(0.0, self.conviction)
            + weights.get("motion", 0.0) * max(0.0, self.motion)
            + weights.get("freshness", 0.0) * max(0.0, self.freshness)
            + weights.get("brand_fit", 0.0) * max(0.0, self.brand_fit)
        )
        return max(0.0, min(100.0, base - self.duplication_penalty))

    def to_dict(self) -> dict[str, float]:
        return {
            "attention": round(self.attention, 2),
            "narrative": round(self.narrative, 2),
            "conviction": round(self.conviction, 2),
            "motion": round(self.motion, 2),
            "freshness": round(self.freshness, 2),
            "brand_fit": round(self.brand_fit, 2),
            "duplication_penalty": round(self.duplication_penalty, 2),
            "edge_score": round(self.edge, 2),
            "hero_score": round(self.hero, 2),
            "homepage_score": round(self.homepage, 2),
            "brief_score": round(self.brief, 2),
            "live_move_score": round(self.live_move, 2),
            "api_score": round(self.api, 2),
        }


@dataclass
class MarketEventCandidate:
    """One market that changed, with all windows merged into a single view."""

    market_id: str
    source: str
    question: str
    slug: str = ""
    category: str = ""
    cluster_key: str = ""
    current_probability: float | None = None
    previous_probability: float | None = None
    deltas: dict[str, float] = field(default_factory=dict)
    volumes: dict[str, float | None] = field(default_factory=dict)
    liquidities: dict[str, float | None] = field(default_factory=dict)
    dominant_window: str = ""
    supporting_windows: list[str] = field(default_factory=list)
    trigger_types: list[str] = field(default_factory=list)
    reason_codes: list[str] = field(default_factory=list)
    severity: str = "low"
    confidence: float = 0.0
    detected_at: str = ""
    updated_at: str = ""
    freshness_label: FreshnessLabel = FreshnessLabel.FRESH
    scores: LayeredScores = field(default_factory=LayeredScores)
    features: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "market_id": self.market_id,
            "source": self.source,
            "question": self.question,
            "slug": self.slug,
            "category": self.category,
            "cluster_key": self.cluster_key,
            "current_probability": self.current_probability,
            "previous_probability": self.previous_probability,
            "deltas": self.deltas,
            "dominant_window": self.dominant_window,
            "supporting_windows": self.supporting_windows,
            "trigger_types": self.trigger_types,
            "reason_codes": self.reason_codes,
            "severity": self.severity,
            "confidence": self.confidence,
            "detected_at": self.detected_at,
            "updated_at": self.updated_at,
            "freshness_label": self.freshness_label.value,
            "scores": self.scores.to_dict(),
            "features": self.features,
        }


@dataclass
class NarrativeCandidate:
    """A synthesized story/intel angle, possibly merging multiple related markets."""

    cluster_key: str
    lead_market_id: str
    lead_candidate: MarketEventCandidate
    supporting_candidates: list[MarketEventCandidate] = field(default_factory=list)
    narrative_angle: str = ""
    strongest_evidence: list[str] = field(default_factory=list)
    counter_signals: list[str] = field(default_factory=list)
    route: Route = Route.TRACK_ONLY
    story_type: StoryType = StoryType.LIVE_REPRICING
    report_plan: ReportPlan | None = None
    freshness_label: FreshnessLabel = FreshnessLabel.FRESH
    is_duplicate_suppressed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_key": self.cluster_key,
            "lead_market_id": self.lead_market_id,
            "lead_candidate": self.lead_candidate.to_dict(),
            "supporting_candidates": [c.to_dict() for c in self.supporting_candidates],
            "narrative_angle": self.narrative_angle,
            "strongest_evidence": self.strongest_evidence,
            "counter_signals": self.counter_signals,
            "route": self.route.value,
            "story_type": self.story_type.value,
            "freshness_label": self.freshness_label.value,
            "is_duplicate_suppressed": self.is_duplicate_suppressed,
        }


@dataclass
class ReportPlan:
    """Structured packet handed to the writer."""

    story_type: StoryType = StoryType.LIVE_REPRICING
    headline_intent: str = ""
    subtitle_intent: str = ""
    article_type: str = ""
    evidence_bullets: list[str] = field(default_factory=list)
    what_changed: str = ""
    why_now: str = ""
    why_it_matters: str = ""
    probability_summary: str = ""
    caveats: list[str] = field(default_factory=list)
    forbidden_phrases: list[str] = field(default_factory=list)
    rewrite_decision: str = "new"
    target_outputs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "story_type": self.story_type.value,
            "headline_intent": self.headline_intent,
            "subtitle_intent": self.subtitle_intent,
            "article_type": self.article_type,
            "evidence_bullets": self.evidence_bullets,
            "what_changed": self.what_changed,
            "why_now": self.why_now,
            "why_it_matters": self.why_it_matters,
            "probability_summary": self.probability_summary,
            "caveats": self.caveats,
            "forbidden_phrases": self.forbidden_phrases,
            "rewrite_decision": self.rewrite_decision,
            "target_outputs": self.target_outputs,
        }
