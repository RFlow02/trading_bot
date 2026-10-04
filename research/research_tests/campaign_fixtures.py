"""Explicit test/benchmark inputs; NOT a canonical economic strategy baseline."""

from dataclasses import replace
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.paper_simulation_runner import run_paper_simulation
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig, create_paper_exchange
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from research.research_files.simulation_campaign import SimulationRuntimeConfig
from research.research_files.simulation_report import SimulationAnalyticsConfig, SimulationQualityPolicy
from research.research_files.simulation_scenarios import ScenarioRegime, SyntheticScenarioConfig, generate_synthetic_scenario


def scenario(**changes):
    config = SyntheticScenarioConfig(
        symbol="BTC/USDT", regime=ScenarioRegime.CALM, seed=23, step_count=30,
        initial_exchange_ms=1_000_000, decision_interval_ms=100,
        reference_price=100.0, tick_size=0.01, baseline_spread_ticks=6,
        book_levels=8, displayed_quantity=0.2, trade_intensity=2.0, trade_quantity=1.0,
    )
    return replace(config, **changes)


def runtime(**changes):
    constraints = InstrumentConstraints(0.01, 0.0)
    config = SimulationRuntimeConfig(
        initial_accounting_state=AccountingState("BTC/USDT", Decimal("5"), Decimal("500"),
                                                 Decimal("100"), Decimal("0"), Decimal("0")),
        fee_schedule=FeeSchedule(Decimal("0.001"), Decimal("0.002")),
        quote_config=QuoteConfig(1, 1.0, 1.0, 0.5, 0.5, 20.0, 20.0, 1.0, 1.0, 0.0),
        instrument_constraints=constraints, execution_constraints=ExecutionConstraints(constraints, 0.1, 0.1),
        inventory_config=InventoryConfig(0.5, 0.2, 0.2, 0.8),
        latency_config=PaperLatencyConfig(5, 10, 5, 10),
    )
    return replace(config, **changes)


def policy(**changes):
    return replace(SimulationQualityPolicy(0, 0.0), **changes)


def analytics(**changes):
    return replace(SimulationAnalyticsConfig((100, 200), 100, 100), **changes)


def execute_direct(config=None, settings=None, steps=None):
    config = config or scenario()
    settings = settings or runtime()
    steps = steps if steps is not None else generate_synthetic_scenario(config)
    queue = EventQueue()
    paper = create_paper_exchange(SimulatedClock(config.initial_exchange_ms), queue,
                                  {config.symbol: settings.execution_constraints}, "direct-fixture")
    result = run_paper_simulation(
        steps, settings.initial_accounting_state, frozenset(), config.initial_exchange_ms,
        OrderStore(), settings.fee_schedule, settings.quote_config, settings.instrument_constraints,
        settings.execution_constraints, settings.inventory_config, ClientOrderIdGenerator("direct-fixture"),
        AuditTrail(), paper, queue, settings.latency_config, LocalTimeGuard(),
        settings.volatility_config, settings.sizing_config,
    )
    return steps, result
