# Editorial Scoring Standards

Purpose
: Rank by importance, activity, freshness, narrative, and PMN brand fit.

Inputs
: signals, event packets, lifecycle memory

Outputs
: ranked candidates and demotion reasons

Required fields
: movement_score, activity_score, importance_score, reader_attention_score, brand_fit_score, risk_penalty

Forbidden outputs
: largest-delta-wins; low-volume celebrity or tiny token lead

Quality score rubric
: 10/10 means source-grounded, identity-complete, reader-useful, low-risk, and protected by tests. Below 9/10 requires fallback, rewrite, rerank, or operator escalation before premium publish.

Fallback behavior
: Keep the public static site alive using the last safe deterministic output; mark degradation in component health and operator reports; never fabricate unavailable data.

When to call Hermes
: Hermes checks top candidates and can override obvious rule failure.

When not to call Hermes
: Do not send raw 2,500-market dumps, secrets, stable mechanical transformations, or work that deterministic Python can safely handle.

Owner feedback incorporated
: PMN must be Polymarket-only for launch, event-aware, long-window honest, token-efficient, and held to a 9/10+ public editorial standard.

Tests that protect the standard
: Run python3 -m unittest discover tests -v. Relevant targeted tests should be added beside the component changed.

Examples of good output
: Specific, source-linked, event/market-ID complete, with window and volume context.

Examples of bad output
: Generic copy, missing source URL, wrong event grouping, fake 30d evidence, low-volume attention traps as lead.
