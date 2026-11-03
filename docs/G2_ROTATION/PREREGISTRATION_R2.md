# G2-R2, rotation without the entry purchase: pre-registration

Written 2026-10-27, after the G2-R result (RESULTS.md) and before any R2 number was computed. The variant was designed
from G2-R's holdout, so those days cannot judge it: the decision is taken only on days after 2026-10-28 00:00 UTC.

## Why

G2-R's rotation harvested more round trips but lost on its holdout because every entering coin bought half its
capital at taker right after the burst that made it the top score, and those lots stayed parked below cost. The
operator's practice starts a coin with no base and buys only on the bands. R2 removes the entry purchase and changes
nothing else.

## Variants (fixed; no choice among them)

All with the G2-R policy (live G2, hysteresis 0), score, eligibility, capital 3000 USDC and K = 3:

- **LIVE**: no rotation, start 0.5 (the live G2 with hysteresis 0).
- **NOSEED**: no rotation, start 0 (only bids below the anchor).
- **NOSEED_H4_PARK**: rotation every 4 h, PARK, start 0: an entering coin only places its bids.

At through 0 and 5 bp.

## Data and decision

A new public collection of the 5m candles of the Hyperliquid spot pairs with at least 200k USDC 24 h notional, made
on or after 2026-11-01. Test window: 2026-10-28 00:00 UTC to the last closed bar, at least 4 whole days, else no
verdict. Earlier bars only warm indicators and scores.

NOSEED_H4_PARK passes iff its alpha is > 0 at through 0 and at 5 bp and above both LIVE's and NOSEED's alpha at
through 0. Pass means only: a second forward window, then the rotation in the continuous Paper runner. A fail closes
rotation for G2 on this evidence.

Descriptive, not a decision: the three variants on the already-seen G2-R windows (TRAIN and HOLDOUT), labelled as
seen.
