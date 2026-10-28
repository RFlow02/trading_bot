# Grid V2 economics: pre-registration

Written 2026-10-24, before any G2 result was computed. Changes after this commit are listed as amendments with a
reason; the decision rules below are not changed after results are seen.

## Why

The live U1 policy (Pine indicator bands taken as a bot) has three structural problems found on 2026-10-23:

1. **Pair selection measures the wrong thing.** V2 gates (spread >= 1 bp, persistence, touch markouts) rate a touch
   market maker; the continuous runner ranks by day volume. Neither measures oscillation at the grid's scale.
2. **Placement is fixed and far.** 1% of the close for every coin, 10 levels of capital/10: UBTC (median 15m range
   0.18%) crossed the first bid 1.4 bars/day, @272 (0.76%) 29/day; ~90% of capital rests at -2%..-10%.
3. **Inventory is one-directional.** Start with no base, buy only; asks on the anchor ladder regardless of cost, no
   inventory cap. Downtrends fill every bid, uptrends sell everything early: profit only in ranges.

## Policy family G2 (quote_engine/quote_files/adaptive_grid.py)

Decided at each bar open from closed bars only (bar i uses bars <= i-1):

| Mechanism | Definition | Variants |
|---|---|---|
| Anchor A | `KAMA_MIN` = min(KAMA 20, KAMA 75) on 15m-equivalent periods (Pine), or `CLOSE` = previous close | 2 |
| Volatility | sigma = std of overlapping 1h log returns over the trailing 24 h of closes | - |
| Spacing | s = max(20 bp, k * sigma) | k in {0.5, 1, 2} |
| Levels | N bid levels at A*(1 - j*s), j = 1..N; lot notional = initial capital / N | N in {3, 6} |
| Asks | `LOT_TP`: each bought lot sells whole at its fill price * (1 + s at fill); `ANCHOR`: base/N on A*(1 + j*s) | 2 |
| Inventory cap | bids are funded only while base value + funded bids <= c * equity (bar open) | c in {0.5, 1.0} |
| Start | base fraction b0 of capital bought at the first trading bar open, taker fee 7 bp | b0 in {0, 0.5} |

96 variants. With `LOT_TP` and b0 = 0.5 the initial base is N lots with targets p0*(1 + j*s0), j = 1..N.

Baseline **U1** = the live policy (KAMA_MIN, 1% of close, 10 levels, ANCHOR asks, no cap, b0 = 0), via
`run_user_bands`. Reference: buy-and-hold of the initial allocation.

## Fill model (identical for every candidate; the causal lab model)

Maker fee 4 bp, taker 7 bp (start only), 10 USDC minimum. A bid at P fills only if the bar low < P*(1 - through);
an ask at P only if the high > P*(1 + through). Bids < previous close, asks > previous close (maker-only). Bids are
funded by the quote held at the bar open; asks sell only inventory held at the bar open; fills change the state
from the next bar. through = 0 (primary), 5 bp and 20 bp (stress).

## Data and split

- **TRAIN**: frozen dataset `stark_evidence/hyperliquid_public_20261019` (29 pairs, collected 2026-10-19), 5m bars
  (17.4 days) primary, 15m (52 days) secondary. Already seen by the earlier lab: used only to choose.
- **FORWARD HOLDOUT**: `stark_evidence/hyperliquid_public_20261024_forward`, the same 29 pairs (frozen universe),
  trading only on bars with t >= the TRAIN dataset end (`summary.end_ms`); earlier bars only warm indicators.
  No analysis has looked at these bars. About 4.5 days: low power, reported as such.

## Metric

Per pair and window: `alpha_vs_average_exposure` (return minus a hold at the strategy's average base exposure),
plus net return, drawdown, round trips per day, realized (FIFO) versus unrealized P&L.

## Decision rules

1. **Variant (TRAIN, 5m, all pairs)**: maximize the median across pairs of alpha, among variants with a median of at
   least 1 round trip per day and median alpha > 0 also at through = 5 bp. Tie: fewer levels, then smaller k.
2. **Selection (TRAIN, chosen variant)**: each day d with 3 days of history, rank pairs with trailing 24 h notional
   >= 200k USDC by the trailing 3-day realized round-trip profit per day; compare the next-day mean alpha of the
   top 3 with the top 3 by trailing 24 h volume (current rule) and with the all-pairs mean. Adopt the score rule
   only if its mean next-day alpha exceeds the volume rule's.
3. **Verdict (FORWARD HOLDOUT, once)**: G2 passes if, over the 29 pairs, median alpha > 0 and G2 beats U1 on more
   than half of the pairs, at through 0 and 5 bp. The selected top 3 (rule 2, scored on the 3 days before the
   split) are reported against U1 on the volume top 3. No parameter is changed after the holdout is seen.

## Amendment A1 (2026-10-23, before computing any of the variants below)

Reason: the operator asked for an inventory-cap compromise (good net margin, bounded drawdown). Cap 1.0 (winner)
and cap 0.5 (operator's first choice) are known; the variants in between are not.

- Fixed: KAMA_MIN, k = 1, N = 6, LOT_TP. Varied: cap in {0.5, 0.6, 0.75, 1.0} x start base in {0.25, 0.5}
  (8 variants). A start below the cap lets bids work from the first bar.
- Decision on TRAIN only: among variants with median max drawdown <= 12% on TRAIN 15m (52 days, the longer
  horizon) and mean alpha >= 0 on TRAIN 15m (tails), pick the highest median alpha on TRAIN 5m at through 0, with
  median alpha > 0 also at through 5 bp. If none qualifies, keep cap 0.5 / start 0.5. The 12% bound sits between
  the two known endpoints (15.6% uncapped, 11.5% cap 0.5) and was fixed before the intermediate variants were run.
- The forward holdout was already seen for two of these variants: it is reported only as a description. The real
  out-of-sample test of the chosen variant is the continuous Paper run on new data.

## Amendment A2 (2026-10-23, before computing any trend-aware variant)

Reason: the drawdown comes from trends (A1). The operator: buying dips is fine if a rebound above the purchase
follows, which is not knowable ex ante. A2 tests whether a causal trend measure improves the trade-off.

- Trend measure (closed bars only): z = (KAMA_slow now - KAMA_slow 1 h earlier) / (KAMA_slow now * hourly sigma),
  KAMA_slow = the Pine 75-period KAMA on 15m-equivalent periods. z < 0 in declines.
- `PAUSE(z0)`: no new bid while z < -z0 (lots keep their asks), z0 in {0.5, 1.0}.
- `WIDEN(m)`: bid spacing = s * min(m, 1 + max(0, -z)); asks unchanged, m in {2, 4}.
- Base: KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5; cap in {0.5, 0.75}; trend in {none, PAUSE 0.5, PAUSE 1,
  WIDEN 2, WIDEN 4}: 10 variants (cap 0.5 / none = the current live policy).
- Decision on TRAIN only, the A1 rule: TRAIN 15m median drawdown <= 12% and mean alpha >= 0, TRAIN 5m through-5
  median alpha > 0; then the highest TRAIN 5m median alpha.
- No unseen holdout is available (the 4-day forward set was seen in A1): its numbers are descriptive only. The
  out-of-sample test of the chosen variant is the continuous Paper run on new data.

## Amendment A3 (2026-10-24, before computing any hysteresis variant)

Reason: the live 10h run showed quote churn - bids cancelled and re-placed every ~5 min for moves of median 1.9 bp
(@188) and 11 bp (@206) against a spacing of ~70-100 bp. Live, each move costs queue priority and venue request
budget; the bar lab re-decides every bar and cannot show this cost.

- Hysteresis h: a resting bid of a level stays at its price (and remaining quantity) while the newly desired price
  of that level is within h x spacing of it (relative); beyond that it is replaced. Asks are unaffected (lot
  targets are fixed).
- Variants: the live G2 (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2) with h in {0, 0.25, 0.5}.
- Extra metric: bid price replacements per day (median across pairs).
- Decision on TRAIN only (non-inferiority): adopt the largest h whose TRAIN 5m median alpha is at least the h = 0
  value minus 0.05 percentage points, with TRAIN 15m median drawdown <= 12%, TRAIN 15m mean alpha >= 0 and TRAIN 5m
  through-5 median alpha > 0. Otherwise h = 0. The forward set is descriptive only.

## Operator decision D1 (2026-10-24): hysteresis 0.25

The operator delegated the hysteresis choice. Adopted: h = 0.25, as a declared risk decision, not a test result:
A3 showed the same TRAIN alpha or better (+1.22 vs +0.88) and 88% fewer bid replacements, at a TRAIN 15m median
drawdown of 12.31% (A3 bound 12%). Live, replacements cost queue priority and venue request budget, which the bar
lab does not price.

## Amendment A4 (2026-10-24, before computing any lot-sizing variant)

Reason: live, with a 50% start and a 75% cap only ~25% of equity can rest as bids: 1-2 of 6 levels are funded with
fixed lots of budget/6, the other levels stay empty.

- `FIXED` (current): each funded level gets min(budget/N, remaining room).
- `SPREAD`: the room under the cap (min(quote, cap*equity - base value)) is split equally over the levels that
  would be placed this bar (unoccupied, below the reference), at least 10 USDC each, nearest level first.
- Base: the live policy after D1 (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0.25).
- Decision on TRAIN only: adopt SPREAD iff its TRAIN 5m median alpha exceeds FIXED's, its TRAIN 15m median drawdown
  is not above FIXED's, its TRAIN 15m mean alpha >= 0 and its TRAIN 5m through-5 median alpha > 0. Else FIXED.
  The forward set is descriptive only.

## Amendment A5 (2026-10-24, before computing TAPER or reading the fresh data)

Reason: A4 showed two trade-offs, FIXED (higher median and tail alpha) and SPREAD (about 2 points less 52-day
drawdown). The operator asked for one compromise between them.

- `TAPER`: the room under the cap is split over the open levels (unoccupied, below the reference) with weights
  n, n-1, ..., 1 from the nearest level outward (6 levels: 29% ... 5%), at least 10 USDC each, nearest first.
  One variant only, no weight search.
- Base: the live policy (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0.25); FIXED and SPREAD
  rerun as references.
- Decision on TRAIN only: adopt TAPER iff its TRAIN 5m median alpha >= FIXED's - 0.05 percentage points, its TRAIN
  15m median drawdown <= 11.3% (midway between FIXED 12.31% and SPREAD 10.26%), its TRAIN 15m mean alpha >= 0 and
  its TRAIN 5m through-5 median alpha > 0. Else FIXED stays.
- Fresh data, never used by any decision: `stark_evidence/hyperliquid_public_20261024_fresh`, same 29 pairs, bars
  after the previous forward set's end (1792783490360). About 20 hours: reported for the three variants,
  descriptive only (too short to decide). The earlier forward set (seen) is not reused.

## Amendment A6 (2026-10-24, before computing it): 3 levels instead of 6

Reason: the operator asked for 3 bid levels (and 3 seeded ask lots). N was last compared on the base grid (rule 1,
no cap/WIDEN/hysteresis), never on the live policy. Declared as the last TRAIN-only variant before the continuous
Paper run collects new data: each further variant on the same TRAIN data raises the risk of fitting it.

- Variants: the live policy (KAMA_MIN, k = 1, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0.25, FIXED) with N = 6
  (current) and N = 3 (lot = capital / 3; start inventory as 3 lots at +1..+3 spacings).
- Decision on TRAIN only: adopt N = 3 iff its TRAIN 5m median alpha is higher than N = 6's, its TRAIN 15m median
  drawdown is not above N = 6's (12.31%), its TRAIN 15m mean alpha >= 0 and its TRAIN 5m through-5 median alpha
  > 0. Else N = 6 stays. The fresh 18.9 h set is descriptive only.

## Amendment A8 (2026-10-26, before implementing or computing it): buy back one spacing below each sale

Reason, from the live continuous runs (not from TRAIN): in rising markets G2 sells its seeded lots a step at a time
and then idles with ~75% quote, because its KAMA_MIN anchor lags and the bid ladder stays far below the price; in
about 30 hours of live runs only one bid filled. A classic grid instead buys back one step below each sale. Another
TRAIN look raises the fitting risk declared at A6, so TRAIN only screens A8 and adoption also needs live captures
that no decision has read.

- `buyback` (G2Config, LOT_TP and FIXED lots only): when a lot (bought or seeded) sells at P, a buyback of the sold
  notional is recorded at P x (1 - s), s the spacing of the decision bar at the sale (partial fills of one ask add
  to one buyback). At most N buybacks are kept, the oldest dropped first. Each is a maker bid while below the
  reference, funded together with the ladder bids nearest-first under the same cap and budget; WIDEN does not move
  it. Its fills become lots sold at fill x (1 + s) like any LOT_TP lot; a buyback below 10 USDC is dropped.
- Base: the live policy (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0.25, FIXED), rerun.
- TRAIN screen: buyback passes iff its TRAIN 5m median alpha > the base's, its TRAIN 15m mean alpha >= 0, its TRAIN
  15m median drawdown <= the base's + 1.0 point, its TRAIN 5m through-5 median alpha > 0 and its TRAIN 5m median
  round trips per day > the base's. Failing ends A8: the live policy stays.
- Live confirmation, only if the screen passes: counterfactual replays (same recorded market, Paper fill model,
  fees and Clock bounds; only the G2 config changes) of the live captures that no decision has read: the run that
  started 2026-10-26 06:43 (g2_24h_v5) and later runs, each of at least 20 hours. Adopt iff on every one of them
  the buyback portfolio alpha vs average exposure >= the base's - 0.05 points. The 2026-10-25 capture (g2_24h_v4)
  was read while designing A8: reported, never decisive. Until then the live config stays unchanged.

## Selection amendment S1 (2026-10-27, before implementing or computing it): score the pair by its whole result

Reason, from the live continuous runs: G2's result is dominated by which pairs it trades. In the run that started
2026-10-26 06:43 one pair cycled in a range (alpha +0.8%) and one fell about 10% (net -6%). The live rule 2 score,
`G2_TRAILING_CYCLE_PROFIT`, counts only the realized round-trip profit of the last 3 days and ignores what the
inventory lost meanwhile. The grid itself is not changed. Rule 2 was decided on 12 TRAIN 5m days; the TRAIN 15m
day-by-day ranking (52 days) has never been computed, so it is the screen.

- Policy, scored and traded: the live G2 (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0.25,
  FIXED). Each UTC day d with 3 days of closed bars after the warm-up and a whole next day, per pair: one G2 run
  started fresh at d - 3 days (the trailing window) and one started fresh at d (the next day), as in rule 2.
- Scores on the trailing window, eligibility unchanged (trailing 24 h notional >= 200k USDC):
  - CYCLES (live): realized round-trip profit per day (`selection_score`).
  - TOTAL: net return of the fresh G2 run over the 3 days, realized plus inventory change.
  - TOTAL_DD: TOTAL minus that run's max drawdown (both in %).
  Reported, not decisive: top 3 by volume and the mean of all eligible pairs.
- Outcome per day: equal-weight mean over the top 3 of the next-day net return (primary: the loss the operator
  sees), alpha vs average exposure and max drawdown. Days are the union over pairs; a day counts if it has at
  least 3 eligible pairs.
- Screen (TRAIN only): a variant passes iff on TRAIN 15m its mean next-day net > CYCLES', its mean next-day alpha
  >= CYCLES' - 0.05 points, and its next-day net beats CYCLES' on more days than it loses; and on TRAIN 5m its mean
  next-day net > CYCLES'. If both pass, the higher TRAIN 15m mean net is chosen. If none passes, CYCLES stays.
- Declared bias: TOTAL and TOTAL_DD prefer pairs that rose recently (a 3-day momentum bet). Whether that persists
  for a day on these pairs is exactly what the screen measures; earlier trend-persistence checks found little.
- Forward confirmation, only if the screen passes: a public dataset collected no earlier than 2026-11-04 with
  `research.research_files.hyperliquid_public_data --universe-from` the TRAIN universe (5m and 15m), evaluated
  once on the decision days from 2026-10-27 on (never available before this amendment): adopt iff, on 15m and on
  5m, the chosen variant's mean next-day net > CYCLES' and its mean next-day alpha >= CYCLES' - 0.05. Until then
  the live coin rule stays `G2_TRAILING_CYCLE_PROFIT`.

## Selection amendment S2 (2026-10-27, before implementing or computing it): downside directional filter

Reason: S1 confirmed on 47 TRAIN 15m days that the live cycles ranking adds alpha (+1.19 vs +0.67 for all pairs),
so it is kept; the operator's draft (G2-S2 v0.1) adds only a veto in front of it, against pairs that fell in a
straight line over the last day. Before this amendment only the DDE distribution was read (no next-day outcome):
on 24 h of 5m/15m closes the draft's 0.60 threshold never occurs (max 0.29/0.45) and the value depends on the bar
size, hence the hourly closes and the quantile threshold below. This is the twelfth look at TRAIN: the TRAIN screen
is exploratory and only the forward confirmation can adopt the filter.

- DDE of a pair at decision bar `end`: the 25 hourly closes c_0..c_24 = close of bars end-1-24h, ..., end-1 (every
  60/minutes bars), DDE = max(0, c_0 - c_24) / sum |c_h - c_(h-1)|; not qualified if the sum is 0 or the G2
  spacing at end-1 is unknown. Drop = max(0, c_0 - c_24) / c_0. Spacing = the live G2 spacing at end-1.
- Veto: a pair is excluded iff DDE is not qualified, or DDE > T and drop > 2 x spacing. T = the 90th percentile of
  the qualified DDE over the eligible pair-days of TRAIN 15m (a function of the feature only, computed by the
  harness and then frozen for the confirmation).
- Selection: per UTC day, the eligible pairs of rule 2 (trailing 24 h notional >= 200k USDC, cycles score
  defined); BASE = top 3 by the cycles score; S2 = top 3 by the cycles score among the non-excluded pairs. A vetoed
  pair is replaced by the next one in the ranking; a slot with no pair left is cash (0 return, 0 alpha, 0
  drawdown, each slot a third of the capital). Policy, days and outcomes as in S1 (the live G2 started fresh on
  the next day; per-slot mean of next-day net, alpha and max drawdown).
- Pass (all four, on TRAIN 15m; and on TRAIN 5m the mean next-day net of S2 >= BASE's): mean next-day net of S2 >
  BASE's; mean net of S2's 5 worst days > mean net of BASE's 5 worst days; mean alpha of S2 >= BASE's - 0.05
  points; on the days where the selections differ, S2's net beats BASE's on more days than it loses.
  Reported: vetoes, days changed, cash slots, next-day net of the vetoed pairs (missed opportunities).
- Forward confirmation, only if the TRAIN screen passes: on the public dataset of S1's confirmation (collected no
  earlier than 2026-11-04, decision days from 2026-10-27 on) with the frozen T, the same four conditions on 15m and
  on 5m. Only then can the live selection adopt the veto; until then the live coin rule is unchanged.

## Selection amendment S3 (2026-10-28, before implementing or computing it): directional veto in rises

Reason: the operator's target is noise, not direction. In the D3 continuous run (2026-10-28) @334 entered the top 3
and then rose about 4% in a straight line; the cycles score also rewards a steady climb, because every lot sells
one spacing above its cost. S2 vetoed only straight falls and changed little (falling pairs rarely close cycles);
S3 tests the same veto on straight rises (UP) and in either direction (BOTH). No S3 feature or outcome was computed
before this commit; S1 and S2 already looked at TRAIN, so the screen is exploratory and only the fresh
confirmation can adopt S3.

- Efficiency at decision bar `end` (S2's hourly closes c_0..c_24 = closes of bars end-1-24h, ..., end-1, path =
  sum |c_h - c_(h-1)|): UP = max(0, c_24 - c_0)/path with move max(0, c_24 - c_0)/c_0; BOTH = |c_24 - c_0|/path
  with move |c_24 - c_0|/c_0; not qualified if the path is 0 or the live spacing at end-1 is unknown.
- Veto (per rule): a pair is excluded iff its efficiency is not qualified, or efficiency > T and move > 2 x spacing.
  T per rule = the 90th percentile of the qualified efficiency over the eligible pair-days of TRAIN 15m, frozen.
- Policy: the live G2 (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0, FIXED), started fresh on
  the next UTC day; selection, replacement by the next ranked pair, cash slots and outcomes exactly as in S2.
- TRAIN screen (`grid_v2_selection_s3 screen`): a rule passes iff the four S2 conditions hold on TRAIN 15m and its
  TRAIN 5m mean next-day net >= BASE's; if both pass, the higher TRAIN 15m mean alpha is chosen. Failing ends S3.
- Fresh confirmation (`grid_v2_selection_s3 confirm`), only if the screen passes: on a public archive dataset
  (stark_evidence/hl_archive, collected no earlier than 2026-11-05), 5m, decision days from 2026-10-29 00:00 UTC
  (at least 6), the frozen T: S3 mean next-day net > BASE's, mean alpha >= BASE's - 0.05 points, and on the days
  where the selections differ S3 beats BASE on more days than it loses (too few days for the worst-days test).
  Only then can the live coin rule adopt the veto; until then it is unchanged.

## Selection amendment S4 (2026-10-28, before implementing or computing it): correlation filter

Reason: in the D3 continuous run (2026-10-28) the 5m returns of @272 and @496 over the first 12 hours had a
correlation of 0.81 (@334 with either: 0.14-0.15). The cycles rule never looks at co-movement, so two of the three
slots can be one bet, and a common fall then hits two thirds of the capital at once. S4 skips a pair that moves with
one already chosen, so the same capital is spread over less correlated noise. Its purpose is a lower portfolio
drawdown at an unchanged result, not a higher return. No S4 feature or outcome was computed before this commit; S1,
S2 and S3 already looked at TRAIN, so the screen is exploratory and only the fresh confirmation can adopt S4.

- Correlation at decision bar `end`: Pearson correlation of the two pairs' bar log returns ln(c_i/c_(i-1)) at the
  dataset interval, for the bars of the 24 h before `end` (the span bars end-span..end-1), on the bar times both
  pairs have. It is undefined when the common returns are fewer than half of the longer of the two series, or a
  series is constant; undefined counts as above the limit (the pair is skipped).
- Selection: walk the cycles ranking of the eligible pairs (S2's eligibility) in order and admit a pair iff its
  correlation with every pair already admitted is <= C, until TOP = 3 are admitted; a missing slot is cash, as in
  S2. C is 0.5 or 0.7, both fixed here.
- Policy: the live G2 (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0, FIXED), started fresh on
  the next UTC day, outcomes as in S2 (per-slot mean next-day net, alpha, drawdown; worst 5 days), plus the
  portfolio drawdown: the maximum drawdown, in percent, of the summed next-day equity of the three slots (a cash
  slot stays at its capital; each pair's equity is carried forward between its own bars, starting at its capital).
- TRAIN screen (`grid_v2_selection_s4 screen`): a C passes iff on TRAIN 15m its mean portfolio drawdown < BASE's,
  its worst-5-days mean net >= BASE's, its mean net >= BASE's - 0.05 points and its mean alpha >= BASE's - 0.05
  points; and on TRAIN 5m its mean portfolio drawdown <= BASE's and mean net >= BASE's - 0.05 points. If both pass,
  the lower TRAIN 15m mean portfolio drawdown is chosen (a tie: C = 0.7, fewer changes). Failing ends S4.
- Fresh confirmation (`grid_v2_selection_s4 confirm`), only if the screen passes: on a public archive dataset
  (stark_evidence/hl_archive, collected no earlier than 2026-11-05), 5m, decision days from 2026-10-29 00:00 UTC
  (at least 6), the frozen C: mean portfolio drawdown < BASE's, mean net >= BASE's - 0.05 points and mean alpha >=
  BASE's - 0.05 points. Only then can the live coin rule adopt the filter; until then it is unchanged.
