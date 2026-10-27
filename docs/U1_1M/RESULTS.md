# U1-1m: results

## D2, the decision window (evidence/u1_1m_d2.json)

Data `stark_evidence/hyperliquid_public_20261027_1m`: the last 5000 1m candles of the 29 frozen pairs, 2026-10-24
08:14 to 2026-10-27 19:12 UTC (78 public requests, no gap or conflict; four illiquid pairs have fewer candles,
minutes without trades). Collected after the pre-registration commit (368bbdf). Trading window about 2.6 days after
the KAMA warm-up. NOISY (most 1% swings in the warm-up): @719, @334, @496, @188, @272, @307, @162.

| NOISY, medians over 7 pairs | Alpha | Pairs alpha > 0 | Net | Coin | Max DD | Fills | Avg exposure |
|---|---|---|---|---|---|---|---|
| U1_1M (operator), through 0 | **+1.05%** | 6/7 | +2.78% | +3.83% | 2.8% | 65 | 0.29 |
| U1_1M, through 5 bp | **+0.57%** | 4/7 | +1.14% | +3.83% | 2.3% | 36 | 0.30 |
| U1_BOT, through 0 | +1.86% | 6/7 | +3.23% | +3.83% | 2.9% | 131 | 0.31 |
| U1_BOT, through 5 bp | +1.82% | 6/7 | +2.87% | +3.83% | 2.8% | 126 | 0.35 |

By rule 1 **U1_1M passes on D2**: its median alpha over the NOISY pairs is positive at both throughs. As
pre-registered this only opens the next step (further forward 1m collections up to at least 10 days of trading);
nothing goes to Paper or live from 2.6 days.

Rule 2 (descriptive): U1_1M minus U1_BOT alpha on the NOISY pairs, median -1.14 points, 2 of 7 positive, sign test
p 0.45. On all 29 pairs U1_1M +0.60% (19/29 positive), U1_BOT +0.96% (23/29).

## D1, context only (evidence/u1_1m_d1.json; already seen)

`hyperliquid_public_20261019`, 2026-10-16 to 10-19, NOISY @188, @496, @206, PURR/USDC, @700, @272, @307: U1_1M
alpha -0.39% (3/7) at through 0 and +0.01% (4/7) at 5 bp; U1_BOT +0.81% and +0.07%. The two windows disagree on
U1_1M's sign: one passing window of 2.6 days is not evidence of an edge.

## Exploratory, not pre-registered: which factor matters

Anchor and number of levels crossed on the NOISY pairs (median alpha, through 0 / 5 bp):

| | D2 4 levels | D2 10 levels | D1 4 levels | D1 10 levels |
|---|---|---|---|---|
| 15m anchor | +2.14% / +1.96% | +1.86% / +1.82% | +1.53% / +1.26% | +0.81% / +0.07% |
| 1m anchor | +1.05% / +0.57% | +0.86% / +0.46% | -0.39% / +0.01% | +1.11% / +1.42% |

The slower 15m anchor is ahead in 6 of 8 cells, and its fills barely depend on the 5 bp stress (131 to 126), while
the 1m anchor's halve (65 to 36). A reading consistent with the operator's own rationale: the profit is the rebound
of volatility bursts, and an anchor that follows a burst minute by minute moves the ladder along with it, while a
slower anchor keeps it in place for the rebound. Exploratory and low power: it decides nothing.

## Limits

1m bars: a fill is assumed when the low or high crosses the band, with no queue position or partial fill; through
5 bp is the only stress. 7 pairs and 2.6 days per window. These noisy pairs are small: the capacity question that
ended G2 applies equally here. The operator's charts use different settings per coin (AIMONICA 4 levels at 1%,
AIDOGE 10 levels at 0.5%): the fixed 4 x 1% tested here is one of them, not the operator's choice rule.
