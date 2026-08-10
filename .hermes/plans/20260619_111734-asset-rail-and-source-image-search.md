# Asset Rail and Source-Image Search Plan

Goal: Make the homepage asset rail useful and non-repetitive, and convert the old image-generation prompt component into a source-image search component.

## Asset rail plan

1. One row per asset.
   - Keep only the best moved row for BTC/ETH/SOL/etc.
   - Rank by absolute move, then 24h volume, then liquidity.
   - Do not allow 2-4 BTC rows to fill the rail.

2. Fill the rail with finance-page Polymarket contracts when crypto-only coverage is thin.
   - Add WTI crude, gold, silver, natural gas, S&P 500, OpenAI valuation, and Anthropic valuation as asset-like rail instruments.
   - Keep one best row per instrument.
   - Use moved signals first; backfill current active Polymarket snapshot pricing if the rail has fewer than 8 instruments.

3. Keep exclusions.
   - Exclude IPO timing by itself.
   - Exclude acquisitions, FDV/airdrop, Fed/rate contracts, gas-fee/gwei contracts, and non-price political markets.
   - Allow market-cap/valuation only when attached to a recognizable asset/company instrument like OpenAI/Anthropic/major equities.

4. Verify.
   - Add regression tests for one-best-BTC plus WTI/gold/silver/S&P/OpenAI/Anthropic backfill.
   - Run full unit tests, run a no-Hermes PMN cycle, inspect assetPredictions, and run public QA.

## Source-image search plan

1. Do not generate images.
   - Remove the runtime call path to generated-image creation.
   - Keep max image generations at zero.

2. Turn image prompts into image-search briefs.
   - The queue should say: do not generate; search the exact headline, market question, and linked article titles.
   - Required output: image URL, source URL, license, license URL, credit, caption, alt text, query used, and relevance evidence.
   - Reject broad topic art, uncredited thumbnails, or images without rights metadata.

3. Keep automated source-image selection in article build.
   - Use `pmn.media.source_images` for Wikimedia/source-image search and relevance scoring.
   - Public QA checks attribution and relevance evidence.

4. Verify.
   - Tests should assert image prompt queue is source-search only.
   - Latest cycle should show `image_generation: null` or `generated: 0`, `image_queue_path: null` when disabled, and budget image generations at 0.
