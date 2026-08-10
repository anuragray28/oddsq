# Hermes Run Prompt: PMN Link Correctness And Curation Reset

Read these files first:

1. `docs/PMN_HERMES_OWNER_RAW_PROMPT.md`
2. `docs/PMN_HERMES_MASTER_EDITORIAL_OPERATOR_PROMPT.md`
3. `docs/PMN_CURRENT_RUNTIME_AND_HERMES_AGENT_LOOPS.md`

Do not hallucinate. Do not invent Polymarket URLs. Do not rewrite the product strategy. Python gives PMN the market/event data. Hermes owns curation, ranking, writing, source-link correctness, and editorial sense-making.

## Goal

Start from zero for this editorial cycle and audit the current PMN public output as Hermes, the PMN editor/operator.

Fix or report these two priority failures:

1. Wrong Polymarket links.
2. Bad top-story ranking.

## Priority 1: Polymarket Link Correctness

Every clickable PMN item must route to the correct Polymarket source.

Check these surfaces:

- Homepage top story.
- Homepage biggest belief shifts.
- Homepage asset odds.
- Moving ticker under the header.
- Any homepage Polymarket button.
- Story page `Open on Polymarket` button.
- Story page source contract link.
- Story page event/market CTA.

For every item, verify the URL using the strongest available source field:

- `source_url`
- `event_id`
- `event_slug`
- `market_id`
- `market_slug`
- `source_contract`
- `token_id`
- `condition_id`
- smart-contract/token fields if present

Rules:

- Event-level articles should open the correct Polymarket event page.
- Market-level/source-contract articles should open the exact market/contract page if available.
- Do not guess links from titles.
- Do not send the user to a related but wrong Polymarket page.
- If the payload is missing required ID/link fields, flag the Python packet as incomplete and give Codex the exact fields that must be added.

## Priority 2: Top Story Curation

The top story must be something a PMN reader would actually care about.

Do not let low-importance/random contracts become the top story just because they moved.

Bad example:

```text
OSTM launches a token by December 21, 2026
```

That cannot be the top story unless there is exceptional real-world volume, liquidity, public attention, and clear importance.

Top-story ranking must consider:

- Real-world importance.
- Reader attention.
- Recognizable subject.
- Volume.
- Liquidity.
- Move size.
- Window freshness.
- Whether a normal reader can understand why it matters in under 5 seconds.
- Whether the story can support a credible second-page memo.

If Python ranking puts something stupid at the top, Hermes must demote it and report why.

## Required Output

Return a concise but complete operator report with:

1. `status`: running/fixed/blocked.
2. `links_checked`: count and list of broken examples.
3. `top_story_before`: current top story.
4. `top_story_after`: corrected top story recommendation.
5. `payload_fields_missing`: exact fields missing, if any.
6. `code_fix_prompt_for_codex`: exact compact prompt if backend/frontend code must change.
7. `safe_to_publish`: yes/no.

If you have file-edit access and can safely patch PMN, make the smallest correct change, then run:

```bash
cd /home/ubuntu/pmn
python3 -m unittest discover tests -v
python3 -m pmn.orchestrator.cli run-once
```

If you cannot safely patch, do not pretend. Report the blocker clearly.

