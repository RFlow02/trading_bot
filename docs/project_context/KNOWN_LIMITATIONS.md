# Known limitations

Verified: 2026-10-01 · code HEAD `5ef7712`. Modeling limits do not establish economic edge.

## A. Accepted v0 limitations

- Aggregate queue-ahead proxy, not individual FIFO reconstruction: displayed residual at arrival, downward caps later. Snapshot depletion cannot distinguish cancellations/aggressive consumption; no hidden/iceberg attribution.
- No shared same-level own queue. Multiple placements may coexist, but exact-price targeting >1 active order raises and invalidates the run. Different prices share market volume.
- UNKNOWN exact-price opportunities are recorded, not filled. Through-price prints exhaust better levels/fill better own orders; this aggregate-print assumption is not matching-engine evidence.
- Fill price is own limit; same_price uses relative-only 1e-12 tolerance. Paper checks amount grids, not tick grids/price bands; book storage uses explicit price keys, requiring coherent caller representations.
- No balance/reservation/fee model, hidden orders, post-only arrival rejection or detailed exchange matching rules. A marketable arrival is not an authentic modeled rejection/taker execution.
- Caller-supplied integer arrival/cancel/ACK delays, no fitted distribution; fills reported immediately at execution time, no separate reporting event. No reflected-trade mode.
- max_book_age_ms defaults to 1000 in simulation time; it does not measure local feed freshness or erase established FIFO merely by age.
- Public float quantities, Paper 15-significant-digit limit, checked conversions: on-grid inputs can yield unrepresentable intermediates, causing explicit fail-stop rather than rounding; no rollback.

## B. Must resolve before accounting / real capital

- **Numeric gap:** OMS OrderState.remaining_quantity still uses default-context Decimal subtraction/unchecked float; diff orders_match/covered_after_fills consume it. Original 1.0, filled 1e-17 → remaining 1.0, exact 0.99999999999999999. Checked fill application does not make all reconciliation arithmetic exact. Documentation only; not fixed here.
- OMS/Paper adapter and fill-driven inventory/P&L ledger absent. Enforce shared constraints, stable retry IDs and separate exchange/local report clocks before trusting a closed loop.
- Specify unique applied fills, fees/currencies, transfers, reservations, cost basis and valuation. InventoryState is policy input; OrderState.price is immutable order price, not an execution ledger. Proxy fills cannot fund accounting.
- Paper fill IDs restart at paper-fill-00000001 per instance; OMS dedup set contains ID strings. Cross-session/multiple-venue uniqueness and synchronized persistence remain external. RECEIVED audit entries may include duplicates/rejected applications.
- Failed batches can mutate venue orders before returning responses; prior returned fills are not undone. All public mutations stop, but integration must exclude invalid-run P&L and define error/report handling.
- No live order adapter, pending-request timeout resolution, authenticated order reconciliation, durable order/inventory journal, restart protocol or independent risk/kill switch. Quote capture/in-memory audit are partial infrastructure only.
- OMS preparation is nontransactional; public store indexes/generator are mutable and lack concurrency ownership. Serialize state changes and define restart/retry ownership. Live capital readiness is unverified.

## C. Requires replay/data calibration

- Queue proxies, same-ms assumptions, through-price print interpretation, hidden liquidity/cancellations and book completeness need captured market/order evidence before interpreting fill rate.
- Arrival/cancel/ACK/feed/report delays and 1000ms book age need empirical characterization; code accepts parameters, does not estimate realism.
- Observer markouts use local receive/observation seconds; entry-mid uses strictly earlier exchange ticker within 250ms. Measure alignment coverage/delay before transferring conclusions to real fills.
- BID/ASK favorable-positive markouts and post-fill movement (gross markout minus entry edge, fill-price denominator) are implemented; adverse-selection estimates still require sample/data validation.
- Flow/OBI, cycle frequency, replenishment and flow quality remain diagnostics. research/outputs/flow_obi_validation_2026-09-26.txt is an observation report, not out-of-sample cost-adjusted evidence.
- replay/ captures quote snapshots/configuration, not raw trades/BOOK/TOP or OMS/Paper event tape. Execution replay/calibration needs a driver and appropriate records.

## D. Deferred engineering

- Typed live trade/flow records remain positional tuples; durable cross-layer identity/correlation registries and execution orchestration are not implemented.
- Operational metrics, structured traces, long-run restart/reconnect tests and risk campaigns are roadmap goals; current reason codes/audit/supervision provide partial evidence.
- EventQueue sorts a list and pops index 0; throughput/memory limits unmeasured. Short deterministic tests do not establish scalability.
- Fee policy, calibrated fill probabilities and inventory/P&L design require explicit decisions; do not infer zero fees, cost basis or profitability from omissions.

Sources: current package code/tests; AGENTS.md; roadmap v0.5 §§5C–5F/6–8. Historical summaries can be stale; CURRENT_STATE and INTERFACES describe this code snapshot.
