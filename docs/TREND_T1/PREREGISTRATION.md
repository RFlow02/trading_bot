# Trend T1: pre-registration (phase 1 of grid + trend)

Written 2026-11-02, before any daily candle or funding rate of this test was collected or looked at. The decision
rules below are not changed after results are seen; changes are amendments with a reason.

## Why

The G2 grid earns on oscillation and loses on trends: it buys falling coins and sells rising ones, so its net
follows the coins' direction (run `hl_continuous_g2_d3_20261030c` at 74 h: round trips +18.0 USDC, held inventory
-158.6 USDC, alpha vs average exposure -0.18%). Earlier attempts to make the grid itself react to trends failed
(A10 lower cap in falls, A9b ask trend). The operator's idea is a separate trend sleeve next to the grid: a
long/short daily trend rule on large perps, which should gain in the trends that hurt the grid.

Phase 1 asks only whether the trend sleeve alone earns after costs on years of history. Phase 2 (the grid + trend
combination) gets its own pre-registration, and only if phase 1 passes.

## Strategy (research/research_files/trend_t1.py)

- Instruments: the Hyperliquid main-dex perps `BTC` and `ETH`. Sleeve capital C (10,000 USDC), half per coin.
- Bars: 1d UTC candles of each perp; c_t is the close of day t, o_t its open.
- Signal at the close of day t: s_t = mean over L in {20, 60, 120} of sign(c_t / c_(t-L) - 1), sign(0) = 0;
  s_t is one of -1, -2/3, -1/3, 0, 1/3, 2/3, 1. The three lookbacks are the usual short, medium and long horizons
  of time-series momentum; they are an ensemble, not a choice among them.
- Volatility: sigma_t = sample standard deviation of the last 30 daily log returns (closes c_(t-30)..c_t) x
  sqrt(365).
- Target: w_t = s_t x min(VOL_TARGET / sigma_t, 1), VOL_TARGET = 0.30. The target notional of a coin is
  w_t x E_t / 2, with E_t the sleeve equity at the close of day t. Gross notional never exceeds E_t (1x).
- Execution: the target of day t is traded at the open o_(t+1). A coin trades iff the target's sign differs from
  the position's sign, or |target notional - position notional at o_(t+1)| > 0.10 x E_t / 2. Each trade pays
  |traded notional| x (4.5 bp taker fee + 2 bp slippage).
- Funding: at each hourly settlement h of day d the position pays quantity x o_d x rate_h (a long pays a positive
  rate, a short receives it). A missing rate pays 0.
- Marking: equity is marked at each daily close. A missing daily candle: no trade that day, the position is marked
  at the last close; the count of missing days is reported.
- No margin or liquidation model: gross is at most 1x, so a short is liquidated only on a move near +100%.
- Cash earns nothing.

## Window

Every UTC day from the first day with 150 daily closes of both coins before it (120-day lookback, 30-day
volatility, margin) to the last complete UTC day of the collected data. The two halves split the window at its
middle day.

## Verdict (decisive, once)

T1 **passes** iff all three hold:
1. annualized Sharpe of the daily net returns (mean / standard deviation x sqrt(365)) >= 0.5 over the window;
2. total net return > 0 over the window;
3. total net return > 0 in each half.

- Pass: phase 2 is pre-registered next (grid + T1 exactly as written here, no retuning), then Paper.
- Fail: T1 ends and the grid + trend combination is dropped. Any other trend rule needs a new pre-registration
  with a reason that is not this result.

## Reported, decides nothing

- Annual net, volatility, maximum drawdown, worst day, share of positive months, longest drawdown in days.
- The long part and the short part of the net separately; funding, fees and slippage totals.
- Hold BTC + ETH 50/50 (1x long) over the same window: net, Sharpe, drawdown; correlation of T1 daily net with it.
- T1 net on the days and months when hold fell (the trends that hurt the grid).
- Each lookback alone, costs x2, and no volatility scaling (w_t = s_t). These do not change the verdict, and phase
  2 uses T1 as registered whatever they show.
- The days from 2026-06-01, separately: the authors know the broad BTC/ETH history before mid-2026, so those
  months are the least seen.

## Limits

- The authors know BTC and ETH rose a lot over 2023-2025 with deep corrections. A long/short trend rule on a mostly
  rising market can pass by being long most of the time; condition 3 and the long/short split are there for that.
- Two coins, about three years: few independent trends; a pass is weak evidence, a fail is strong.
- Daily bars: fills at the next open with fixed costs, no intraday stop, no depth limit; funding at the day open
  mark; no margin model.

## Amendment A1 (2026-11-02, after the data were collected, before the screen ran)

The dataset `stark_evidence/hyperliquid_daily_perp_20261102` serves 1d candles of BTC and ETH from 2020-08-19, but
every candle before 2023-02-26 has zero trades (`n = 0`), and funding starts on 2023-05-12. Those candles are not a
Hyperliquid market, and with them the window would start in 2021 with two years without funding or real trading.
Only the trade counts, the first funding time and the candle counts were looked at; no price, return or result.

Change: a candle with zero trades counts as a missing day (not traded, marked at the last close) and is not one of
the 150 warmup closes. So the window starts 150 traded days after 2023-02-26, inside the funding history, which
matches the "about three years" stated above. Everything else is unchanged.
