# Grid V2 economics: results

Protocol: `PREREGISTRATION.md` (commit 198c6ed), code frozen at 286c6d7 before the run. Evidence:
`evidence/g2_experiment.json`. Verdict by the pre-registered rule: **PASS**.

## Rule 1: variant (TRAIN, 5m, 17 days, 29 pairs)

Chosen: **G2_KAMA_MIN_k1_N6_LOT_TP_cap1_b0.5** (8 of 96 variants eligible).
Spacing = 1 x hourly sigma (floor 20 bp), 6 levels, each lot sold at its own cost + spacing, no inventory cap,
half the capital bought at the start.

| TRAIN 5m, through 0 | G2 chosen | U1 (live) |
|---|---|---|
| Median alpha vs average exposure | +1.47% | -1.70% |
| Pairs with positive alpha | 62% | 21% |
| Median net return (market fell) | -1.97% | -6.95% |
| Median drawdown | 11.7% | 13.1% |
| Round trips per day (median) | 1.43 | n/a |
| Realized cycles / unrealized inventory | +3.88% / -5.97% | n/a |

## Rule 2: selection (TRAIN, 12 days, chosen variant)

Mean next-day alpha: top 3 by trailing 3-day realized cycle profit **0.73%**, top 3 by volume (current rule) 0.36%,
all eligible pairs 0.63%. The score rule is adopted; its edge over "all pairs" is small.

## Rule 3: FORWARD HOLDOUT (3.98 days after 2026-10-19, never analysed before)

| 29 pairs | through 0 | through 5 bp | through 20 bp |
|---|---|---|---|
| G2 median alpha | +0.61% | +0.64% | +0.55% |
| G2 positive pairs | 76% | 72% | 69% |
| U1 median alpha | -0.97% | -0.72% | -0.41% |
| G2 better than U1 (pairs, sign-test p) | 83% (0.0005) | 79% (0.002) | 90% (<0.0001) |
| G2 median net / drawdown | +0.48% / 2.3% | +0.53% / 2.4% | +0.41% / 2.7% |

Portfolio: score-selected @700, @496, @272 with G2: alpha +1.50%, +1.89%, -0.87%. Current live choice (volume top
@142, @107, @272 with U1): -0.55%, -0.51%, -4.40%.

## What the numbers do not show

- **Inventory risk is still the dominant cost.** TRAIN 15m (52 days, descriptive): G2 median alpha +1.35% but mean
  -0.44%, median drawdown 15.6%, realized cycles +11.9% against inventory -8.0%. The cycle profit is real; trends
  still cost most of it on some pairs.
- **The inventory cap lost on this metric by construction.** Alpha vs average exposure neutralizes exposure, so a
  cap's main benefit (smaller drawdowns) is not credited: on TRAIN 5m the cap 0.5 twins have about half the
  drawdown (5.1-6.7% vs 8.7-11.7%) and lower alpha. Choosing the cap is a risk decision, not something this test
  decides.
- Short holdout (4 days, one regime); pairs move together, so sign-test p values overstate independence; bar model
  fills on trade-through without queue position (the 20 bp stress keeps the ordering).

## Amendment A1: inventory-cap compromise (evidence/amendment_a1.json)

Rule fixed before the run: TRAIN 15m median drawdown <= 12%, TRAIN 15m mean alpha >= 0, then best TRAIN 5m median
alpha. **Chosen: cap 0.5, start 0.5** - the only eligible variant, i.e. the operator's first choice.

| cap / start | TRAIN 5m alpha | TRAIN 15m alpha median / mean | TRAIN 15m drawdown | holdout alpha (seen, descriptive) |
|---|---|---|---|---|
| 0.5 / 0.5 | +0.30 | +0.23 / +0.10 | 11.5% | +0.24 |
| 0.6 / 0.5 | +0.33 | +0.27 / +0.01 | 13.0% | +0.30 |
| 0.75 / 0.5 | +0.94 | +0.83 / -0.12 | 14.2% | +0.61 |
| 1.0 / 0.5 | +1.47 | +1.35 / -0.44 | 15.6% | +0.61 |
| x / 0.25 | +0.09..+0.82 | mean -0.69..-1.61 | 11.5-15.3% | -0.01 |

Each extra 0.1 of cap adds about 1.5 points of 52-day drawdown and pushes the mean (tail) alpha below zero. The
cap does not buy margin cheaply: the drawdown comes from trends, so a better trade-off needs a trend-aware rule
(a separate, pre-registered experiment), not a different cap. Starting at 0.25 base was worse in every window.

## Amendment A2: trend-aware bids (evidence/amendment_a2.json)

Rule fixed before the run (the A1 rule). **Chosen: cap 0.75, start 0.5, WIDEN 2** (bid spacing up to 2x in
declines). PAUSE did not help; WIDEN 4 behaves like WIDEN 2 (z rarely falls below -1). Trend NONE reproduces A1.

| variant | TRAIN 5m alpha | TRAIN 15m alpha median / mean | TRAIN 15m drawdown | holdout (seen, descriptive) |
|---|---|---|---|---|
| cap 0.5, none (previous live) | +0.30 | +0.23 / +0.10 | 11.5% | +0.24, 66% pairs positive |
| cap 0.5, WIDEN 2 | +0.30 | +0.34 / +0.84 | 10.9% | +0.37, 76% |
| cap 0.75, none | +0.94 | +0.83 / -0.12 | 14.2% | +0.61, 76% |
| **cap 0.75, WIDEN 2** | **+0.88** | +0.41 / +0.54 | 11.97% | +0.61, 83% |

Caveats: the chosen variant sits at the drawdown bound (11.97% vs 12%); at 5 bp through-fill its TRAIN 15m mean
alpha is +0.05 (cap 0.5 + WIDEN 2: +0.36). Widening bids in declines buys lower instead of stopping: it keeps the
dip buying the operator wants, and the lots still sell only above their own cost. No unseen data validated A2:
the continuous Paper run is its out-of-sample test.

## Amendment A3: bid hysteresis (evidence/amendment_a3.json)

Rule fixed before the run (non-inferiority, then the A1 bounds). **Chosen: h = 0** (unchanged live policy).

| h | TRAIN 5m alpha | TRAIN 15m drawdown | TRAIN 15m mean alpha | bid replacements / day | holdout (seen) |
|---|---|---|---|---|---|
| 0 | +0.88 | 11.97% | +0.54 | ~810 | +0.61, 83% pairs positive |
| 0.25 | +1.22 | 12.31% (over the 12% bound) | +0.55 | ~100 | +0.59, 79% |
| 0.5 | +0.76 (below h0 - 0.05) | 12.45% | +0.28 | ~48 | +0.48, 76% |

h = 0.25 cuts replacements by 88% with no loss of alpha but misses the drawdown bound by 0.31 points; the rule
excludes it. The lab metric does not price churn; live, every replace costs queue priority and venue request
budget. Adopting h = 0.25 would be an operator risk decision, not a result of this test. Note: A1-A3 all decided on
the same TRAIN data; each further variant raises the risk of fitting it. The live Paper run on new data is the test.

## Operator decision D1 and amendment A4: lot sizing (evidence/amendment_a4.json)

Live config after D1: hysteresis 0.25. A4 rule (SPREAD only if its TRAIN 5m median alpha is higher): **FIXED kept**.

| sizing | TRAIN 5m alpha / net / drawdown | TRAIN 15m alpha median / mean / drawdown | holdout (seen) |
|---|---|---|---|
| FIXED | +1.22 / -2.48 / 8.9% | +0.67 / +0.55 / 12.31% | +0.59, 79% pairs positive, dd 1.9% |
| SPREAD | +1.03 / -1.75 / 7.3% | +0.72 / +0.27 / 10.26% | +0.61, 90%, dd 1.6% |

SPREAD beats FIXED on 62% of pairs (TRAIN 5m, sign-test p 0.26) with about 2 points less 52-day drawdown, but a
lower median and tail-mean alpha; it is a lower-risk alternative, not a better-return one.

## Amendment A5: TAPER lot sizing (evidence/amendment_a5.json)

Rule fixed before the run. **TAPER rejected; FIXED stays.** (The first harness run crashed before producing any
output: the fresh window was below the shared 24 h minimum; fixed to 12 h for that descriptive set only, 4b3246a.)

| sizing | TRAIN 5m alpha / drawdown | TRAIN 15m alpha median / mean / drawdown | fresh 18.9 h (never used to decide) |
|---|---|---|---|
| FIXED | +1.22 / 8.9% | +0.67 / +0.55 / 12.31% | +0.02, 59% pairs positive, net -1.48%, dd 3.21% |
| SPREAD | +1.03 / 7.3% | +0.72 / +0.27 / 10.26% | +0.05, 72%, net -1.25%, dd 2.35% |
| TAPER | +0.65 / 10.0% | +0.15 / +0.03 / 13.51% | +0.04, 66%, net -1.34%, dd 2.70% |

TAPER is below FIXED on 79% of pairs (TRAIN 5m, sign-test p 0.002) and has the highest drawdown: weighting the
deeper levels buys more inventory deep in declines, where each lot needs a larger rebound to sell above its cost.
On the fresh hours the three are indistinguishable. The choice stays between FIXED (return) and SPREAD (risk).

## Amendment A6: 3 levels vs 6 on the live policy (evidence/amendment_a6.json)

Rule fixed before the run. **N = 6 kept.** Declared as the last TRAIN-only variant before new Paper data.

| N | TRAIN 5m alpha / net / drawdown / exposure / round trips per day | TRAIN 15m alpha / mean / drawdown | fresh 18.9 h |
|---|---|---|---|
| 6 | +1.22 / -2.48 / 8.9% / 0.36 / 1.10 | +0.67 / +0.55 / 12.31% | +0.02, 59% positive, dd 3.21% |
| 3 | -0.13 / -5.90 / 12.0% / 0.53 / 0.86 | -0.13 / +0.08 / 17.10% | +0.01, 55%, dd 3.49% |

N = 3 is below N = 6 on 86% of pairs (TRAIN 5m, sign-test p 0.0001): a lot of capital / 3 brings inventory near the
75% cap in one fill, so exposure rises and each larger lot needs a larger rebound to sell above its cost.

## Amendment A8: buyback one spacing below each sale (evidence/amendment_a8_screen.json)

Rule fixed before the run. **Screen failed: the live policy stays**; no live confirmation is due. (A first run of the
harness stopped on a lab bug before printing any result: a buyback bought in two fills; fixed and rerun.)

| Policy | TRAIN 5m alpha / net / drawdown / exposure / round trips per day | through 5 | TRAIN 15m alpha / mean / net / drawdown |
|---|---|---|---|
| live | +1.22 / -2.48 / 8.92% / 0.36 / 1.10 | +0.71 | +0.67 / +0.55 / +1.96 / 12.31% |
| buyback | -0.61 / -8.42 / 16.04% / 0.67 / 1.96 | -0.94 | +0.18 / -2.37 / -2.06 / 20.49% |

Buyback nearly doubles the round trips but is below the live policy on 86% of pairs at 5m (median difference -1.93,
sign-test p 0.0001). Buying back one step under every sale keeps refilling inventory near the top: when the price
then falls, exposure is 0.67 instead of 0.36 and the trend loss swamps the extra cycles. The few bids of the live
policy in rising markets are its protection, not a defect.

## Selection amendment S1: trailing total result vs cycles (evidence/selection_s1_screen.json)

Rule fixed before the run. **Screen failed: the live coin rule `G2_TRAILING_CYCLE_PROFIT` stays**; no forward
confirmation is due.

| Top 3 by | TRAIN 15m (47 days) next-day net / alpha / drawdown | days net better/worse than cycles | TRAIN 5m (12 days) net / alpha / drawdown |
|---|---|---|---|
| cycles (live) | +0.24 / +1.19 / 3.45% | | -1.49 / +0.72 / 4.65% |
| total | +0.30 / +1.07 / 3.29% | 17 / 19 | -1.48 / +0.55 / 4.02% |
| total_dd | +0.39 / +1.00 / 2.70% | 19 / 23 | -0.81 / +0.52 / 3.00% |
| volume | -0.07 / +0.32 / 1.60% | | -0.36 / +0.25 / 2.04% |
| all eligible | +0.08 / +0.67 / 2.41% | | -0.61 / +0.49 / 3.25% |

Both variants raise the mean next-day net but lose to cycles on more days than they win and fall below the alpha
guard (cycles - 0.05): the higher mean comes from a few days, not a steady edge. TOTAL_DD has smaller next-day
drawdowns on both sets; that is a risk observation, not a passed rule. On 47 days the live cycles score is the best
of the five rules on alpha (+1.19 vs +0.67 for all eligible pairs), first evidence beyond rule 2's 12 days that the
current selection adds to the grid.

## Selection amendment S2: downside directional efficiency veto (evidence/selection_s2_screen.json)

Rule fixed before the run; exploratory TRAIN screen. **Failed: the live coin rule stays**; no forward confirmation
is due. T (p90 of hourly DDE, TRAIN 15m) = 0.357.

| Top 3 | TRAIN 15m (47 days) net / alpha / drawdown / mean of 5 worst days | TRAIN 5m (12 days) net / alpha / drawdown / 5 worst |
|---|---|---|
| cycles (live) | +0.241 / +1.187 / 3.45% / -5.03 | -1.489 / +0.716 / 4.65% / -4.51 |
| S2 veto + cycles | +0.246 / +1.161 / 3.42% / -5.03 | -1.490 / +0.653 / 4.61% / -4.51 |

The veto hit 69 eligible pair-days on 15m but changed the top 3 on only 7 of 47 days (3 better, 4 worse) and never
left a slot in cash: a pair falling in a straight line rarely closes cycles, so the cycles ranking already keeps
it out. The 5 worst days are identical: they were not preceded by a clean one-day fall. The vetoed pairs earned
+0.39% the next day on 15m (all eligible: +0.08%): after a straight fall the next day was more often a rebound,
which the grid harvests.

## Descriptive: capacity by liquidity floor (evidence/capacity_by_liquidity.json)

Not a decision rule: TRAIN was seen before. `research.research_files.grid_v2_capacity` reruns the S1 day table (live
G2 started fresh each UTC day) restricted to pairs whose trailing 24 h notional is at least the floor.

| Floor (24 h notional) | TRAIN 15m pairs (median notional) | all pair-days alpha mean / positive | top 3 by cycles alpha / net / drawdown | TRAIN 5m top 3 alpha / net |
|---|---|---|---|---|
| 200k (live) | 25 (2.1M) | +0.68 / 87% | +1.19 / +0.24 / 3.45% | +0.72 / -1.49 |
| 1M | 17 (5.7M) | +0.66 / 89% | +1.08 / -0.02 / 3.24% | +0.61 / -0.93 |
| 2M | 14 (10.4M) | +0.65 / 89% | +0.97 / +0.28 / 2.89% | +0.66 / -0.69 |
| 5M | 11 (20.0M) | +0.53 / 89% | +0.67 / -0.03 / 2.55% | +0.49 / -0.78 |
| 10M | 7 (28.7M) | +0.32 / 88% | +0.35 / -0.13 / 1.82% | +0.22 / -0.61 |

- The next-day alpha stays positive on about 9 pair-days in 10 at every floor; it shrinks with depth (the 2M floor
  keeps about 80% of the top-3 alpha, 10M under a third). On deep pairs the cycles ranking adds little over all
  pairs. The next-day net is near zero at every floor: the limit is market direction, not capacity.
- Rough capacity, assuming the live turnover of about one capital per pair per day (g2_24h_v5, PURR: about 1,000
  USDC traded on 1,000 against 567k of 24 h notional) and at most 1% of a pair's notional: the live selection
  (chosen pairs near 0.4-0.6M) holds about 5k USDC per pair; a 2M floor 20k-100k per pair. Beyond a few tens of
  thousands USDC the trade-through Paper fill model (no queue position) becomes optimistic.

## Operator decision D2 (2026-10-27): hysteresis 0

The live config returns to h = 0, the value A3's rule had chosen: the bid bands follow the KAMA anchor at every 5m
bar, as on the operator's TradingView chart, instead of resting until it drifts a quarter spacing. A3 measured the
same alpha and a TRAIN 15m drawdown within the 12% bound; the cost is about 810 instead of ~100 bid replacements a
day (queue priority and request budget live). Context: docs/G2_ROTATION and docs/U1_1M.

## Operator decision D3 (2026-10-28): quoted-spread filter on the coin rule

The first continuous run with D2 (2026-10-27 21:13 UTC, stopped after ~9 h) selected @245, whose quoted spread
was about 2350 bp from the first snapshot (bid 0.000805, ask 0.001019; 4 trades in 9 h). Its high cycle-profit
score was candle "noise" made of trades bouncing across the spread, which a maker grid cannot capture: Risk vetoed
every new order on that pair (VETO_NEW_ORDERS on all 94,071 decisions) while the seeded start had already bought
half the allocation at the ask, costing ~11% of it at the mid. The other two pairs (@272 ~2 bp, @206 ~7 bp) quoted
normally (4 sells, no buys in 9 h). The run is evidence of the defect only; it carries no verdict.

The coin rule now walks the cycle-profit ranking in order and admits a pair only if its median quoted spread over
5 public l2Book snapshots taken 2 s apart, at startup, is <= 20 bp, the G2 band-spacing floor (a wider spread puts
the inner bands inside it). A one-sided snapshot rejects the pair. Rejected pairs are replaced by the next ranked
ones; the measured spreads are recorded in the header's selection_table. A single snapshot at 2026-10-28 06:40 UTC
put 22 of the 30 candidates within 20 bp (@245 at 2508 bp, @136 at 170 bp, @1059 at 62 bp). The filter only removes
candidates; the G2 policy, Risk limits and the declared verdict criteria are unchanged.

## Selection amendment S3: directional veto in rises or both ways (evidence/selection_s3_screen.json)

Rule fixed before the run; exploratory TRAIN screen. **Failed for both rules: the live coin rule stays**; no fresh
confirmation is due. Policy: the live G2 with h = 0 (BASE differs slightly from S1/S2, which used h = 0.25).

| Top 3 | T | TRAIN 15m (47 days) net / alpha / drawdown / 5 worst days; changed days better/worse | TRAIN 5m (12 days) net / alpha |
|---|---|---|---|
| cycles (live) | | +0.269 / +1.194 / 3.39% / -5.03 | -1.623 / +0.539 |
| UP veto + cycles | 0.349 | +0.114 / +1.065 / 3.38% / -4.69; 5/6 | -1.527 / +0.561 |
| BOTH veto + cycles | 0.442 | +0.138 / +1.139 / 3.48% / -5.03; 4/6 | -1.631 / +0.540 |

Each veto hit 69 eligible pair-days on 15m but changed the top 3 on 10-11 of 47 days, and lowered the mean net and
the alpha: pairs that rose in a straight line earned +0.17% the next day (all vetoed by UP), so the climb tended
to continue or pause rather than reverse, and the grid still harvested it. UP softened the 5 worst days (-4.69 vs
-5.03), a risk observation only. With S1 and S2 this is the third selection variant that the cycles ranking beats.

## Selection amendment S4: correlation filter (evidence/selection_s4_screen.json)

Rule fixed before the run (commit 8c407e5); exploratory TRAIN screen. **Passed with C = 0.5**; only the fresh
confirmation (archive collected no earlier than 2026-11-05, at least 6 decision days from 2026-10-29) can adopt
it. Policy: the live G2 with h = 0, as in S3.

| Top 3 | TRAIN 15m (47 days) net / alpha / portfolio drawdown / 5 worst days; changed days better/worse | TRAIN 5m (12 days) net / alpha / portfolio drawdown |
|---|---|---|
| cycles (live) | +0.269 / +1.194 / 2.555% / -5.03 | -1.623 / +0.539 / 3.960% |
| C = 0.5 | +0.387 / +1.257 / 2.474% / -4.72; 6/6 | -1.447 / +0.648 / 3.718% |
| C = 0.7 | +0.289 / +1.199 / 2.549% / -5.03; 2/1 | -1.479 / +0.598 / 3.838% |

The cycles top 3 was not very correlated on TRAIN (mean pairwise 24 h correlation 0.20 on 15m, 0.22 on 5m), so
C = 0.5 changed the selection on 12 of 47 days (5 of 12 on 5m) and lowered it to 0.14 and 0.12. On those days it
improved every outcome a little: portfolio drawdown -0.08 points on 15m and -0.24 on 5m, net +0.12 and +0.18,
alpha +0.06 and +0.11, the 5 worst days -4.72 vs -5.03. The changed days split 6/6 on 15m and 4/1 on 5m, so the
gain is small and concentrated; the 0.81 correlation seen live on 2026-10-28 is the case it targets, rarer on TRAIN.
