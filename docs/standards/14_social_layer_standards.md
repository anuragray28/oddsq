# Social Layer Standards

Purpose
: Social is owner-enabled for the Telegram queue path. The active production cycle may queue/schedule website-qualified stories when `publish_social=true`; live Telegram sending still requires the explicit send gate (`social_telegram_live` / `PMN_SOCIAL_TELEGRAM_LIVE`) or an operator CLI send command.

Inputs
: website-qualified story rows from `stories` (`published`, `published_active`, `published_developing`). Do not apply a second editorial filter.

Outputs
: Telegram-ready plain text in `social_posts.telegram_text`, scheduled with a hard 300-second minimum gap. Telegram bodies must contain no JSON, metadata, site name, hashtags, links, or OddsQ/PMN branding; every body must include `on Polymarket`.

Required fields
: approval_status, source story, copy, image_prompt only if requested

Forbidden outputs
: uncontrolled automatic posting; image generation without owner request; hallucinated virality; links/hashtags/JSON/metadata/PMN or OddsQ branding in Telegram message bodies

Quality score rubric
: 10/10 means source-grounded, identity-complete, reader-useful, low-risk, and protected by tests. Below 9/10 requires fallback, rewrite, rerank, or operator escalation before premium publish.

Fallback behavior
: Keep the public static site alive using the last safe deterministic output; mark degradation in component health and operator reports; never fabricate unavailable data.

When to call Hermes
: Hermes may draft only on explicit instruction.

When not to call Hermes
: Do not send raw 2,500-market dumps, secrets, stable mechanical transformations, or work that deterministic Python can safely handle.

Owner feedback incorporated
: PMN must be Polymarket-only for launch, event-aware, long-window honest, token-efficient, and held to a 9/10+ public editorial standard.

Tests that protect the standard
: Run python3 -m unittest discover tests -v. Relevant targeted tests should be added beside the component changed.

Social posting runtime hardening
: Live X posting requires both CLI `--live-post` and `PMN_ENABLE_X_POSTING=1`; dry-runs must never consume approved posts. X copy must pass weighted-length validation, story links must be valid public http(s) URLs, transient X failures should retry/back off, and media upload may only use already-existing local card/image files.

Examples of good output
: Specific, source-linked, event/market-ID complete, with window and volume context.

Examples of bad output
: Generic copy, missing source URL, wrong event grouping, fake 30d evidence, low-volume attention traps as lead.
