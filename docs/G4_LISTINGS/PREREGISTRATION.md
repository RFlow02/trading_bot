# G4-L1 new Hyperliquid perp listings: pre-registration

Written 2026-10-27, after the data-availability audit and before any return of any listing was computed. Research
only: no order, no account, no perp support in the venue layer. The rules below are not changed after results are
seen; a change is an amendment with a reason, and an amendment cannot rescue a failed holdout.

## Why

G2 (spot grid) was dropped and G3 (trend following on liquid perps) was eliminated on TRAIN (G3_TREND/RESULTS.md).
G4 changes the information source instead of the rule on the same prices: the event of a new perp listing on
Hyperliquid. The hypothesis is that newly listed tokens underperform over the following weeks (supply unlocks,
airdrop selling, listing hype fading), so a short at a fixed time after listing earns more than its costs, funding
and liquidation losses. Only this one economic rule is tested; the event study of Phase A is descriptive and does
not choose the rule.

## Data audit (done before this document; no return computed)

- `research/research_files/g4_listing_data.py`, datasets `stark_evidence/hyperliquid_g4_listings_20261027` (1d
  candles of all 235 main-dex perps, 56 delisted, no gap, no conflict, every delisted perp still has its candles up to
  its delisting) and `stark_evidence/hyperliquid_g4_listing_funding_20261027` (first hourly funding settlement of
  every perp and its next 61 days of funding, no conflict).
- The 1d candles of many perps start before Hyperliquid traded them (back to 2020): those imported candles have 0
  trades (`n = 0`). The LISTING DAY L of a perp is the UTC day of its first 1d candle with `n > 0`. It is
  cross-checked with the first funding settlement: same day for 209 perps, one day later for 26 (a listing late in
  the UTC day), except the perps listed before the funding archive starts (2023-05-12).
- The archived funding is settled every 8 hours until 2023-06-08 and hourly afterwards.

## Events

Every main-dex perp of the collection, delisted ones included, is an event at its listing day L, except:

1. L before 2023-06-10: no hourly funding archive (25 perps, the oldest markets).
2. The first funding settlement is not on L or L + 1 (source disagreement): excluded and reported.
3. Renamed or migrated tokens, not new tokens: RENDER (from RNDR), POL (from MATIC), S (from FTM), SKY (from MKR).
4. Phase B only: more than 24 missing hourly funding settlements over the holding window of the event perp or of
   BTC: excluded and reported.

Entry day E = L + 1 (the first whole UTC day after listing; it is known at its open that the perp listed on L).
TRAIN = events with L <= 2024-12-31; HOLDOUT = events with L >= 2025-01-01. An event enters a computation only if
the window it needs ends before the last closed day of the collection.

## Phase A: descriptive event study, TRAIN only

For h in 1, 3, 7, 14, 30 days: the token return from the open of E to the open of E + h (if the perp is delisted
before, its last close), minus the same-interval return of BTC (EXCESS_BTC) and minus the equal-weight mean return
of the ESTABLISHED perps (EXCESS_MARKET): perps with L at least 90 days before E that traded on E (`n > 0`), with the
same delisting treatment, the event perp excluded. Per h: events, mean, median, share negative; by half-year of L;
by whether the perp had imported pre-listing candles (the token traded elsewhere before); by delisted at collection.
Nothing in Phase A chooses the horizon, the cost or any parameter: they are fixed below.

## Phase B: one frozen economic rule, TRAIN

- At the open of E: short the token perp for notional N and long BTC perp for notional N, each leg isolated at 1x
  (margin N per leg, capital 2N per event). No stop, no averaging, every event taken, unlimited concurrency.
- Exit both legs at the open of E + 14 (HOLD = 14 days, the middle of the 1-30 day range, fixed here and never
  tuned). If the token perp is delisted before, the token leg exits at its last close and the BTC leg at the same
  time.
- Liquidation: the short is liquidated on the first day whose high reaches P0 x 2 / (1 + m), with maintenance margin
  m = 1/6 (Hyperliquid maintenance = half the initial margin at the maximum leverage; 3x, the lowest maximum leverage
  observed, gives the largest m, so the earliest liquidation). A liquidated leg loses its whole margin N (funding
  and fees included) and no better exit is assumed; the BTC leg exits at the next open. Mark-price differences from
  the traded high are not modeled.
- Costs per side on the entry notional: token leg BASE 15 bp (taker 4.5 bp + 10.5 bp slippage on a new listing),
  STRESS 40 bp; BTC leg BASE 7.5 bp, STRESS 15 bp.
- Funding: every settlement in (entry, exit]: the short receives the token's rate x N, the long pays BTC's rate x N.
- Event net (in units of N) = -(token exit/entry - 1) + (BTC exit/entry - 1) - costs + token funding - BTC funding;
  the return on the event capital is half of it. Daily P&L marks both legs at the daily closes, funding by
  settlement day, costs on the entry and exit days.

Metrics at BASE and STRESS: events, mean and median net per event, share positive, worst event, 5% quantile,
liquidations, delisted during the hold, funding received and paid, max concurrent events; daily Sharpe of the summed
daily P&L, its max drawdown in event-capital units, worst day. Block bootstrap: listing months (of E) resampled with
replacement, 10000 draws, seed 0; p = (1 + draws whose mean net per event <= 0) / 10001.

Tail risk (short token + long BTC is not market neutral): beta of the daily P&L to the daily BTC return, and the mean
net of the events whose BTC leg rose more than 10% during the hold. Reported, not part of the decision.

## Decision rules

1. TRAIN passes iff the mean net per event is > 0 at BASE and at STRESS and the BASE bootstrap p <= 0.05. Otherwise
   G4-L1 is eliminated on TRAIN and nothing about HOLDOUT events is computed.
2. Phase C, HOLDOUT, read once with the same frozen rule: passes iff the mean net per event is > 0 at BASE and at
   STRESS and the BASE bootstrap p <= 0.10. Otherwise G4-L1 is eliminated, with no amendment on this dataset.
3. Pass means only: build perp support (margin, liquidation, funding in OMS/Paper/Risk) and run a Paper forward test
   on new listings, with its success criterion written before it starts. Nothing goes live from this.

## Declared limits

- Maximum leverage and maintenance margin at listing are not archived; m = 1/6 is the conservative bound.
- Daily bars: an intraday liquidation is detected by the daily high, the liquidation price by the trade price, not
  the mark price.
- Listing day L is not the listing hour: entering at the open of L + 1 skips the first hours after a listing.
- The BTC funding of the holding windows comes from a separate collection of BTC funding from 2023-06-01 (after this
  commit).
