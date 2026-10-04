# Simulation Campaign v1

Implemented on 2026-10-04 from `5676d6b` in RFlow02/trading_bot.
Evidence kind: **SYNTHETIC_STRESS**. These markets are stress/research processes,
not calibrated MEXC models and not evidence of live profitability.

## Scope and files

Added:

- `research/research_files/simulation_scenarios.py`
- `research/research_files/simulation_report.py`
- `research/research_files/simulation_campaign.py`
- `research/research_tests/campaign_fixtures.py`
- `research/research_tests/test_simulation_scenarios.py`
- `research/research_tests/test_simulation_report.py`
- `research/research_tests/test_simulation_campaign.py`
- this document.

Existing domain/runtime files changed: **none**. Quote Engine, OMS, Accounting,
Paper, closed loop, runner, observations and metric semantics remain intact.
The pre-existing working-tree edits in `run_tests.py` and
`pair_selection/selector_files/market_universe_updated.py` are excluded from
this work and its commit. No production entry point, connectivity, replay,
shadow mode, risk engine, parallel execution or deployment was added.

## Contracts and usage

`ScenarioRegime`: CALM, CHOPPY, TREND_UP, TREND_DOWN, HIGH_VOL, TOXIC_FLOW.

`SyntheticScenarioConfig` is frozen and has exactly:

`symbol`, `regime`, `seed`, `step_count`, `initial_exchange_ms`,
`decision_interval_ms`, `reference_price`, `tick_size`, `baseline_spread_ticks`,
`book_levels`, `displayed_quantity`, `trade_intensity`, `trade_quantity`.

All scenario parameters are supplied explicitly. `trade_intensity` means
expected prints per decision interval; the integer part is guaranteed and the
fractional part is a seeded Bernoulli draw. `trade_quantity` is a base lot
multiplied by integers. Book levels are adjacent ticks away from each touch.
Reference price must be on-grid and leave room for positive ladder prices.
Decision interval must be at least 4 ms, allowing strict refresh/trade/move
ordering. Scenario and runtime symbols/ticks must agree; displayed/trade lots
must be on the runtime amount grid. Failures are explicit, without normalization.

`SimulationRuntimeConfig` is frozen, accepting the existing domain contracts:

`initial_accounting_state`, `fee_schedule`, `quote_config`,
`instrument_constraints`, `execution_constraints`, `inventory_config`,
`latency_config`, `max_book_age_ms` (existing Paper default 1000), optional
`volatility_config`, optional `sizing_config`. No strategy default is invented.

`SimulationAnalyticsConfig`: `horizons_ms` (default 100, 500, 1000, 5000),
`max_lag_ms` (250), `max_entry_age_ms` (250), matching existing analytics defaults.
Horizons must be unique positive built-in integers; matching allowances are
non-negative built-in integers. `SimulationQualityPolicy` requires caller values
for `max_snapshot_age_ms` and `minimum_markout_coverage` in [0, 1].

Library API:

```python
steps = generate_synthetic_scenario(scenario_config)
campaign = run_simulation_campaign(
    scenarios=(scenario_seed_1, scenario_seed_2),
    runtime_config=caller_selected_runtime_config,
    quality_policy=caller_selected_quality_policy,
    analytics_config=caller_selected_analytics_config,
)
```

The config values and seeds are retained in the immutable result. Stable episode
ordinal/regime/seed session identifiers make whole-campaign results reproducible,
including fill IDs, while avoiding fill-ID collisions between episodes. Repeated
seeds are repeatability checks; they are not independent experimental evidence.
For independent runs the caller supplies distinct seeds per regime.

## Exact regime semantics

All state evolves in integer price-tick coordinates. Decimal converts integer
ticks to float at domain-object boundaries; no prices accumulate floating-point
increments. Quantities use Decimal multiplication of input lots by integers.
Every generation call owns `random.Random(seed)`; module-global RNG state and
wall-clock time are never used. Exact repeatability is tested in this Python
environment; record the Python version when archiving cross-version campaigns.

| Regime | Tick increment per interval | Spread / displayed book | Aggressive flow |
| --- | --- | --- | --- |
| CALM | Uniform -1, 0, +1 | Configured fixed spread and quantity | Configured intensity; independent random BUY/SELL; lot multiple 1..3 |
| CHOPPY | 3/4 probability of one tick toward reference (zero at reference); 1/4 uniform -1, 0, +1 | Configured fixed spread and quantity | Same moderate caller-controlled flow |
| TREND_UP | +1 plus uniform -1, 0, +1 (0..2) | Configured fixed spread and quantity | Flow independent of price increment |
| TREND_DOWN | -1 plus uniform -1, 0, +1 (-2..0) | Configured fixed spread and quantity | Flow independent of price increment |
| HIGH_VOL | Uniform -8..+8 | Baseline spread plus 0..4 ticks; displayed quantity multiple 1..3 | Intensity multiple 0..3; lot multiple 1..6; independent BUY/SELL |
| TOXIC_FLOW | 2 times the interval's random aggressor sign plus uniform -1, 0, +1 | Configured fixed spread and quantity | All prints in an interval have that aggressor sign; subsequent price move is 1..3 ticks in its direction |

Price is clipped at a documented lower boundary sufficient for all bid levels
to remain positive. This floor can truncate downward drift or toxic movement
near the boundary. Distinct float bid/ask prices are verified; an unrepresentable
tick size produces an explicit generation error, never a locked/crossed book.
These are deliberately simple stress mechanisms, not fitted price processes.

## Causal book/flow and clocks

Decision snapshots contain only the start book and trailing five-second trades
from earlier intervals. They never include the interval's future flow or price.
Snapshot ticker/depth exchange timestamp equals the current Paper time. Trades
use exchange coordinates; feedback, response and decision processed timestamps
use a separate local coordinate starting at 0 and increasing by 2 per step.

Each interval supplies TopOfBookUpdate plus both small BookLevelUpdate ladders,
then actual AggressiveTradeEvents at the current touch. BUY hits ASK; SELL hits
BID. The first refresh is at the initial exchange time (before any same-ms order
arrivals according to Paper priority). Later refreshes are at start+1 ms to avoid
late insertion ahead of previous boundary ACK/cancel events. Prints are after
refresh and strictly before target. Price and book move at target, supplying the
next decision's snapshot. Trades have deterministic unique IDs within an episode.
The generator never reads strategy orders, injects fills or fabricates responses.

## Runtime isolation and completion accounting

Full-plan runner preflight runs before constructing mutable runtime state. Each
episode owns a new SimulatedClock, EventQueue, PaperExchange and its book/trade
tracking, OrderStore, AuditTrail, ClientOrderIdGenerator and LocalTimeGuard.
AccountingState is safely reused as an immutable initial value; processed fill
IDs start empty, then are passed forward only inside that episode.

The existing runner does not return partial results when a later step fails.
The harness therefore calls `run_paper_simulation(steps=(step,), ...)` for each
step of the preflighted plan, carrying its returned state forward, then forms
one PaperSimulationResult for existing extraction/analytics. It counts only
steps that returned a complete real result. A regression verifies economic
equivalence with the runner's full-plan call. No callback, monkey-patch or runner
change is used in production code.

An ordinary Exception creates a failed report with its original class/message,
phase and completed-step count; Paper is invalidated and the runtime is discarded.
The next episode starts fresh. Failure phases are generation, preflight,
execution or analytics. Interrupted/exiting processes propagate KeyboardInterrupt
and SystemExit rather than recording them as ordinary campaign failures.
Partial accounting/metrics from failed episodes are unavailable, not zero-filled.

## Exact report fields

SimulationRunReport dataclass fields:

- `scenario_config`, `analytics_config`, `quality_policy`
- `completed_step_count`, `success`, `failure_type`, `failure_message`, `failure_phase`
- `interpretable`, `quality_issues`, `max_snapshot_age_ms` (observed exchange age)
- `observations` (immutable steps, applied fills, placed orders)
- `market_spread_distribution`, `strategy_spread_distribution`
- `order_fill_summary` (existing OrderFillSummary)
- `inventory_summary` (existing InventorySummary)
- `horizon_reports` (tuple, ordered BID then ASK, caller horizon order)
- `final_accounting_state`, `total_applied_fill_count`, `total_placed_order_count`
- `final_realized_pnl`, `fees_paid_quote` (exact cumulative AccountingState values)
- fixed `evidence_kind="SYNTHETIC_STRESS"`
- fixed `inventory_mark_label="DECISION_SNAPSHOT_INVENTORY_RESEARCH_PROXY"`.

Properties `regime`, `seed`, `requested_step_count` refer directly to the scenario
config. Each SimulationHorizonReport has exactly `side`, `horizon_ms`, `markout`,
`markout_coverage`, `post_fill_movement`, `post_fill_coverage`, `adverse_selection`.
All summaries use existing sample, coverage, distribution and adverse-selection
APIs. No formula is reimplemented. Samples are matched once per family, with
existing summaries/coverage applied to them. Fees are never subtracted a second
time. Inventory equity is the existing decision-mark research proxy, not true
end-of-step marked equity. No Sharpe, VaR, annualization or significance is added.

SimulationCampaignResult dataclass fields:

`runtime_config`, `quality_policy`, `analytics_config`, `run_reports`,
`total_episodes`, `successful_episodes`, `failed_episodes`,
`interpretable_episodes`, `uninterpretable_episodes`, `regime_summaries`,
fixed `evidence_kind="SYNTHETIC_STRESS"`.

Counts satisfy total = successful + failed; successful = interpretable +
uninterpretable. Failed episodes are counted separately from technically
successful but uninterpretable episodes. Regime summaries retain those counts
and descriptive distributions of order_fill_ratio, quantity_fill_ratio and max
inventory fraction for successful episodes (including those failing quality).
None values are omitted, never coerced to zero; no P&L is pooled across regimes.
Exact per-run P&L stays in raw reports. Ratio pooling is descriptive only: review
each retained scenario config before comparing runs with different market knobs.

## Quality policy

Snapshot age = exchange time at the step's start minus ticker exchange timestamp.
The initial step uses scenario.initial_exchange_ms; later steps use the previous
target. Neither local clocks nor end-of-step targets determine freshness. Age
strictly above the caller threshold raises `stale_snapshot` quality evidence.

For every requested side/horizon, existing total-markout coverage below the
caller threshold raises `low_markout_coverage`. Threshold equality passes.
No eligible fills retain ratio None and raise `markout_coverage_unavailable`,
even with a zero threshold. They never become 100% coverage. Post-fill coverage
is exposed separately; this v1 policy does not silently add a threshold for it.
Any such issue gives interpretable=False while success=True and no execution
failure. Final-horizon censoring is included in the existing denominator. A zero
threshold explicitly permits zero coverage when eligible fills do exist.

## Validation

30 new deterministic test functions cover identical/different seeds, global RNG
isolation, every regime/grid/ladder/clock preflight, toxic causal ordering, mean
reversion/drift/variability, zero flow, positive price floor, clock epochs,
invalid/unrepresentable inputs, immutable configs/reports/results, exact reuse
of every existing analytic family, fee/P&L preservation, stale snapshot and
coverage boundary behavior, None coverage, all six regimes in the real closed
loop, independent runtime components, ordinary fail-stop error after a completed
step followed by a healthy episode, interrupt/exit propagation, full-plan
preflight before runtime creation, campaign/group counts, API validation and
per-step/full-plan economic equivalence.

Focused command (new tests plus runner, observations and metrics):

```text
python -B -m pytest research/research_tests/test_simulation_scenarios.py research/research_tests/test_simulation_report.py research/research_tests/test_simulation_campaign.py integration/integration_tests/test_paper_simulation_runner.py research/research_tests/test_simulation_observations.py research/research_tests/test_simulation_metrics.py -q
```

Results: **70 passed** (30 new tests, 40 existing focused tests).
Source compilation: **15 relevant/new files compiled successfully**, without
writing bytecode. Full repository command `python -B run_tests.py`:
**995 tests passed, 0 failures/errors**. Git whitespace validation passed.

## Smoke and scale evidence

Environment: Windows, Python 3.14.7. Sequential runs, explicit noncanonical
test fixtures, 100 ms interval, 8 levels per side, 2 prints per interval,
latency 5/10 ms, horizons 100/200 ms, lag and entry age 100 ms, required
markout coverage 0.8, maximum snapshot age 0. Timing is approximate and includes
scenario generation, execution, observations and report construction.

| Regime | Seed | Requested/completed steps | Seconds | Peak traced MiB | Applied fills | Placed orders |
| --- | --- | --- | --- | --- | --- | --- |
| CALM | 11 | 1000/1000 | 5.797 | 26.870 | 492 | 1017 |
| CALM | 12 | 1000/1000 | 5.747 | 26.756 | 505 | 1020 |
| TOXIC_FLOW | 11 | 1000/1000 | 6.356 | 26.273 | 432 | 1148 |
| TOXIC_FLOW | 12 | 1000/1000 | 6.554 | 26.445 | 428 | 1148 |
| TOXIC_FLOW | 13 | 5000/5000 | 74.942 | Not traced | 2223 | 5768 |

All five episodes succeeded and passed the caller quality thresholds. The
four 1000-step episodes used tracemalloc; the 5000-step episode ran without
tracing to avoid tracing overhead. These timings are not strict like-for-like
scaling measurements. Memory is traced Python allocations, not total process
RSS; 5000-step peak memory was not measured.

A diagnostic profiled 1000-step TOXIC_FLOW episode (seed 13) also succeeded:
about 3.61 seconds with cProfile; Paper advance took about 2.25 seconds and
`_sync_queues_with_book` about 1.19 seconds over 32,000 calls. The existing Paper
implementation scans accumulated orders on each book update. This is an obvious
scaling bottleneck for much longer episodes. Existing closed-loop step results
also retain cumulative fill-ID snapshots until observation extraction, so peak
memory can grow faster than the final report alone. No internals were optimized
under this task. No 300,000-step campaign was run.

## Baseline / readiness decision

No canonical/versioned economic strategy baseline was found: existing config
instantiations are test fixtures or caller-supplied contracts. No optional
research CLI was added. The new campaign_fixtures.py is explicitly a test and
benchmark input, not a silent production/economic baseline.

The library is verified for thousands of cycles and independent sequential
episodes. Before the first large economic synthetic campaign, select and version
the strategy/capital/fees/constraints/latency baseline, scenario matrix and
quality/analytics thresholds. Review the Paper scaling bottleneck before
committing to substantially longer episodes. Technical completion and synthetic
quality alone do not establish live edge. These open decisions prevent an
unqualified READY FOR LARGE SYNTHETIC RUNS claim.

The completed work is committed with a focused feature message. No manual
git push is run; the repository's existing post-commit hook owns synchronization.
