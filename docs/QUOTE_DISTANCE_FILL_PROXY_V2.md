# Replay / quote-distance fill-proxy analyzer v2-R0

**IDEALIZED CAUSAL REQUOTE BASELINE. Diagnostic research only.**

Analyzer v1 = fixed resting quote baseline.
Analyzer v2-R0 = idealized causal requote baseline.

The sole execution-policy change is causal repricing of an active side when its
desired price changes. This is not realistic paper execution, profitability
evidence or an economic-edge claim. Queue-free plausible fills remain optimistic.
No queue-ahead model, cancel latency, cancel race, order/ACK latency, inventory
constraint, skew, balance/capital model, fees or P&L is introduced. PaperExchange
and the production QuoteEngine are architectural references, not execution engines.

## Running offline

From the repository root:

```text
python -B -m research.analyze_quote_distance_fill_proxy_v2 --input CAPTURE.jsonl --summary SUMMARY.json --symbols CT/USDT CRV/USDT ZRO/USDT --output-json research/outputs/quote_distance_fill_proxy_v2/report.json --output-md research/outputs/quote_distance_fill_proxy_v2/report.md
```

The default journal is the JSON output's sibling `.ledger.jsonl`.
`--output-ledger-jsonl` overrides it. Output paths must be distinct and cannot
overwrite capture/summary evidence. Generated outputs stay local. This task does
not run the real captures or choose/optimize any parameters.

Notional is frozen at 10 USDT per new logical cycle. The compatible
`--order-notional` argument accepts only 10 in v2-R0. Distance remains
1/3/5/10 bps; rearm sensitivity remains 0/250/500/1000/2000 ms. The 500 ms row is
the existing research sensitivity baseline, not calibrated execution latency.
Each side/grid case is an independent counterfactual; volumes cannot be summed
across cases. CONTINUOUS always runs. Repeat `--tick-size SYMBOL=VALUE` only with
authoritative user-supplied ticks to add separate USER_SUPPLIED cases. No tick
inference is performed; continuous prices have no executable-price guarantee.

## Frozen evidence and arithmetic contracts

The unchanged v1 loader supplies canonical schema-2 parsing, COMPLETE/loss-free
FAIL_STOP checks, raw/summary/footer count reconciliation and SHA-256 provenance.
Recovery/restart captures and receive-clock regressions are refused. Invalid
book envelopes and lineage/generation behavior remain those of v1.

Strict recorder file order is authoritative, including equal wall or monotonic
timestamps. Events are never sorted. Local monotonic receive time governs causal
eligibility and ages; local receive wall time governs cooldown and markout
horizons, as in v1. Exchange timestamps are retained as evidence only. No clock
conversion or market-event look-ahead is performed.

Economic arithmetic uses an isolated 50-digit Decimal context, exactly as v1.
Quotes use the unchanged `quote_price()` geometry. BID rounds outward/down;
ASK rounds outward/up. JSON numeric values are float presentation; journal
Decimal strings retain the economic arithmetic.

## Quote and logical-cycle lifecycle

The first eligible valid MARKET_BOOK places the same 10 USDT target as v1:

```text
BID = mid * (1 - distance_bps / 10000)
ASK = mid * (1 + distance_bps / 10000)
target_base = 10 / initial_quote_price
```

On each valid MARKET_BOOK, compare the desired quantized price independently
against each active side. Equality means KEEP. Inequality means atomic,
zero-latency REPLACE for that side on that event. Continuous mode compares exact
Decimal targets. In tick mode, a changed mid on the same outward-rounded ticks
causes no replacement. No timer, threshold, hysteresis or adaptive trigger exists.

Replacement preserves the logical ID, original target, already consumed base,
initial placement relation and exact current residual. It increments only the
revision number and changes the active quote price. No new 10 USDT target is
created and no cooldown starts. BID and ASK remain independent.

TRADE then BOOK: the trade sees the old revision and cannot be undone by the
later book. BOOK then TRADE: the trade sees the new revision. Equal timestamps
do not change this rule. A fill additionally requires the prior placement/
revision receive times and generation to be causally compatible with the trade.

Matching SELL affects BID only; matching BUY affects ASK only. Queue-free
crossing quantities are capped at the logical residual and executed at the
active resting quote, not the public print. Excess print quantity is discarded.
The sum of consumed base and residual reconciles to the original target within
v1's Decimal completion arithmetic. Completion tolerates a residual no larger
than 1e-9 of the target without booking that residual as a fill. It is exported
separately as `completion_tolerance_unfilled_base`.

Only full completion starts the existing side-specific rearm cooldown. The new
cycle is placed on the first eligible valid later book: wall time at/after
expiry, file index strictly after the completion trade, monotonic time no earlier
than completion. Zero rearm still needs that later book. A completed side can be
in cooldown while the other active side is repriced.

Invalid books cannot place or reprice and clear the current mid reference. They
do not cancel an existing quote. As in v1, a compatible trade can still fill it;
entry edge is then null. No cancel-all risk policy is added.

## Audit journal and metrics

The deterministic JSONL journal contains PLACE, REPLACE and FILL rows in event,
scenario and side processing order. IDs include symbol, version, tick mode,
distance, delay, side and cycle sequence. Revisions start at zero and have IDs
`logical_order_id:rN`. PLACE records the target and source book. REPLACE records
previous/new revision and price, source book and residual transferred. FILL
records its logical/revision IDs, consumed/residual base and PARTIAL/COMPLETE
status. A COMPLETE fill closes the cycle; tolerance residual stays visible.

Existing audit, traded-flow upper bounds, spreads, cadence, placement groups,
fill counts/quantities/notionals, partial/completed cycles, one-sidedness, entry
edge, markouts and sample counts remain available. Additional diagnostics include:

- BID/ASK and combined replacement/stale-side-book counts;
- replacements per logical order, including zero-replacement cycles;
- revision lifetime distributions, closed lifetime distributions and count of
  open revisions right-censored at the last analyzed event for that symbol;
- logical order age and current revision age at fill;
- residual transferred per replacement and summed transferred base;
- effective favorable-signed quote distance at fill (same current-mid geometry
  as realized entry edge, not the original distance target).

All distributions retain count, p5/p25/p50/p75/p90/p95/p99 and max. Placement
groups stay attached to the initial logical placement, as in v1. Each journal
row additionally names the current revision's placement relation. Repeated
transfers of the same residual are counted as transfer activity, not added
exposure. A stale-side-book count equals replacement count in this atomic model;
it is not a continuous-time stale-exposure estimate.

Target notional uses initial price and target base, never the revised price.
Filled notional uses each actual active quote. Consequently the retained
`fill_fraction_of_placed_notional` ratio can exceed one after price changes; it is
not a completion probability or a profit measure. Completion remains base-based.
Initial placement edge, causal fill edge and revision relation remain separate.

## Markouts and limitations

Markouts reuse the unchanged v1 lookup and pure formulas. After execution has
finished, the first valid future book at/after fill receive wall time + 1/5 seconds
is considered, with a maximum lag of 250 ms, later file index and compatible
generation/lineage. Missing or rejected matches are null; there is no
interpolation or relaxed lag. BID/ASK favorable signs, post-fill movement,
negative ratios and valid-sample counts are unchanged. Future books used for
reporting never influence prior placements, replacements or fills.

No continuous stale exposure model is inferred. Open revision ages are censored
observations, not predicted lifetimes. One short window cannot establish
repeatability. Inside-spread and at/behind-touch fills are not execution-equivalent;
queue uncertainty and our impact on the touch are omitted. ASK assumes base we
may not own. Before running CT/CRV/ZRO or ZRO/DOT/INJ, verify capture health and
provenance, authoritative ticks and separate tick modes, and interpret differences
against v1 only as the effect of this idealized requote policy. CT volume remains
outside the intended capital class. Do not rank pairs or infer an edge.
