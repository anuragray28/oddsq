# Story Writing Standards

Purpose
: Produce premium neutral market intelligence copy.

Inputs
: story packet, movement evidence, source context if actually checked

Outputs
: headline, lede, what_moved, why_it_matters, market_context, PMN read, source links

Required fields
: specific subject/outcome, direction, size/window, activity, source URL, caveat

Forbidden outputs
: generic AI-ish copy; unsupported causality; “No article context available”; copied question-as-headline

Quality score rubric
: 10/10 means source-grounded, identity-complete, reader-useful, low-risk, and protected by tests. Below 9/10 requires fallback, rewrite, rerank, or operator escalation before premium publish.

Fallback behavior
: Keep the public static site alive using the last safe deterministic output; mark degradation in component health and operator reports; never fabricate unavailable data.

When to call Hermes
: Hermes writes/rewrites important stories within budget; deterministic fallback keeps site live.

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
