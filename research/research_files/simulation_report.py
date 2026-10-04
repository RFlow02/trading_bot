"""Immutable synthetic episode evidence, using the existing research analytics."""

from dataclasses import dataclass, field
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from common.numbers import is_finite_number
from integration.integration_files.paper_simulation_runner import PaperSimulationResult, PaperSimulationStep
from research.research_files import simulation_metrics as metrics
from research.research_files.simulation_observations import (
    SimulationObservations,
    extract_simulation_observations,
)
from research.research_files.simulation_scenarios import SyntheticScenarioConfig, ScenarioRegime
from research.research_files.simulation_reconciliation import (
    BalanceReconciliationResult,
    reconcile_simulation_balances,
)


@dataclass(frozen=True)
class SimulationAnalyticsConfig:
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000)
    max_lag_ms: int = 250
    max_entry_age_ms: int = 250

    def __post_init__(self) -> None:
        if (type(self.horizons_ms) is not tuple or not self.horizons_ms
                or any(type(h) is not int or h <= 0 for h in self.horizons_ms)
                or len(set(self.horizons_ms)) != len(self.horizons_ms)):
            raise ValueError("horizons_ms must be a non-empty tuple of unique positive integers")
        for name in ("max_lag_ms", "max_entry_age_ms"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative built-in integer")


@dataclass(frozen=True)
class SimulationQualityPolicy:
    max_snapshot_age_ms: int
    minimum_markout_coverage: float

    def __post_init__(self) -> None:
        if type(self.max_snapshot_age_ms) is not int or self.max_snapshot_age_ms < 0:
            raise ValueError("max_snapshot_age_ms must be a non-negative built-in integer")
        if (not is_finite_number(self.minimum_markout_coverage)
                or not 0 <= self.minimum_markout_coverage <= 1):
            raise ValueError("minimum_markout_coverage must be finite and in [0, 1]")


@dataclass(frozen=True)
class SimulationHorizonReport:
    side: str
    horizon_ms: int
    markout: metrics.DistributionSummary
    markout_coverage: metrics.HorizonCoverageSummary
    post_fill_movement: metrics.DistributionSummary
    post_fill_coverage: metrics.HorizonCoverageSummary
    adverse_selection: metrics.AdverseSelectionSummary


@dataclass(frozen=True)
class SimulationRunReport:
    scenario_config: SyntheticScenarioConfig
    analytics_config: SimulationAnalyticsConfig
    quality_policy: SimulationQualityPolicy
    completed_step_count: int
    success: bool
    failure_type: str | None
    failure_message: str | None
    failure_phase: str | None
    interpretable: bool
    quality_issues: tuple[str, ...]
    max_snapshot_age_ms: int | None
    observations: SimulationObservations | None
    market_spread_distribution: metrics.DistributionSummary | None
    strategy_spread_distribution: metrics.DistributionSummary | None
    order_fill_summary: metrics.OrderFillSummary | None
    inventory_summary: metrics.InventorySummary | None
    horizon_reports: tuple[SimulationHorizonReport, ...]
    final_accounting_state: AccountingState | None
    total_applied_fill_count: int | None
    total_placed_order_count: int | None
    final_realized_pnl: Decimal | None
    fees_paid_quote: Decimal | None
    balance_reconciliation: BalanceReconciliationResult | None
    evidence_kind: str = field(default="SYNTHETIC_STRESS", init=False)
    inventory_mark_label: str = field(default="DECISION_SNAPSHOT_INVENTORY_RESEARCH_PROXY", init=False)

    @property
    def regime(self) -> ScenarioRegime:
        return self.scenario_config.regime

    @property
    def seed(self) -> int:
        return self.scenario_config.seed

    @property
    def requested_step_count(self) -> int:
        return self.scenario_config.step_count


def build_simulation_run_report(
    scenario_config: SyntheticScenarioConfig,
    steps: tuple[PaperSimulationStep, ...],
    result: PaperSimulationResult,
    quality_policy: SimulationQualityPolicy,
    analytics_config: SimulationAnalyticsConfig = SimulationAnalyticsConfig(),
    *,
    initial_accounting_state: AccountingState,
    fee_schedule: FeeSchedule,
) -> SimulationRunReport:
    """Technical completion is independent of stale/unavailable analytics.

    Age compares each decision ticker to the exchange start of its step, never
    local processing time or the end target. A side with no eligible fills has
    unavailable coverage (None), and makes the requested side/horizon analysis
    uninterpretable even when the threshold is zero. Threshold equality passes.
    Post-fill coverage is exposed separately; the configured coverage threshold
    applies to total markout coverage only. Fees are reported, never subtracted.
    """
    if len(steps) != scenario_config.step_count:
        raise ValueError("steps must match scenario_config.step_count")
    observations = extract_simulation_observations(steps, result)
    start_ms = scenario_config.initial_exchange_ms
    ages = []
    for step in steps:
        age = start_ms - step.market_state.ticker_timestamp_ms
        if age < 0:
            raise ValueError("snapshot cannot be ahead of the step's exchange start")
        ages.append(age)
        start_ms = step.target_exchange_ms
    max_age = max(ages, default=None)
    issues = []
    if max_age is not None and max_age > quality_policy.max_snapshot_age_ms:
        issues.append(f"stale_snapshot: max_age_ms={max_age} exceeds {quality_policy.max_snapshot_age_ms}")
    # Reuse sample and coverage APIs once per metric family, avoiding repeated
    # matching passes without changing any matching/formula/denominator rules.
    markout_samples = metrics.markout_samples_by_horizon(
        observations, analytics_config.horizons_ms, analytics_config.max_lag_ms)
    post_samples = metrics.post_fill_move_samples_by_horizon(
        observations, analytics_config.horizons_ms, analytics_config.max_lag_ms,
        analytics_config.max_entry_age_ms)
    markouts = metrics.summarize_markouts_by_horizon(markout_samples)
    posts = metrics.summarize_markouts_by_horizon(post_samples)
    coverage = metrics.summarize_horizon_coverage(observations, markout_samples)
    post_coverage = metrics.summarize_horizon_coverage(observations, post_samples)
    horizons = []
    for side in ("BID", "ASK"):
        for horizon in analytics_config.horizons_ms:
            ratio = coverage[side][horizon].coverage_ratio
            if ratio is None:
                issues.append(f"markout_coverage_unavailable: {side}/{horizon}ms (no eligible fills)")
            elif ratio < quality_policy.minimum_markout_coverage:
                issues.append(f"low_markout_coverage: {side}/{horizon}ms ratio={ratio}")
            horizons.append(SimulationHorizonReport(
                side, horizon, markouts[side][horizon], coverage[side][horizon],
                posts[side][horizon], post_coverage[side][horizon],
                metrics.summarize_adverse_selection(post_samples[side][horizon])))
    final_state = result.final_accounting_state
    reconciliation = reconcile_simulation_balances(
        initial_accounting_state, observations.fills, fee_schedule, final_state,
    )
    if not reconciliation.matches:
        issues.append("balance_reconciliation_mismatch: independent base/quote/maker-fee reconstruction differs")
    return SimulationRunReport(
        scenario_config=scenario_config, analytics_config=analytics_config, quality_policy=quality_policy,
        completed_step_count=len(result.step_results), success=True,
        failure_type=None, failure_message=None, failure_phase=None,
        interpretable=not issues, quality_issues=tuple(issues), max_snapshot_age_ms=max_age,
        observations=observations,
        market_spread_distribution=metrics.summarize_distribution(metrics.market_spread_samples(observations)),
        strategy_spread_distribution=metrics.summarize_distribution(metrics.strategy_spread_samples(observations)),
        order_fill_summary=metrics.summarize_order_fills(observations),
        inventory_summary=metrics.summarize_inventory(observations),
        horizon_reports=tuple(horizons), final_accounting_state=final_state,
        total_applied_fill_count=len(observations.fills),
        total_placed_order_count=len(observations.placed_orders),
        final_realized_pnl=final_state.realized_pnl, fees_paid_quote=final_state.fees_paid_quote,
        balance_reconciliation=reconciliation,
    )


def failed_simulation_run_report(
    scenario_config: SyntheticScenarioConfig,
    completed_step_count: int,
    exception: Exception,
    failure_phase: str,
    quality_policy: SimulationQualityPolicy,
    analytics_config: SimulationAnalyticsConfig,
) -> SimulationRunReport:
    """No partial accounting/analytics from a discarded fail-stop runtime."""
    return SimulationRunReport(
        scenario_config=scenario_config, analytics_config=analytics_config, quality_policy=quality_policy,
        completed_step_count=completed_step_count, success=False,
        failure_type=type(exception).__name__, failure_message=str(exception), failure_phase=failure_phase,
        interpretable=False, quality_issues=(f"episode_failed: {failure_phase}",),
        max_snapshot_age_ms=None, observations=None, market_spread_distribution=None,
        strategy_spread_distribution=None, order_fill_summary=None, inventory_summary=None,
        horizon_reports=(), final_accounting_state=None, total_applied_fill_count=None,
        total_placed_order_count=None, final_realized_pnl=None, fees_paid_quote=None,
        balance_reconciliation=None,
    )
