"""Sequential research episodes; no live startup, connectivity or routing."""

from dataclasses import dataclass, field
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from common.numbers import is_finite_number
from integration.integration_files.paper_simulation_runner import (
    PaperSimulationResult,
    validate_simulation_plan,
    run_paper_simulation,
)
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
    create_paper_exchange,
)
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig
from research.research_files.simulation_metrics import DistributionSummary, summarize_distribution
from research.research_files.simulation_report import (
    SimulationAnalyticsConfig,
    SimulationQualityPolicy,
    SimulationRunReport,
    build_simulation_run_report,
    failed_simulation_run_report,
)
from research.research_files.simulation_scenarios import (
    ScenarioRegime,
    SyntheticScenarioConfig,
    generate_synthetic_scenario,
)


@dataclass(frozen=True)
class SimulationRuntimeConfig:
    initial_accounting_state: AccountingState
    fee_schedule: FeeSchedule
    quote_config: QuoteConfig
    instrument_constraints: InstrumentConstraints
    execution_constraints: ExecutionConstraints
    inventory_config: InventoryConfig
    latency_config: PaperLatencyConfig
    max_book_age_ms: int = 1000
    volatility_config: VolatilityConfig | None = None
    sizing_config: SizingConfig | None = None

    def __post_init__(self) -> None:
        for name, expected in (("initial_accounting_state", AccountingState), ("fee_schedule", FeeSchedule),
                               ("quote_config", QuoteConfig), ("instrument_constraints", InstrumentConstraints),
                               ("execution_constraints", ExecutionConstraints), ("inventory_config", InventoryConfig),
                               ("latency_config", PaperLatencyConfig)):
            if not isinstance(getattr(self, name), expected):
                raise ValueError(f"{name} must be a {expected.__name__}")
        if self.execution_constraints.quote_constraints != self.instrument_constraints:
            raise ValueError("execution and instrument quote constraints must match")
        if type(self.max_book_age_ms) is not int or self.max_book_age_ms < 0:
            raise ValueError("max_book_age_ms must be a non-negative built-in integer")
        for name, expected in (("volatility_config", VolatilityConfig), ("sizing_config", SizingConfig)):
            value = getattr(self, name)
            if value is not None and not isinstance(value, expected):
                raise ValueError(f"{name} must be None or a {expected.__name__}")


@dataclass(frozen=True)
class SimulationRegimeSummary:
    regime: ScenarioRegime
    total_episodes: int
    successful_episodes: int
    failed_episodes: int
    interpretable_episodes: int
    uninterpretable_episodes: int  # Completed episodes only; failures counted separately.
    order_fill_ratio_distribution: DistributionSummary
    quantity_fill_ratio_distribution: DistributionSummary
    max_inventory_fraction_distribution: DistributionSummary


@dataclass(frozen=True)
class SimulationCampaignResult:
    runtime_config: SimulationRuntimeConfig
    quality_policy: SimulationQualityPolicy
    analytics_config: SimulationAnalyticsConfig
    run_reports: tuple[SimulationRunReport, ...]
    total_episodes: int
    successful_episodes: int
    failed_episodes: int
    interpretable_episodes: int
    uninterpretable_episodes: int
    regime_summaries: tuple[SimulationRegimeSummary, ...]
    evidence_kind: str = field(default="SYNTHETIC_STRESS", init=False)


def _validate_scenario_runtime(scenario: SyntheticScenarioConfig, runtime: SimulationRuntimeConfig) -> None:
    if scenario.symbol != runtime.initial_accounting_state.symbol:
        raise ValueError("scenario and accounting symbols must match")
    if Decimal(str(scenario.tick_size)) != Decimal(str(runtime.instrument_constraints.tick_size)):
        raise ValueError("scenario and instrument tick_size must match")
    amount_step = Decimal(str(runtime.execution_constraints.amount_step))
    for name in ("displayed_quantity", "trade_quantity"):
        units = Decimal(str(getattr(scenario, name))) / amount_step
        if units != units.to_integral_value():
            raise ValueError(f"scenario {name} must be on the execution amount grid")


def _run_episode(
    scenario: SyntheticScenarioConfig,
    runtime: SimulationRuntimeConfig,
    quality_policy: SimulationQualityPolicy,
    analytics_config: SimulationAnalyticsConfig,
    episode_index: int,
) -> SimulationRunReport:
    completed = []
    paper = None
    phase = "generation"
    try:
        _validate_scenario_runtime(scenario, runtime)
        steps = generate_synthetic_scenario(scenario)
        phase = "preflight"
        # Reuse the runner's full-plan preflight before constructing mutable state.
        validate_simulation_plan(steps, scenario.initial_exchange_ms, None)
        clock = SimulatedClock(scenario.initial_exchange_ms)
        queue = EventQueue()
        session = f"campaign-{episode_index}-{scenario.regime.value}-{scenario.seed}"
        paper = create_paper_exchange(clock, queue, {scenario.symbol: runtime.execution_constraints},
                                      session, runtime.max_book_age_ms)
        store, audit = OrderStore(), AuditTrail()
        ids, guard = ClientOrderIdGenerator(session), LocalTimeGuard()
        accounting = runtime.initial_accounting_state
        fill_ids = frozenset()
        phase = "execution"
        # The runner does not expose partial results after failure. Execute each
        # preflighted step through it, preserving shared state only INSIDE this
        # episode. Count completion only when a real closed-loop result returns.
        for step in steps:
            result = run_paper_simulation(
                steps=(step,), initial_accounting_state=accounting, initial_processed_fill_ids=fill_ids,
                initial_exchange_ms=paper.current_time_ms, order_store=store,
                fee_schedule=runtime.fee_schedule, quote_config=runtime.quote_config,
                instrument_constraints=runtime.instrument_constraints,
                execution_constraints=runtime.execution_constraints, inventory_config=runtime.inventory_config,
                id_generator=ids, audit_trail=audit, paper_exchange=paper, event_queue=queue,
                latency_config=runtime.latency_config, local_time_guard=guard,
                volatility_config=runtime.volatility_config, sizing_config=runtime.sizing_config,
            )
            completed.extend(result.step_results)
            accounting, fill_ids = result.final_accounting_state, result.final_processed_fill_ids
        result = PaperSimulationResult(tuple(completed), accounting, fill_ids)
        phase = "analytics"
        return build_simulation_run_report(
            scenario, steps, result, quality_policy, analytics_config,
            initial_accounting_state=runtime.initial_accounting_state,
            fee_schedule=runtime.fee_schedule,
        )
    except Exception as exception:
        if paper is not None:
            paper.invalidate_run()
        return failed_simulation_run_report(scenario, len(completed), exception, phase,
                                             quality_policy, analytics_config)
    # KeyboardInterrupt/SystemExit propagate; no runtime survives this function.


def _ratio_distribution(values) -> DistributionSummary:
    samples = tuple(float(value) for value in values if value is not None)
    if any(not is_finite_number(value) for value in samples):
        raise ValueError("campaign ratios must be representable as finite floats")
    return summarize_distribution(samples)


def run_simulation_campaign(
    scenarios: tuple[SyntheticScenarioConfig, ...],
    runtime_config: SimulationRuntimeConfig,
    quality_policy: SimulationQualityPolicy,
    analytics_config: SimulationAnalyticsConfig = SimulationAnalyticsConfig(),
) -> SimulationCampaignResult:
    """Run fresh sequential episodes and retain raw evidence/configuration.

    Ratios are aggregated within regime, across completed episodes (including
    quality failures); None is omitted, never zero-filled. Monetary results stay
    exact Decimal values in each report, with no pooled P&L across regimes.
    Uninterpretable counts describe successful-but-low-quality episodes only.
    Repeated seeds are explicit repeatability runs, not independent evidence.
    """
    if type(scenarios) is not tuple or any(not isinstance(s, SyntheticScenarioConfig) for s in scenarios):
        raise ValueError("scenarios must be a tuple of SyntheticScenarioConfig values")
    for value, expected in ((runtime_config, SimulationRuntimeConfig),
                            (quality_policy, SimulationQualityPolicy),
                            (analytics_config, SimulationAnalyticsConfig)):
        if not isinstance(value, expected):
            raise ValueError(f"expected {expected.__name__}")
    reports = tuple(_run_episode(s, runtime_config, quality_policy, analytics_config, i)
                    for i, s in enumerate(scenarios, start=1))
    summaries = []
    for regime in ScenarioRegime:
        group = tuple(r for r in reports if r.regime is regime)
        if not group:
            continue
        successful = tuple(r for r in group if r.success)
        summaries.append(SimulationRegimeSummary(
            regime, len(group), len(successful), len(group) - len(successful),
            sum(r.interpretable for r in successful), sum(not r.interpretable for r in successful),
            _ratio_distribution(r.order_fill_summary.order_fill_ratio for r in successful),
            _ratio_distribution(r.order_fill_summary.quantity_fill_ratio for r in successful),
            _ratio_distribution(r.inventory_summary.max_inventory_fraction for r in successful)))
    successes = sum(r.success for r in reports)
    return SimulationCampaignResult(
        runtime_config, quality_policy, analytics_config, reports, len(reports), successes,
        len(reports) - successes, sum(r.interpretable for r in reports),
        sum(r.success and not r.interpretable for r in reports), tuple(summaries))
