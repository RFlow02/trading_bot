# Synthetic Baseline Strategy v1

Baseline identity: `SYNTHETIC_BASELINE_V1`. Evidence kind: `SYNTHETIC_STRESS`.
This is a controlled research reference, not an optimized or production strategy,
not calibrated to MEXC, and not proof of live profitability. Values were fixed
before inspecting the pilot and must not be tuned from its outcomes.

## Exact contract

`research/research_files/simulation_baselines.py` exposes the frozen
`SyntheticBaselineV1` record and `SYNTHETIC_BASELINE_V1` instance. Its fields are
`baseline_id`, `evidence_kind`, `runtime_config`, `quality_policy`,
`analytics_config`, `scenario_template`, `pilot_seeds`, `pilot_regimes`.
These are initialization-disabled immutable fields: constructor overrides of
economic parameters are rejected. Nested domain configs are frozen too.

The `scenario_config(regime, seed, steps=2000)` and
`campaign_matrix(steps=2000, seeds=(41,42,43), regimes=tuple(ScenarioRegime))`
methods construct deterministic scenario tuples. Only length, regime selection
and distinct seed selection are experiment axes. A strategy or common market
assumption change belongs to a separately versioned future hypothesis.

| Contract | Fixed v1 values |
| --- | --- |
| AccountingState | symbol SYNTH/USDT; base Decimal("5"); quote Decimal("500"); average cost Decimal("100"); realized P&L and cumulative fees Decimal("0") |
| FeeSchedule | maker Decimal("0"); taker Decimal("0.001") |
| QuoteConfig | one level; bid/ask k 1.0; bid/ask step 0.5; bid/ask target notional 20.0; size decay 1.0 both sides; min spread 2.0 bps |
| InstrumentConstraints | tick 0.01; minimum order notional 0.0 |
| ExecutionConstraints | the same InstrumentConstraints instance; amount step 0.1; minimum amount 0.1 |
| InventoryConfig | target base ratio 0.50; skew strength 0.20; min ratio 0.20; max ratio 0.80 |
| PaperLatencyConfig | place arrival/ACK 5/10 ms; cancel arrival/effective 5/10 ms |
| Other runtime | max book age 1000 ms; volatility_config None; sizing_config None |
| Common market | SYNTH/USDT; exchange epoch 1,000,000 ms; interval 100 ms; reference 100.0; tick 0.01; spread 6 ticks; 8 levels per side; displayed quantity 0.2; trade intensity 2.0; trade quantity 1.0 |
| Analytics | horizons 100/500/1000/5000 ms; max lag 250 ms; max entry age 250 ms |
| Quality | maximum snapshot age 0 ms; minimum total-markout coverage 0.80 |
| Default pilot | CALM, CHOPPY, TREND_UP, TREND_DOWN, HIGH_VOL, TOXIC_FLOW; seeds 41,42,43 within each regime; 2000 cycles per episode |

At price 100 initial capital is 500 base-value plus 500 cash-value, total 1000
quote units, 50/50 by value. Maker zero is a research hypothesis motivated by
the intended venue use case, not a current fee assertion for an exchange,
account or pair. Current Paper fills are passive maker fills; no taker
rebalancing was added. Taker 0.001 remains an explicit unused assumption here.
The 5/10 ms latency is a low-latency synthetic reference, not a measured
EU-to-venue connection. Optional volatility/sizing capabilities remain available
but disabled in this baseline for interpretation simplicity.

The generator mechanics are unchanged. TOXIC_FLOW's conditional directional
mechanism requires sufficient aggressive prints; very low intensity can leave
no-trade intervals and dilute that mechanism. Fixed v1 intensity 2.0 supplies
two prints per interval. It remains a synthetic mechanism, not a venue model.

## Public preflight

`integration.integration_files.paper_simulation_runner.validate_simulation_plan`
is now a public pure wrapper of the existing `_validate_simulation_plan`.
The campaign imports the public name. Existing private callers remain compatible;
error classes/messages, clock rules, validation order and runner execution
semantics are unchanged. The wrapper accepts `(steps, initial_exchange_ms,
initial_local_ms=None)`. No runner refactor or clock normalization was performed.

## Independent balance reconciliation

`simulation_reconciliation.py` provides immutable `BalanceReconciliationResult`
and `reconcile_simulation_balances(initial_state, fills, fee_schedule, final_state)`.
Only initial base/cash/cumulative fees, applied fill observations and maker fee
rate determine expected balances. Final AccountingState is only the comparison
target. No Accounting engine/business function is imported or called.

For each BID, add quantity to base and subtract notional and maker fee from cash.
For each ASK, subtract quantity from base and add notional less maker fee to cash.
Notional = Decimal(str(price)) * Decimal(str(quantity)); fee = notional * maker rate.
Numeric helper sums and adequate local Decimal product precision preserve exact
values. No tolerance, fee double subtraction, state correction, average-cost
reimplementation or independent realized-P&L formula is used. Initial cumulative
fees are retained. Duplicate fills, wrong symbol/side, invalid quantities/prices
and out-of-order step sequences are rejected as malformed evidence.

Result fields: `expected_base_quantity`, `actual_base_quantity`,
`expected_quote_quantity`, `actual_quote_quantity`, `expected_fees_paid_quote`,
`actual_fees_paid_quote`, `matches` (exact equality of all three balances).

Successful SimulationRunReport values now contain `balance_reconciliation`.
Their builder requires explicit keyword-only `initial_accounting_state` and
`fee_schedule`; the campaign supplies its immutable initial runtime config.
Existing report tests retain all assertions and supply this new initial context.
Failed execution reports have reconciliation None.

A numeric mismatch sets interpretable=False and adds
`balance_reconciliation_mismatch`, preserving success=True if execution completed.
Observed final accounting values are reported unchanged. Quality/coverage None
semantics remain intact; integrity evidence does not manufacture coverage.
This check validates base, cash and maker fee flows, not cost-basis/P&L correctness.

## Research executable and output

```text
python -B -m research.run_synthetic_baseline
python -B -m research.run_synthetic_baseline --steps 2000 --seeds 41 42 43 --regimes CALM TOXIC_FLOW
```

Defaults are the complete 18-episode v1 pilot. This is research-only composition,
not production main.py. Each measured episode invokes the existing public
campaign library with a singleton scenario; that library owns fresh runtime
creation and the unchanged real closed loop. No simulation execution logic is
duplicated. The first episode uses tracemalloc for representative peak Python
allocation measurement; others are untraced. Duration includes scenario,
execution, observation extraction and analytics. Memory is not total process RSS.

Output follows the repository's `research/outputs/` convention:

- `synthetic_baseline_v1_pilot.md`: human-readable compact run/horizon tables.
- `synthetic_baseline_v1_pilot.json`: exact configuration, provenance, run-level
  numeric evidence, reconciliation balances, None coverage, durations and
  across-seed min/median/max summaries. Decimal money/fractions are serialized
  as strings. No raw step/fill/order history is persisted in Git.

The artifact records the source parent commit plus LF-normalized SHA256 values
of all new/modified production source files. Those values are captured before
the pilot and checked again after it. The final work commit contains the exact
code and results together; the source parent excludes the then-uncommitted new
implementation, which the recorded hashes identify. Seeds/settings are explicit.
Ratios are numeric floats from existing analytics; exact Decimal money is never
converted to float for aggregation. Per-seed evidence accompanies descriptive
min/median/max summaries rather than only means. No significance claims are made.
CLI exit 0 means all episodes succeeded, reconciled and passed quality; exit 2
means the completed pilot contains technical, quality or reconciliation blockers.

## Validation and review gate

21 new focused deterministic tests cover baseline identity/immutability and exact
values, uniform common market settings, deterministic/distinct matrix axes,
compatible public/private preflight, BID/ASK/multiple fills, zero and nonzero maker
fee, initial cumulative fees, malformed fill evidence, exact low-context Decimal
precision, corruption detection without state correction, independence from
cost-basis/P&L, real closed-loop reconciliation, fresh baseline runtimes, compact
export/Decimal preservation, seed dispersion, Markdown evidence and None coverage.

Before the pilot: **17 files compiled**, **91 focused tests passed**,
`python -B run_tests.py`: **1016 passed, 0 failures/errors**. Existing tests were
not weakened or skipped. Pilot findings and qualitative model sanity review are
in the result artifact and its completion review.

## Known scale limit and next decision

Cumulative processed-fill IDs retained in step results cause approximately
quadratic peak-memory growth inside long single episodes; growing Paper order
scans add runtime cost. No fill-ID contract, indexing, EventQueue or OMS history
retention was changed. The controlled 18 x 2000 matrix uses shorter independent
episodes; no 300,000-step campaign or additional giant episode was run.

Further scaling should retain independent seeds, bounded episode lengths and a
measured memory budget. Diagnostic conclusions from this fixed baseline can
motivate separately reviewed hypotheses, not automatic parameter optimization.
