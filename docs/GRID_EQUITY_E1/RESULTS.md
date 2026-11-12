# Grid on equities E1: results

Protocol: `PREREGISTRATION.md` (commit 7ec7bdf), run once after it. Data: `stark_evidence/yahoo_equity_1h_20261103`
(downloaded 2026-11-03, SHA-256 in the manifest). Evidence: `evidence/e1_report.json` (rows dropped).

Yahoo's `range=730d` returned more than two years: 72 windows of 10 trading days, the first from 2023-12-11, the
last from 2026-10-12, about 2.9 years.

## Verdict: **Q1 passes, Q2 fails**

| Decisive universe (SPY, QQQ, IWM, DIA) | through 0 | through 5 bp |
|---|---|---|
| G2 mean alpha per window | **+0.243%** | **+0.190%** |
| windows with a positive mean alpha | 62 / 72 | |
| G2 mean net per window | +0.027% | -0.025% |
| PASSIVE mean alpha per window | +0.373% | +0.305% |
| G2 - PASSIVE alpha (better share, periods better) | -0.129 (39%, 22 / 72) | -0.114 |

- **Q1** (G2 harvests oscillation on index ETFs): passes. Within 10-day windows started from half inventory, the grid
  earns about 0.2% per window over the hold at its own average exposure, in most windows, also at 5 bp.
- **Q2** (G2 beats the passive grid): fails clearly. The plain grid harvests more: G2's KAMA anchor, lot targets
  and trend rule cost alpha on these markets.

## Against the operator's goal (declared consequence of Q1 passing; descriptive)

One continuous run per ETF from 2023-12-11 to 2026-11-02 (726 trading days), at through 0:

| ETF | market | G2 net | G2 drawdown | G2 exposure | HOLD50 net | HOLD50 drawdown | HOLD100 net | HOLD100 drawdown |
|---|---|---|---|---|---|---|---|---|
| SPY | +63.4% | +11.5% | 13.0% | 0.32 | +31.7% | 11.1% | +63.4% | 19.4% |
| QQQ | +73.7% | +31.7% | 14.8% | 0.57 | +36.6% | 13.4% | +73.1% | 23.2% |
| IWM | +49.4% | +22.8% | 17.7% | 0.51 | +24.9% | 16.5% | +50.0% | 29.1% |
| DIA | +43.0% | +8.1% | 10.9% | 0.30 | +21.4% | 9.7% | +42.8% | 17.5% |

- On every ETF the continuous G2 earns less than holding half the capital and has the deeper drawdown. Its alpha vs
  its own average exposure over the whole run is negative (SPY -9.0, QQQ -9.7, IWM -2.5, DIA -4.8 points).
- The windowed alpha and the continuous result are both real. Started fresh at 50% every 10 days, the grid harvests
  the swings. Left to run, it sells into the rises, holds little in the long up legs, and is fullest in the falls.
  On markets that trend for weeks, that timing costs more than the swings pay.
- So, for a steady net: on index ETFs over these 2.9 years, G2 is dominated by a plain 50% hold (more return, less
  drawdown, no trading).

## Descriptive only, survivorship-biased: ten large caps

Q1 also passes (mean alpha +0.41% per window, 60 / 72 windows positive) and Q2 fails. In the continuous runs G2
earns less than HOLD50 on all ten (for example NVDA +94.6% against +166.8%, GOOGL +7.2% against +55.4%), with the
deeper drawdown on five of them.

## Conclusion

The grid does harvest oscillation on equities, and more reliably than on the Hyperliquid coins. It does not turn
that into a better result than holding: the swings pay about 0.2% per 10 days, while the inventory timing loses more
over the long run. Per the pre-registration, no Paper or live use follows from this run.
