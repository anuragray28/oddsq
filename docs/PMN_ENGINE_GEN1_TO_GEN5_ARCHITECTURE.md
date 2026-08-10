# PMN Engine: Gen 1 → Gen 5 Architecture

## Overview

PMN is a prediction-market media agency. The engine converts raw prediction-market data into publishable news signals, stories, and social posts. It senses market movement, curates real signal from noise, writes sharp copy, publishes across surfaces, measures response, and learns from feedback.

This document describes the architecture after the Gen 1–5 upgrade.

## Pipeline

```
Sources → Storage → Sense → Curate → Write → Publish → Measure → Learn
```

### Sources
- Polymarket (on-chain + Gamma API)
- Kalshi (regulated US markets)
- Galaxy Research (institutional research notes)
- Historical archive (replay training)

### Storage
- SQLite today (`pmn.db`)
- Postgres migration path preserved
- `market_snapshots` stores every observed state
- `feature_store` caches computed features

### Sense (`pmn/signals/`)
- **Delta engine** compares current snapshot to prior snapshots across 10 windows: 5m, 15m, 1h, 3h, 6h, 24h, 3d, 7d, 14d, 30d
- **Trigger taxonomy**: velocity_spike, sustained_grind, breakout, reversal, threshold_crossing, liquidity_surge, volume_anomaly, new_liquid_board, consensus_lock, tail_wake_up
- **Features**: slope, acceleration, volatility, max_drawdown, whipsaw_score, persistence_score, volume_zscore, liquidity_zscore, cluster_confirmation_score
- Every signal has: `trigger_type`, `severity`, `confidence`, `reason_codes`, `feature_snapshot`

### Curate (`pmn/curation/` + `pmn/learning/`)
- Deterministic editorial scoring (volume, liquidity, freshness, topic seriousness)
- Hybrid learned ranker with fallback
- Safety gates: weird/spam rejection, near-settled penalty, duplicate cluster suppression
- Diversification: lead (1), hot (3), sharp (5), browse (rest)

### Write (`pmn/reporter/`)
- **Rule-based fallback**: `rule_based.py` — deterministic templates, always works
- **Hermes/LLM writer**: `hermes_engine.py` — generates sharp financial-news copy
- **Quality gate**: numeric preservation, banned phrase detection, unsupported causality check, headline repetition guard
- **Variants**: multiple headline/body variants stored in `story_variants`, best selected by quality score

### Publish (`pmn/publish/`)
- Website payload (`data.json`, `out/frontend/v2/`)
- Static API (`out/api/`)
- Story HTML pages (`stories/`)
- Social queue (`out/social/`)
- Share-card SVGs

### Measure (`pmn/feedback/`)
- Raw events: `story_events` table
- Aggregated feedback: `signal_feedback` table
- Metrics: views, unique_views, dwell_time, scroll_depth, source_clicks, shares, api_pulls, X engagement
- Feedback score: weighted composite

### Learn (`pmn/learning/`)
- **Feature vectors**: dense feature representation per signal
- **Ranker**: hybrid deterministic + learned weights
- **Model registry**: versioned models with champion/challenger promotion
- **Bandit**: contextual bandit for headline variant selection
- **Feedback attribution**: correlate performance back to features and variants

## Key Design Decisions

1. **Deterministic fallback everywhere**: If ML/LLM fails, PMN still publishes safe rule-based output.
2. **Versioned decisions**: Every published item has prediction logs with feature_version, model_version, prompt_version.
3. **Reproducible**: Given source snapshots + feature JSON + ranker version + writer version, we can explain why it was published.
4. **Self-learning with eval gates**: Live feedback proposes improvements, but updates only ship after offline eval and safety checks.
5. **No token-burning**: Runs locally on a laptop. LLM calls are optional and cached.

## File Map

```
pmn/
  signals/
    delta.py          — expanded time windows + trend features
    triggers.py       — rich taxonomy with severity/confidence/reason_codes
  features/
    market_features.py   — feature vector builder
    trend_features.py    — slope, acceleration, volatility, breakout
    volume_features.py   — volume anomaly, z-scores, velocity
    cluster_features.py  — cross-market context, confirmation, duplicates
  curation/
    scoring.py        — deterministic editorial scoring
    policy.py         — topic quality rules
    clustering.py     — deterministic topic clusters
  reporter/
    rule_based.py     — deterministic fallback writer
    packet.py         — structured writer input
    hermes_engine.py  — LLM writer interface
    quality_gate.py   — strict copy quality checks
    variants.py       — variant generation and selection
    style_guide.py    — tone and pattern rules
  publish/
    frontend.py       — website payload generation
    api_static.py     — static API files
    stories.py        — story HTML pages
    social_queue.py   — social post queue
  feedback/
    events.py         — raw telemetry logging
    aggregate.py      — feedback aggregation
    scoring.py        — composite feedback score
  learning/
    features.py       — feature vector spec
    ranker.py         — hybrid ranker
    predict.py        — prediction helpers
    train_ranker.py   — training from feedback
    model_registry.py — model versioning
    champion_challenger.py — safe promotion
    bandit.py         — contextual bandit
    feedback_attribution.py — performance attribution
  monitoring/
    drift.py          — drift detection
  orchestrator/
    runner.py         — main cycle runner
    jobs.py           — base jobs
    jobs_gen2.py      — Gen 2+ jobs (features, logging, learning)
```

## Operation

Run the full pipeline:
```bash
cd /c/Users/anura/OneDrive/Documents/codex/pmn
python -m pmn.orchestrator.runner
```

Run a single cycle:
```python
from pmn.orchestrator.runner import run_once
run_once()
```

Run learning cycle:
```bash
python scripts/learning_cycle.py
```

Run tests:
```bash
python -m unittest discover tests/
```

## Next Steps

1. Import 2-year historical market data via `scripts/replay_historical_engine.py`
2. Train initial ranker weights from historical feedback
3. Connect Hermes/LLM API key to `pmn/reporter/hermes_engine.py`
4. Add frontend telemetry JS to capture real user events
5. Schedule learning cycle as a cron job or orchestrator job
