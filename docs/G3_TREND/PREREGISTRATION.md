# G3 directional trend on Hyperliquid perps: pre-registration

Written 2026-10-27, before any G3 data was collected or any G3 result was computed. Research only: no order, no
account, no perp support in the venue layer. The rules below are not changed after results are seen; a change is
an amendment with a reason, and an amendment cannot rescue a failed holdout.

## Why

G2 (spot grid) was dropped by the operator on 2026-10-27: its alpha lived on small unhedgeable pairs, the net
depended on market direction and a causal perp hedge kept about a tenth of it (GRID_V2_ECONOMICS/RESULTS.md, H1).
G3 tests the opposite hypothesis: persistent moves, where G2 lost, can be followed. Trend following has the best
public evidence among simple rules on daily-to-monthly horizons; at a few hours crypto tends to revert. Three
horizons are declared here instead of one, so that the weakest one does not decide alone; nothing else is tuned.

## Data (research/research_files/g3_trend_data.py, collected after this commit)

- Hyperliquid public `metaAndAssetCtxs`, `candleSnapshot` (4h and 1d) and `fundingHistory`, mainnet main dex.
- Universe, fixed at collection: the 20 listed perps with the largest 24 h notional that have all 5000 available 4h
  candles (about 833 days), i.e. listed for the whole window. Declared bias: today's liquid survivors; delisted and
  recently listed perps are excluded.
- Window: the 5000 4h candles before collection. HOLDOUT = the last 240 days (from the UTC day boundary 240 days
  before collection); TRAIN = everything before it. Candles that are not closed at collection are dropped.

## Strategy (research/research_files/g3_trend_lab.py)

Per perp and horizon, on closed bars only:

| Horizon | Bars | Channel L |
|---|---|---|
| H1D | 4h | 6 bars (24 h) |
| H7D | 1d | 7 bars |
| H30D | 1d | 30 bars |

- ATR = Wilder ATR(14) on the horizon's bars. Upper = max high of the L bars before bar i, lower = min low of them.
- Signal at the close of bar i: LONG if close > upper, SHORT if close < lower. Flat: enter at the open of bar i+1,
  initial stop 2 ATR(i) away. Holding the opposite side: exit and reverse at the open of bar i+1.
- Stop: a bar whose low (long) / high (short) reaches the stop exits at the stop, or at the open if it gaps through.
  At each close not stopped, the stop trails to the best close since entry -/+ 3 ATR (never loosened).
- No averaging, no pyramiding. Size: each perp has a fixed slot of CAPITAL / 20, held at 1x (quantity = slot /
  entry price); total exposure never exceeds 1x. No compounding.
- Costs per side on the fill notional: taker 4.5 bp + slippage 3 bp = 7.5 bp (BASE); STRESS = 15 bp. Funding: at
  every hourly settlement while open, longs pay and shorts receive rate x entry notional (a missing hour is 0 and
  counted).
- Daily portfolio P&L = sum over perps of mark-to-market at the bar closes, fills, costs and funding, by UTC day of
  the event, over CAPITAL. Flat days count as 0.

## Metrics

- Net Sharpe = mean / standard deviation of the daily portfolio returns x sqrt(365); also annual net return, max
  drawdown, trades, share of time in market, funding paid.
- RANDOM: for every trade (direction, holding time in bars), an entry bar drawn uniformly in the same period such
  that the holding fits; the trade opens at that bar's open and closes at the open after the same number of bars,
  with the same costs and funding. 1000 draws with a fixed seed; p = (1 + draws whose mean net per trade >= the
  strategy's) / 1001.
- BUY_HOLD: equal weight long all 20 perps from the period's first day open to its end, no funding, one BASE cost
  in and out; its daily Sharpe.

## Decision rules

1. TRAIN: a horizon qualifies iff its net Sharpe is > 0 at BASE and at STRESS and RANDOM p <= 0.05. The qualifying
   horizon with the highest BASE net Sharpe is chosen. If none qualifies, G3 is eliminated on TRAIN and the holdout
   is never read.
2. HOLDOUT, read once, chosen horizon only: G3 passes iff its net Sharpe is > 0 at BASE and at STRESS, RANDOM
   p <= 0.10, and its BASE net Sharpe >= BUY_HOLD's. Otherwise G3 is eliminated, with no amendment on this dataset.
3. Pass means only: build perp support (margin, liquidation, funding accounting in OMS/Paper/Risk) and run a Paper
   forward test; the success criterion of that test is written before it starts. Nothing goes live from this.

## Side analysis, descriptive only: funding carry

Per perp and period: mean hourly funding annualized (x 24 x 365), share of positive hours, and the equal-weight mean
over the universe: the gross income of a short perp hedged by spot, without the spot leg, basis or costs. It decides
nothing; a carry strategy would need its own pre-registration.

## Amendment 1 (2026-10-27, during the data collection, before any G3 result): data integrity and period isolation

Reason: an external review of the committed lab found that discontinuous series, funding gaps at the edges of the
data and partial UTC days could pass silently, and that the descriptive funding analysis read HOLDOUT data even
when the TRAIN screen fails. No result had been computed. Strategy, costs, metrics and decision rules are unchanged.

- Periods are whole UTC days: TRAIN starts at the first UTC day boundary at or after the first 4h candle; the window
  ends at the UTC day boundary before collection; HOLDOUT = its last 240 days.
- The screen is refused, with no result, if any universe perp has: a gap in its 4h candles over the window or in
  its 1d candles over the window plus 60 warm-up days; any candle or funding conflict; more than 24 missing funding
  hours over the window. Missing hours are counted on the whole window, edges included; up to 24 are treated as 0
  and reported per perp. A refused screen means recollecting, not loosening the check.
- The funding-carry description covers TRAIN only. Nothing about the HOLDOUT period is computed unless a horizon is
  chosen on TRAIN.
- Universe bias (survivors selected by today's liquidity) stays a declared limit of this first screen: BUY_HOLD and
  RANDOM use the same universe, so the bias inflates the long side of all three alike, but a pass does not establish
  an edge on a causally defined universe; the Paper forward test (rule 3) is causal by construction.
