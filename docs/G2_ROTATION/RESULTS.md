# G2-R, G2 with coin rotation: results

## Screen (evidence/g2_rotation.json): rotation chosen on TRAIN, failed on the HOLDOUT; the live G2 stays

Data `stark_evidence/hyperliquid_public_20261027_rot` (41 public requests), collected after the pre-registration
commit (1dcf45d): 5m candles 2026-10-10 to 10-27 of the Hyperliquid spot pairs with at least 200k USDC 24 h notional
at collection. Only 17 pairs met the floor (the limit was 30): @1059, @107, @142, @151, @162, @182, @188, @206, @245,
@256, @260, @272, @334, @496, @700, @702, PURR/USDC. No gap or conflict. TRAIN 2026-10-13 to 10-24, HOLDOUT
2026-10-24 to 10-27 19:55 UTC.

| TRAIN (11 days), 3000 USDC | Alpha through 0 / 5 bp | Net | Max DD | Rotations | Coins | Realized | Taker notional |
|---|---|---|---|---|---|---|---|
| NONE | +3.01% / +2.99% | +0.36% | 8.4% | 0 | 3 | +128.8 | 1500 |
| D24_SELL | +1.88% / +1.59% | +0.32% | 8.2% | 18 | 9 | +62.2 | 17553 |
| D24_PARK | +1.19% / +1.09% | -3.21% | 11.7% | 18 | 9 | +157.2 | 4229 |
| H4_SELL | -1.12% / -1.62% | -1.79% | 8.8% | 57 | 12 | +2.5 | 52356 |
| **H4_PARK** | **+3.80% / +3.55%** | -0.43% | 9.8% | 57 | 12 | +169.9 | 4604 |

Rule 1 chose H4_PARK (alpha above NONE's +3.01%).

| HOLDOUT (3.8 days) | Alpha through 0 / 5 bp | Net | Max DD | Rotations | Realized |
|---|---|---|---|---|---|
| NONE (reference) | -0.01% / +0.31% | +2.77% | 4.5% | 0 | +82.8 |
| H4_PARK | **-6.86% / -6.75%** | **-4.15%** | 9.3% | 25 | +165.1 |

By rule 2 **H4_PARK fails the holdout**: rotation is not adopted and the live G2 stays.

## Why

- Rotating harvests more round trips (realized +165 against +83 in the holdout) but buys the inventory at the wrong
  time. The score picks the coin that was noisiest in the last 24 h, i.e. usually just after a burst; the entering
  coin buys half its capital at taker at once, near the burst. When the coin leaves 4 hours later its lots stay
  parked below cost. At the holdout end 43 lots were held with -289.8 USDC unrealized against +165.1 realized; the
  accounting reconciles to the cent (equity 2875.36 = 3000 + realized + unrealized).
- SELL avoids the parked inventory but pays taker and slippage on every exit: at 4 h it turns over 17x the capital and
  loses even on TRAIN.
- On TRAIN the same mechanism worked (H4_PARK above NONE) and on the holdout it reversed: the TRAIN advantage was not
  stable. "Noisy in the last 24 h" does not predict "noisy and mean-reverting in the next 4 h" well enough to pay
  for the entry.

## The bands follow the KAMA (evidence/g2_bands_188_seen_data.svg)

Hysteresis 0 makes every bid band move with the KAMA_MIN anchor at each 5m bar; WIDEN 2 opens the bids in declines.
The chart (on already-seen data, @188 2026-10-17 to 10-19) shows the anchor, the six bid bands and each lot's own
ask (its cost + spacing): unlike the operator's TradingView bands, G2's asks are not a ladder above the anchor, by
design (selling on the anchor ladder sells below cost when the anchor falls, which is how U1 lost in downtrends).

## R2 on the already-seen windows (evidence/r2_seen_descriptive.json): descriptive only

Computed after the R2 pre-registration commit (75e936e), on the G2-R days that suggested R2: they cannot judge it.
The decision waits for at least 4 days from 2026-10-28 (PREREGISTRATION_R2.md).

| Seen window, through 0 | Alpha | Net | Max DD | Realized | Taker notional |
|---|---|---|---|---|---|
| TRAIN LIVE / NOSEED / NOSEED_H4_PARK | +3.01% / +1.21% / +2.02% | +0.36% / -0.01% / +1.83% | 8.4% / 6.2% / 3.4% | +128.8 / +83.4 / +117.9 | 1500 / 0 / 0 |
| HOLDOUT LIVE / NOSEED / NOSEED_H4_PARK | -0.01% / +0.26% / +0.89% | +2.77% / +1.16% / +1.67% | 4.5% / 1.3% / 3.4% | +82.8 / +34.5 / +118.5 | 1500 / 0 / 0 |

Without the entry purchase the rotation no longer loses on the G2-R holdout (+0.89% against -6.86% with it) and has
the lowest drawdown of the rotating variants; on TRAIN its alpha is below LIVE's. Hypothesis-generating only.

## R2 decision (2026-11-01, evidence/r2_verdict.json): PASSES, a second forward window is next

Run once on hyperliquid_public_20261101_0802, 5m, 14 coins, 2026-10-28 00:00 UTC to the last closed bar (about 4.3 days).

| Variant | Through | Alpha | Net | Max DD | Rotations | Realized | Taker notional |
|---|---|---|---|---|---|---|---|
| LIVE | 0 | +0.74% | +0.17% | 3.7% | 0 | +93.7 | 1500 |
| LIVE | 5 | +0.76% | +0.28% | 3.7% | 0 | +97.2 | 1500 |
| NOSEED | 0 | -0.49% | -0.95% | 4.1% | 0 | +57.8 | 0 |
| NOSEED | 5 | -0.47% | -0.83% | 4.2% | 0 | +61.4 | 0 |
| NOSEED_H4_PARK | 0 | +1.97% | +3.15% | 1.6% | 46 | +122.4 | 0 |
| NOSEED_H4_PARK | 5 | +1.54% | +2.75% | 1.6% | 46 | +109.5 | 0 |

NOSEED_H4_PARK meets the rule: alpha > 0 at through 0 and 5 bp and above LIVE and NOSEED at through 0. By the
pre-registration a pass means only a second forward window, then the rotation in the continuous Paper runner. Four
days are one market stretch; this is not evidence of a lasting edge and changes nothing live.
