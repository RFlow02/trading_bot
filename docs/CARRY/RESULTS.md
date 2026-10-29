# Carry C1: results

Protocol: `PREREGISTRATION.md` (commit 5379bb1), run after it. Evidence: `evidence/c1_screen.json`.

## History screen (192 days, 2026-04-10 .. 2026-10-19): **no variant passes; C1 ends, no fresh test is due**

| Variant | annual | total | positive days | worst day | drawdown | funding / fees | squeeze exits | steady 15-day windows |
|---|---|---|---|---|---|---|---|---|
| ALL | +1.5% | +0.78% | 100/192 | -0.91% | 1.48% | +3.69% / 0.40% | 18 | 1/178 |
| TOP5 | -10.7% | -5.66% | 96/192 | -4.01% | 8.27% | +6.55% / 3.37% | 11 | 18/178 |

## Descriptive, decides nothing: ALL per pair (each pair alone, same 192 days, % of its account)

| Pair (perp) | net | funding | fees | price and basis | squeeze exits | funding a year |
|---|---|---|---|---|---|---|
| @142 (BTC) | +1.98 | +2.26 | 0.16 | -0.12 | 0 | +4.3% |
| @151 (ETH) | +2.14 | +2.37 | 0.16 | -0.06 | 0 | +4.5% |
| @107 (HYPE) | +2.20 | +3.58 | 0.53 | -0.86 | 2 | +6.8% |
| @260 (XMR) | +10.75 | +12.27 | 0.37 | -1.15 | 1 | +23.3% |
| @210 (XPL) | +3.00 | +3.05 | 0.12 | +0.07 | 0 | +5.8% |
| @162 (FARTCOIN) | +3.11 | +4.12 | 0.30 | -0.70 | 1 | +7.8% |
| @243 (MON) | +1.68 | +1.81 | 0.13 | -0.00 | 0 | +3.4% |
| @184 (PENGU) | +1.06 | +1.60 | 0.32 | -0.21 | 1 | +3.0% |
| @206 (ENA) | +0.80 | +3.17 | 0.70 | -1.67 | 3 | +6.0% |
| @286 (SEI) | -1.72 | -0.16 | 0.32 | -1.24 | 1 | -0.3% |
| PURR/USDC (PURR) | -3.87 | +6.65 | 0.47 | -10.05 | 2 | +12.6% |
| @188 (PUMP) | -5.35 | +3.67 | 0.68 | -8.34 | 3 | +7.0% |
| @272 (ZEC) | -5.72 | +3.17 | 0.84 | -8.06 | 4 | +6.0% |

@307 (TAO) and @496 (NEAR) were not tradable at the first day (incomplete data) and stay out of ALL.

- The funding is real and steady but small: on a 1.5x account it pays about 3-7% a year on most pairs (BTC and ETH
  4.3-4.5%, below the venue's ~11% baseline on the notional for part of the period), up to 23% on XMR.
- BTC and ETH are the steadiest (price and basis within 0.12 points over 192 days, no squeeze) but earn about 4% a
  year. The losses come from squeeze exits on coins that rose 40% or more (ZEC, PUMP, PURR): each closes the short at
  the hour's high and re-enters. Without a margin model this rule is harsh (a live operator would move spot gains to
  the perp margin), but even the funding alone (ALL +3.69% in 192 days, about 7% a year) is below the 10% bar.
- TOP5 chases the highest funding: it pays 3.37% in switching fees and buys the coins most likely to squeeze.
- Conclusion for the operator's goal: on Hyperliquid spot-perp pairs a hedged carry is steady at roughly 4-7% a
  year; 10% a year with no day below -2% and a drawdown under 3% is not met by C1's rules on six months of history.
