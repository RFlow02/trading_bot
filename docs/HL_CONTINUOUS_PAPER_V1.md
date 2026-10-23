# Hyperliquid continuous Paper V1

One question: does the G2 adaptive grid (docs/GRID_V2_ECONOMICS) earn after the 4 bp maker fee on Hyperliquid
Spot, over days, on public data? No orders, signing, wallet or credentials. G2 replaced the U1 grid (Pine bands,
10 levels, fixed 1%) in this runner after the pre-registered experiment; U1 remains for the finite campaign and
replays of earlier captures.

```
python -E -s -B -m research.run_hl_continuous_paper run --config config/hyperliquid_continuous_paper_g2_v1.json --output DIR --hours 72
python -E -s -B -m research.run_hl_continuous_paper replay --capture DIR/capture --output DIR_Q2 --queue-multiplier 2
python -E -s -B -m research.run_hl_continuous_paper evaluate --config config/hyperliquid_continuous_paper_g2_v1.json --report DIR_Q2/report.json
```

## The policy (config/hyperliquid_continuous_paper_g2_v1.json)

- Spacing = 1 x hourly sigma (floor 20 bp), 6 bid levels below the Pine KAMA_MIN anchor, lot = budget / 6, from
  closed 5m candles (live inputs equal the experiment lab, tested).
- Start: half the budget bought as a simulated taker at the best ask (spread + 7 bp paid, recorded), as 6 lots.
- Each lot sells whole at its own fill price + spacing (never below its cost); inventory cap 75% of equity.
- Declines (1 h slow-KAMA change below 0 in hourly sigmas) widen the bid spacing up to 2x: dip buying continues,
  lower. Coins: top 3 by the G2 realized cycle profit of the last 3 days among liquid pairs (>= 200k USDC / 24 h).

## What runs

The native campaign pipeline, unchanged: G2 policy, Risk, OMS, Paper (FIFO, unknown queue, ALO), Accounting with
the token fee ledger, journal and capture. `ContinuousCampaign` (orchestration/hyperliquid_continuous.py) changes only:

| Area | Finite campaign | Continuous |
|---|---|---|
| Admission | V2 selector gates + code receipt | G2 cycle-profit coin rule from the config, PAPER ONLY, not Registry-qualified |
| Exchange time | local wall clock (+2 s tolerance) | Hyperliquid multi-epoch session Clock: outward bounds on every frame, no tolerance |
| Public gap | quarantine | proven fill-free from 1m candles, otherwise stop (`STOPPED_GAP_FILL_AMBIGUOUS`) |
| Late/stale trade | quarantine / error | never simulated; stop only if it could have touched a resting order |
| Trade-id dedupe | 100k lifetime budget | 15 min exchange-time retention |
| L2 feed | 20-level l2Book (V2 plans may opt into fast) | fast l2Book, explicit in the config |

## Found by the live smokes (2026-10-23)

- **Causality fail-stop in the shared `_drain` (fixed for both campaigns).** One Hyperliquid block stamps book,
  bbo and trades with the same ms. The campaign stepped Paper after each event, so an order event at that ms
  could be processed before the remaining market events of the same ms, and Paper refused (correctly). Now every
  market event of one exchange ms is queued before one step. Reproduced offline from the smoke capture; regression
  test `test_events_of_one_exchange_ms_are_all_queued_before_one_step`.
- **Non-fast l2Book arrives every ~5.4 s**, above the unchanged 5 s Paper Risk freshness: 35% of decisions were
  vetoed (STALE_DEPTH/STALE_VOLATILITY). With the fast feed (~0.5 s, five levels) vetoes fell to ~0.2% (warm-up
  and shutdown). Levels outside the fast prefix stay UNKNOWN to Paper: an at-price trade with unknown queue is an
  unmodeled opportunity, never a fill; only trades through our price fill.
- **Clock renewal live:** epoch 0 -> 1 after 15 min with the exchangeStatus source, continuity check passed.

## Multi-epoch Clock on Hyperliquid

`ReceiveClock` moved to `common/receive_clock.py` (re-exported by the MEXC module, same class). The epoch stack
(`SessionLocalClock`, `ExchangeEpoch`, `ClockCampaign`, `EpochRenewalMonitor`, `select_clock`) is unchanged; the
public-time source is `exchangeStatus`. Measured 2026-10-23: the local clock was 161-165 ms ahead of NTP, and
`exchangeStatus.time` trailed the NTP-corrected request instant by 160-310 ms (a block stamp, not "now").
Declared skew: 1000 ms; width limit 4000 ms; epoch lifetime 15 min; local assumptions as the MEXC plans
(100 ppm, 5 ms). Any acquisition, renewal or local discontinuity beyond tolerance stops the run.

Session local time is the monotonic clock anchored once to exchangeStatus, not the Windows clock: after a reboot
Windows ran ~800-990 ms off NTP and corrects slowly, which stopped the Clock at start. No decision reads the OS
clock; it is recorded only (`os_wall_minus_exchange_ms` in the header). Live check: 20 min with the OS 988 ms off,
one renewal.

## Gap proof

A resting bid at P can fill only on a trade at <= P. If the low of every 1m candle overlapping
[last observed trade, first post-reconnect trades message] is above every bid that rested during the gap (and
the high below every ask), no fill was missed. Missing minutes or a failed fetch are ambiguous, never assumed.

## Verdict (declared in the config before any run)

PASS iff, after >= 72 h and >= 20 sell fills, portfolio net return > 0 and alpha vs average base exposure > 0
(G2 starts at 50% base, so holding 100% base is not its benchmark), on the live report and on the replay with
queue multiplier 2. Fewer hours or sells: INCONCLUSIVE. Any stop: INVALID_RUN.

## Known limits

- Fill model: public trades through our price after the visible queue; no hidden liquidity, no queue position
  beyond the native conservative model.
- Paper Risk drawdown limit (10%) unchanged: a pair beyond it stops quoting.
- Coins without a trade in some minute make any gap over that minute ambiguous (stop), by design.
- Capture grows by a few GB per day (budget 32 GiB).
