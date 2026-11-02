# Trend T1: results

Protocol: `PREREGISTRATION.md` (commit 894b610, amendment A1 63e66f1), code 72b1438, run once after A1.
Data: `stark_evidence/hyperliquid_daily_perp_20261102` (BTC, ETH 1d candles and hourly funding, collected
2026-11-02). Evidence: `evidence/t1_screen.json`.

## Verdict (1195 days, 2023-07-26 .. 2026-11-01): **T1 passes**

| Check | Bar | Result |
|---|---|---|
| Sharpe of daily net | >= 0.5 | 0.64 |
| Total net | > 0 | +46.0% |
| First half | > 0 | +21.3% |
| Second half | > 0 | +20.4% |

Phase 2 (grid + T1, T1 exactly as registered) is due its own pre-registration.

## Reported, decides nothing

| | T1 | Hold BTC + ETH 50/50 |
|---|---|---|
| Annual net | +12.3% | +22.7% |
| Volatility | 22.0% | 49.7% |
| Sharpe | 0.64 | 0.66 |
| Max drawdown | 28.5% | 58.0% |
| Longest drawdown | 815 days (peak 2024-03-11, recovered 2026-06-04) | 391 days |
| Worst day | -5.8% | -14.3% |
| Positive months | 19/41 | 24/41 |

- Calendar years, T1 vs hold: 2023 (from 07-26) +11.5% vs +33.8%; 2024 +7.3% vs +86.7%; 2025 +8.1% vs -8.0%;
  2026 (to 11-01) +12.8% vs -15.1%. T1 was positive in every year, including the two years hold fell.
- Correlation of daily net with hold: -0.006. On the 578 days hold fell T1 compounded -4.9%; in the 17 months
  hold fell it was positive in 8. So T1 is uncorrelated with holding the coins, not a mirror of it day by day.
- Net split: long part +45.2%, short part +8.7% of capital; funding -18.3%, fees and slippage -7.9%; 489 trades.
- From 2026-06-01 (154 days, least seen by the authors): +8.4%, Sharpe 0.97, drawdown 8.4%.
- Variants: lookback 20 only Sharpe 0.53 (drawdown 45%); 60 only 0.70; 120 only 0.23; costs x2 0.55; no volatility
  scaling 0.37 (drawdown 49%). The ensemble with volatility scaling is not the best variant, and the 120-day
  lookback alone is weak.

## Reading

T1 clears a modest bar: a Sharpe near holding the coins, at less than half the volatility and drawdown, and
uncorrelated with them. It is not steady on its own: fewer than half of the months were positive and the sleeve was
below its March 2024 peak for 815 days. Two coins over three years are few independent trends, so the pass is weak
evidence. The diversification the grid needs is the open question of phase 2; the grid's own history is short
(about 47 days of TRAIN plus the archives), so phase 2 can only indicate, and Paper must confirm.

# Grid + trend GT1 (phase 2): results

Protocol: `PHASE2_PREREGISTRATION.md` (commit d2aecbe), code f56119d, run once. Evidence: `evidence/gt1_screen.json`.
Grid days: the 47 TRAIN days of `hyperliquid_public_20261019` (2026-09-02 .. 2026-10-18, 15m, live rule, no cash day;
its series matches the H1 TRAIN live rule: mean +0.29% vs +0.33% a day, worst day -8.48% vs -8.50%).

## TRAIN screen: **fails, phase 2 ends, no fresh test is due**

| Check | P = half grid + half T1 | Q = half grid + half cash | Result |
|---|---|---|---|
| Total net | +5.25% | +6.54% | T1 adds no return |
| Max drawdown | 12.25% | 9.90% | T1 adds drawdown |

## Reported, decides nothing

| Curve | total | worst day | drawdown | positive days |
|---|---|---|---|---|
| P (GT1) | +5.25% | -4.60% | 12.25% | 29/47 |
| Q (control) | +6.54% | -4.24% | 9.90% | 28/47 |
| g (grid, full capital) | +12.59% | -8.48% | 19.21% | 28/47 |
| t (T1) | -2.28% | -2.48% | 5.85% | 22/47 |

- Correlation of grid and T1 daily nets: **+0.43**. On the 19 days the grid lost, T1's nets summed -9.96%; on the five
  worst grid days (-8.48, -7.16, -3.97, -2.77, -2.75%) T1 lost too (-0.72, -1.95, -0.19, -0.18, -0.53%).
- V2 bar on P: met in 11 of 33 15-day windows (the hedged grid met it in 10 of 33 on TRAIN).

## Reading

Over these days the trend sleeve moved with the grid instead of against it. A 20-120 day trend rule is long for
most of a rising period, and the grid holds coins too, so a market fall hits both on the same day; T1 can offset the
grid only after a trend lasts long enough to turn it short, and the grid's losses are faster than that. 47 days are
one regime and weak evidence, but the rule registered before the run ends phase 2 here: the grid + T1 combination
is dropped. T1 alone remains a passed, modest, uncorrelated-with-hold sleeve; using it alone needs its own decision.
