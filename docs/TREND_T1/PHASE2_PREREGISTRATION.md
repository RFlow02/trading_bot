# Grid + trend GT1: pre-registration (phase 2)

Written 2026-11-02, after T1 passed (RESULTS.md) and before any combined number was computed. The decision rules
below are not changed after results are seen; changes are amendments with a reason.

## Question

Does the trend sleeve T1 improve the live G2 grid, compared with the grid alone? Not whether the combination is
steady: the operator's steadiness bar (verdict V2) is reported but decides nothing here.

## Accounts (research/research_files/trend_gt1.py)

- Grid: the live G2 rule exactly as verdict V2 runs it (`grid_v2_verdict_v1.LIVE`, the top 3 pairs by the trailing
  cycles score among those with the 24 h notional floor, a fresh grid each UTC day, 15m bars, through 0,
  unhedged): daily net g_d in % of the grid capital; a day without 3 eligible pairs is cash (0).
- Trend: T1 exactly as registered, simulated on its whole window; t_d is its daily net in % on day d.
- **GT1** = half the capital in the grid, half in T1, rebalanced to 50/50 at each UTC day open:
  P_d = 0.5 g_d + 0.5 t_d. Transfers between the two halves are free (one Hyperliquid account).
- **Control** = the same half in the grid, the other half in cash: Q_d = 0.5 g_d. GT1 against the control isolates
  what T1 adds; against the grid at full capital any half-cash mix would look safer.

## Rule

GT1 **improves the grid** on a set of days iff both hold:
1. total net of P > total net of Q (T1 adds return);
2. maximum drawdown of the daily P curve <= that of Q (T1 does not add drawdown).

## Steps

1. **TRAIN screen** (indicative): the 47 days of `stark_evidence/hyperliquid_public_20261019` at 15m, the days the H1
   screen used. These grid days were seen by earlier amendments, and T1's aggregate from 2026-06-01 was seen in its
   screen; their day-by-day combination has not been computed. Fail: phase 2 ends, no fresh test.
2. **Fresh, decisive once**: days 2026-11-01 .. 2026-11-15 on the spot dataset verdict V2 uses (TRAIN universe, data
   past 2026-11-16 00:00 UTC) and a daily perp dataset collected after 2026-11-16 00:00 UTC
   (`hyperliquid_daily_perp_data`). Pass: GT1 deserves a Paper forward run of both sleeves under its own
   pre-registration; nothing is adopted here. Fail: the grid + trend combination is dropped.

## Reported, decides nothing

Both steps: total, worst day, maximum drawdown and positive days of P, Q and the grid at full capital (g); T1 alone;
the correlation of g and t; T1 on the days the grid lost; the V2 steadiness bar on P.

## Limits

47 and 15 days hold few trends: a daily trend rule trades rarely in them, so either step is weak evidence and
mainly asks whether T1 hurts. The grid here is the lab grid (15m bars, fills at touch), more optimistic than Paper.
T1 trades BTC/ETH perps while the grid trades smaller spot coins: the offset works only through their common
market direction.
