# G2-R, G2 with coin rotation: pre-registration

Written 2026-10-27, before the test data was collected and before any rotation result. Research only: no order, no
account. The rules below are not changed after results are seen; a change is an amendment with a reason, and an
amendment cannot rescue a failed holdout.

## Why

The operator's band practice (U1_1M/RESULTS.md) harvests volatility bursts and, by the operator's account, works by
moving often to the coin that is noisy now. G2 is that practice made adaptive (KAMA_MIN anchor, spacing = hourly
sigma, lots sold above their own cost) and passed its holdout, but it picks its 3 coins once per session from 3 days
of history. G2-R tests only the missing piece: rotating to the currently noisiest coins, with the cost of leaving a
coin's inventory behind. The target is noise, not small coins as such.

## Policy per coin (fixed)

The live G2 (config/hyperliquid_continuous_paper_g2_v1.json): KAMA_MIN, k = 1, 6 levels, LOT_TP, inventory cap 0.75,
start 0.5, WIDEN 2, FIXED lots, except **hysteresis 0** (the operator's requirement of 2026-10-27: the bid bands
follow the KAMA at every 5m bar instead of resting until it drifts a quarter spacing; A3 measured the same alpha).
5m closed bars, the causal fill model of the G2 lab, maker fee 4 bp. Each lot's ask is its own fill price + spacing
(it never sells below cost), as in G2.

## Portfolio and rotation (research/research_files/g2_rotation_lab.py)

- Capital 3000 USDC, K = 3 coins. Coin score = the G2 lab's `selection_score` (realized round-trip profit of the
  policy) over the trailing 24 h of closed bars: the noise this policy actually harvests. Eligible: trailing 24 h
  notional >= 200k USDC (the live rule) and a score. The K best scores are selected; an active coin still among them
  keeps its slot.
- Rotation times: NONE (selected once at the window start, as live), D24 (every 24 h), H4 (every 4 h).
- Leaving a coin: **SELL** = its inventory is sold at the next bar open at taker 7 bp + 10 bp slippage, its quote goes
  to the entering coin. **PARK** = no new bids on it; its lots keep their own asks and sell when the price returns
  above their cost; its free quote goes to the entering coin; the quote its later sales free up is shared equally
  among the active coins at the next rotation; if the coin is selected again it resumes with its lots.
- An entering coin (or a reactivated coin without lots) buys 0.5 of its capital at taker 7 bp + 10 bp slippage, as
  the live start; its lot notional is its capital at entry / 6.
- Variants: NONE, D24_SELL, D24_PARK, H4_SELL, H4_PARK. Each at through 0 and through 5 bp.

## Data and periods

A new public collection, after this commit, of the 5m candles (the last 5000, about 17 days) of the 30 Hyperliquid
spot pairs with the largest 24 h notional of at least 200k USDC (`hyperliquid_public_20261027_rot`). Declared: the
candidate list is fixed by today's volume; the 24 h notional filter at each rotation is causal.

- TRAIN: from the first UTC day boundary with 2 days of history to 2026-10-24 00:00 UTC (chooses the variant).
- HOLDOUT: 2026-10-24 00:00 UTC to the last closed bar, read once. Declared: the same days were seen at 1m for the
  29 pairs of U1_1M (a different policy; no rotation was evaluated).
- Each period starts fresh with 3000 USDC; earlier bars only warm the indicators and the scores.

## Metric

Portfolio alpha = net return - sum over coins of (average exposure to the coin over the period) x (the coin's return
over the period); exposure = base value / portfolio equity at each bar close. For one coin held throughout it is the
G2 experiment's alpha. Also: net return, max drawdown, rotations, rotation costs, realized round-trip profit, fills.

## Decision rules

1. TRAIN: among the rotation variants with alpha > 0 at through 0 and at 5 bp, the highest alpha at through 0 is
   chosen if it is also above NONE's alpha at through 0. Otherwise rotation is rejected on TRAIN, the live G2 stays,
   and the holdout is not read for rotation.
2. HOLDOUT, read once: the chosen variant passes iff its alpha is > 0 at through 0 and at 5 bp and above NONE's alpha
   at through 0 (NONE is computed on the holdout as the reference only).
3. Pass means only: a forward confirmation on a later collection (at least 5 more days) and then the rotation in the
   continuous Paper runner. Nothing goes live from this.
