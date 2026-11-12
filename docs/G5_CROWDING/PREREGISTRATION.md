# G5 premium crowding on Hyperliquid perps: pre-registration

Written 2026-10-27, before any G5 result was computed. Research only: no order, no account, no perp support in the
venue layer. The rules below are not changed after results are seen; a change is an amendment with a reason, and an
amendment cannot rescue a failed holdout.

## Why

G2, G3 and G4-L1 were eliminated (G3_TREND/RESULTS.md, G4_LISTINGS/RESULTS.md). G5 uses information that price
rules do not see: the premium of the perp over its oracle, which measures how much leveraged traders pay to hold one
side. The hypothesis is that crowded perps (a persistently high premium) underperform the uncrowded ones in the
following week, and that the short of a crowded perp is paid funding while it waits. Funding is derived from the
premium (clamped); the premium is the unclamped measure of crowding, so it is the signal, while the P&L uses the
funding actually settled. One rule, no tuning.

## Data

The G3 dataset `stark_evidence/hyperliquid_g3_perps_20261027`, unchanged: the 20 listed perps with the largest 24 h
notional that were listed for the whole window (BTC, ETH, NEAR, SOL, XRP, ENA, WLD, SUI, ZRO, kPEPE, UNI, LINK,
AAVE, INJ, CRV, ONDO, DOGE, ADA, STRK, BNB), their 1d candles and their hourly `fundingHistory` (rate and premium)
from 2024-07-16. Its integrity gate (G3 amendment 1) is applied again and must pass. Declared: this universe is
today's liquid survivors (G3's limit), and G3's descriptive funding-carry table already showed TRAIN funding levels
per perp; no HOLDOUT data of any kind has been read.

Periods as in G3: TRAIN from 2024-07-17 to 2026-03-01, HOLDOUT the last 240 days, 2026-03-01 to 2026-10-27, both
whole UTC days.

## Rule (research/research_files/g5_crowding_lab.py)

- Rebalance at 00:00 UTC every 7 days from the period start (the close of the previous UTC day). A rebalance whose
  7-day lookback has fewer than 144 premium entries for some perp keeps the book flat until the next one (only the
  first TRAIN week).
- Signal: the mean premium of each perp's settlements in the 7 days before the rebalance. Rank the 20 perps: SHORT
  the 5 with the highest signal, LONG the 5 with the lowest. Every position is reset to notional CAPITAL / 10 at the
  rebalance price (gross 1x, dollar neutral), 1x, no stop.
- Prices are daily closes: the rebalance trades at the close of the day before, positions are marked at each close,
  everything is closed at the last close of the period.
- Costs per side on the traded notional (the change of each position at a rebalance, the whole book at the end):
  BASE 7.5 bp (taker 4.5 bp + slippage 3 bp), STRESS 15 bp.
- Funding: every hourly settlement while open; longs pay and shorts receive rate x the notional set at the rebalance.
- Daily P&L over CAPITAL, flat days 0.

## Metrics

- Net daily Sharpe x sqrt(365), annual net return, max drawdown, turnover, P&L split into price and funding, beta of
  the daily P&L to the daily BTC return.
- RANDOM: at every rebalance 5 longs and 5 shorts drawn uniformly from the same 20 perps, same mechanics, costs and
  funding; 1000 draws, seed 0; p = (1 + draws whose net Sharpe >= the rule's) / 1001.
- Descriptive (TRAIN): the mean weekly rank correlation between the signal and the next week's unit return (price +
  funding) of each perp.

## Decision rules

1. TRAIN passes iff the net Sharpe is > 0 at BASE and at STRESS and the BASE RANDOM p <= 0.05. Otherwise G5 is
   eliminated on TRAIN and the HOLDOUT is never read.
2. HOLDOUT, read once: passes iff the net Sharpe is > 0 at BASE and at STRESS and the BASE RANDOM p <= 0.10.
   Otherwise G5 is eliminated, with no amendment on this dataset.
3. Pass means only: build perp support (margin, funding accounting in OMS/Paper/Risk) and run a Paper forward test
   with its success criterion written before it starts. Nothing goes live from this.
