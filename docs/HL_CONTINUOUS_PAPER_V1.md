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

## End-of-run audit

`evaluate` also prints `audit`, from research/research_files/hl_paper_audit.py. It reads the pair journals next to the
report and, with `--archive HL_PUBLIC_DATASET`, the 5m candles of a dataset collected after the run started.

- Rebuilds base, quote and fees from the fills and compares them with the journal.
- Every fill needs an active order at its price, no overfill, the 4 bp maker fee and trades that reach the order, are
  not older than it and cover its size. An order swept by a trade and never filled is a named anomaly, unless its
  cancel was already in flight (counted apart).
- Candles: journal volume and each bar's high and low against the public candle.

The audit does not alter the verdict: `clean: false` means the verdict cannot be used until the anomaly is explained.
It cannot see how far Paper is from a real order book, nor whether G2 chose the right orders (the lab-vs-Paper
comparison covers that). Its candles come from the same exchange: they are independent of this pipeline only.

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
Declared skew: 1000 ms; width limit 4000 ms; epoch lifetime 60 min (15 min until 2026-10-29); local assumptions as the MEXC plans
(100 ppm, 5 ms). Any acquisition or local discontinuity beyond tolerance stops the run; a rejected renewal
candidate is retried (below).

Session local time is the monotonic clock anchored once to exchangeStatus, not the Windows clock: after a reboot
Windows ran ~800-990 ms off NTP and corrects slowly, which stopped the Clock at start. No decision reads the OS
clock; it is recorded only (`os_wall_minus_exchange_ms` in the header). Live check: 20 min with the OS 988 ms off,
one renewal.

### Renewal retries (2026-10-29)

**What stopped the 80 h run** (`hl_continuous_g2_d3_20261030`, 4.0 h): `CLOCK_FAILED: EpochRenewalError:
CLOCK_BOUNDARY_CLOSURE_OUTSIDE_INTERVAL` at 20:01:28 UTC. The renewal campaign ran inside a Hyperliquid lag
episode: from 20:01:00 the WebSocket event times (l2Book, bbo, trades) fell behind the Clock's exchange-now by
0 -> 3.2 s within ~15 s and stayed there, with the event rate unchanged. exchangeStatus lagged the same way, so the
20 probes agreed with one another, and the closure probe's server time fell below the lower bound of the current
epoch (true time - ~1 s). Pure network delay cannot put a server time *before* the request start minus the skew,
so the lag was on the exchange side. The local clock was fine: in the 16 earlier renewals, probe residuals were
within ±0.23 s and closure residuals within ±0.14 s.

**How often.** Seconds whose newest WebSocket event lagged more than 1 s: 5 episodes in this run's 4 h. There were
23 episodes in the 20.2 h run of 2026-10-28, six of them long (27-54 s, peaks 2.9-7.0 s). Most short ones fall at
hh:00:11 UTC. The native renewal starts about 63 s before epoch expiry and has no room for a second attempt, so a
long episode overlapping one of the ~4 renewals per hour stopped the run. The 20 h run survived by chance.

**A live probe confirmed it and found longer episodes.** exchangeStatus was polled once a second from 20:33 UTC.
From 20:41 to about 20:53 UTC (~12 min) its time ran up to 12.2 s behind the OS clock, while round trips stayed at
~0.3 s. The normal level is -0.4 s, and the minute medians reached -10.0 s. Within the episode the values jumped
between about -1, -4, -7 and -11 s, as if different backend servers were behind by different amounts. One such
episode is longer than the whole 8 min that a first draft of this fix allowed for retries. A second 40 min probe
saw another episode at 21:00 UTC (minute median -5.5 s, worst -7.6 s, ~1.5 min) and single seconds of -2.5 s at
21:05 and 21:15. Between episodes it held -0.32 to -0.48 s.

**Fix** (`integration/integration_files/hyperliquid_session_clock.py`, config `clock`):
- A candidate rejected for an exchange-side observation is now discarded, and the current epoch stays. Rejection
  reasons are closure outside interval, campaign intervals disagree, no valid sample, deadline, warm-up or timeout.
- Each rejection is written to `clock_epochs.ndjson` as `rejected_renewal`, with the probes and with the closure's
  server time against both allowed intervals. It is also counted in `run.runner_counts.clock_renewals_rejected`.
- A new campaign follows after `retry_backoff_ms` (15 s).
- Epoch lifetime goes from 15 to 60 min. Campaigns start once the epoch is `renewal_age_ms` (10 min) old, so the
  retries cover up to ~49 min of lag with the current epoch kept. The epoch's bounds stay as computed: in 60 min,
  drift widens the interval by 2 × 100 ppm × 3600 s = 0.72 s, to ~3.0 s, under the unchanged 4 s width limit. The
  monitor's native skew and width margins still apply at every tick.
- Skew, drift and width limit are unchanged. Every adopted epoch passes the same closure and continuity checks.
- The run stops when the current epoch's own margin runs out (`CLOCK_RENEWAL_INSUFFICIENT_SAFE_MARGIN after N
  rejected renewals (last: ...)`).
- Local-clock faults (`LOCAL_FAULTS`) stay terminal.
- Start (`research/run_hl_continuous_paper.py`): epoch 0 anchored inside a lag would carry the lag for the whole
  run, so the run waits, up to 30 min, until exchangeStatus is within 2.5 s of the OS clock.

Keeping the current epoch during a lag is the right reading. Exchange times only ever trail the true instant, and the
current epoch still tracks the true instant through the local monotonic clock. Market data that is seconds late then
looks late to Paper's unchanged 5 s freshness gate, and is not re-labelled as fresh.

Tests: a 3 s lag over the first campaigns is rejected, then renewed after the lag. The live config survives a 30 min
lag of 11.8 s. A lag that never ends stops on the margin. A local wall step during a campaign is still terminal.

## Gap proof

A resting bid at P can fill only on a trade at <= P. If the low of every 1m candle overlapping
[last observed trade, first post-reconnect trades message] is above every bid that rested during the gap (and
the high below every ask), no fill was missed. Missing minutes or a failed fetch are ambiguous, never assumed.

## Verdict (declared in the config before any run)

PASS iff, after >= 72 h and >= 20 sell fills, portfolio net return > 0 and alpha vs average base exposure > 0
(G2 starts at 50% base, so holding 100% base is not its benchmark), on the live report and on the replay with
queue multiplier 2. Fewer hours or sells: INCONCLUSIVE. Any stop: INVALID_RUN.

## Early stop by the operator (2026-11-02)

Create the empty file `DIR/STOP` in the run folder. Within ~1 s the runner halts with stop reason `STOP_FILE`, on the
same clean path as `CAPTURE_BUDGET_NEARLY_FULL`: the campaign finishes, writes `report.json` and closes the capture
as COMPLETE, so the run replays and evaluates. Ctrl+C or killing the process instead quarantines the run and
writes no report.

The early stop changes no criterion. `evaluate` reads the elapsed hours, so a run stopped before 72 h is
INCONCLUSIVE_SHORT_RUN. Stopping when the P&L looks good or bad is optional stopping: the verdict of a run stopped
early after looking at its results is weaker evidence than one that ran its declared `--hours`. The stop reason is
in `report.json` under `run.stop_reasons`.

## Consumer behind (2026-11-02)

Run `hl_continuous_g2_d3_20261030c` died at 74.8 h, 5 h before its end, quarantined with `CLI_FAILURE:ExceptionGroup`
and no report, so its verdict is INVALID_RUN. The lag from receipt to processing rose from ~0.15 s to 20 s at 19:20
local and to 200 s by 19:35, while other disk-heavy jobs ran on the same PC (a full read of the pair journals, a Git
worktree checkout, a full test suite with 6 jobs at below-normal priority). The consumer writes SQLite and is
disk-bound, so CPU priority did not protect it. The 4096-frame queue filled and `put_nowait` raised `QueueFull`.

Fix: a frame that does not fit halts the run with stop reason `CONSUMER_BEHIND`, on the same clean path as the
other stops, so the report is written. That frame and every later one are dropped, even once space frees up, so the
processed stream ends just before the first lost frame and never skips over a hole. The count is in
`run.runner_counts.frames_dropped_consumer_behind`. The verdict criteria are unchanged.

Operating rule: while a live run is going, run nothing disk-heavy on the same PC.

End-of-run audit of that run (2026-11-03, journals of the whole 74.8 h, 5m candles of the three coins collected at
06:28 UTC into `stark_evidence/hl_audit_run_c_20261103`, 897 bars per coin):
- no anomaly in the journals: 58 fills, each on an active order and a trade that reaches it, books and fees
  rebuilt exactly; no trade through a resting order left unfilled (2 went through while a cancel was in flight);
- volume missing 0.053% (@107), 0.018% (@188), 0.013% (@210); median mid vs close 0.3, 5.8, 6.6 bp;
- one `CANDLE_EXTREME_NOT_SEEN`: @188, bar 2026-11-01 11:35 UTC, candle low 0.004254 against the journal's 0.0042578,
  one trade of 4690 coins (1.8% of the bar) never received. The highest resting bid was 0.0041941, 1.4% below that
  low, so the missing trade could not have filled any order. Explained, no effect on the result.

## Capture budget (2026-10-29)

The capture budget counts payload bytes. A write past it raises `CAPTURE_BYTE_BUDGET_EXHAUSTED`, and the run then
ends without a report.

The rate depends on the coins. Measured rates:
- 304 MiB/h, run 10-30 (PURR, @188, @334);
- ~340 MiB/h, run 10-28;
- 422 MiB/h in the first hour of run 10-30b (@188, @272, @496).

At 422 MiB/h, 80 h needs 33 GiB, over the old 32 GiB budget. The budget is now 48 GiB. The disk has ~290 GB free,
and the physical limit is 4× the budget. The runner also stops cleanly at 97% of the budget
(`CAPTURE_BUDGET_NEARLY_FULL`). That leaves room for the queued frames and the final report, so the report is
written and evaluable.

## Late trades during Hyperliquid lag episodes (2026-10-30)

Run `hl_continuous_g2_d3_20261030b` stopped after 3.3 h with `STOPPED_UNSIMULATED_TRADE_COULD_FILL`, at 00:22 UTC.
The fixed Clock held throughout: 20 epochs, no rejected renewal. The cause was again a Hyperliquid lag episode, this
time reaching Paper. From 00:18:42 UTC the feed ran up to 6.6 s behind for 126 s, then 3.8 s from 00:21:51.

Trades more than 5 s older than the Clock's exchange-now (`freshness_ms`) were counted as stale and never simulated,
404 of them. The first one priced through a resting order stopped the run.

Simulating these trades is causal. Paper's time is the events' own exchange time. The observed data lag
(`wall - exchange_ms`) is already added to every place and cancel latency, so a decision taken on late data reaches
the simulated venue late as well. A uniformly late stream therefore stays in exchange-time order.

`ContinuousCampaign._stale_trade` now admits a stale trade to the ordered Paper path, counted in
`counts.stale_trades_admitted`, when it is within half the trade-identity retention (450 s), so dedupe still
recognises a repeat. Then:
- a trade out of order (behind Paper's time) is still late, and through a resting order it still stops the run;
- an older stale trade is unsimulated, as before;
- the reconnect snapshot is still left to the gap proof.

The base `HyperliquidCampaign` is unchanged, since its `_stale_trade` returns `None`.

Tests:
- a stream 7 s late from 20 s, with a trade through the bids, is simulated and replays exactly; the old code stops
  on it;
- one isolated 9 s-old trade is late, and stops the run when it touches a resting order.

## Known limits

- Fill model: public trades through our price after the visible queue; no hidden liquidity, no queue position
  beyond the native conservative model.
- Paper Risk drawdown limit (10%) unchanged: a pair beyond it stops quoting.
- Coins without a trade in some minute make any gap over that minute ambiguous (stop), by design.
- Capture grows by a few GB per day (budget 32 GiB).
