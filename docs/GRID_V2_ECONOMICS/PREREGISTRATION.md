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

## Hedge amendment H1 (2026-10-27, before collecting any perp data or computing it): short perp against the inventory

Reason: on 47 TRAIN 15m days the live G2 beats a hold at its average exposure (top 3 alpha +1.19, positive on
87-89% of pair-days at every liquidity floor) but its net is near zero: the base inventory carries the coins'
direction. `alpha_vs_average_exposure` uses the exposure known only at the end of the day, so it is not a return
anyone can earn. H1 measures what a causal hedge with real costs leaves. It is research only: it changes no live
policy, places nothing and decides only whether a hedged G2 deserves a forward test. Thirteenth look at TRAIN.

- Perp data (`research.research_files.hyperliquid_perp_data`, public `meta`, `candleSnapshot` 1h, `fundingHistory`,
  collected after this commit): for each TRAIN pair, the candidate perps of `candidates(base)` (the name, the name
  without one bridge prefix U/H/O, without a trailing digit suffix, alias UFART -> FARTCOIN) listed in the main-dex
  perp universe. A pair is hedgeable by the first candidate whose 1h closes track its spot 1h closes from the first
  TRAIN 15m bar to the TRAIN end: present on >= 95% of the spot hours, median |perp/spot - 1| <= 1%, 95th percentile
  <= 3%. No other pair is hedged and no candidate is chosen by hand.
- Policy and days as in S1: the live G2 started fresh at each UTC day with 3 trailing days, next-day outcome on
  CAPITAL, marked on the 24 hourly closes of the day (same marks hedged and unhedged).
- Hedge, on the perp of the pair: a short of start_base x CAPITAL notional at the perp 1h open of the day, closed at
  the next day's open. DAY keeps that quantity all day; HOUR resets it at every hour to the base the grid holds at
  that hour's close (causal: known at that time). Every change pays the perp taker fee 4.5 bp at the hour's open; the
  short receives rate x quantity x mark at every hourly funding settlement (negative rates are paid). Basis between
  perp and spot is in the result because the hedge is marked on perp prices. A day without every perp mark, funding
  rate or spot bar on the hour is not hedgeable for that pair.
- Selection: per day the eligible pairs of rule 2 (trailing 24 h notional >= 200k USDC); LIVE = top 3 by cycles among
  all of them (reference); HEDGED = top 3 by cycles among the hedgeable ones, with UNHEDGED the same three without the
  hedge. Days need 3 pairs. Reported: per rule the mean and median next-day net, positive days, drawdown, worst day,
  alpha, hedge fees and funding, the share of LIVE picks that are hedgeable, and the net on grid plus perp margin
  (margin = inventory cap / 2x leverage, i.e. net / 1.375).
- Screen (TRAIN): a hedge mode survives iff on TRAIN 15m its mean and its median next-day net are > 0 and on TRAIN 5m
  its mean next-day net is > 0.
- If no mode survives: the alpha of G2 on these pairs does not survive a causal hedge with costs; the hedged route is
  closed and the documented conclusion is that G2's net depends on market direction.
- If a mode survives: nothing is adopted. Next step is a forward test on decision days from 2026-10-27 on (never
  available before this amendment), on a spot dataset collected no earlier than 2026-11-04 with
  `--universe-from` the TRAIN universe and a perp dataset collected after it, with the same rules and the same
  screen. A live hedged G2 would also need an operator decision, perp support in the venue layer and its own risk
  limits (perp margin, liquidation, funding), none of which exists.
- Declared limits: the lab fill model (bar touch, no queue) is optimistic for the grid; hedge fills at the 1h open
  with no slippage beyond the taker fee; no liquidation check on the short (a 2x short is liquidated near +50% in
  a day); pairs without a perp, where the alpha may be largest, cannot be hedged.

## Verdict V1 (2026-10-29, before computing it on any market data): G2 against a passive grid, decisive, with a stop criterion

Reason: thirteen and more amendments looked at the same TRAIN data, and the metric they used, alpha vs average
exposure, compares G2 with a hold that never trades. Any grid that buys falls and sells rises earns that alpha from
oscillation alone, without G2's KAMA anchor, per-lot targets or trend rule. A constant-mix rebalancer was considered
first and dropped before any market data: at 1000 USDC per pair and the 10 USDC venue minimum, its trades at 20-100
bp bands are 0.5-2.5 USDC and almost never happen. V1 asks once, on fresh data only, whether G2's machinery adds
value over a passive grid of the same scale.

- Policies, `research.research_files.grid_v2_verdict_v1` (each window traded from a fresh start, like a live run):
  - `G2`: the live policy unchanged (config/hyperliquid_continuous_paper_g2_v1.json: KAMA_MIN, k = 1, N = 6, LOT_TP,
    start 0.5, cap 0.75, WIDEN 2, h = 0, FIXED).
  - `PASSIVE` (`run_passive_grid`): the same start (half the capital bought at the first open, taker 7 bp), the same
    spacing formula fixed once at the start, s0 = max(20 bp, 1 x hourly sigma), and the same cap. Levels are fixed at
    P0 x (1 + s0)^n around the start price P0. The target base share of equity at level n is 0.5 - n/6 within
    [0, 0.75] (one G2 lot, capital / 6, per level). At each bar open one maker bid rests at the level below the
    reference and one maker ask at the level above, each sized to bring the base share to its level's target at its
    own price (10 USDC minimum). It crosses at most one level per side per bar.
  - `HOLD50`: half the capital bought at the first open (taker 7 bp) and held. `CASH`: 0 net, 0 alpha.
  - The G2 bar fill model, maker fee 4 bp and 10 USDC minimum for all; through-fill 0 (primary) and 5 bp.
- Data, decisive once: the 5m bars of the hl_archive datasets (stark_evidence/hl_archive). Five fixed 72 h periods
  starting 2026-11-01 00:00 UTC (to 2026-11-16 00:00). A pair-period counts if all its bars are present and the
  pair's trailing 24 h notional at the period start is >= 200,000 USDC. The first archive dataset, in collection
  order, in which every one of the five periods counts for at least one pair decides (expected: the dataset of
  2026-11-17); an earlier one is refused by the harness, a later one is never run once one has decided.
- Rule: **G2 beats the passive grid** iff, paired by pair-period, at through 0 its mean alpha difference
  (G2 - PASSIVE) > 0 and it is better on more than half of the pair-periods, at through 5 bp its mean alpha
  difference > 0, and at through 0 the mean alpha difference is > 0 in more than half of the five periods (pairs
  move together, so the periods are the independent units).
- Consequence, declared now:
  - G2 beats it: G2's machinery adds measured value; the G2 line continues.
  - Otherwise, **stop criterion**: no new G2 amendment is pre-registered. Verdicts already declared (A9b, S4, R2, H1)
    run as declared. The operator chooses between closing the G2 line and testing the passive grid as the live
    Paper policy (a new pre-registration).
- Reported with the verdict, never decisive: G2 against HOLD50 and CASH (net, alpha, drawdown, exposure), and
  the TRAIN numbers (`train` command, TRAIN 15m and 5m windows as in A10), computed only after this commit.
- Limits: 12 archive coins, 15 days, one market regime; the bar fill model takes fills on a touch without queue
  position (in the 2026-10-28 live Paper run 33 of 37 fills were trade-throughs, where a queue does not matter).

## Verdict V2 (2026-10-29, before computing it on any market data): is the hedged G2's net steady enough?

Reason: the operator stated the goal of the bot: a small net that keeps growing steadily, well above a passive ~3% a
year; steadiness is the reason the bot exists, alpha vs exposure is not. Unhedged, G2's net follows the coins'
direction (TRAIN 72 h windows: -12.6% mean worst decile in falls, A10). H1 is the only tested way to remove that
direction: its DAY hedge passed the TRAIN screen (47 days: mean net +0.108% a day on capital, worst day -3.07%,
positive on 60% of days, in-sample). V2 asks once, on fresh days, whether that net meets the operator's bar.

- Policy: H1's daily portfolio, `research.research_files.grid_v2_verdict_v2` (H1's `pair_days` and `rank_days`), with
  the current live G2 (h = 0 after D2; H1 ran the h = 0.25 of its time): each UTC day the top 3 hedgeable pairs by
  trailing 3-day cycles among those with trailing 24 h notional >= 200,000 USDC, each started fresh with 1000 USDC
  and hedged by H1's DAY mode (a short of half the capital on the pair's perp, opened at the day's first hourly open,
  closed at the next day's, perp taker 4.5 bp, hourly funding). The perp of each pair is H1's frozen TRAIN mapping
  (evidence/hedge_h1_screen.json); no pair is mapped on fresh data. 15m bars (5000 bars reach each day's 3 trailing
  days and warmup).
- Account: grid capital plus perp margin (H1: x 1.375); the daily account net is the top-3 mean net / 1.375. A day
  with fewer than 3 hedgeable eligible pairs is cash: 0.
- Data, decisive once: decision days 2026-11-01 .. 2026-11-15 (15 days, five 3-day blocks), on the first spot
  dataset collected with `hyperliquid_public_data --universe-from` the TRAIN universe whose data reach 2026-11-16
  00:00 UTC, and the first perp dataset (`hyperliquid_perp_data --spot` that dataset) collected after it. The
  harness refuses any other data.
- Rule (the operator's thresholds, fixed now): **the hedged G2 is steady** iff over the 15 days
  - the mean daily account net x 365 >= 10%,
  - the account net is positive in at least 4 of the 5 three-day blocks,
  - no day's account net is below -2%,
  - the daily account curve never draws down more than 3%.
- Consequence, declared now:
  - Steady: a live hedged G2 deserves engineering (perp support in the venue layer, margin, liquidation and funding
    risk limits) and a live Paper run under its own pre-registration; nothing is adopted by V2 itself.
  - Not steady, **stop criterion**: no further G2 hedge variant is pre-registered. With V1 the operator chooses
    between closing the G2 line and a different steady-income candidate (spot-perp funding carry), each under a new
    pre-registration.
- Reported, never decisive: the same numbers for the same three pairs unhedged and for the live rule's top 3 among
  all pairs, unhedged (account = capital); daily series, fees and funding. H1's own forward test runs as H1 declared.
- Limits: 15 days and one market regime; the lab bar fill model (touch, no queue); the hedge fills at the hourly
  open with no slippage beyond the taker fee and no liquidation check; only pairs with a perp can be traded.

## Search M1 (2026-10-29, before computing it on any market data): the highest daily net, any drawdown

Reason: the operator asked for the G2 configuration with the highest daily net, accepting any drawdown, provided the
strategy is the best one. Maximising net alone on a rising period picks the most exposure, which is holding the
coins under another name; so the choice must also beat holding the same coins. Trying hundreds of configurations on
47 days makes the winner partly luck; so TRAIN only chooses and fresh days decide.

- Search space, `research.research_files.grid_v2_search_m1` (144 configs x 3 pair counts = 432 candidates): the live
  G2 (KAMA_MIN, LOT_TP, h = 0, FIXED) with k in {0.5, 1, 2}, N in {3, 6, 10}, (cap, start) in {(0.5, 0.25),
  (0.5, 0.5), (0.75, 0.25), (0.75, 0.5), (0.75, 0.75), (1, 0.25), (1, 0.5), (1, 0.75)}, trend in {NONE, WIDEN 2},
  and the number of pairs held each day TOP in {1, 3, 5}. The live policy is one of them (k 1, N 6, cap 0.75,
  start 0.5, WIDEN 2, TOP 3).
- Portfolio, as H1 and S1: each UTC day the TOP pairs with trailing 24 h notional >= 200,000 USDC ranked by the live
  G2's trailing 3-day realized cycles per day (the ranking does not depend on the candidate), each started fresh at
  the day open with 1000 USDC and the candidate config; the day's net is their mean net at the day's last close
  (start purchase at the taker fee). A day with fewer eligible pairs is cash (0). HOLD: the same coins bought at the
  day open (taker 7 bp) and held to the same close.
- TRAIN choice (stark_evidence/hyperliquid_public_20261019): a candidate is eligible iff on TRAIN 15m (47 days) its
  mean daily net > the HOLD of its coins and its mean daily net at 5 bp through-fill > 0, and on TRAIN 5m (12 days)
  its mean daily net > the HOLD of its coins. The eligible candidate with the highest TRAIN 15m mean daily net is
  chosen (a tie: the earlier in the grid order). None eligible: no configuration of this space beats holding the
  coins, and M1 ends.
- Fresh confirmation, decisive, once: decision days 2026-11-01 .. 2026-11-15 on 15m bars of the spot dataset that
  verdict V2 uses (TRAIN universe, reaching 2026-11-16 00:00 UTC). **Confirmed** iff the chosen candidate's mean
  daily net is > 0, > the HOLD of its coins and > the live policy's (TOP 3) on the same days. Confirmed: it may
  replace the live config by an operator decision; not confirmed: the live config stays and M1 ends.
- Reported, never decisive: drawdown, worst day, positive days and total for every candidate; the top ten on TRAIN.
- Limits: 432 candidates on 47 days (the TRAIN winner's net overstates what it will earn); 15 fresh days; the lab
  bar fill model; daily fresh starts (each pays the start purchase) instead of one continuous run.

## Search M2 (2026-10-29, after M1's TRAIN numbers, before computing M2): the highest daily net within -10% in 14 days

Reason: the operator wants the high-return grid but accepts at most a 10% loss over two weeks. M1's TRAIN choice
lost 28.6% over its last 12 TRAIN days. Putting only a fraction of the capital in the grid (the rest stays in USDC)
scales every daily result by that fraction, gains and losses alike; M2 searches that fraction together with M1's
candidates. M2 was designed after M1's TRAIN results were seen, so TRAIN only chooses and fresh days decide.

- Candidates, `research.research_files.grid_v2_search_m2`: M1's 144 configs x TOP {1, 3, 5} x fraction f in
  {0.25, 1/3, 0.5, 0.75, 1} (2160 candidates). M1's daily portfolio (fresh start each day, pairs ranked by the live
  G2's trailing cycles); the day's net is f times M1's day net; the HOLD of the same coins is also scaled by f.
- TRAIN choice (stark_evidence/hyperliquid_public_20261019): eligible iff the worst compounded net over any 14
  consecutive days is >= -10% on TRAIN 15m (47 days) and over the whole TRAIN 5m (12 days), the mean daily net
  beats the HOLD of its coins on both, and the TRAIN 15m mean daily net at 5 bp through-fill is > 0. The eligible
  candidate with the highest TRAIN 15m mean daily net is chosen (a tie: the earlier in the order). None: M2 ends.
- Fresh confirmation, decisive, once: decision days 2026-11-01 .. 2026-11-15 on M1's fresh dataset (15m, TRAIN
  universe, reaching 2026-11-16 00:00 UTC). **Confirmed** iff the chosen candidate's mean daily net is > 0, > the
  HOLD of its coins with the same fraction, > the live policy's (TOP 3, all the capital), and its worst 14 days are
  >= -10%. Confirmed: it may become the live config by an operator decision, with a live Paper run first; not
  confirmed: the live config stays and M2 ends.
- Limits: the -10% bound holds on the TRAIN days only; a fall worse than TRAIN's breaks it, and 15 fresh days can
  falsify it, not prove it. 2160 candidates on 47 days (the chosen net is an upper bound). The lab bar fill model.

## Search M3 (2026-10-29, after M2's TRAIN numbers, before computing M3): M2 with a stop and a coin switch

Reason: the operator proposed leaving a coin as soon as it turns against the grid. Earlier tests changed coins on a
schedule (G2-R), on a directional filter (S2, S3) or held less in falls (A10), and failed; an exit on the pair's own
loss was never tested. Prior expectation, declared: stops usually cost a mean-reverting strategy more than they save.

- Candidates, `research.research_files.grid_v2_search_m3`: M2's (144 configs x TOP {1, 3, 5} x fraction
  {0.25, 1/3, 0.5, 0.75, 1}) x rule in {NOSTOP (= M2), STOP L CASH, STOP L SWITCH} with L in {2, 3, 5}% (15,120).
- Stop: a slot's equity (1000 USDC at the day open) at a bar close at or below (1 - L) x 1000 sells the base at the
  next bar's open at the taker fee (not on the day's last bar). CASH: the slot holds USDC to the day close. SWITCH:
  what is left starts the live-ranked next pair not yet used that day (the slots in rank order take the spare pairs
  in rank order) with the same config at that bar (its start purchase at the taker fee); a stop of the replacement
  holds USDC (one switch per slot a day).
- Everything else, the TRAIN choice rule (-10% worst 14 days on TRAIN 15m and over TRAIN 5m, beats the HOLD of its
  first coins with the same fraction on both, positive at 5 bp on 15m, highest TRAIN 15m mean daily net) and the
  data, are M2's.
- Fresh confirmation, decisive, once, M2's fresh days and dataset: **confirmed** iff M2's confirmation holds for the
  chosen candidate and, if it has a stop, its mean daily net is above its NOSTOP twin's on the same days.
- Limits: M2's, plus the stop sells at the next 15m/5m open without slippage beyond the taker fee.

## Amendment A10 (2026-10-29, before computing it on any market data): a lower inventory cap in falls

Reason, from the live continuous run started 2026-10-28 06:56 (interrupted after 20.2 h by an operating-system
restart): in a fall of about 5% @272 bought at every level down to 1264 and ended with a 74% base share, at the
0.75 cap; the portfolio ended -1.22% net. A grid's worst case is a sustained fall: it buys to the cap and holds the
loss. That run's capture was read while designing A10: reported, never decisive.

- Variants: the live policy (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0, FIXED) with cap in
  {0.75 (live), 0.70, 0.65, 0.60}; nothing else changes. A stronger WIDEN (3, 4) was considered and dropped before
  any market data: on a synthetic steady decline it reaches the same cap, only later (it changes entry prices,
  not the inventory held).
- Windows: per pair, consecutive non-overlapping 72 h windows from the first UTC day boundary after the warmup,
  each traded from a fresh start (50% base, like a live run); a window counts only if the pair's trailing 24 h
  notional at its start is >= 200,000 USDC. A window is a fall when the pair's close moved by at most -3% over it.
  Outcomes per window: net return (%, maker fees included), alpha vs average exposure, max drawdown; differences
  are paired by window (variant - live).
- TRAIN screen (stark_evidence/hyperliquid_public_20261019, 15m and 5m). A variant passes iff: on the TRAIN 15m
  falls its mean net difference > 0, it is better on more than half of them and the two-sided sign test p <= 0.10;
  on the TRAIN 5m falls its mean net difference > 0; on all windows of both, its mean net difference and median
  alpha difference are >= -0.05 points. Among passing variants the one with the largest TRAIN 15m falls mean net
  difference is chosen (a tie: the cap nearest the live one). None passing ends A10: the live policy stays.
  TRAIN already informed A2 (cap 0.5 vs 0.75), so the screen carries a fitting risk; it only screens.
- Fresh confirmation, decisive, once: 5m archive data (stark_evidence/hl_archive) with windows starting at or
  after 2026-10-30 00:00 UTC, the chosen variant against the live policy. The first archive dataset with at least
  20 fall windows decides (the count depends only on prices and notional, not on any result); with fewer the
  confirmation is not run. Confirmed iff on the falls the mean net difference > 0 and the variant is better on
  more than half of them, and on all windows the mean net difference and median alpha difference are >= -0.05
  points. Until then the live config stays unchanged.

## Amendment A9 (2026-10-28, before computing any variant): trend-aware asks, the mirror of A2 in rises

Reason: in the continuous run started 2026-10-28 06:56 UTC (D3) @334 rose about 4% in 4.5 h; LOT_TP sold its lots
one spacing above their cost and the pair held 9% base for the rest of the rise. A2 already widens bids in
declines; asks never react to the trend. Before this amendment only the distribution of the trend measure was read
on TRAIN 5m (no outcome): z > 0 on 47% of the bars, median 0.13, 90th percentile 0.54, z > 1 on 1.5%. A literal
mirror of A2 (lift = z spacings, at most 1) would therefore move the asks by about a tenth of a spacing; two
steeper responses are included. This is a further look at TRAIN, so the screen is exploratory and only the fresh
confirmation can adopt A9.

- Trend measure: the A2 z (1 h change of the slow KAMA in hourly sigmas; z > 0 in rises), closed bars only.
- A9(g, M): in a rise every LOT_TP ask rests at target x (1 + (min(M, 1 + g x max(0, z)) - 1) x s) instead of the
  lot's target (s the current spacing); declines and an unknown z change nothing; lot targets, bids, sizing and
  the cap are unchanged. An ask rests while its price is above the reference (as before, when the lift is 0).
- Variants: the live policy (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2, h = 0, FIXED) and
  A9(1, 2) (the literal mirror), A9(2, 2), A9(4, 3): 4 configurations.
- TRAIN screen (`grid_v2_amendment_a9 screen`, the A1/A2 rule): eligible iff TRAIN 15m median drawdown <= 12%,
  TRAIN 15m mean alpha >= 0 and TRAIN 5m through-5 median alpha > 0; the eligible variant with the highest TRAIN 5m
  median alpha is chosen; A9 passes only if it is not the live policy, beats the live TRAIN 5m median alpha and does
  not lose on the TRAIN 15m median alpha. The 4-day forward set (seen) is descriptive only. Caveat declared now:
  the TRAIN market fell (median net -1.97%), so rises are rare in it and the screen may under-state A9.
- Fresh confirmation (`grid_v2_amendment_a9 confirm`), only if the screen passes: on a public archive dataset
  (stark_evidence/hl_archive) with at least 72 h of 5m candles after 2026-10-29 00:00 UTC, every pair simulated
  from that instant (earlier candles only warm the indicators): adopt iff the paired median alpha difference
  (chosen - live) is > 0 at through 0 and at through 5 bp, and the chosen median drawdown is at most 1.0 point
  above the live one. The counterfactual replay of the D3 capture (read while designing A9) is descriptive only.
  Until then the live config stays unchanged.

## Amendment A9b (2026-10-28, after the failed A9 screen, before any data after 2026-10-29 00:00 UTC exists)

Operator decision: A9 failed its screen on the 12% drawdown bound by 0.01-0.94 points, while pair by pair it raised
the alpha on most pairs of TRAIN 5m and of the seen forward set. A9b is a new, separate test decided after reading
those numbers, so it is judged only on data that does not exist yet. One variant is fixed now to avoid choosing
among several on the fresh data: **A9(2, 2)** (the median of the three on the seen sets: higher TRAIN 15m alpha
than the mirror, similar drawdown, smaller than A9(4, 3)'s drawdown cost).

- Data (`grid_v2_amendment_a9 fresh`): a public archive dataset (stark_evidence/hl_archive) with at least 72 h of 5m
  candles after 2026-10-29 00:00 UTC; every pair of its universe with those 72 h, simulated from that instant
  (earlier candles only warm the indicators). The first archive collection that qualifies decides; no later
  dataset may be tried if it fails.
- Pass iff all of: at through 0, A9(2, 2) has a higher alpha vs average exposure than the live policy on more than
  half of the pairs, the paired median alpha difference is > 0 and the two-sided sign test p <= 0.10 (one-sided
  0.05 in the favourable direction); at through 5 bp the paired median difference is > 0; the A9(2, 2) median
  drawdown is at most 1.0 point above the live one.
- Pass: A9(2, 2) may replace the live asks (a config change by operator decision, then a continuous run). Fail: the
  live policy stays and A9 is closed. The D3 capture is not part of the decision.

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
