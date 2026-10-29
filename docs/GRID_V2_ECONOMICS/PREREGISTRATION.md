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
