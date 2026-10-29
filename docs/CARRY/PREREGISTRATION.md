# Carry C1: pre-registration

Written 2026-10-29, before any carry result was computed. The decision rules below are not changed after results
are seen; changes are amendments with a reason.

## Why

The operator's goal is a small net that keeps growing steadily, well above a passive ~3% a year. The G2 grid's net
follows the coins' direction; hedged (H1, verdict V2) it keeps little of its edge (TRAIN 47 days, descriptive:
+9.8% a year, the steadiness bar met in 10 of 33 15-day windows). A spot-perp carry is built for steadiness: long the
spot, short the same quantity of the perp, so the price direction cancels and the funding the perp's longs pay the
shorts is the income. Its risks are funding turning negative, spot-perp basis moves (the spot tokens are bridged:
UBTC, UETH, ...), a squeeze on the short and costs on every switch.

## Strategy (research/research_files/carry_c1.py)

- Pairs: the 15 TRAIN spot pairs with a perp in hedge amendment H1's frozen mapping
  (docs/GRID_V2_ECONOMICS/evidence/hedge_h1_screen.json); no pair is mapped on new data.
- Position per pair: buy spot notional N at the spot 1h open, short the same quantity on the perp at the perp 1h
  open; perp margin N / 2 (2x), so a pair's account is 1.5 N. Both legs pay taker fees on entry and exit (spot 7 bp,
  perp 4.5 bp), no slippage beyond them. The short receives rate x quantity x perp mark (the perp 1h open) at each
  hourly settlement; a negative rate is paid. Marked hourly on the 1h closes of both legs (basis included); a missing
  candle carries the last observed price forward, a missing rate pays 0.
- Squeeze: if the perp 1h high reaches 40% above the short's entry, both legs are closed (perp at that high, spot at
  the hour's close) and the pair may be re-entered at a later day open. Margin top-ups are not modelled.
- Variants (two only), capital 10,000 USDC:
  - `ALL`: every mapped pair with 7 days of complete data at the first day, equal accounts, held to the end.
  - `TOP5`: at each UTC day open, the 5 pairs with the highest trailing 7-day mean funding rate among those with
    7 days of complete data, only if that mean is > 0; leaving pairs are closed, new ones entered with
    equity / number held (fewer than 5 is allowed, none is cash).
- Outcome: daily account net (%), and per 15-day window the operator's steadiness bar of verdict V2: mean daily net
  x 365 >= 10%, positive in at least 4 of 5 three-day blocks, no day below -2%, drawdown of the daily curve <= 3%.

## History screen (data collected before this commit)

Spot `stark_evidence/hyperliquid_public_20261019` (1h) and perp `stark_evidence/hyperliquid_perp_20261027` (1h
candles and hourly funding), every UTC day from 8 days after the latest perp's first candle to the spot dataset end
(about six months). The perp data were collected for H1, which reported only the mean funding of its TRAIN days
(Aug-Oct); no carry number has been computed on them.

- A variant passes iff its whole-history mean daily net x 365 >= 10% and the steadiness bar is met on at least 75%
  of the 15-day windows starting on each day, each window run from cash with entry and exit costs (as the fresh
  test runs).
- Choice: the passing variant with the larger share of steady windows (a tie: ALL). None passing ends C1: the carry
  with these rules is not steady enough, and no fresh test is due.

## Fresh confirmation (decisive, once)

Days 2026-11-01 .. 2026-11-15 from cash, on the datasets verdict V2 uses: the spot dataset of the TRAIN universe
whose data reach 2026-11-16 00:00 UTC and the perp dataset collected after it (scheduled task hl-v2-collection).
The chosen variant is **steady** iff it meets the steadiness bar over the 15 days.

- Steady: a live carry deserves engineering (perp orders, margin and liquidation limits, funding accounting, spot
  bridge-token risk) and a live Paper run under its own pre-registration; nothing is adopted by C1 itself.
- Not steady: C1 ends; any other carry rule needs a new pre-registration.

## Limits

Hourly bars; fills at the 1h open with taker fees and no slippage or depth limit; no margin model besides the
squeeze exit; bridged spot tokens can depeg from the perp's underlying; 15 fresh days are one market regime.
