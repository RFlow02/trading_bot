# G4-L1 new Hyperliquid perp listings: results

## TRAIN (evidence/g4_l1_train.json): G4-L1 eliminated, the holdout was not read

Data: `stark_evidence/hyperliquid_g4_listings_20261027` (1d candles of the 235 main-dex perps),
`hyperliquid_g4_listing_funding_20261027` (first 61 days of funding of every perp) and
`hyperliquid_g4_hedge_funding_20261027` (BTC funding from 2023-06-01, 61 public requests). Rules and code committed
before any return was computed (7c26c23). Events: 139 TRAIN listings (2023-06-17 to 2024-12-20), 66 HOLDOUT listings
untouched; excluded 25 perps listed before the hourly funding archive, 4 renames (RENDER, POL, S, SKY) and 1 perp
without a closed traded candle. No event lost to missing funding, none delisted during its hold.

### Phase A, descriptive (TRAIN)

| From the open of L+1 | 1 d | 3 d | 7 d | 14 d | 30 d |
|---|---|---|---|---|---|
| Raw: median / mean | -2.3% / +2.2% | -0.5% / +3.1% | -3.2% / +5.3% | -1.3% / +10.4% | -0.7% / +17.8% |
| Excess vs BTC: median / mean | -2.5% / +1.8% | -2.3% / +1.9% | -4.3% / +3.2% | -8.7% / +5.9% | -13.5% / +6.5% |
| Excess vs established perps: median / mean | -2.1% / +2.0% | -2.0% / +1.9% | -4.8% / +4.3% | -6.9% / +6.8% | -12.0% / +6.2% |
| Share below the market | 61% | 58% | 58% | 59% | 64% |

The typical new listing does underperform, more with time (median -12% against the market at 30 days, 64% of
listings), in every half-year cohort except 2024H2 at 14 days. But the mean is positive at every horizon: a minority
of listings rises by multiples, and it outweighs the majority.

### Phase B, the frozen rule (short token / long BTC, 1x isolated each, 14 days)

| TRAIN | BASE | STRESS |
|---|---|---|
| Mean net per event (on the leg notional) | **-13.2%** | **-13.7%** |
| Median net per event | +4.9% | +4.2% |
| Events positive | 54% | 54% |
| Liquidated shorts (whole margin lost) | 31 of 139 (22%) | 31 |
| 5% quantile / worst event | -100.6% / -106.2% | -100.8% / -106.4% |
| Block bootstrap p (months) | 0.9999 | 0.9999 |
| Daily Sharpe | -2.39 | -2.49 |
| Max drawdown | 9.3 event capitals | 9.7 |
| Beta of the daily P&L to BTC | -0.71 | -0.72 |

By rule 1 the rule fails on every term: G4-L1 is eliminated on this dataset, with no amendment, and nothing about
the holdout listings was computed.

- The liquidations are not data artifacts: 19 of the 31 liquidated tokens also closed a day above the liquidation
  price (1.71x the entry), and most were still 1.4x-3.9x the entry 14 days later (GRASS, GAS, JUP, W, HPOS). A stop or
  a lower leverage would not avoid the loss: without liquidation the same events lose more than the margin.
- The 108 events that were not liquidated earned +10.7% on average (median +11.6%): the drift exists, the short side
  cannot hold it through the right tail.
- Equal notional in BTC does not hedge: new listings move more than BTC, and the book is net short the market (beta
  -0.71). Funding roughly cancels: the shorts received 0.74% per event, the BTC longs paid 0.69%.

What this rules out is the linear short of new listings with a funded margin. The same descriptive asymmetry would
only be usable with an instrument of bounded loss, which Hyperliquid does not offer; no such study is opened here.
