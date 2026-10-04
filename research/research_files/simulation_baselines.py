"""Frozen research reference. Values are fixed before inspecting pilot outcomes.

Maker=0 is a research hypothesis, not a current venue/account fee assertion.
5/10 ms latency is a low-latency synthetic reference, not a measured venue link.
TOXIC_FLOW needs sufficient prints: lower intensity can dilute its mechanism.
Use fresh shorter episodes; cumulative fill-ID histories and Paper scans remain
known scale limitations. This module performs no parameter optimization.
"""

from dataclasses import dataclass, field, replace
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from research.research_files.simulation_campaign import SimulationRuntimeConfig
from research.research_files.simulation_report import SimulationAnalyticsConfig, SimulationQualityPolicy
from research.research_files.simulation_scenarios import ScenarioRegime, SyntheticScenarioConfig


def _runtime_v1() -> SimulationRuntimeConfig:
    instrument = InstrumentConstraints(tick_size=0.01, minimum_order_notional=0.0)
    return SimulationRuntimeConfig(
        initial_accounting_state=AccountingState(
            symbol="SYNTH/USDT", base_quantity=Decimal("5"), quote_quantity=Decimal("500"),
            average_cost=Decimal("100"), realized_pnl=Decimal("0"), fees_paid_quote=Decimal("0")),
        fee_schedule=FeeSchedule(maker_rate=Decimal("0"), taker_rate=Decimal("0.001")),
        quote_config=QuoteConfig(
            num_levels=1, bid_k=1.0, ask_k=1.0, bid_step=0.5, ask_step=0.5,
            bid_target_notional=20.0, ask_target_notional=20.0,
            bid_size_decay=1.0, ask_size_decay=1.0, min_spread_bps=2.0),
        instrument_constraints=instrument,
        execution_constraints=ExecutionConstraints(
            quote_constraints=instrument, amount_step=0.1, minimum_amount=0.1),
        inventory_config=InventoryConfig(
            target_base_ratio=0.5, k_skew_strength=0.2, min_base_ratio=0.2, max_base_ratio=0.8),
        latency_config=PaperLatencyConfig(
            place_arrival_ms=5, place_ack_ms=10, cancel_arrival_ms=5, cancel_effective_ms=10),
        max_book_age_ms=1000, volatility_config=None, sizing_config=None,
    )


@dataclass(frozen=True)
class SyntheticBaselineV1:
    """Versioned immutable settings; no constructor overrides of economic values.

    Only length, seeds and regime selection are experiment axes. Changing any
    strategy/market assumption requires a separately named future baseline.
    """

    baseline_id: str = field(default="SYNTHETIC_BASELINE_V1", init=False)
    evidence_kind: str = field(default="SYNTHETIC_STRESS", init=False)
    runtime_config: SimulationRuntimeConfig = field(default_factory=_runtime_v1, init=False)
    quality_policy: SimulationQualityPolicy = field(
        default_factory=lambda: SimulationQualityPolicy(0, 0.80), init=False)
    analytics_config: SimulationAnalyticsConfig = field(
        default_factory=lambda: SimulationAnalyticsConfig((100, 500, 1000, 5000), 250, 250), init=False)
    scenario_template: SyntheticScenarioConfig = field(default_factory=lambda: SyntheticScenarioConfig(
        symbol="SYNTH/USDT", regime=ScenarioRegime.CALM, seed=41, step_count=2000,
        initial_exchange_ms=1_000_000, decision_interval_ms=100, reference_price=100.0,
        tick_size=0.01, baseline_spread_ticks=6, book_levels=8, displayed_quantity=0.2,
        trade_intensity=2.0, trade_quantity=1.0), init=False)
    pilot_seeds: tuple[int, ...] = field(default=(41, 42, 43), init=False)
    pilot_regimes: tuple[ScenarioRegime, ...] = field(default=tuple(ScenarioRegime), init=False)

    def scenario_config(self, regime: ScenarioRegime, seed: int, steps: int = 2000) -> SyntheticScenarioConfig:
        return replace(self.scenario_template, regime=regime, seed=seed, step_count=steps)

    def campaign_matrix(
        self,
        steps: int = 2000,
        seeds: tuple[int, ...] = (41, 42, 43),
        regimes: tuple[ScenarioRegime, ...] = tuple(ScenarioRegime),
    ) -> tuple[SyntheticScenarioConfig, ...]:
        if (type(seeds) is not tuple or not seeds or any(type(s) is not int for s in seeds)
                or len(set(seeds)) != len(seeds)):
            raise ValueError("seeds must be a non-empty tuple of distinct built-in integers")
        if (type(regimes) is not tuple or not regimes
                or any(not isinstance(r, ScenarioRegime) for r in regimes)
                or len(set(regimes)) != len(regimes)):
            raise ValueError("regimes must be a non-empty tuple of distinct ScenarioRegime values")
        return tuple(self.scenario_config(regime, seed, steps) for regime in regimes for seed in seeds)


SYNTHETIC_BASELINE_V1 = SyntheticBaselineV1()
