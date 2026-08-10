# PMN Dashboard Pixel Repair Prompt

This is a correction prompt for the failed dashboard redesign pass.

Read this carefully. The previous implementation did not match the target. It made the dashboard worse in several places:

- `Live Sports` rows are cramped and broken.
- Sports text collides: examples like `AUS40% EGY60%` are unreadable.
- Sports still feels like text dumped into boxes instead of a designed module.
- `Asset Odds` sparklines overlap asset names and make the rows messy.
- Asset rows do not use the available width cleanly.
- The article columns still show ugly empty-state/debug language such as `No qualified move yet`, `WAITING`, and `Window below PMN threshold`.
- Polymarket buttons are still inconsistent and too muted in some cards.
- The page does not look like the polished generated reference.

This prompt is stricter than the previous one. Do not interpret it loosely. Execute this as a precision frontend repair.

## Files And References

Current bad output screenshot:

Local stable copy:
`C:\Users\anura\Downloads\G6\docs\product_design\reference_images\pmn_dashboard_current_bad_20260704.png`

VPS copy:
`/home/ubuntu/pmn/docs/product_design/reference_images/pmn_dashboard_current_bad_20260704.png`

Original current dashboard screenshot before the bad pass:

`C:\Users\anura\AppData\Local\Temp\codex-clipboard-21f2f935-5c14-4ab5-b7b6-5fe702aa02a4.png`

Target generated mockup:

Local stable copy:
`C:\Users\anura\Downloads\G6\docs\product_design\reference_images\pmn_dashboard_target_mockup_20260704.png`

VPS copy:
`/home/ubuntu/pmn/docs/product_design/reference_images/pmn_dashboard_target_mockup_20260704.png`

Markdown preview image:

![Target PMN dashboard mockup](reference_images/pmn_dashboard_target_mockup_20260704.png)

Current failed implementation:

![Current bad PMN dashboard output](reference_images/pmn_dashboard_current_bad_20260704.png)

The target generated mockup is the visual source of truth. Open it and inspect it before editing. The current bad screenshot is the failure state to move away from. Do not work from memory. Do not rely only on the text in this prompt. Use the images.

Live frontend files to edit:

- `/home/ubuntu/pmn/index.html`
- `/home/ubuntu/pmn/assets/styles.css`
- `/home/ubuntu/pmn/assets/app.js`

Do not rebuild the site. Repair the current dashboard in place.

## Hard Goal

Make the dashboard look like the target generated mockup, not like the current bad screenshot.

The outcome must be:

- Dense but readable.
- Symmetrical.
- No text overlap.
- No fake debug text.
- No random floating dots.
- No wasted right-side space in `Asset Odds`.
- No unreadable sports probability strings.
- No placeholder-heavy lower article columns in the first visible dashboard area.

## Pixel-Level Execution Rule

Think like you are personally building the page for the owner's laptop screen. The owner wants the page to feel finished in the exact browser space shown in the screenshots. Every visible gap, row height, button position, logo size, and section edge matters.

Do the work as a measured UI repair:

1. Open the target mockup image.
2. Open the current bad screenshot.
3. Compare them section by section.
4. Edit only the current frontend files.
5. Take a new screenshot.
6. Compare again.
7. Keep correcting until the screenshot is visibly close to the target.

Do not stop after changing CSS once. The proof of completion is the screenshot, not the code diff.

## Screen Geometry Contract

The dashboard must be designed for the browser content area shown in the screenshot, roughly a laptop/desktop width with the Windows taskbar visible.

Use this geometry as the design contract:

- Page background begins immediately under the browser chrome.
- Header occupies one compact horizontal band.
- Top row begins directly under header with a small consistent gap.
- Top row has exactly three panels:
  - Top Story: left, widest.
  - Live Sports: center.
  - Asset Odds: right.
- Category filter row begins directly under top row with a small consistent gap.
- Five article columns begin directly under category filters.
- Footer appears after the first visible article-column area, not after a giant empty vertical area.

Spacing should feel like the target mockup:

- Outer page padding: 20-24px.
- Header vertical padding: tight, about 10-14px.
- Header logo to left edge: visually about 20-24px.
- Logo to brand text gap: about 10-12px.
- Search bar height: about 42-46px.
- Top row gap from header: about 10-12px.
- Gap between top panels: about 10-12px.
- Panel internal padding: about 14-16px.
- Category row gap from top row: about 8-10px.
- Category button height: about 34-38px.
- Gap between article columns: about 10-12px.
- Article card padding: about 14-16px.

The page should not feel like separate blocks floating around. It should feel like one complete information terminal.

## Visual Source Of Truth By Section

When there is any doubt, follow the target mockup:

- Header logo size, brand text, search placement, nav spacing, and social icon treatment should follow the target mockup.
- Live Sports should follow the target mockup's compartmentalized row structure, not the current bad screenshot's cramped text.
- Asset Odds should follow the target mockup's right-aligned price rail, not the current bad screenshot's overlapping green lines.
- Article columns should follow the target mockup's populated-card feeling, not the current bad screenshot's repeated empty fallback cards.
- Polymarket icon buttons should follow the target mockup's consistent blue treatment.
- Footer should follow the target mockup's compact complete ending.

## Absolute Rules

- Do not increase the height of the top row.
- Do not move `Live Sports` or `Asset Odds` outside their existing panel spaces.
- Do not add a new full-width module.
- Do not make a separate design page.
- Do not leave any row where text touches, overlaps, or visually collides.
- Do not render draw in `Live Sports`.
- Do not show `No qualified move yet`, `WAITING`, `Window below PMN threshold`, or similar backend/debug labels in the visible article cards.
- Do not show sparklines on top of text.
- Do not use random emojis as primary UI icons if a clean circular icon or text label is better.
- Do not hide the issue by making text tiny. Fix layout.

## Header Repair

The header is acceptable but needs precision.

Keep:

- circular PMN logo at far left.
- `Prediction Market Intel` text next to it.
- centered search bar.
- right nav: `HOME`, `API`, `ABOUT`.
- right social buttons: X, LinkedIn, Telegram/launch.

Fix:

- Logo must be crisp and vertically centered.
- Brand text baseline must align with logo center.
- `Intel` stays gold.
- Search bar should not dominate the page. Keep it centered and balanced.
- Social icons must be evenly sized circular buttons.
- LinkedIn icon should look like LinkedIn, not a generic lowercase artifact.
- X icon should look like X.

Header acceptance details:

- Logo left edge aligns with the left edge of the dashboard grid below.
- Logo is not cropped, stretched, or blurry.
- Logo diameter is visually close to the target mockup, not oversized.
- Brand text starts after a clean gap from the logo; no touching.
- `Prediction Market` and `Intel` sit on one line on desktop.
- `Intel` is gold and not visually detached from the brand.
- Search bar is centered between brand and nav, not randomly offset.
- Search icon sits inside the search box with consistent left padding.
- Search placeholder is vertically centered.
- Active `HOME` underline begins and ends cleanly under the word.
- `API` and `ABOUT` use the same baseline as `HOME`.
- X, LinkedIn, and launch/Telegram buttons are the same size, same border, and same visual weight.

## Top Story Repair

Top Story is mostly okay. Polish only.

Fix:

- Headline should be 2 lines max if possible.
- Headline should not feel jammed into the panel.
- Metric row should align on one baseline.
- Blue Polymarket button should be brighter and consistent with lower cards.
- Keep current top-story data if real.

Do not spend most effort here. The main failures are `Live Sports`, `Asset Odds`, and visible empty cards.

Top Story acceptance details:

- `TOP STORY` label aligns with the left padding used by the category pill and headline.
- Category pill does not touch the headline.
- Headline wraps cleanly and stays inside the panel.
- Subline stays directly under the headline and does not collide with the divider.
- Metric blocks have equal spacing.
- The volume metric is not pushed too far right or clipped.
- The Polymarket button sits inside the lower-right corner with equal bottom/right inset.

## Live Sports Exact Contract

The current sports module is unacceptable. Rebuild this module inside the same panel space.

Purpose:

Show upcoming football matches and market-implied winner odds. It must be instantly readable.

Header:

- Left: gold icon/dot, then `LIVE SPORTS`.
- Right: `View all ->`.
- Header row height around 22-26px.
- Everything aligned to one baseline.

Rows:

Show 3 rows maximum in the visible panel.

Each row must use this exact internal grid:

```css
grid-template-columns: minmax(0, 1fr) auto;
grid-template-rows: auto auto auto;
```

Inside each row:

- Top-left: competition label, e.g. `FIFA WORLD CUP`.
- Top-right: kickoff label, e.g. `Today · 18:00 UTC`.
- Middle-left: match label, e.g. `AUS vs EGY`.
- Middle-right: winner lean, e.g. `EGY 60%`.
- Bottom: two-team probability bar with labels separated into left and right areas.

Probability row must not be a raw string like `AUS40% EGY60%`.

Use this structure:

```html
<div class="sports-prob-row">
  <span><b>AUS</b> 40%</span>
  <span><b>EGY</b> 60%</span>
</div>
```

Then below or behind it:

```html
<div class="sports-prob-bar">
  <i style="width:40%"></i>
  <b style="width:60%"></b>
</div>
```

Visual requirements:

- Row height: about 58-64px.
- Row padding: 8-10px.
- Competition label: 10px, gold, uppercase.
- Kickoff label: 10px, muted/gold, right-aligned.
- Match label: 13-14px, white, left-aligned.
- Winner lean: 13-14px, white/gold, right-aligned.
- Probability labels: 11-12px, readable, separated.
- Bar height: 4px.
- Bar must not cover text.
- Bar uses two colors only: gold/green for stronger side, muted red/charcoal for weaker side.
- No draw.
- No random status dot in the center.
- No row should visually overflow its border.

Example visible rows:

1. `FIFA WORLD CUP` | `Today · 18:00 UTC`
   `AUS vs EGY` | `EGY 60%`
   `AUS 40%` and `EGY 60%`

2. `FIFA WORLD CUP` | `Today · 22:00 UTC`
   `ARG vs CPV` | `ARG 96%`
   `ARG 96%` and `CPV 4%`

3. `FIFA WORLD CUP` | `Today · 01:30 UTC`
   `COL vs GHA` | `COL 88%`
   `COL 88%` and `GHA 12%`

Acceptance test:

If any visible sports row can be read as a merged string, the implementation fails.

Live Sports visual target:

- It should feel like three well-designed compact match tickets stacked vertically.
- Each match ticket uses the full panel width.
- The left and right text columns never touch.
- The top label row is small but readable.
- The middle row carries the main information: match and leader.
- The bottom row/bar carries the probabilities.
- No row should look like raw JSON, a terminal log, or text pasted into a rectangle.

## Asset Odds Exact Contract

The current asset module is also unacceptable. Sparklines overlap labels and the layout feels unplanned.

Purpose:

Show market-implied end-of-month price ranges for assets. This should be one of the most premium parts of the dashboard.

Header:

- Left: gold icon/dot, then `ASSET ODDS`.
- Right: `View all ->`.

Rows:

Use a proper grid for each row:

```css
grid-template-columns: 30px minmax(0, 1fr) auto 54px;
```

Columns:

1. Asset icon.
2. Asset name and date.
3. Price range.
4. Confidence/sparkline column.

Do not place sparkline near the asset name. It belongs far right.

Row HTML should look conceptually like:

```html
<div class="asset-row">
  <span class="asset-icon btc">BTC</span>
  <span class="asset-copy">
    <b>Bitcoin</b>
    <em>by July 31</em>
  </span>
  <span class="asset-range">$104K-$112K</span>
  <span class="asset-signal">
    <b>68%</b>
    <i class="sparkline up"></i>
  </span>
</div>
```

Visual requirements:

- Row height: 42-48px.
- Icon: circular, 22-26px.
- Asset name: 13-14px, white.
- Date: 10-11px, muted.
- Price range: 15-16px, gold, right-aligned, no wrap.
- Confidence: 12-13px, white, right-aligned.
- Sparkline: tiny, right-aligned, below or beside confidence, never overlapping text.
- Row separator: thin charcoal/gold.
- Scrollbar/fade: subtle, not thick.

Visible examples:

- `WTI` | `$60-$65` | `by July 31` | `64%`
- `Gold` | `$4,300-$4,400` | `by July 31` | `34%`
- `Silver` | `$66-$68` | `by July 31` | `49%`
- `S&P 500` | `$720-$730` | `by July 31` | `59%`
- `Ethereum` | `$3.2K-$3.6K` | `by July 31` | `58%`

Scrolling:

- The rail may auto-scroll upward slowly.
- It must pause on hover.
- It should show 4-5 rows in the current panel height.
- If only 4 rows exist, do not force auto-scroll.

Acceptance test:

If a sparkline overlaps the asset name or price range, the implementation fails.

Asset Odds visual target:

- It should feel like a premium mini Bloomberg-style rail for asset price targets.
- Every row should be scannable left to right: icon, asset, date, range, confidence/trend.
- The right edge should look deliberate: ranges and confidence values align vertically.
- The sparkline is an accent, not the main content.
- The rail should use all available height without becoming cramped.
- If the scroll indicator is visible, it should be slim and gold, like the target mockup.

## Lower Article Columns Repair

The lower article columns currently make the whole dashboard look unfinished because they show debug/fallback language.

Remove these visible phrases from public cards:

- `No qualified move yet`
- `WAITING`
- `Window below PMN threshold`
- `Awaiting qualified move`
- `Example market headline will appear here`
- `PLACEHOLDER`

Replace with one of these:

1. Real article cards if backend has real data.
2. Lifecycle-preserved older valid cards if available.
3. Polished neutral empty state only at the bottom of the column.

Polished empty state:

```text
No qualified move in this window.
Watching for the next market repricing.
```

But do not make the first visible card of every column an empty state. The dashboard must feel populated.

If real data is missing, use display-safe demo cards for visual layout while clearly keeping them separate in code as `demoFallbackCards`.

Demo cards should look like real cards:

- Short headline.
- Category/window.
- Probability.
- Move.
- Yes/No split.
- Volume/time.
- Blue Polymarket icon button disabled or linked to `#`.

Example demo cards:

- `Fed hike odds rise as rate path shifts`
- `France World Cup odds reprice over 7d`
- `OpenAI IPO odds slide after valuation repricing`
- `Bitcoin month-end range tightens near $110K`
- `New Mexico Senate GOP odds jump from 3% to 18%`

Acceptance test:

The first desktop viewport should not look like a data error page.

Article column visual target:

- The five columns should feel like five active desks, not five empty containers.
- Each column header should have the same height and same `VIEW ALL ->` placement.
- Each card should have a clear headline area, metadata area, probability area, and source-button area.
- Cards should have consistent internal spacing across all five columns.
- If a card is a fallback/demo card, it should still look polished and should not expose backend state.
- The lower section should feel dense enough to justify the dashboard format.

## Polymarket Button Repair

All source buttons should use the same blue treatment.

CSS target:

```css
.source-button,
.poly-button,
.pm-icon-button {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  background: #145cff;
  border: 1px solid #7eb4ff;
  color: #fff;
  display: inline-grid;
  place-items: center;
}
```

Use a small white paper-plane/Polymarket-like icon inside.

Do not render gray inactive buttons in the main visible cards unless no link exists.

## Exact CSS Safety Rules

Add CSS that prevents text collisions:

```css
.sports-row,
.asset-row,
.market-card {
  min-width: 0;
}

.sports-row *,
.asset-row *,
.market-card * {
  box-sizing: border-box;
}

.asset-range,
.sports-time,
.sports-lean {
  white-space: nowrap;
}

.asset-copy,
.sports-match {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
```

Do not solve overflow by making everything microscopic. Use correct grids and ellipsis.

## QA Steps

After editing:

1. Hard refresh the website.
2. Take a desktop screenshot.
3. Compare it against the bad screenshot and target mockup.
4. Confirm:
   - Live Sports has no draw.
   - Live Sports has no merged probability strings.
   - Asset sparklines do not overlap names.
   - Asset rows use the full width.
   - No debug empty-state wording is visible in the first viewport.
   - Polymarket buttons are blue and consistent.
   - Top row panels align perfectly.
   - The dashboard looks closer to the target mockup than the bad screenshot.

Do not claim success until the screenshot visually proves it.

## One-Line Mission

Repair the current frontend so it stops looking like a rough implementation and starts matching the generated target: clean sports rows, premium scrolling asset odds, populated article columns, consistent blue source buttons, and no public debug wording.
