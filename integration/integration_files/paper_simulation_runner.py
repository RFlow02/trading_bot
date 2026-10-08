from dataclasses import dataclass

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.paper_closed_loop import (
    PaperClosedLoopStepResult,
    run_paper_closed_loop_step,
)
from integration.integration_files.risk_session_state import RiskSessionState, validate_risk_mode
from risk.risk_files.risk_models import ControlInputs
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
)
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
    TopOfBookUpdate,
)
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
)
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig


PaperMarketEvent = AggressiveTradeEvent | BookLevelUpdate | TopOfBookUpdate


@dataclass(frozen=True)
class PaperSimulationStep:
    """A decision snapshot and events using the run's Paper exchange coordinates.

    Decision/feedback processed timestamps belong to a separate local clock.
    """

    market_state: MarketState
    market_events: tuple[PaperMarketEvent, ...]
    decision_id: str
    decision_processed_at_ms: int
    feedback_processed_at_ms: int
    target_exchange_ms: int
    risk_control: ControlInputs | None = None


@dataclass(frozen=True)
class PaperSimulationResult:
    step_results: tuple[PaperClosedLoopStepResult, ...]
    final_accounting_state: AccountingState
    final_processed_fill_ids: frozenset[str]
    final_risk_session: RiskSessionState | None = None


def _schedule_market_event(
    event_queue: EventQueue,
    event: PaperMarketEvent,
    current_exchange_ms: int,
) -> None:
    if isinstance(event, AggressiveTradeEvent):
        event_queue.schedule(
            scheduled_at_ms=event.exchange_timestamp_ms,
            event_type=PaperEventType.MARKET_TRADE,
            client_order_id=None,
            current_time_ms=current_exchange_ms,
            trade=event,
        )
        return
    if isinstance(event, BookLevelUpdate):
        event_queue.schedule(
            scheduled_at_ms=event.exchange_timestamp_ms,
            event_type=PaperEventType.BOOK_UPDATE,
            client_order_id=None,
            current_time_ms=current_exchange_ms,
            book_update=event,
        )
        return
    if isinstance(event, TopOfBookUpdate):
        event_queue.schedule(
            scheduled_at_ms=event.exchange_timestamp_ms,
            event_type=PaperEventType.TOP_OF_BOOK_UPDATE,
            client_order_id=None,
            current_time_ms=current_exchange_ms,
            top_of_book=event,
        )
        return

    raise ValueError("unsupported Paper market event")


def _validate_simulation_step(
    step: PaperSimulationStep,
    current_exchange_ms: int,
) -> None:
    """Validate structure and each clock domain without mutating runtime state.

    The ticker uses Paper exchange coordinates; stale snapshots are allowed.
    """
    if not isinstance(step, PaperSimulationStep):
        raise ValueError("step must be a PaperSimulationStep")
    if not isinstance(step.market_state, MarketState):
        raise ValueError("market_state must be a MarketState")
    if (
        not isinstance(step.market_state.symbol, str)
        or not step.market_state.symbol.strip()
    ):
        raise ValueError("market_state symbol must be a non-empty string")
    ticker_timestamp_ms = step.market_state.ticker_timestamp_ms
    if type(ticker_timestamp_ms) is not int or ticker_timestamp_ms < 0:
        raise ValueError(
            "market_state.ticker_timestamp_ms must be a non-negative built-in integer"
        )
    if ticker_timestamp_ms > current_exchange_ms:
        raise ValueError(
            "market_state.ticker_timestamp_ms cannot be after current exchange time"
        )
    if not isinstance(step.market_events, tuple):
        raise ValueError("market_events must be a tuple")
    if not isinstance(step.decision_id, str) or not step.decision_id.strip():
        raise ValueError("decision_id must be a non-empty string")

    for name, value in (
        ("decision_processed_at_ms", step.decision_processed_at_ms),
        ("feedback_processed_at_ms", step.feedback_processed_at_ms),
        ("target_exchange_ms", step.target_exchange_ms),
    ):
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")

    if step.feedback_processed_at_ms < step.decision_processed_at_ms:
        raise ValueError("feedback_processed_at_ms must be >= decision_processed_at_ms")
    if step.target_exchange_ms < current_exchange_ms:
        raise ValueError("target_exchange_ms must be >= current_exchange_ms")

    for event in step.market_events:
        if not isinstance(event, PaperMarketEvent):
            raise ValueError("unsupported Paper market event")
        if event.symbol != step.market_state.symbol:
            raise ValueError("market event symbol must match step market_state symbol")
        if event.exchange_timestamp_ms < current_exchange_ms:
            raise ValueError("market event cannot occur before current exchange time")

        if event.exchange_timestamp_ms > step.target_exchange_ms:
            raise ValueError("market event cannot occur after target_exchange_ms")


def _validate_simulation_plan(
    steps: tuple[PaperSimulationStep, ...],
    initial_exchange_ms: int,
    initial_local_ms: int | None,
) -> None:
    """Preflight all steps using expected clock times without mutating runtime."""
    expected_exchange_ms = initial_exchange_ms
    last_local_ms = initial_local_ms

    for step in steps:
        _validate_simulation_step(
            step=step,
            current_exchange_ms=expected_exchange_ms,
        )
        decision_local_ms = step.decision_processed_at_ms
        if last_local_ms is not None and decision_local_ms < last_local_ms:
            raise ValueError(
                f"local time {decision_local_ms} is earlier than the last accepted {last_local_ms}"
            )

        expected_exchange_ms = step.target_exchange_ms
        last_local_ms = step.feedback_processed_at_ms


def validate_simulation_plan(
    steps: tuple[PaperSimulationStep, ...],
    initial_exchange_ms: int,
    initial_local_ms: int | None = None,
) -> None:
    """Public pure preflight; preserve the existing validation/clock semantics."""
    _validate_simulation_plan(steps, initial_exchange_ms, initial_local_ms)


def _schedule_step_market_events(
    event_queue: EventQueue,
    step: PaperSimulationStep,
    current_exchange_ms: int,
) -> None:
    """Schedule market events after the step has passed pure validation."""
    for event in step.market_events:
        _schedule_market_event(
            event_queue=event_queue,
            event=event,
            current_exchange_ms=current_exchange_ms,
        )


def run_paper_simulation(
    steps: tuple[PaperSimulationStep, ...],
    initial_accounting_state: AccountingState,
    initial_processed_fill_ids: frozenset[str],
    initial_exchange_ms: int,
    order_store: OrderStore,
    fee_schedule: FeeSchedule,
    quote_config: QuoteConfig,
    instrument_constraints: InstrumentConstraints,
    execution_constraints: ExecutionConstraints,
    inventory_config: InventoryConfig,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    paper_exchange: PaperExchange,
    event_queue: EventQueue,
    latency_config: PaperLatencyConfig,
    local_time_guard: LocalTimeGuard,
    volatility_config: VolatilityConfig | None = None,
    sizing_config: SizingConfig | None = None,
    initial_risk_session: RiskSessionState | None = None,
) -> PaperSimulationResult:
    """Run deterministic steps with shared execution state.

    The queue must be Paper's own queue, and initial_exchange_ms must match
    its current clock. After each step, feedback's final_time_ms supplies the
    current exchange time. The entire plan is validated before any mutation;
    plan validation failures are recoverable. Preflight predicts exchange time
    from each target and local time from each feedback, starting at the guard's
    last accepted time. The two clock domains are compared independently.
    Paper time, market-event timestamps, ticker timestamps and fill timestamps
    must share one exchange-time coordinate system. A decision ticker snapshot
    may be stale but cannot be ahead of that step's Paper time. Local processed
    timestamps remain separate; no implicit clock conversion is performed.
    Per-step validation remains a defensive execution check. Any BaseException
    during execution invalidates Paper and is re-raised unchanged, including
    scheduling and defensive validation failures. No rollback is attempted.
    Risk session/control must be explicit for the whole plan or absent for the
    whole legacy plan. Carry returns each decision's exact next_latch and the
    initial baselines; no global clock, health override or implicit reset.
    """
    if paper_exchange.event_queue is not event_queue:
        raise ValueError("event_queue must be the PaperExchange event_queue")
    if (
        type(initial_exchange_ms) is not int
        or initial_exchange_ms != paper_exchange.current_time_ms
    ):
        raise ValueError("initial_exchange_ms must match PaperExchange current_time_ms")

    _validate_simulation_plan(
        steps=steps,
        initial_exchange_ms=initial_exchange_ms,
        initial_local_ms=local_time_guard.last_local_ms,
    )

    # Validate the entire Risk plan before queue scheduling or local-clock updates.
    if initial_risk_session is not None:
        if not isinstance(initial_risk_session, RiskSessionState):
            raise ValueError("initial_risk_session must be RiskSessionState")
        initial_risk_session.__post_init__()
        if not isinstance(initial_accounting_state, AccountingState):
            raise ValueError("initial_accounting_state must be AccountingState")
    for step in steps:
        risk_enabled = validate_risk_mode(initial_risk_session, step.risk_control)
        if risk_enabled:
            if step.market_state.symbol != initial_accounting_state.symbol:
                raise ValueError("Risk plan market and accounting symbols must agree")
            if instrument_constraints != execution_constraints.quote_constraints:
                raise ValueError("instrument constraints must match execution quote constraints")
            paper_exchange.validate_amount_step(step.market_state.symbol, execution_constraints.amount_step)

    current_accounting_state = initial_accounting_state
    current_processed_fill_ids = initial_processed_fill_ids
    current_exchange_ms = initial_exchange_ms
    current_risk_session = initial_risk_session
    step_results: list[PaperClosedLoopStepResult] = []

    for step in steps:
        try:
            _validate_simulation_step(
                step=step,
                current_exchange_ms=current_exchange_ms,
            )
            _schedule_step_market_events(
                event_queue=event_queue,
                step=step,
                current_exchange_ms=current_exchange_ms,
            )
            risk_kwargs = (
                dict(risk_session=current_risk_session, risk_control=step.risk_control)
                if current_risk_session is not None else {}
            )
            step_result = run_paper_closed_loop_step(
                market_state=step.market_state,
                accounting_state=current_accounting_state,
                processed_fill_ids=current_processed_fill_ids,
                order_store=order_store,
                fee_schedule=fee_schedule,
                quote_config=quote_config,
                instrument_constraints=instrument_constraints,
                execution_constraints=execution_constraints,
                inventory_config=inventory_config,
                id_generator=id_generator,
                audit_trail=audit_trail,
                paper_exchange=paper_exchange,
                latency_config=latency_config,
                local_time_guard=local_time_guard,
                decision_id=step.decision_id,
                decision_processed_at_ms=step.decision_processed_at_ms,
                feedback_processed_at_ms=step.feedback_processed_at_ms,
                target_exchange_ms=step.target_exchange_ms,
                volatility_config=volatility_config,
                sizing_config=sizing_config,
                **risk_kwargs,
            )

            step_results.append(step_result)

            current_accounting_state = step_result.feedback_result.accounting_state
            current_processed_fill_ids = step_result.feedback_result.processed_fill_ids
            current_exchange_ms = step_result.feedback_result.advance_result.final_time_ms
            if current_risk_session is not None:
                if not isinstance(step_result.next_risk_session, RiskSessionState):
                    raise ValueError("Risk-enabled step must return next_risk_session")
                current_risk_session = step_result.next_risk_session
        except BaseException:
            paper_exchange.invalidate_run()
            raise

    try:
        return PaperSimulationResult(
            step_results=tuple(step_results),
            final_accounting_state=current_accounting_state,
            final_processed_fill_ids=current_processed_fill_ids,
            final_risk_session=current_risk_session,
        )
    except BaseException:
        if step_results:
            paper_exchange.invalidate_run()
        raise
