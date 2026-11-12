# G5 premium crowding on Hyperliquid perps: results

## TRAIN screen (evidence/g5_screen.json): G5 eliminated, the holdout was not read

Data `stark_evidence/hyperliquid_g3_perps_20261027` (G3's 20 perps), integrity gate passed, rules and code committed
before the run (a252d23). TRAIN 2024-07-17 to 2026-03-01, 84 weekly books; HOLDOUT 2026-03-01 to 2026-10-27
untouched.

| TRAIN | BASE | STRESS |
|---|---|---|
| Net Sharpe | **-0.18** | **-0.34** |
| Annual net return | -4.3% | -8.1% |
| Max drawdown | 44.3% | 48.7% |
| Price P&L (whole TRAIN) | -14.1% | -14.1% |
| Funding P&L | +13.1% | +13.1% |
| Costs (turnover 80x capital) | -6.0% | -12.0% |
| Beta to BTC | -0.04 | -0.04 |
| RANDOM p | 0.457 | - |

By rule 1 G5 fails on every term and is eliminated on this dataset, with no amendment.

- The premium of the past week does not rank next week's returns: the mean weekly rank correlation is -0.003.
- Shorting the crowded perps does collect their funding (+13.1% of capital over TRAIN), but the same perps rose
  enough to take it back (-14.1%): the carry pays for holding the risk, it is not free. Costs then make it negative.
- The book is market neutral as intended (beta -0.04): the loss is not a market move.
