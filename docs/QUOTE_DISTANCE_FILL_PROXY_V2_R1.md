# Quote-distance fill-proxy analyzer v2-R1: fixed latency

v1: fixed resting quote baseline.
v2-R0: atomic zero-latency causal requote upper baseline.
v2-R1: fixed-latency causal requote sensitivity experiment.

The single additional execution-policy variable relative to R0 is replacement
delay. This remains queue-free, optimistic research. It is not realistic exchange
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
- requote latency: 0/100/250/500/1000 ms;
- CONTINUOUS, plus separate USER_SUPPLIED cases for explicitly mapped ticks.

Rearm delay starts only after completion. Requote latency starts on stale-price
detection. These are distinct axes. No winner or optimal latency is selected.
The corresponding CLI grid arguments accept only their full frozen grids.
Repeat `--tick-size SYMBOL=VALUE` with authoritative user-supplied ticks only.
Default journal: the JSON output's sibling `.ledger.jsonl`;
`--output-ledger-jsonl` overrides it. Outputs cannot overwrite input evidence.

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

The new latency uses **local monotonic receive nanoseconds**:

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

The latency grid multiplies counterfactual state/journal volume; request/update/
cancellation rows add further growth beyond R0. Journal objects are not copied
per report. Real capture analysis is outside this implementation task. Verify
capture health/provenance and authoritative ticks before running it. Deterministic
byte comparisons assume identical evidence/configuration and output paths, since
provenance and journal references intentionally contain paths.
