# OddsQ Candidate Funnel Audit

Source release: `20260722T142417Z` (published July 22, 2026, 16:06 UTC).

This is a read-only audit of the completed release. It did not query, stop, or alter the currently running cycle.

## Market And Window Funnel

| Stage | 1h | 6h | 24h | 7d | 30d |
|---|---:|---:|---:|---:|---:|
| Active Polymarket markets collected | 67,588 | 67,588 | 67,588 | 67,588 | 67,588 |
| Passed volume and liquidity prefilter | 1,710 | 1,206 | 704 | 563 | 732 |
| Valid movement evidence checked | 1,290 | 1,206 | 547 | 450 | 545 |
| Qualified movement candidates | 95 | 90 | 75 | 32 | 13 |
| Published window cards | 0 | 1 | 1 | 2 | 2 |

The 305 qualified movement candidates are not 305 distinct articles. Event grouping, event quality, duplicate prevention, and editorial selection occur after movement qualification.

## Selection Funnel

| Stage | Count | Purpose |
|---|---:|---|
| Detected movement signals | 3,186 | All qualifying movement signals before editorial routing. |
| Event representatives | 63 | One representative per meaningful event after sibling grouping. |
| Event candidates suppressed | 60 | Same-event or less useful sibling candidates not promoted separately. |
| Editorial shortlist | 14 | Candidates selected for article writing. |
| Writer drafts | 14 | Drafts produced or recovered for judging. |
| Editorially accepted | 6 | Passed factual and quality gates. |
| Omitted after editorial review | 8 | Rejected with retained audit reasons. Seven were in the 305 movement-qualified manifest. |
| Published window cards | 6 | One 6h, one 24h, two 7d, two 30d. |

The restrictive step is not Polymarket collection or movement qualification. It is the conversion from 63 event representatives to a 14-item editorial shortlist, followed by the strict final judge.

## Published Cards

| Window | Headline |
|---|---|
| 6h | Ethereum's July Chance of Reaching $2,000 Gains Ground |
| 24h | Fed rate-hold outlook loses ground before the July 2026 meeting |
| 7d | Russia and Ukraine meeting odds retreat ahead of July 31 deadline |
| 7d | Bank of Russia rate-cut odds rise to 62.5% ahead of July meeting |
| 30d | Polymarket Cuts Ethereum's $1,250 Dip Outlook by December 31, 2026 |
| 30d | Bitcoin's $55,000 Dip Odds Fell Sharply Ahead of the 2026 Deadline |

## Editorial Rejections

| Market | Window | Result | Why it was not published |
|---|---|---|---|
| Trump meeting Netanyahu by July 31 | 1h | Rejected | Headline/card omitted the named subject; rewrite failed numeric preservation. |
| Strait of Hormuz traffic normalizes by December 31 | 30d | Rejected | Unsupported reader-relevance claim and duplicated caveat. Core evidence was otherwise strong. |
| U.S.-Iran 60-day negotiation period extended | 7d | Rejected | Wording overstated a 35.5% result as a clear No; deadline wording needed repair. |
| Ethereum reaches $2,000 in July | 1h | Rejected | Quality score 8.2 versus the 9.0 threshold; body repeated evidence and caveat. |
| Bitcoin reaches $68,000 in July | 6h | Rejected | Quality score 8.3 versus the 9.0 threshold; headline used ambiguous timing. |
| Ukraine re-enters Uspenivka by December 31 | 1h | Rejected | Quality score 6.8; thin liquidity and insufficient event context. |
| Bitcoin reaches $70,000 in July | 24h | Rejected | Factual accuracy 9.0/10 because the draft confused market end time with the July event deadline. |
| Israel-Iran ceasefire continues through July 25 | 24h | Rejected | Quality score 8.3; awkward public language and duplicated caveat, not weak data. |

The U.S.-Iran 60-day negotiation item entered the broader event-thinking path but was not one of the 305 strict owner-window-qualified rows in the archived ledger. The candidate manifest therefore correctly contains seven editorial rejections plus six published cards; it does not falsely label that eighth item as a strict movement-qualified candidate.

## What Was Not Retained

This release retained aggregate window counts and the 14-item editorial audit, but not a machine-readable manifest naming all 305 qualified movement candidates or all 63 event representatives. That means their exact historical names cannot be reconstructed faithfully from the archived release without re-running the old data snapshot.

For the next funnel update, the production cycle should persist a compact per-cycle candidate manifest containing market ID, event ID, window, probability, prior probability, movement, volume, liquidity, lifecycle decision, event-grouping decision, shortlist decision, writer result, judge result, and public-surface result. This is an observability improvement only; it does not require changing collection or active-cycle behavior.
