# Quote-distance fill-proxy analyzer v2-R1: decision holdoff

v1: fixed resting quote baseline.
v2-R0: decision holdoff H = 0, execution latency = 0.
v2-R1: decision holdoff H in {0,100,250,500,1000} ms, execution latency = 0.

The single additional execution-policy variable relative to R0 is replacement
decision holdoff. This remains queue-free, optimistic research. It is not realistic exchange
execution, profitability evidence or an economic-edge claim. Inventory, capital,
balances, QuoteEngine, PaperExchange, queue ahead, order/ACK latency, cancel races,
fees and P&L are excluded. No parameter is calibrated, optimized or ranked.

## Offline invocation and fixed axes

```text
python -B -m research.analyze_quote_distance_fill_proxy_v2_r1 --input CAPTURE.jsonl --summary SUMMARY.json --symbols CT/USDT CRV/USDT ZRO/USDT --output-json research/outputs/quote_distance_fill_proxy_v2_r1/report.json --output-md research/outputs/quote_distance_fill_proxy_v2_r1/report.md
```

All cases run independently for exactly these axes:

- 10 USDT target per new logical order;
- distance: 1/3/5/10 bps;
- rearm delay: 0/250/500/1000/2000 ms;
- decision holdoff: 0/100/250/500/1000 ms;
- CONTINUOUS, plus separate USER_SUPPLIED cases for explicitly mapped ticks.

Rearm delay starts only after completion. Decision holdoff starts on stale-price
detection. These are distinct axes. No winner or optimal holdoff is selected.
The corresponding CLI grid arguments accept only their full frozen grids.
Repeat `--tick-size SYMBOL=VALUE` with authoritative user-supplied ticks only.
Default journal: the JSON output's sibling `.ledger.jsonl`;
`--output-ledger-jsonl` overrides it. Outputs cannot overwrite input evidence.

## Timing interpretation: DECISION_HOLDOFF

For compatibility, serialized `requote_latency_ms`, its fixed grid and the CLI
argument `--requote-latencies-ms` retain their names. Their formal semantics are
**DECISION_HOLDOFF**, H: stale detection -> wait H -> activate the latest desired
target. This is a strategy decision holdoff/debounce with zero execution latency.

Latest desired target wins because no exchange request is considered submitted
until the decision holdoff expires at its eligible activation checkpoint. It is
not a previously submitted replacement whose price changes while in flight.
This is optimistic relative to a real cancel + replace lifecycle: an already
submitted order generally cannot change its replacement price in flight.
The model is exchange-agnostic and makes no claim about MEXC amend behavior.

Conceptually, future realistic timing would be:

```text
total requote timing = decision_holdoff + execution_latency
```

Current R1 models only decision_holdoff. It adds no cancel request/effective
stages, order arrival, ACK, execution delay or cancel race. Report configuration
explicitly records `timing_semantics = DECISION_HOLDOFF` and
`execution_latency_ms = 0`. The economic experiment and timing rules are unchanged.

## Journal policies and report separation

`--journal-mode full` remains the compatibility default. It persists all six
lifecycle event types in the same event/scenario/side order and existing schema.
FULL is forensic/debug mode: it bounds lifecycle RAM, not journal disk size.

`--journal-mode fills` persists only the finished FILL rows in their original
order, including markouts and the paired H=0 flags. FILLS is the recommended
large measurement mode; aggregate lifecycle statistics remain complete.

`--journal-mode none` writes only JSON/Markdown reports. It creates no JSONL
artifact and does not modify an existing file at the configured journal path.
NONE is intended for report-only/profiling runs. No fake journal list is built.

Report metadata includes `journal_mode`. The separate `journal` section records
`mode`, `content` (FULL_LIFECYCLE/FILLS_ONLY/NONE), `persisted_row_count`,
`full_lifecycle_event_count`, `fill_event_count`, and counts for all six event
types in every mode. Path/SHA are null for NONE. Legacy `ledger.row_count` and
`ledger.fill_row_count` describe persisted rows only; FULL retains its previous
contract. Counts and economic distributions are identical across modes.

The CLI uses `analyze_events_to_outputs`, returning the report only. The existing
`analyze_events -> (report, ledger)` API remains for small synthetic/unit tests.
Both execute the same state machine and exact metric calculations.

## Preserved baseline contracts

Canonical schema-2 parsing, COMPLETE/loss-free FAIL_STOP validation, raw/summary/
footer count reconciliation, SHA-256 provenance, invalid envelopes and
generation/lineage handling reuse the unchanged v1 loader. Receive-clock
regressions and recovery/restart captures still fail closed. Recorder file order
is never sorted; equal receive timestamps retain file order.

Economic arithmetic retains the isolated 50-digit Decimal context. Quote geometry
and BID-down/ASK-up tick rounding reuse v1 `quote_price()`. Initial placement,
finite residual, partial fills, taker direction, active-quote fill price, discarded
excess trade volume and 1e-9 relative completion tolerance remain unchanged.
Unfilled tolerance residual is reported without fabricating filled quantity.

The decision holdoff uses **local monotonic receive nanoseconds**:

```text
deadline_ns = first_request.monotonic_ns + requote_latency_ms * 1_000_000
```

Rearm and markout horizons retain local receive wall time. Exchange timestamps
remain evidence only. These clock domains are not converted or substituted.

## Per-side state machine

WAITING_FOR_BOOK -> ACTIVE: first eligible valid book places a new logical cycle.

ACTIVE -> REQUOTE_PENDING: a valid book has desired quantized price different
from the active quote. Store one request with start event, deadline, target price
and target-source book. The old active quote remains fillable.

While pending, a new distinct desired price updates that same target. It does
not queue another replacement or reset the deadline. A repeated identical target
does not produce a redundant update. If desired returns to active price, emit
REQUOTE_CANCELLED with reason DESIRED_RETURNED_TO_ACTIVE_PRICE and return ACTIVE.

REQUOTE_PENDING -> ACTIVE: effective replacement changes price/revision only,
transfers the current residual exactly and clears pending. No cooldown starts.

ACTIVE/REQUOTE_PENDING -> COOLDOWN: full logical completion starts the unchanged
rearm behavior. A pending request is explicitly cancelled with reason
LOGICAL_ORDER_COMPLETED before entering cooldown. It cannot survive its cycle.
The first eligible later valid book creates a fresh logical cycle/revision zero.
BID and ASK states, targets and deadlines are independent.

Partial fills immediately reduce residual while pending stays alive. At effective
replacement, only residual after all prior fills transfers. The original target
never replenishes; all fills plus residual reconcile within baseline arithmetic.

## Causal activation boundaries

The clarified ordering is frozen as follows. Eligible checkpoints are the same
symbol's valid MARKET_BOOK or MARKET_TRADE, following the baseline's independent
per-symbol timeline. No unrelated symbol's event reprices this symbol.

1. Event monotonic time < deadline: process market event with old quote.
2. Event time > deadline: activate overdue requests BEFORE processing that event.
3. Event time == deadline: process the first eligible market event, then activate
   surviving requests AFTER it. If another event has the same timestamp, it sees
   the newly active quote, in strict file order.

An exact-deadline book can update/cancel its pending target before activation.
An exact-deadline full fill cancels pending instead of activating it. Both follow
the market-first rule. A later book strictly beyond deadline cannot retroactively
change the target activated before it; it can request a new pending episode.

L=0 requests activate after that book, before any following recorder event,
including another event with identical receive time. This reproduces R0
economically. Tests compare placement/price/quantity histories, residuals,
completion, markouts and existing metrics against frozen R0.

The scheduled deadline and actual observed activation boundary are both recorded.
If no event occurs at deadline, the transition is represented at the first later
eligible checkpoint with phase BEFORE. No market record is invented at deadline.
That checkpoint's trade can fill the newly activated revision; phase distinguishes
activation-before-trade from activation-after-trade at the same file index.
Both sides' due BEFORE transitions precede market processing for the scenario;
AFTER transitions follow it. No future book is used to choose an earlier price.

INVALID_BOOK clears current valid mid but cannot place, request, update, cancel
or activate a pending replacement. Even if overdue, pending waits for the next
eligible valid book/trade. Active quote remains fillable; missing causal mid
gives null entry/stale diagnostics. No cancel-all policy is introduced.

At end of input, no synthetic timer flush occurs. Pending requests and active
revisions stay open and are reported with observed right-censoring. Actual wait
can exceed configured latency because eligible recorder checkpoints are sparse
or invalid. This is a checkpoint model, not a hidden continuous-time simulator.

## Journal and diagnostics

JSONL events are PLACE, REQUOTE_REQUEST, REQUOTE_TARGET_UPDATE, REQUOTE_CANCELLED,
REPLACE_EFFECTIVE and FILL. Every relevant row identifies symbol, grids/latency,
logical order/revision, file index, receive clocks, active/desired/pending prices,
remaining base and original target. Decimal strings retain economic precision.
Replacement rows add anchored deadline, BEFORE/AFTER activation boundary,
source target book, old/new price/revision and transferred residual.
Cancellation reason and target updates remain explicitly auditable.

The full JSON retains R0's distributions/counts and adds requests, effective
replacements, pending cancellations/updates, completion-before-activation counts,
open pending counts, pending lifetimes, stale displacement and fill-event overlap.
Requests reconcile as effective + cancelled + still pending. Full-fill
cancellations are included in total cancellations and separately counted.

`pending_requote_lifetime_ms` includes open episodes right-censored at the last
analyzed event for that symbol; its closed subset is separate.
`actual_stale_duration_ms` means the elapsed monotonic time of a **closed observed
stale/pending episode**, from first detection to activation, cancellation or full
fill at its actual checkpoint. It is not inferred continuous market staleness;
invalid-reference periods do not provide proof of contemporaneous geometry.
No terminal duration is fabricated for an open episode.

Active quote age is current revision age; logical cycle age remains separate.
Pending age at fill is null when no pending exists. Stale geometry at fill uses
the current causal valid book and the same tick policy:

```text
stale_displacement_bps = abs(active_quote - current_desired_quote) / current_mid * 10000
stale_fraction_of_half_spread = abs(active_quote - current_desired_quote) / half_spread
```

These are absolute distances, not favorable-signed economic edge. They are zero
when active equals desired and null without a compatible causal market reference.
Initial placement relation stays attached to the logical cycle. Current revision
placement relation remains in the journal. Residual transfer totals count repeated
transfer activity, not added exposure. Filled-notional/initial-target-notional can
exceed one after repricing the same base target, as documented for R0.

## Adverse selection and paired comparisons

**Primary adverse-selection metrics: post_fill_move_1s_bps and
post_fill_move_5s_bps.** Existing formulas preserve favorable BID/ASK signs and
post_fill_move = markout - entry_edge. Gross markout remains a diagnostic, never
an edge claim. Negative post-fill ratios use only valid samples. Distributions
keep counts, p5/p25/p50/p75/p90/p95/p99 and max.

Future midpoint lookup is unchanged: first valid book at/after fill receive wall
time + 1/5 seconds, max lag 250 ms, compatible lineage/generation, later file
index, no interpolation. Missing samples are null. This reporting pass cannot
affect prior placements, fills, requests or replacements.

For identical symbol/mode/distance/rearm/dataset, compare all five latencies.
The verified equivalent L=0 case supplies R0 public-trade file-index sets. Output
reports shared, R0-only and R1-only fill-event counts, separately per side. These
are paired public-print opportunities, not matched logical orders: cycles and
quantities may diverge. A fill row flags whether L=0 also filled on that print.
No summed cross-scenario volume, parameter ranking or optimization is performed.

Historical inside-spread fills are diagnostic counterfactual upper bounds. They
do not prove the same public trade would occur unchanged if our order improved
the recorded touch. AT_OR_BEHIND_TOUCH still omits queue ahead. ASK assumes base
we may not own. No executability, profit or edge is inferred.

## Memory accounting and reproducible synthetic profiling

Inspection/profiling of the old path separates these contributors:

- A: all lifecycle dictionaries in `ledger` dominate; repeated context strings
  and dictionary storage are much larger than numeric samples.
- B/C: per-order fill/replacement lists share dictionaries with the ledger.
  Removing only the ledger list would leave replacements alive through orders.
- D/E: pending episode and revision objects retain full histories; the rearm
  comparison additionally materializes their descriptors a second time.
- F: all independent scenarios coexist, multiplying history costs. Their fixed
  live states are small; no scenario chunking or journal reordering is required.
- G: the unchanged canonical loader retains capture events. This input cost
  remains separate from lifecycle materialization.
- H: report objects and exact distributions/sorting require memory. They remain
  exact; no quantile sketches or discarded diagnostics are introduced. JSON
  report encoding is also streamed, avoiding a second large serialized string.

The large-input path emits non-fill FULL rows into a private temporary disk
spool, with ordinal placeholders for fills. After the unchanged post-run
markout/paired comparison pass, a sequential output pass replaces placeholders
with finished fill dictionaries. The final JSONL schema, row order and bytes
are unchanged. The spool is closed on success or failure. Temporary disk demand
can approach another FULL journal during finalization. FILLS/NONE use no spool.

Only the current revision and pending episode remain as lifecycle objects.
Closed ages use compact numeric arrays; counters hold request/update/outcome
totals. Decimal residual-transfer samples preserve the original summation order
and strings. Exact compact comparison bytes preserve rearm equivalence without
probabilistic fingerprints or a second object history. Fills are stored once,
with shared references for reporting and output, because markouts and H=0
comparison require them and they were not the dominant source in the profile.

Memory is not constant in capture size: loaded events, fills, final logical-order
reconciliation, exact samples/comparison bytes, and report/sort temporaries still
grow. No full lifecycle dictionary history is required by the streaming CLI.
Fill-dense captures and very large exact sample sets remain scalability limits.

Reproducible benchmark (synthetic drifting books, sparse partial fills, full
frozen grids, fresh subprocess per mode; no real capture is read):

```text
python -B -m research.profile_quote_distance_fill_proxy_v2_r1 --books-per-symbol 150 --symbols 3 --output-json PROFILE.json
```

It compares current in-memory compatibility FULL, streamed FULL, FILLS and NONE,
measuring peak traced Python allocations, analysis/write time, lifecycle/fill/
persisted counts and output bytes. It verifies identical economic digests and
byte-identical FULL journals. `--baseline-source PATH_TO_UNCHANGED_R1.py` instead
loads a saved original R1 source for the in-memory baseline; its SHA is recorded.
The original source is available at commit
`bf57568707867b2e15cb1e1c53f58c4839ba35ce` under the existing R1 module path.
Normal tests impose no fragile RAM threshold. Profiling overhead affects timing;
traced Python allocation peaks are not total process RSS or a real-capture RAM
guarantee. No holdoff is calibrated, ranked or selected by the benchmark.

Measured original-source comparison on this synthetic workload (450 books + 9
trades, 3 symbols, 300 scenarios, 115,020 lifecycle events, 900 fills):

| Path | Peak traced Python MiB | Analysis/write seconds with tracemalloc | Persisted rows | Journal bytes |
|---|---:|---:|---:|---:|
| Original bf57568 in-memory FULL | 281.76 | 19.146 | 115,020 | 192,914,175 |
| Streamed FULL | 50.74 | 19.373 | 115,020 | 192,914,175 |
| FILLS | 50.61 | 9.772 | 900 | 2,486,685 |
| NONE | 50.61 | 9.596 | 0 | 0; no JSONL file |

Economic digests match in all four modes; original and streamed FULL journal
hashes match exactly. FULL's disk size is unchanged. FILLS/NONE share almost the
same memory floor as FULL because exact samples, fills and the report are common;
their main additional benefit is reduced persistence cost. These measured values
are a synthetic implementation check, not a large-capture resource guarantee.

Real capture analysis is outside this task. Deterministic byte comparisons assume
identical evidence/configuration and output paths, since provenance and journal
references intentionally contain paths.
