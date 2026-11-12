# Grid on equities E1: pre-registration

Written 2026-11-03, before any equity data was downloaded or any E1 number was computed. The decision rules below are
not changed after results are seen; changes are amendments with a reason.

## Why

G2 was only ever tested on crypto (MEXC, then Hyperliquid spot). There its oscillation profit was real but small,
and the inventory carried the coins' falls (run c, 74 h: round trips +18 USDC, inventory -158.6). The operator asked
whether the same grid works on stocks and index ETFs. Index ETFs differ from small coins in two ways that matter to
a grid: a long-run upward drift (the inventory is less likely to be held through a collapse) and trading only
6.5 hours a day with overnight gaps.

E1 asks once, on two years of history, whether G2 harvests oscillation on US index ETFs, and whether its machinery
beats the passive grid of verdict V1 there.

## Policies (research/research_files/grid_equity_e1.py)

Verdict V1's harness unchanged (`grid_v2_verdict_v1.outcomes`): only the data change.

- `G2`: the live policy `grid_v2_verdict_v1.LIVE` (KAMA_MIN, k = 1, N = 6, LOT_TP, start 0.5, cap 0.75, WIDEN 2,
  h = 0, FIXED).
- `PASSIVE`: V1's passive grid with the same start, lots, cap and spacing formula.
- `HOLD50`: half the capital bought at the first open and held.
- Fill model, fees and capital as in V1: maker 4 bp, the start bought as taker at 7 bp, 1000 per instrument, 10
  minimum per order, through-fill 0 (primary) and 5 bp. 4 bp is above what a US retail broker charges on ETFs, so
  costs are conservative. Fractional shares are allowed (the lab works in notional).
- Bars are 1h regular-session bars (09:30-16:00 New York, the last bar of a day is 30 minutes). Time in the policy
  is counted in bars, as the lab does with `minutes = 60`: the 24-close sigma window spans about 3.4 trading days,
  KAMA 20 and 75 (15m-equivalent) become 5 and 19 bars, and the overnight gap is one bar step. A bid that a gap
  opens through fills at its own price (the real fill would be the lower open), an ask likewise: this errs against
  the grid.
- Prices are split-adjusted and exclude dividends, for the grids and the holds alike.

## Data

- Yahoo Finance chart API, `interval=1h`, `range=730d`, `includePrePost=false`, downloaded once after this commit
  into `stark_evidence/yahoo_equity_1h_<date>` (raw JSON per symbol plus a manifest with SHA-256). Bars with a missing
  field are dropped; bars of the download day (New York date) are dropped.
- **Decisive universe**: SPY, QQQ, IWM, DIA (the four main US index ETFs).
- **Descriptive only**: AAPL, MSFT, NVDA, AMZN, GOOGL, META, AVGO, TSLA, BRK-B, JPM. They are today's largest US
  stocks, chosen because they rose: survivorship makes any result on them optimistic, so they decide nothing.

## Windows

- From the first trading day whose first bar is at or after `warmup_bars(60)`, consecutive windows of 10 New York
  trading days (the whole bars of those days), each traded from a fresh start like a live run (V1). A last window
  of fewer than 10 days is dropped. A window counts for an instrument if it has at least 60 bars.
- Windows are aligned across instruments by their first trading day; the window is the period unit (instruments
  move together).
- Also reported, never decisive: one continuous run per instrument over the whole history after the warmup, with
  net, drawdown and the same numbers for HOLD50 and a 100% hold.

## Decision rules (decisive universe only)

- **Q1, G2 harvests oscillation on index ETFs**, iff at through 0 the mean G2 `alpha` (alpha vs average exposure,
  as in V1) over the instrument-windows is > 0 and the window means (over the instruments) are > 0 in more than half
  of the windows, and at through 5 bp the mean G2 alpha is > 0.
- **Q2, G2 beats the passive grid**, iff V1's rule `g2_beats_passive` holds on the instrument-windows, with the
  windows as its periods.
- Consequence, declared now:
  - Q1 fails: the grid does not harvest oscillation on index ETFs after costs; G2 on equities is closed, with no
    amendment.
  - Q1 passes: reported against the operator's goal (a steady net): G2's net and drawdown against HOLD50 and the 100%
    hold. Any Paper or live use needs a new pre-registration on data after this run; two years of history seen
    once are not a forward test.
  - Q2 is reported in either case; it says whether G2's KAMA anchor, lot targets and trend rule add anything over a
    plain grid on these markets.

## Limits

One download, one source (Yahoo), about two years and one market regime (largely rising). The bar fill model fills on
a touch without queue position. Index ETFs are among the most liquid instruments, so a resting order at the touch
usually fills behind a large queue: a touch is optimistic, the 5 bp through-fill is the stress case.
