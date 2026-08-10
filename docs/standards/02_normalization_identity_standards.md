# Normalization and Identity Standards

Purpose
: Preserve market/event identity as first-class PMN data.

Inputs
: Gamma event/market JSON

Outputs
: normalized PMN market rows plus events/event_markets/market_tokens

Required fields
: source_market_id, event_id, event_slug, market_slug, condition_id, token ids, related_market_ids, canonical URLs

Forbidden outputs
: burying identity only in raw_json; title-derived URLs when source fields exist

Quality score rubric
: 10/10 means source-grounded, identity-complete, reader-useful, low-risk, and protected by tests. Below 9/10 requires fallback, rewrite, rerank, or operator escalation before premium publish.

Fallback behavior
: Keep the public static site alive using the last safe deterministic output; mark degradation in component health and operator reports; never fabricate unavailable data.

When to call Hermes
: Hermes samples identity completeness and link correctness; Python performs extraction.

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
