# G3 directional trend on Hyperliquid perps: results

## TRAIN screen (evidence/g3_screen.json): G3 eliminated, the holdout was not read

Data `stark_evidence/hyperliquid_g3_perps_20261027` (872 public requests): BTC, ETH, NEAR, SOL, XRP, ENA, WLD, SUI,
ZRO, kPEPE, UNI, LINK, AAVE, INJ, CRV, ONDO, DOGE, ADA, STRK, BNB (HYPE, ZEC, PUMP, XMR, FARTCOIN and six others
were too recent). Integrity gate of amendment 1 passed: contiguous candles, no conflicts, one missing funding hour
per perp (the same hour on all 20). TRAIN 2024-07-17 to 2026-03-01 (592 days); HOLDOUT 2026-03-01 to 2026-10-27,
untouched.

| TRAIN | Net Sharpe BASE / STRESS | Annual net BASE | Max drawdown | Trades | Net per trade | Win rate | Funding | RANDOM p |
|---|---|---|---|---|---|---|---|---|
| H1D (4h, 24 h channel) | +0.27 / -0.06 | +16.7% | 54% | 4378 | +0.12% | 37% | -6.8% | 0.016 |
| H7D (1d, 7 days) | -0.32 / -0.37 | -19.8% | 128% | 713 | -0.90% | 30% | -8.8% | 0.827 |
| H30D (1d, 30 days) | +0.27 / +0.25 | +14.1% | 63% | 265 | +1.73% | 35% | -6.6% | 0.162 |
| BUY_HOLD (equal weight) | -0.21 | -22.2% | 168% | - | - | - | - | - |

Drawdowns are in points of the initial capital (no compounding): equal-weight longs rose about 130% and then lost
it all and more.

- H1D times its entries better than random (p = 0.016) but the edge is 0.12% per trade at 4378 trades: doubling
  the costs makes it negative. It fails on STRESS.
- H30D survives the costs but its trades at random entries with the same direction and holding earn about as much
  (p = 0.16): the result comes from being in the market on the right side of a few long moves, not from the
  breakout timing. It fails on RANDOM.
- H7D loses on every measure.
- Funding paid by the trend positions was 6.6-8.8% of capital over TRAIN: longs paid in the rising phases.

By rule 1 no horizon qualifies: this G3 is eliminated on this dataset, with no amendment.

## Descriptive: funding carry (TRAIN only)

Equal-weight mean funding over TRAIN +8.5% a year with 82% positive hours (kPEPE +16.3%, AAVE +15.6%, UNI and LINK
+14.0%, BTC +12.5%, ETH +10.8%; ENA -7.0%). This is the gross income of a short perp hedged by spot, without the spot
leg, basis, costs or the capital tied in both legs (roughly halving it on total capital). It decides nothing.
