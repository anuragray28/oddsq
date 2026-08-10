# PMN Dashboard Perfect Redesign Prompt

Use this prompt to edit the existing PMN frontend into the exact polished dashboard direction from the latest generated mockup.

Reference mockup on local machine:
`C:\Users\anura\.codex\generated_images\019e4b31-33e8-7101-b2d3-bcc447987af5\ig_049aa89dc2f6dce7016a48747d2b588191ab371a7483f4a359.png`

Current dashboard screenshot to improve from:
`C:\Users\anura\AppData\Local\Temp\codex-clipboard-21f2f935-5c14-4ab5-b7b6-5fe702aa02a4.png`

## Master Instruction

You are editing the existing PMN dashboard. Do not rebuild from zero. Do not replace the product with a new landing page. Keep the current PMN page structure, data flow, source links, backend payloads, and generated article logic intact. Your job is to make the current dashboard look like the polished reference mockup as closely as possible, section by section, within the same screen footprint.

The result must feel like a serious prediction-market intelligence terminal: compact, premium, symmetrical, data-rich, sharp, readable, and complete. It should fit cleanly inside a desktop browser viewport, with no dead lower space, no accidental overflow behind the Windows taskbar, and no modules that look unfinished. The page should look complete from the top browser content area to the footer area.

The current screenshot is about 40 percent of the desired product. The target is the generated mockup: the same dashboard, but tighter, more balanced, more premium, with every small element aligned and every millimeter used intentionally.

## Non-Negotiable Visual Rules

- Keep the dark PMN identity: black background, charcoal panels, thin gold borders, white text, muted gray secondary text, gold labels, green positive moves, red negative moves, blue Polymarket action buttons.
- Do not add extra page sections above, below, or between the existing dashboard blocks.
- Use the current allocated space for every module. Do not enlarge `Live Sports` or `Asset Odds` beyond their current top-row boxes.
- The first screen must look complete on a laptop browser. The footer should be visible naturally; the page should not look like it continues into a large blank void.
- No section should look empty unless the backend genuinely has no data. If no real data exists, render tasteful example/placeholder cards that visually preserve the layout without pretending to be live data.
- No section should contain messy placeholder wording like `Awaiting another qualified market headline` in the polished public view.
- Every icon, dot, label, percentage, and button must align to a visible grid.
- No random red/yellow/green dots floating in the middle of rows. Any dot or status marker must be part of a defined label group.
- The Polymarket icon button should be consistently blue wherever it appears.
- Do not use negative letter spacing. Keep text readable at laptop scale.
- Avoid huge text except for the main probability in Top Story and window headers like `1H`, `8H`, `24H`, `7D`, `30D`.

## Viewport And Page Fit

Design for a desktop browser view similar to the user's screenshot:

- Width target: 1366px to 1920px desktop.
- Height target: laptop browser viewport with Windows taskbar visible.
- Header height should stay compact.
- Top row should remain one row: Top Story, Live Sports, Asset Odds.
- Category filter row should remain one compact row.
- Five market columns should be visible below the filters.
- Footer should sit after the columns and feel intentional, not like a leftover strip.
- No unnecessary vertical blank area after footer.

Implementation guidance:

- Use `box-sizing: border-box` globally.
- Use stable CSS grid tracks for top row and columns.
- Use `minmax(0, 1fr)` for flexible columns to prevent overflow.
- Use fixed or bounded heights only where needed to preserve the dashboard feel.
- Use `overflow: hidden` inside panels and internal scroll areas only where intentional.
- The page body may scroll if there are many articles, but the first viewport must look polished and complete.

## Header Prompt

Edit the existing header to match the polished mockup.

Header layout:

- Left: circular PMN cosmic logo, then text `Prediction Market Intel`.
- Middle: compact search bar centered horizontally.
- Right: nav links `HOME`, `API`, `ABOUT`, then social icons for X, LinkedIn, and Telegram/launch.

Logo:

- Use the uploaded logo file:
  `/home/ubuntu/pmn/assets/logos/pmn-cosmic-logo-20260703.png`
- Display it as a circular icon, about 42-46px desktop, 34-38px mobile.
- It should have a subtle gold/dark glow but not look blurry.
- It should align vertically with the text next to it.

Brand text:

- Text should read `Prediction Market Intel`.
- `Prediction Market` should be white.
- `Intel` should be gold.
- Text should be tight, clear, and not too large.
- Do not split into awkward multiple lines on desktop.

Search:

- Keep search centered and visually important but not dominant.
- Placeholder: `Search active markets...`
- Use a small search icon on the left.
- Height about 42-46px.
- Width should feel balanced: roughly 430-560px depending viewport.
- Border: thin charcoal/gold-tinted.
- Background: near black.
- Text: muted gray placeholder, white typed text.
- Radius: 6-8px, not pill-like.

Navigation:

- `HOME` active with gold underline.
- `API` and `ABOUT` white or muted white.
- Spacing should be even.
- Do not crowd the social icons.

Social icons:

- X icon must look like a proper X logo, not a generic letter if possible.
- LinkedIn icon should be recognizable and use LinkedIn blue or a clean white-on-dark version with a subtle blue accent.
- Telegram/launch icon should be clear and aligned with the other icons.
- Use circular 32-36px icon buttons with thin gold/charcoal border.
- Hover state can slightly brighten border/gold.

Header spacing:

- No logo/text overlap.
- No search bar collision with nav.
- All elements vertically centered.
- Header bottom border should be thin and gold/charcoal.

## Top Row Prompt

The top row has three panels:

1. `Top Story` on the left, largest panel.
2. `Live Sports` in the middle.
3. `Asset Odds` on the right.

The three panels must share the same height and align perfectly across the top and bottom edges.

Panel style:

- Background: near black with subtle charcoal gradient.
- Border: thin gold/charcoal.
- Radius: 6-8px.
- Inner padding: tight but breathable, about 16-18px.
- Section title row must align consistently across all three panels.
- Use gold uppercase section titles.
- The section icon/dot must be aligned to the text baseline.
- `View all ->` links should sit top-right in Live Sports and Asset Odds.

## Top Story Panel Prompt

Keep Top Story in the left panel, using the same allocated space.

Structure:

- Small gold star/icon + `TOP STORY` label.
- Category pill like `POLITICS`.
- Headline, 2-3 lines maximum.
- One concise subline that explains the move: example `Odds rose from 3% to 18% in the 1h window.`
- Horizontal divider.
- Metric row with current probability, change, before, volume.
- Last updated below the main probability.
- Blue Polymarket button at bottom-right.

Headline:

- Must be strong, readable, not too long.
- Avoid repetitive `odds jump`, `odds collapse` everywhere.
- Should answer: who/what, what changed, and the window.
- Example style:
  `New Mexico Senate odds reprice after GOP move`
  `Republican New Mexico Senate odds jump from 3% to 18%`

Metric row:

- Current probability large and gold.
- Change green/red with arrow and points.
- Before value white.
- Volume white.
- Labels under numbers in small uppercase muted gray.
- Divider lines between metric blocks should align vertically.

Polymarket button:

- Use one consistent blue square/circle icon button.
- It should sit in the lower-right corner of the panel.
- It should not float awkwardly or overlap content.
- Use same icon treatment as article cards.

## Live Sports Panel Prompt

This is one of the most important modules to fix.

Purpose:

Live Sports shows upcoming football matches and how prediction markets price the likely winner. It is not a full match betting table. It should be quick to read in 1-2 seconds per match.

Use only the current `Live Sports` panel space. Do not enlarge it.

Header:

- Left: aligned gold circular icon/dot + `LIVE SPORTS`.
- Right: `View all ->`.
- No floating random dot in the center.
- Subtitle can be omitted if space is tight, or use very small muted text: `Upcoming matches priced by markets`.

Row structure:

Each match row should be a compact card/strip with:

- Competition label, e.g. `FIFA WORLD CUP`.
- Kickoff time at top-right, e.g. `Today · 18:00 UTC`.
- Match name, e.g. `AUS vs EGY`.
- Two team compartments only. Remove draw completely.
- Team 1 short code + probability.
- Team 2 short code + probability.
- A two-color confidence bar at bottom, showing Team 1 vs Team 2.

Example rows:

- `FIFA WORLD CUP` | `Today · 18:00 UTC`
  `AUS vs EGY`
  `AUS 27%` | `EGY 73%`

- `FIFA WORLD CUP` | `Today · 22:00 UTC`
  `ARG vs CPV`
  `ARG 87%` | `CPV 13%`

- `FIFA WORLD CUP` | `Today · 01:30 UTC`
  `COL vs GHA`
  `COL 69%` | `GHA 31%`

Visual:

- Three rows should fit comfortably.
- Each row should have a thin gold/charcoal border.
- The leading/winning side can have gold or white emphasis.
- Use green or gold for stronger side only if it helps.
- Do not use a red dot as a loose status marker.
- The confidence bar should sit at the bottom of each row and match the probabilities.
- Bars must be horizontal, thin, and clean.
- The stronger probability should visually dominate but not scream.

Text:

- No draw label.
- No tiny unreadable clusters.
- No overlong team names; use 3-letter team codes in the row and full names only on hover or detail page if needed.
- Time should be visible but secondary.

Data contract:

Frontend should accept an array like:

```json
{
  "sportsMatches": [
    {
      "competition": "FIFA World Cup",
      "kickoffLabel": "Today · 18:00 UTC",
      "matchLabel": "AUS vs EGY",
      "teamA": "AUS",
      "teamB": "EGY",
      "teamAProbability": 27,
      "teamBProbability": 73,
      "sourceUrl": "https://polymarket.com/..."
    }
  ]
}
```

If backend still has draw values, frontend should ignore draw for this module. Do not render draw.

## Asset Odds Panel Prompt

This is the second most important module to fix.

Purpose:

Asset Odds should read like a premium market-implied price range rail. It should tell the user what prediction markets imply about where assets may land by the end of the month.

Use only the current `Asset Odds` panel space. Do not enlarge it.

Header:

- Left: aligned gold icon + `ASSET ODDS`.
- Right: `View all ->`.
- No wasted header spacing.

Behavior:

- Asset Odds is a vertical scrolling rail.
- It should show 4-5 rows at a time.
- It should continue scrolling upward slowly when there are more assets.
- The scroll should be smooth and readable, not fast.
- Add a subtle bottom fade or slim scrollbar to communicate more rows exist.
- If hover is possible, pause scrolling on hover.

Row structure:

Each asset row should include:

- Asset icon on far left.
- Asset name.
- Price range by month-end.
- Date label.
- Probability/market confidence.
- Tiny green/red sparkline or trend mark at far right.

Example rows:

- `Bitcoin`
  `$104K-$112K`
  `by July 31`
  `68%`

- `Gold`
  `$4,300-$4,400`
  `by July 31`
  `61%`

- `WTI Oil`
  `$60-$65`
  `by July 31`
  `55%`

- `Ethereum`
  `$3.2K-$3.6K`
  `by July 31`
  `58%`

- `Silver`
  `$66-$68`
  `by July 31`
  `49%`

- `S&P 500`
  `$720-$730`
  `by July 31`
  `52%`

Visual:

- The price range should be the dominant field, gold and right-aligned.
- Asset name should be white, left-aligned.
- Date should be smaller and muted.
- Probability should be visible but not bigger than the range.
- Icons should be clean circular tokens.
- Use recognizable colors:
  - BTC orange.
  - ETH blue/purple.
  - Gold gold.
  - Silver gray.
  - WTI dark/oil gray.
  - S&P 500 blue.
- Rows should use the full width of the panel.
- No blank right-side area.
- No cramped left-side labels.
- No messy wrap in the price range.

Data contract:

Frontend should accept an array like:

```json
{
  "assetOdds": [
    {
      "symbol": "BTC",
      "assetName": "Bitcoin",
      "rangeLabel": "$104K-$112K",
      "dateLabel": "by July 31",
      "confidence": 68,
      "direction": "up",
      "sourceUrl": "https://polymarket.com/..."
    }
  ]
}
```

Rules:

- Asset Odds should include only true asset price/range markets.
- Include crypto, commodities, stock indices, and major stock price ranges when available.
- Do not include IPO, market cap race, Fed, recession, or company-status markets here.
- Avoid repeating the same asset too many times. Prefer one strongest row per asset unless the targets are meaningfully different.

## Category Filter Prompt

Keep category filters in one compact row below the top panels.

Buttons:

- `ALL MARKETS`
- `POLITICS`
- `CRYPTO`
- `MACROECONOMICS`
- `TECH`
- `SPORTS`
- `BUSINESS`
- `ENTERTAINMENT`
- `RESET`

Visual:

- One row on desktop.
- Equal heights.
- Gold outline for active filter.
- Charcoal/gold border for inactive filters.
- Small icon at left of each label.
- Center text vertically and horizontally.
- No wrapping on desktop.
- If viewport is narrower, allow horizontal scroll instead of wrapping into ugly multiple rows.

## Five Window Columns Prompt

The lower section has five columns:

- `1H` Intraday Shocks
- `8H` Session Moves
- `24H` Daily Shifts
- `7D` 7 Day Trends
- `30D` 30 Day Trends

Keep all five columns visible across desktop. Do not collapse them unless mobile.

Column header:

- Big gold window label (`1H`, `8H`, etc).
- Small muted subtitle.
- `VIEW ALL ->` button top-right.
- Header height must be consistent across all columns.

Article card structure:

Each article card should include:

- Short headline, 2-3 lines max.
- Category and window label.
- Current probability large.
- Movement in green/red with arrow and points.
- Yes/No split.
- Volume and time.
- Blue Polymarket button at bottom-right.

Example headlines:

- `New Mexico Senate GOP odds jump from 3% to 18%`
- `France World Cup odds reprice over 7d`
- `Fed hike odds rise as rate path shifts`
- `OpenAI IPO odds slide after valuation repricing`
- `Bitcoin month-end range tightens near $110K`

Visual:

- Each card should be visually complete.
- No placeholder text like `Example market headline will appear here`.
- No repeated `Awaiting qualified move` visible in production layout unless there is genuinely no fallback content.
- Cards should have thin separators.
- Button alignment must be identical across cards.
- Probability and movement should sit on the same visual baseline where possible.
- Each column should show enough content to feel populated.

If there are not enough real cards:

- Use backend fallback inventory from older still-valid lifecycle articles.
- If still not enough, render a polished empty state only at the bottom, not as the main visible card.
- Empty state copy should be short: `No qualified move yet`.

## Polymarket Button Prompt

All Polymarket buttons/icons must be consistent.

Style:

- Blue circular or rounded-square button.
- White Polymarket-like paper-plane/market icon.
- Thin lighter blue border.
- Slight glow on hover.
- Same size everywhere:
  - Top Story: around 36-42px.
  - Article cards: around 30-34px.
  - Sports/Asset rows only if needed; otherwise row click can link.

Behavior:

- Click should open the correct Polymarket source URL.
- Do not link to wrong market/event.
- Use `target="_blank"` and `rel="noopener"`.
- If no source URL exists, disable visually and do not show as active.

## Typography Prompt

Use a premium, compact, readable font system.

Preferred stack:

```css
font-family: -apple-system, BlinkMacSystemFont, "Segoe UI Variable", "Segoe UI", "SF Pro Display", "SF Pro Text", Arial, sans-serif;
```

Rules:

- No negative letter spacing.
- Use uppercase only for small labels, filters, and section titles.
- Headlines should use normal sentence case.
- Body text should not be below 11px.
- Small labels can be 10-11px if high contrast.
- Data values should be 15-20px except main Top Story probability.
- Main probability in Top Story can be 42-56px depending panel height.

## Color Prompt

Use a strict PMN palette:

```css
--bg: #020202;
--panel: #080806;
--panel-2: #0d0c08;
--border: #2d2614;
--border-strong: #5c4614;
--gold: #ffd84a;
--gold-soft: #caa83a;
--text: #ffffff;
--muted: #b7aa99;
--faint: #6f675c;
--green: #5ee06f;
--red: #ff5148;
--blue: #1463ff;
--blue-border: #7eb4ff;
```

Rules:

- Gold should guide attention, not paint every object.
- Green/red should only communicate movement or competing probabilities.
- Blue should be reserved for Polymarket/source actions and selected brand icons where relevant.
- Borders should be visible but not heavy.
- Background should be black, not gray.

## Spacing Prompt

Every gap must look intentional.

Desktop rhythm:

- Page side padding: about 20-24px.
- Header inner gap: about 18-24px.
- Top row gap: about 10-14px.
- Panel padding: about 14-18px.
- Filter row gap: about 8-10px.
- Column gap: about 10-12px.
- Card padding: about 14-16px.

Alignment:

- Left edges of panels and columns should align.
- Top row bottom should align perfectly.
- Filter row should align with top panels.
- Five columns should have equal widths.
- Footer should align with page grid.

## Footer Prompt

Footer should be visible and complete.

Structure:

- Left: `PMN` and `PREDICTION MARKET INTEL`.
- Center: `DATA SOURCES: POLYMARKET API`, `API`, `METHOD`.
- Right: `ALPHA FRONTEND`.

Visual:

- Same panel border style.
- Compact height.
- No huge bottom blank space after footer.
- Text aligned center vertically.

## Backend And Data Safety Prompt

This is a frontend presentation pass. Do not break backend data.

Keep:

- Existing `home.json` loading.
- Existing article URLs.
- Existing story pages.
- Existing source URLs.
- Existing Polymarket event/market linking.
- Existing category filters unless they need light frontend display cleanup.

Add frontend normalization if useful:

- If old backend emits `assetPredictions`, map it into `assetOdds`.
- If old backend emits sports rows with draw, ignore draw in `Live Sports`.
- If backend lacks enough sports/assets, use a small display-safe fallback only for the module, clearly replaceable when real data arrives.

Do not:

- Delete backend fields.
- Hardcode final fake production data as if it is real.
- Remove future ability to populate 1H/8H/24H/7D/30D article columns.

## Implementation Tasks

Edit the current files in place:

- `/home/ubuntu/pmn/index.html`
- `/home/ubuntu/pmn/assets/styles.css`
- `/home/ubuntu/pmn/assets/app.js`

Possibly also update:

- `/home/ubuntu/pmn/window-1h.html`
- `/home/ubuntu/pmn/window-8h.html`
- `/home/ubuntu/pmn/window-24h.html`
- `/home/ubuntu/pmn/window-7d.html`
- `/home/ubuntu/pmn/window-30d.html`

Main work:

1. Tighten global page grid and viewport fit.
2. Polish header logo, brand, search, nav, and social icons.
3. Redesign `Live Sports` inside the same panel footprint.
4. Redesign `Asset Odds` inside the same panel footprint with scrolling rail.
5. Populate lower article columns visually using real data or display-safe fallback.
6. Standardize Polymarket blue icon buttons.
7. Normalize typography, colors, borders, and spacing.
8. Verify desktop screenshot against reference mockup.

## Quality Gate

Before calling the work complete, inspect the dashboard visually and answer yes to every item:

- Does the page look like the generated mockup, not the old screenshot?
- Does it fit cleanly in the desktop browser viewport?
- Is the header balanced from logo to search to nav/social icons?
- Is the logo circular, crisp, and aligned?
- Does `Prediction Market Intel` look premium and readable?
- Does `Live Sports` remove draw completely?
- Does `Live Sports` show only two-team probabilities with clean confidence bars?
- Are all status dots/icons aligned and purposeful?
- Does `Asset Odds` look like a premium scrolling rail?
- Are asset ranges dominant, readable, and right-aligned?
- Are asset icons recognizable and consistent?
- Are the five article columns populated enough to make the dashboard feel complete?
- Are all Polymarket buttons blue and aligned?
- Are there no ugly placeholder strings visible in the main dashboard?
- Are there no huge empty gaps?
- Are all section edges aligned?
- Does the footer look intentional?
- Does the page avoid extra blank space after footer?

## Screenshot QA

After implementation:

1. Open the live site in a desktop browser.
2. Hard refresh.
3. Take a screenshot at the same size as the user's current screenshot.
4. Compare against the generated reference mockup.
5. Fix spacing, alignment, and section density until the result visually matches.

Target rating:

- Current screenshot: about 40/100.
- Required output: 95/100 or better.

Do not stop at "working." Stop only when the dashboard looks premium, complete, symmetrical, and as close as possible to the generated reference.

