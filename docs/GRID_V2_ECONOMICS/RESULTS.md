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
