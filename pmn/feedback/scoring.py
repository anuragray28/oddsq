"""Feedback score computation for PMN signals and stories.

Weights are configurable. The formula rewards engagement and penalizes
high bounce rates.
"""

from __future__ import annotations

import math
from typing import Any


def _normalize(value: float | None, cap: float = 1.0) -> float:
    """Normalize a value, capping at cap."""
    if value is None or not math.isfinite(value):
        return 0.0
    return min(float(value), cap) / cap if cap > 0 else 0.0


def compute_feedback_score(
    unique_views: int | None = None,
    dwell_seconds: float | None = None,
    source_clicks: int | None = None,
    shares: int | None = None,
    api_pulls: int | None = None,
    bounce_rate: float | None = None,
    x_bookmarks: int | None = None,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compute a composite feedback score from raw metrics.

    Returns dict with:
        - score: float 0-100+
        - breakdown: dict of weighted contributions
        - weights_used: dict
    """
    w = dict(weights) if weights else {}
    defaults = {
        "unique_views": 1.0,
        "dwell_time": 1.5,
        "source_clicks": 2.0,
        "shares": 2.0,
        "api_pulls": 1.2,
        "bounce_rate": -1.0,
        "x_bookmarks": 1.5,
    }
    for k, v in defaults.items():
        w.setdefault(k, v)

    # Normalize inputs (simple log1p scaling for counts)
    nu = math.log1p(unique_views or 0)
    nd = math.log1p(dwell_seconds or 0)
    nc = math.log1p(source_clicks or 0)
    ns = math.log1p(shares or 0)
    na = math.log1p(api_pulls or 0)
    nb = bounce_rate or 0.0
    nx = math.log1p(x_bookmarks or 0)

    # Soft caps per metric (empirically tuned)
    nu = min(nu, 5.0) / 5.0
    nd = min(nd, 4.0) / 4.0
    nc = min(nc, 3.0) / 3.0
    ns = min(ns, 3.0) / 3.0
    na = min(na, 3.0) / 3.0
    nx = min(nx, 3.0) / 3.0

    contributions = {
        "unique_views": w["unique_views"] * nu,
        "dwell_time": w["dwell_time"] * nd,
        "source_clicks": w["source_clicks"] * nc,
        "shares": w["shares"] * ns,
        "api_pulls": w["api_pulls"] * na,
        "bounce_rate": w["bounce_rate"] * _normalize(nb),
        "x_bookmarks": w["x_bookmarks"] * nx,
    }

    raw_score = sum(contributions.values())
    # Scale to roughly 0-100 range
    score = round(max(0.0, raw_score * 10.0), 2)

    return {
        "score": score,
        "breakdown": {k: round(v, 4) for k, v in contributions.items()},
        "weights_used": {k: v for k, v in w.items()},
    }
