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

## Hedge amendment H1: short perp against the G2 inventory (evidence/hedge_h1_screen.json)

Rule fixed before the perp data was collected (`stark_evidence/hyperliquid_perp_20261027`, public, 15 candidate
perps, no gap or conflict); thirteenth look at TRAIN. **The pre-registered screen passes for DAY only**: nothing is
adopted, the next step is the forward test of the amendment. Nets here are on CAPITAL at the hourly marks (start
taker fee included), so LIVE differs slightly from the S1 table.

15 of 29 pairs are hedgeable; every chosen perp tracks its spot pair with a median gap of at most 0.4% (BTC, HYPE,
ZEC, ETH, NEAR, XMR, PUMP, PURR, FARTCOIN, ENA, XPL, MON, PENGU, SEI, TAO). The pairs without a perp include
@719, @700 and @334, frequent live picks: 71% of the live picks (15m) and 75% (5m) are hedgeable.

| Next day, top 3 | TRAIN 15m (47 days) net mean / median / positive / drawdown / worst | TRAIN 5m (12 days) net mean / median / positive / drawdown / worst |
|---|---|---|
| LIVE (all pairs, no hedge) | +0.330 / +0.917 / 60% / 3.12% / -8.50 | -1.424 / -0.906 / 33% / 4.19% / -8.46 |
| UNHEDGED (hedgeable top 3) | +0.083 / +0.611 / 60% / 2.75% / -7.18 | -1.100 / -0.196 / 42% / 3.72% / -7.28 |
| DAY hedge | +0.108 / +0.216 / 60% / 1.59% / -3.07 | +0.013 / +0.114 / 58% / 1.21% / -1.28 |
| HOUR hedge | +0.064 / -0.121 / 40% / 0.59% / -1.17 | -0.309 / -0.234 / 8% / 0.60% / -1.39 |

Hedge costs per day (15m): DAY fees 0.045%, funding received 0.023%; HOUR fees 0.083%, funding 0.018%. On grid plus
perp margin (net / 1.375) DAY earns +0.079% a day on 15m and +0.009% on 5m.

- The causal hedge keeps about a tenth of the ex-post alpha (UNHEDGED alpha +0.996 on 15m, DAY net +0.108): the
  grid's exposure moves against the price within the day (it buys falls and sells rises), which a constant short
  cannot follow. HOUR follows it and removes the harvest itself: lowest drawdown, no return.
- DAY mainly trades return for risk: drawdown halves and the worst day goes from -7.2% to -3.1%; the mean net of the
  same pairs rises only by 0.03 points on 15m but by 1.1 points on the falling 5m days. 28 of 47 positive days is
  not distinguishable from chance (two-sided sign test p = 0.24).
- Restricting the selection to hedgeable pairs costs more than the hedge brings on 15m (LIVE +0.330 vs UNHEDGED
  +0.083): the unhedgeable small pairs carry much of the live result.
- Limits declared in the amendment apply: optimistic bar-touch fills for the grid, hedge at the 1h open without
  slippage, no liquidation check, in-sample data.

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

## Verdict V1: TRAIN, descriptive only (evidence/verdict_v1_train.json)

Computed after the pre-registration (d4f4bf5); decides nothing, the fresh periods from 2026-11-01 decide once.
72 h windows as in A10, each from a fresh start; means over pair-windows, alpha vs average exposure and net in %.

| TRAIN, through 0 | windows | alpha G2 / PASSIVE / HOLD50 | G2 - PASSIVE alpha: mean, better share, sign p | net G2 / PASSIVE / HOLD50 | drawdown G2 / PASSIVE | exposure G2 / PASSIVE |
|---|---|---|---|---|---|---|
| 15m | 236 | +1.28 / +1.34 / -0.16 | -0.06, 49%, 0.75 | +0.65 / +0.30 / +0.72 | 4.12 / 4.47 | 0.37 / 0.41 |
| 5m | 73 | +0.93 / +1.00 / -0.09 | -0.06, 41%, 0.16 | -1.22 / -1.61 / -1.64 | 5.24 / 6.13 | 0.41 / 0.45 |

At 5 bp through-fill the alpha differences are -0.01 (15m) and -0.08 (5m). On TRAIN the passive grid earns the
same alpha as G2: the alpha of every earlier table is the oscillation a grid of this scale harvests, not a product
of the KAMA anchor, per-lot targets or WIDEN. G2 holds less base (0.37-0.41 vs 0.41-0.45), and on both sets it has the
higher net and the lower drawdown than the passive grid: a difference in exposure and risk, which V1's alpha rule
does not credit by design. TRAIN was seen by thirteen earlier looks; the fresh verdict stays the only decision.

## Search M1: TRAIN choice (evidence/search_m1_train.json)

Computed after the pre-registration (cdba756). **Chosen: G2_KAMA_MIN_k1_N3_LOT_TP_cap1_b0.75, TOP 1** (one pair a
day, 3 levels, no inventory cap, 75% of the capital in base at the start). It is not adopted: the fresh days
2026-11-01 .. 15 decide.

| Candidate | TRAIN 15m mean daily net / at 5 bp / HOLD of its coins | total 47 days | max drawdown | worst day | TRAIN 5m mean daily net / HOLD |
|---|---|---|---|---|---|
| chosen, TOP 1 | +0.742% / +0.653% / -0.506% | +28.1% | 41.7% | -13.7% | -2.34% / -3.70% |
| live (k 1, N 6, cap 0.75, start 0.5, WIDEN 2), TOP 3 | +0.287% / +0.241% / +0.105% | +12.6% | 19.2% | -8.5% | -1.55% / -2.73% |

Descriptive, on the chosen candidate's 47 TRAIN 15m days: +79.3% over the first 35 (HOLD of its coins +14.1%) and
-28.6% over the last 12 (HOLD -40.3%); 15 days above +3%, five days between -9.5% and -13.7%. The ten best
candidates are all TOP 1 with 3 levels and k = 1 except the tenth (TOP 3): concentrating on the noisiest pair with
large lots raises both the harvest and the swings. With 432 candidates on 47 days the chosen net is an upper bound,
not an expectation.

## Search M2: TRAIN choice (evidence/search_m2_train.json)

Computed after the pre-registration (9891525). 601 of 2160 candidates are eligible. **Chosen:
G2_KAMA_MIN_k2_N3_LOT_TP_cap1_b0.5, TOP 5, 75% of the capital in the grid** (spacing 2 x sigma, 3 levels, no cap,
half the grid capital in base at the start). Not adopted: the fresh days 2026-11-01 .. 15 decide.

| Candidate | TRAIN 15m mean daily net / at 5 bp / HOLD | total 47 days | worst 14 days | max drawdown | worst day | positive days | TRAIN 5m 12 days total (mean daily / HOLD) |
|---|---|---|---|---|---|---|---|
| chosen (k 2, N 3, cap 1, start 0.5, TOP 5, f 0.75) | +0.327% / +0.292% / +0.320% | +15.6% | -9.7% | 10.0% | -6.15% | 30/47 | -8.1% (-0.67% / -1.31%) |
| runner-up (k 2, N 3, cap 1, start 0.25, TOP 3, f 0.75) | +0.299% / +0.252% / +0.079% | +14.5% | -7.2% | 7.9% | -4.88% | 31/47 | -7.8% (-0.65% / -2.05%) |
| live (TOP 3, all the capital) | +0.287% / +0.241% / +0.105% | +12.6% | -19.1% | 19.2% | -8.48% | 28/47 | -17.7% (-1.55% / -2.73%) |

Descriptive: under the -10% bound the best TRAIN net is about a third of M1's unbounded choice (+0.74% a day). The
chosen candidate sits at the bound (-9.7%) and beats the HOLD of its five coins by only 0.007 points a day on 15m: on
TRAIN it is mostly the coins' own rise at 75% exposure, with the grid adding little except in the falling 5m days
(-0.67% vs -1.31% a day). The runner-up beats its HOLD by 0.22 points a day with a smaller worst 14 days (-7.2%):
more of its net is the grid's harvest. The rule picks the chosen one; the fresh days decide.

## Search M3: TRAIN choice (evidence/search_m3_train.json)

Computed after the pre-registration (fb4d585). 3316 of 15,120 candidates are eligible. **Chosen:
G2_KAMA_MIN_k2_N3_LOT_TP_cap0.75_b0.5, TOP 1, 75% of the capital, STOP 2% SWITCH** (spacing 2 x sigma, 3 levels,
cap 0.75, start 0.5; one pair a day; at -2% of the slot's day-open equity sell and move to the next ranked pair).
Not adopted: the fresh days 2026-11-01 .. 15 decide.

| TRAIN 15m (47 days) | mean daily net / at 5 bp / HOLD | total | first 35 / last 12 days | worst 14 days | max drawdown | worst day |
|---|---|---|---|---|---|---|
| chosen, STOP 2% SWITCH | +0.741% / +0.717% / -0.379% | +39.2% | +52.7% / -8.8% | -9.6% | 14.8% | -3.44% |
| same, STOP 2% CASH (descriptive) | | +20.0% | +27.4% / -5.7% | | | -4.2% |
| its twin without stop | +0.161% / +0.138% / -0.379% | +5.2% | +26.3% / -16.7% | -21.8% | 28.6% | -7.73% |
| live (TOP 3, all the capital) | +0.287% / +0.241% / +0.105% | +12.6% | | -19.1% | 19.2% | -8.48% |

TRAIN 5m (12 falling days): chosen -0.68% a day, -8.1% total (HOLD of its coins -2.77% a day).

Descriptive: the stop fired on 22 of the 47 days. Against the declared prior, on TRAIN the stop more than quadruples
the same candidate's net and cuts its worst day from -7.7% to -3.4%: the grid's large losses come from single days
when the chosen pair trends away, and a -2% exit followed by the next noisy pair keeps most of the harvest. The
nine best eligible candidates all use a 2% stop. Caveats: 15,120 candidates on 47 days (an upper bound); the stop and
the replacement's start pay the taker fee with no slippage, while a stop fires on about every second day, often on
a thin top-1 pair in a fast move; the 5 bp through-fill stress does not touch the stop's execution.

## Descriptive: what M3's stop and switch would cost at market (evidence/m3_stop_cost_l2.json)

Not a decision; it sizes M3's main doubt (the lab stop sells at the next bar open with no slippage).
`research.research_files.l2_taker_cost` walks every 5th recorded l2Book snapshot (5 levels a side) of the two live
captures (2026-10-27 21:13, 9 h; 2026-10-28 06:56, 20 h) and prices a market sell or buy against the mid. Stop-like
moments: mid down >= 2% over the trailing hour. M3 sells at most about 560 USDC per slot (cap 0.75 of 750) and the
switch buys about 370 USDC.

| Pair (24 h notional) | spread median | sell 500 USDC: median / p90 | sell 750, stop-like moments: median / p90 | buy 500: median / p90 |
|---|---|---|---|---|
| @272 ZEC (about 6 M) | 1.5 bp | 1.0 / 2.2 bp | 1.2 / 2.5 bp | 0.9 / 2.2 bp |
| @496 NEAR (about 4.5 M) | 4.6 bp | 3.2 / 7.3 bp | 6.9 / 11.3 bp | 2.6 / 5.1 bp |
| @206 ENA (about 0.8 M) | 7.2 bp | 4.9 / 7.7 bp (35% beyond 5 levels) | 7.3 / 8.6 bp | 5.3 / 7.9 bp |
| @334 | 6.2 bp | 6.4 / 17.0 bp | 5.3 / 16.4 bp | 8.1 / 16.7 bp |
| @245 (removed by D3) | 2347 bp | 1628 bp | none | 3702 bp |

The archived single snapshots of M3's most frequent TRAIN picks show quoted spreads of 0.2-3.4 bp (@188 PUMP, 13 of
47 days), 0.1-16 bp (@719, 12 days), 5-9 bp (@700, 6 days), 4-13 bp (ENA) and 8-47 bp (PURR). At 10 bp a leg a stop
plus its switch costs about 0.09% of a 1000 USDC slot, at 20 bp about 0.17%; with a stop on 22 of 47 TRAIN days and
75% of the capital this is about 0.03-0.06% a day against M3's +0.74% a day. The stop's execution does not erase
M3's TRAIN edge; the lab's touch fills on thin pairs, the daily start purchase's slippage (shared by every
candidate) and the 15,120-candidate search remain the larger doubts. The lab applies no D3 spread filter: a pick
with a spread above 20 bp (@292 about 60 bp, one TRAIN day) would be skipped live.

## Amendment A10 (2026-10-29): a lower inventory cap in falls - TRAIN screen failed, the live cap stays

TRAIN screen as pre-registered (evidence/amendment_a10_screen.json): 236 liquid 72 h windows on 15m (76 falls), 73
on 5m (39 falls). Paired differences, variant - live (cap 0.75), mean net in percentage points:

| cap | 15m all net / alpha | 15m falls net / better / p | 5m falls net | 15m falls worst decile |
|---|---|---|---|---|
| 0.70 | -0.022 / -0.012 | +0.034 / 0.30 / 0.001 | +0.078 | -12.64 -> -12.14 |
| 0.65 | -0.043 / -0.035 | +0.076 / 0.30 / 0.001 | +0.171 | -12.64 -> -11.60 |
| 0.60 | -0.060 / -0.088 | +0.146 / 0.39 / 0.085 | +0.332 | -12.64 -> -10.85 |

No variant passes: none is better on more than half of the 15m falls. A lower cap loses less in falls (mean and
worst decile) and costs on all windows; its alpha vs average exposure is lower in every row, so the gain is the
smaller exposure, not a better trade-off. Defect in the rule, found after the result: "better on more than half"
and the sign test count a tie (a window where the cap never binds and both runs are identical) as not better, so
the low shares and small p mostly measure ties, not losses. It does not change the verdict: per the declared
rule A10 ends here, and the alpha differences show nothing a tie-free rule would turn into an edge.

## Amendment A9: trend-aware asks (evidence/amendment_a9_screen.json)

Rule fixed before the run. **Screen failed: the live policy stays**; no fresh confirmation is due under A9's rule.
Every A9 variant breaks the 12% TRAIN 15m median-drawdown bound, which the live policy itself meets by 0.03
points (11.97%).

| variant | TRAIN 5m median alpha / through 5 | TRAIN 15m median / mean alpha, drawdown | paired vs live, TRAIN 5m: median diff, pairs better, sign p | forward (seen), same |
|---|---|---|---|---|
| live (WIDEN 2, h 0) | +0.88 / +0.71 | +0.41 / +0.54, 11.97% | | |
| A9(1, 2) mirror | +0.84 / +0.44 | +0.68 / +0.69, 12.04% | +0.051, 76%, 0.008 | +0.029, 79%, 0.002 |
| A9(2, 2) | +0.51 / +0.49 | +0.82 / +0.86, 12.01% | +0.069, 69%, 0.061 | +0.068, 79%, 0.002 |
| A9(4, 3) | +0.61 / +0.27 | +1.04 / +0.79, 12.94% | +0.078, 66%, 0.136 | +0.141, 79%, 0.002 |

Descriptive, not a decision: pair by pair, lifting the asks in rises raised the alpha on most pairs on both TRAIN 5m
and the seen forward set, and every variant raised the TRAIN 15m alpha; the cross-pair median alpha on TRAIN 5m fell
because the gains and losses land on different pairs. Holding lots longer in rises costs drawdown when the rise
reverses, which is what breaks the bound. Any further test of A9 needs a new rule fixed before unseen data.

## Amendment A9b fresh test (2026-11-01, evidence/amendment_a9b_fresh.json): FAILS, the live policy stays

Run once on hyperliquid_public_20261101_0802, 5m, 2026-10-29 00:00 UTC to 2026-11-01 08:02 UTC, 14 pairs.

| Through | Paired median alpha diff (A9(2, 2) - live) | Pairs better | Sign p |
|---|---|---|---|
| 0 bp | +0.012 | 50% | 1.000 |
| 5 bp | +0.013 | 57% | 0.791 |

Median drawdown 3.59% against 3.21% live. The rule needs more than half of the pairs better at through 0 with sign
p <= 0.10; it gets exactly half. A9 is closed on this evidence.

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

# Fresh verdicts (run once on 2026-11-19)

Each harness ran once, as pre-registered, from master 4a775b1 with the development runtime. Data, all public, no
conflicts and no missing bars:

- V1: `stark_evidence/hl_archive/hyperliquid_public_20261116_0930` (the extra collection for V1; the first archive
  dataset that covers all five periods, 5m from 2026-10-30 00:50 UTC).
- V2, M1, M2, M3: `stark_evidence/hyperliquid_public_20261116_0900_v2` (TRAIN universe, 15m, to 2026-11-16 09:00 UTC)
  and `stark_evidence/hyperliquid_perp_20261116_0917_v2` (perps, collected after it); decision days 2026-11-01 .. 15.
- S4: `stark_evidence/hl_archive/hyperliquid_public_20261105_0801`. S4's rule names no single archive; the first one
  collected on or after 2026-11-05 was fixed before the run, as V1 does.

H1's forward test was not run: its harness has only the TRAIN screen, and on fresh data it would include days before
2026-10-27 and map the perps again. V2 tests the same DAY hedge on fresh days with the frozen mapping.

## Verdict V1 (evidence/verdict_v1_fresh.json): **G2 does not beat the passive grid; the stop criterion applies**

| 57 pair-windows, 5 periods | mean alpha G2 / PASSIVE | difference | G2 better | periods better | net G2 / PASSIVE | drawdown G2 / PASSIVE |
|---|---|---|---|---|---|---|
| through 0 | +1.246 / +1.249 | -0.003 | 56% (p 0.43) | 4 / 5 | -1.80 / -2.55 | 7.10 / 9.18 |
| through 5 bp | +1.150 / +1.161 | -0.011 | 58% | 3 / 5 | -1.92 / -2.65 | 7.23 / 9.19 |

The rule needs a positive mean alpha difference at both throughs; it is -0.003 and -0.011. As on TRAIN, the alpha is
the oscillation any grid of this scale harvests. G2 holds less base (0.46 vs 0.59), so it loses less and draws down
less than the passive grid; against HOLD50 (descriptive) its alpha is +1.35 points higher in 5 of 5 periods, while
both lose money (net -1.80% vs -2.82% per window). By V1's declared consequence no new G2 amendment is pre-registered.

## Verdict V2 (evidence/verdict_v2_fresh.json): **the hedged G2 is not steady; the stop criterion applies**

| 15 days | annual | total | positive days | positive 3-day blocks | worst day | drawdown |
|---|---|---|---|---|---|---|
| Bar | >= 10% | | | >= 4 / 5 | >= -2% | <= 3% |
| DAY hedge | +2.5% | +0.07% | 9 / 15 | 3 / 5 | -1.70% | 2.26% |
| unhedged, same pairs | -353% | -14.15% | 7 / 15 | 1 / 5 | -8.40% | 16.07% |
| live rule, unhedged | -361% | -14.42% | 7 / 15 | 0 / 5 | -6.87% | 15.89% |

The hedge did what it was built for: on two weeks in which the unhedged grid lost 14%, the hedged account was flat,
with no day below -2% and a 2.3% drawdown. It earned nothing: +2.5% a year against the 10% bar, and 3 positive
blocks of 5. No further G2 hedge variant is pre-registered.

## Search M1 (evidence/search_m1_fresh.json): **not confirmed**

Chosen candidate (TOP 1, 3 levels, no cap): mean daily net -1.019% (HOLD of its coins -0.187%, live -0.988%), total
-16.9%, drawdown 23.8%, worst day -15.9%. It needed a positive mean above both. M1 ends; the live config stays.

## Search M2 (evidence/search_m2_fresh.json): **not confirmed**

Chosen candidate (TOP 5, 75% of the capital): mean daily net -0.690% (HOLD -1.452%, live -0.988%), total -10.2%, worst
14 days -11.6% against the -10% bound. Negative mean and the bound broken. M2 ends.

## Search M3 (evidence/search_m3_fresh.json): **confirmed by its rule, on a net of about zero**

| 15 days | mean daily net | at 5 bp | HOLD | total | worst 14 days | drawdown | worst day | positive days |
|---|---|---|---|---|---|---|---|---|
| chosen, STOP 2% SWITCH | +0.023% | +0.082% | -0.140% | -0.14% | -1.93% | 7.77% | -3.77% | 7 / 15 |
| its twin without stop | -0.171% | -0.130% | -0.140% | -3.4% | -5.2% | 10.8% | -7.84% | |
| live (TOP 3, all the capital) | -0.988% | -0.979% | -1.606% | -14.4% | -15.9% | 15.9% | -6.87% | |

Every term of the rule holds: the mean is above 0, above the HOLD, above the live policy and above the no-stop twin,
and the worst 14 days are within -10%. The margin is small: +0.023% a day is about +8% a year as a mean, but the
15 days compounded to -0.14%, with a 7.8% drawdown and a worst day of -3.8%, in a fall of the coins (HOLD -0.14% a day,
live -0.99%). The stop is what separates it from its twin (+0.19 points a day), and the lab sells at the next bar
open with no slippage beyond the taker fee. Declared consequence: it may become the live config only by an operator
decision, with a live Paper run first. Nothing is adopted here.

## Selection amendment S4 (evidence/selection_s4_fresh.json): **not confirmed; the live coin rule stays**

On the 7 fresh decision days the correlation limit C = 0.5 changed the selection on none (mean pairwise correlation
of the top 3: 0.12), so S4 and the live rule gave identical results and the rule (lower portfolio drawdown) is not met.

## Reading the fresh verdicts together

On two weeks of falling coins the G2 line ends: its machinery adds nothing over a passive grid (V1), the hedge makes
it flat rather than steady (V2), and the high-return searches lose (M1, M2). The one confirmation, M3, is a stop that
cut the losses of a concentrated grid to about zero; 15 days, one regime and a 15,120-candidate search make it weak
evidence, not an income.
