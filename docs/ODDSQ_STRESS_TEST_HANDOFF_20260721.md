# OddsQ Five-Iteration Editorial Stress Test Handoff

Durable operator handoff; no credentials are stored here.

```json
{
  "stress_test": "oddsq-editorial-five-iteration",
  "completed_at": "2026-07-21T22:01:56.985701Z",
  "readiness_probe": {
    "provider": "openai-codex",
    "model": "gpt-5.6-luna",
    "result": "READY"
  },
  "effective_cycle_provider": {
    "provider": "openai-codex",
    "model": "gpt-5.6-luna",
    "fallback_enabled": false,
    "judge_provider": "openai-codex",
    "judge_model": "gpt-5.6-luna"
  },
  "safety_flags": {
    "heisenberg_enabled": false,
    "x_publishing": false,
    "linkedin_publishing": false,
    "production_timer_enabled": false,
    "telegram_dispatch_timer_enabled": true
  },
  "last_known_good_edition": "/home/ubuntu/pmn/out/releases/20260718T123208Z",
  "iterations": [
    {
      "iteration": 1,
      "cycle_id": "20260721T183057Z",
      "started_at": "2026-07-21T18:30:57.965672Z",
      "ended_at": "2026-07-21T19:14:46.274584Z",
      "duration_seconds": 2628.309,
      "status": "failed",
      "publication": "retained_last_known_good",
      "retained_edition": "/home/ubuntu/pmn/out/releases/20260718T123208Z",
      "failure_reason": "public_payload_qa_failed: [\"Premium special surfaces contain weak, sports, malformed, near-expiry, or invalid consensus rows: 4; samples: certainNews: Thin support: Anthropic to be acquired before 2027 || certainNews: Pricing skepticism: Avigdor Lieberman to be the next Prime Minister of Israel || certainTicker: Thin support: Anthropic to be acquired before 2027 || certainTicker: Pricing skepticism: Avigdor Lieberman to be the next Prime Minister of Israel\"]",
      "heisenberg_requests": 0,
      "editorial_cache_recovery_candidates": 0,
      "telegram": "not_attempted_due_failed_cycle",
      "article_additions_updates_removals": "not promoted; no public article inventory change",
      "comparison_to_prior": "out/current unchanged; candidate failed before atomic promotion; no partial output exposed"
    },
    {
      "iteration": 2,
      "cycle_id": "20260721T191608Z",
      "started_at": "2026-07-21T19:16:08.869229Z",
      "ended_at": "2026-07-21T19:57:48.916336Z",
      "duration_seconds": 2500.047,
      "status": "failed",
      "publication": "retained_last_known_good",
      "retained_edition": "/home/ubuntu/pmn/out/releases/20260718T123208Z",
      "failure_reason": "public_payload_qa_failed: [\"Premium special surfaces contain weak, sports, malformed, near-expiry, or invalid consensus rows: 4; samples: certainNews: Thin support: Anthropic to be acquired before 2027 || certainNews: Pricing skepticism: Avigdor Lieberman to be the next Prime Minister of Israel || certainTicker: Thin support: Anthropic to be acquired before 2027 || certainTicker: Pricing skepticism: Avigdor Lieberman to be the next Prime Minister of Israel\"]",
      "heisenberg_requests": 0,
      "editorial_cache_recovery_candidates": 0,
      "telegram": "not_attempted_due_failed_cycle",
      "article_additions_updates_removals": "not promoted; no public article inventory change",
      "comparison_to_prior": "out/current unchanged; candidate failed before atomic promotion; no partial output exposed"
    },
    {
      "iteration": 3,
      "cycle_id": "20260721T195840Z",
      "started_at": "2026-07-21T19:58:40.132600Z",
      "ended_at": "2026-07-21T20:39:43.973300Z",
      "duration_seconds": 2463.841,
      "status": "failed",
      "publication": "retained_last_known_good",
      "retained_edition": "/home/ubuntu/pmn/out/releases/20260718T123208Z",
      "failure_reason": "public_payload_qa_failed: [\"Premium special surfaces contain weak, sports, malformed, near-expiry, or invalid consensus rows: 2; samples: certainNews: Thin support: Anthropic to be acquired before 2027 || certainTicker: Thin support: Anthropic to be acquired before 2027\"]",
      "heisenberg_requests": 0,
      "editorial_cache_recovery_candidates": 0,
      "telegram": "not_attempted_due_failed_cycle",
      "article_additions_updates_removals": "not promoted; no public article inventory change",
      "comparison_to_prior": "out/current unchanged; candidate failed before atomic promotion; no partial output exposed"
    },
    {
      "iteration": 4,
      "cycle_id": "20260721T204053Z",
      "started_at": "2026-07-21T20:40:53.036728Z",
      "ended_at": "2026-07-21T21:17:38.411650Z",
      "duration_seconds": 2205.375,
      "status": "failed",
      "publication": "retained_last_known_good",
      "retained_edition": "/home/ubuntu/pmn/out/releases/20260718T123208Z",
      "failure_reason": "public_payload_qa_failed: [\"Premium special surfaces contain weak, sports, malformed, near-expiry, or invalid consensus rows: 2; samples: certainNews: Thin support: Anthropic to be acquired before 2027 || certainTicker: Thin support: Anthropic to be acquired before 2027\"]",
      "heisenberg_requests": 0,
      "editorial_cache_recovery_candidates": 0,
      "telegram": "not_attempted_due_failed_cycle",
      "article_additions_updates_removals": "not promoted; no public article inventory change",
      "comparison_to_prior": "out/current unchanged; candidate failed before atomic promotion; no partial output exposed"
    },
    {
      "iteration": 5,
      "cycle_id": "20260721T211842Z",
      "started_at": "2026-07-21T21:18:42.450307Z",
      "ended_at": "2026-07-21T22:01:56.985701Z",
      "duration_seconds": 2594.535,
      "status": "failed",
      "publication": "retained_last_known_good",
      "retained_edition": "/home/ubuntu/pmn/out/releases/20260718T123208Z",
      "failure_reason": "public_payload_qa_failed: [\"Premium special surfaces contain weak, sports, malformed, near-expiry, or invalid consensus rows: 2; samples: certainNews: Thin support: Anthropic to be acquired before 2027 || certainTicker: Thin support: Anthropic to be acquired before 2027\"]",
      "heisenberg_requests": 0,
      "editorial_cache_recovery_candidates": 2,
      "telegram": "not_attempted_due_failed_cycle",
      "article_additions_updates_removals": "not promoted; no public article inventory change",
      "comparison_to_prior": "out/current unchanged; candidate failed before atomic promotion; no partial output exposed"
    }
  ],
  "aggregate_findings": {
    "all_cycles_failed_at": "public_payload_qa",
    "recurring_rejected_rows": [
      "certainNews: Thin support: Anthropic to be acquired before 2027",
      "certainTicker: Thin support: Anthropic to be acquired before 2027"
    ],
    "cycle_1_and_2_additional_rejected_row": "certainNews/certainTicker: Pricing skepticism: Avigdor Lieberman to be the next Prime Minister of Israel",
    "provider_blocker": false,
    "telegram_delivery": "no successful cycle produced an eligible queue; dispatcher evidence remained sent=0 failed=0 skipped=no due queued posts",
    "database_observation": "pmn-live.db remained writable by cycles; final observed counts markets=151789, stories=637, social_posts=448, sent=0, queued=0; snapshots query unavailable because that table is absent in this DB schema",
    "public_surface_observation": "current retained release is pre-removal and still contains api/v1/stories.json and storyUrl fields; nginx returns 410 for /stories/; no stories directory is present; requested homepage/View All-only contract is not yet represented by the retained public release",
    "fixes": "No repository defect was patched. QA correctly rejected unsupported/thin special-surface rows; filters were not weakened."
  }
}
```

Next operator action: do not enable the production timer or promote any candidate until the special-surface QA blocker and the retained-release public-surface mismatch are resolved and independently verified.

## Superseded status - 2026-07-22

The blockers above were resolved and independently verified by the full
service-path run `20260722T023141Z`. See
`docs/HERMES_LIVE_PRODUCTION_HANDOFF_20260722.md` for the authoritative live
state. The production timer may now remain enabled unless a new launch-blocking
failure is observed.
