# U1-1m, the operator's band practice on a 1m chart: pre-registration

Written 2026-10-27, before the test data was collected. Research only: no order, no account. The rules below are
not changed after results are seen; a change is an amendment with a reason, and an amendment cannot rescue a failed
test window.

## Why

The live U1 bot (`quote_engine/quote_files/u1_faithful.py`) did not quote as the operator does:

| | Operator (TradingView, 1m chart) | U1 bot |
|---|---|---|
| Anchor | min(KAMA 300, KAMA 1125) on 1m closes (Pine: FV x 15 / chart minutes) | min(KAMA 20, KAMA 75) on closed 15m candles |
| Update | every minute | every 15 minutes |
| Spacing | 1% of the last 1m close | 1% of the last 15m close |
| Levels | 4 per side | 10 per side |
| Coins | noisy microcaps | liquid pairs (volume rank or V2 touch gates) |

KAMA is not invariant to the timeframe: on the 29 Hyperliquid pairs of 2026-10-19 the two anchors differ by a
median 0.38% of the price, and the 15m anchor sits about twice as far from the price. The research lab ran U1 at 1m
only on about 1.3 days per half, with 10 levels, on all pairs mixed. The operator's practice, as confirmed on
2026-10-27 (all bands always active, orders at the band prices of the last closed bar, 4 levels), was never tested
on noisy coins over a window of its own.

## Policies (research/research_files/u1_1m_lab.py), on the same 1m bars

- **U1_1M (operator)**: at each 1m bar open, from closed bars only: anchor A = min(KAMA 300, KAMA 1125) of the 1m
  closes, s = 1% of the previous close; bids at A - j*s and asks at A + j*s, j = 1..4. Each bid band rests quote/4,
  each ask band base/4 (quote and base held at the bar open). Bids only below the previous close, asks only above
  (maker only), 10 USDC minimum. This is the lab's `run_user_bands` with 4 levels.
- **U1_BOT (what the bot did)**: the same mechanics with the anchor min(KAMA 20, KAMA 75) of the 15m closes (the last
  1m close of each 15-minute bucket), s = 1% of that 15m close, 10 levels, levels changing only when a 15m bucket
  closes. Declared approximation: the bot kept already-funded orders and split only free funds among new slots; here
  every bar re-splits the balances, as the lab's U1 does.
- Start: 1000 USDC per pair, no base. Fill model: a bid at P fills if the bar low < P*(1 - through), an ask if the
  high > P*(1 + through); maker fee 4 bp; fills change the balances from the next bar. through = 0 (primary) and 5 bp
  (stress).
- Window per dataset: KAMA warm-up on the first 1125 bars, trading from bar 1126 to the last closed bar.

## Coins

The frozen universe of `stark_evidence/hyperliquid_public_20261019` (29 pairs). NOISY = the 7 pairs (a quarter) with
the most 1% swings per day (reversals of at least 1% between extremes of the 1m closes) measured on the warm-up bars
of the same dataset only, so the choice is causal. Results are reported for NOISY and for all 29.

## Data

- D1 = `hyperliquid_public_20261019` (2026-10-16 to 10-19). Already seen: the 1m U1 lab with 10 levels and, on
  2026-10-27, the swing counts and anchor distances quoted above. Context only.
- D2 = a new public collection of the last 5000 1m candles of the same 29 pairs, made after this commit
  (`hyperliquid_public_20261027_1m`). The decision is taken on D2 alone, read once.

## Metric

Per pair: `alpha_vs_average_exposure` (return minus a hold at the strategy's average base exposure: the noise
harvested by buying dips and selling rallies), net return, the coin's return, max drawdown, fills, average exposure.

## Decision rules (D2)

1. U1_1M PASSES iff the median alpha over the NOISY pairs is > 0 at through 0 and at through 5 bp. Pass means only:
   accumulate further forward 1m collections (at least 10 days of trading in total) and, if they confirm, implement
   U1_1M as the Paper policy. Nothing goes live from this. Fail means the operator's practice does not harvest the
   noise of Hyperliquid's noisy pairs; the MEXC microcaps stay untested here (MEXC is not called; only CSV exports the
   operator provides could test them, under their own pre-registration).
2. Descriptive, not a decision: U1_1M minus U1_BOT alpha per NOISY pair (how much the bot's version changed the
   result), with a sign test; low power (7 pairs, about 2.6 days) declared.
