from decimal import Decimal

import pytest

from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from integration.integration_files.paper_feedback_cycle import (
    run_paper_feedback_cycle,
)
from oms.oms_files.audit_trail import AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import (
    DesiredOrder,
    DesiredOrderSet,
    ExecutionConstraints,
)
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
    create_paper_exchange,
    route_prepared_command,
)
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
)
from quote_engine.quote_files.quote_engine import InstrumentConstraints

SYMBOL = "BTC/USDT"

LATENCY = PaperLatencyConfig(
    place_arrival_ms=40,
    place_ack_ms=70,
    cancel_arrival_ms=30,
    cancel_effective_ms=60,
)


def make_fee_schedule() -> FeeSchedule:
    return FeeSchedule(
        maker_rate=Decimal("0.001"),
        taker_rate=Decimal("0.002"),
    )


def make_accounting_state(
    quote: str = "1000",
) -> AccountingState:
    return AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("0"),
        quote_quantity=Decimal(quote),
        average_cost=None,
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )


def make_context():
    constraints = ExecutionConstraints(
        quote_constraints=InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=0.0,
        ),
        amount_step=0.1,
        minimum_amount=0.0,
    )

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: constraints,
        },
        execution_session_id="feedback-test",
    )

    order_store = OrderStore()
    id_generator = ClientOrderIdGenerator("feedback")
    audit_trail = AuditTrail()
    local_time_guard = LocalTimeGuard()

    return (
        clock,
        event_queue,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )


def route_bid_place(
    paper_exchange: PaperExchange,
    order_store: OrderStore,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    local_time_guard: LocalTimeGuard,
):
    _ = local_time_guard.accept(5000)

    desired = DesiredOrderSet(
        symbol=SYMBOL,
        orders=(
            DesiredOrder(
                symbol=SYMBOL,
                side="BID",
                price=100.0,
                quantity=1.0,
            ),
        ),
    )

    cycle = run_oms_cycle(
        desired=desired,
        store=order_store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-1",
        processed_at_ms=5000,
    )

    assert len(cycle.prepared_commands) == 1

    prepared = cycle.prepared_commands[0]

    _ = route_prepared_command(
        prepared_command=prepared,
        exchange=paper_exchange,
        latency_config=LATENCY,
    )

    return prepared


def schedule_bid_fill(
    clock: SimulatedClock,
    event_queue: EventQueue,
    quantity: float = 0.4,
):
    book_update = BookLevelUpdate(
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        displayed_quantity=0.0,
        exchange_timestamp_ms=1010,
    )

    _ = event_queue.schedule(
        scheduled_at_ms=1010,
        event_type=PaperEventType.BOOK_UPDATE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        book_update=book_update,
    )

    trade = AggressiveTradeEvent(
        symbol=SYMBOL,
        taker_side="SELL",
        price=100.0,
        quantity=quantity,
        exchange_timestamp_ms=1050,
        trade_id="feedback-fill-trade",
    )

    _ = event_queue.schedule(
        scheduled_at_ms=1050,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=trade,
    )


def test_feedback_cycle_with_no_responses_preserves_local_state():
    (
        clock,
        _,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    prepared = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )

    accounting_state = make_accounting_state()

    result = run_paper_feedback_cycle(
        paper_exchange=paper_exchange,
        target_exchange_ms=1030,
        local_processed_at_ms=5001,
        local_time_guard=local_time_guard,
        order_store=order_store,
        processed_fill_ids=frozenset(),
        audit_trail=audit_trail,
        accounting_state=accounting_state,
        fee_schedule=make_fee_schedule(),
    )

    assert result.advance_result.final_time_ms == 1030
    assert result.advance_result.execution_responses == ()
    assert result.remapped_responses == ()
    assert result.apply_results == ()
    assert result.accounting_state == accounting_state
    assert result.processed_fill_ids == frozenset()

    order = order_store.get_by_client_id(
        prepared.order.client_order_id,
    )

    assert order is not None
    assert order.status is OrderStatus.PENDING_NEW
    assert clock.now_ms() == 1030
    assert paper_exchange.failed is False


def test_feedback_cycle_applies_ack_to_oms_without_changing_accounting():
    (
        clock,
        _,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    prepared = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )

    accounting_state = make_accounting_state()

    result = run_paper_feedback_cycle(
        paper_exchange=paper_exchange,
        target_exchange_ms=1070,
        local_processed_at_ms=5001,
        local_time_guard=local_time_guard,
        order_store=order_store,
        processed_fill_ids=frozenset(),
        audit_trail=audit_trail,
        accounting_state=accounting_state,
        fee_schedule=make_fee_schedule(),
    )

    assert len(result.remapped_responses) == 1
    assert len(result.apply_results) == 1

    response = result.remapped_responses[0]
    apply_result = result.apply_results[0]

    assert response.response_type is ExecutionResponseType.ORDER_ACCEPTED
    assert response.processed_at_ms == 5001

    assert apply_result.order.status is OrderStatus.OPEN
    assert apply_result.applied_fill is None

    stored_order = order_store.get_by_client_id(
        prepared.order.client_order_id,
    )

    assert stored_order is not None
    assert stored_order.status is OrderStatus.OPEN
    assert stored_order.exchange_order_id is not None

    assert result.accounting_state == accounting_state
    assert result.processed_fill_ids == frozenset()
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


    response_entry, order_entry = audit_trail.entries()[-2:]
    assert response_entry.event_type is AuditEventType.EXECUTION_RESPONSE_RECEIVED
    assert order_entry.event_type is AuditEventType.ORDER_STATE_UPDATED
    assert response_entry.decision_id == "decision-1"
    assert order_entry.decision_id == "decision-1"


def test_feedback_cycle_applies_fill_once_then_late_ack_without_double_accounting():
    (
        clock,
        event_queue,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    prepared = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )

    schedule_bid_fill(
        clock,
        event_queue,
        quantity=0.4,
    )

    result = run_paper_feedback_cycle(
        paper_exchange=paper_exchange,
        target_exchange_ms=1070,
        local_processed_at_ms=5001,
        local_time_guard=local_time_guard,
        order_store=order_store,
        processed_fill_ids=frozenset(),
        audit_trail=audit_trail,
        accounting_state=make_accounting_state(),
        fee_schedule=make_fee_schedule(),
    )

    assert len(result.remapped_responses) == 2
    assert len(result.apply_results) == 2

    fill_response = result.remapped_responses[0]
    ack_response = result.remapped_responses[1]

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert ack_response.response_type is ExecutionResponseType.ORDER_ACCEPTED

    assert fill_response.processed_at_ms == 5001
    assert ack_response.processed_at_ms == 5001

    fill_result = result.apply_results[0]
    ack_result = result.apply_results[1]

    assert fill_result.applied_fill is not None
    assert ack_result.applied_fill is None

    assert result.processed_fill_ids == frozenset(
        {fill_response.fill_id}
    )

    order = order_store.get_by_client_id(
        prepared.order.client_order_id,
    )

    assert order is not None
    assert order.status is OrderStatus.PARTIAL
    assert order.filled_quantity == 0.4
    assert order.remaining_quantity == 0.6

    assert result.accounting_state.base_quantity == Decimal("0.4")
    assert result.accounting_state.quote_quantity == Decimal("959.9600")
    assert result.accounting_state.average_cost == Decimal("100.100")
    assert result.accounting_state.fees_paid_quote == Decimal("0.0400")
    assert result.accounting_state.realized_pnl == Decimal("0")

    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


def test_local_time_failure_happens_before_paper_advance():
    (
        clock,
        _,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    _ = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )

    with pytest.raises(
        ValueError,
        match="earlier than the last accepted",
    ):
        _ = run_paper_feedback_cycle(
            paper_exchange=paper_exchange,
            target_exchange_ms=1070,
            local_processed_at_ms=4999,
            local_time_guard=local_time_guard,
            order_store=order_store,
            processed_fill_ids=frozenset(),
            audit_trail=audit_trail,
            accounting_state=make_accounting_state(),
            fee_schedule=make_fee_schedule(),
        )

    assert clock.now_ms() == 1000
    assert paper_exchange.failed is False


def test_response_application_failure_invalidates_paper_run():
    (
        clock,
        _,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    prepared = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )

    with pytest.raises(
        ValueError,
        match="client_order_id does not exist in store",
    ):
        _ = run_paper_feedback_cycle(
            paper_exchange=paper_exchange,
            target_exchange_ms=1070,
            local_processed_at_ms=5001,
            local_time_guard=local_time_guard,
            order_store=OrderStore(),
            processed_fill_ids=frozenset(),
            audit_trail=audit_trail,
            accounting_state=make_accounting_state(),
            fee_schedule=make_fee_schedule(),
        )

    assert clock.now_ms() == 1070
    assert paper_exchange.failed is True

    response_entry = audit_trail.entries()[-1]
    assert response_entry.event_type is AuditEventType.EXECUTION_RESPONSE_RECEIVED
    assert response_entry.decision_id == "decision-1"
    assert response_entry.execution_response is not None
    assert response_entry.execution_response.client_order_id == prepared.order.client_order_id

    with pytest.raises(RuntimeError, match="run is invalid"):
        _ = paper_exchange.advance_to(1080)


def test_accounting_failure_after_fill_invalidates_paper_run():
    (
        clock,
        event_queue,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    prepared = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )

    schedule_bid_fill(
        clock,
        event_queue,
        quantity=0.4,
    )

    with pytest.raises(
        ValueError,
        match="insufficient quote balance",
    ):
        _ = run_paper_feedback_cycle(
            paper_exchange=paper_exchange,
            target_exchange_ms=1050,
            local_processed_at_ms=5001,
            local_time_guard=local_time_guard,
            order_store=order_store,
            processed_fill_ids=frozenset(),
            audit_trail=audit_trail,
            accounting_state=make_accounting_state(
                quote="1",
            ),
            fee_schedule=make_fee_schedule(),
        )

    order = order_store.get_by_client_id(
        prepared.order.client_order_id,
    )

    assert order is not None
    assert order.status is OrderStatus.PARTIAL
    assert order.filled_quantity == 0.4

    assert paper_exchange.failed is True
    assert clock.now_ms() == 1050

    with pytest.raises(RuntimeError, match="run is invalid"):
        _ = paper_exchange.advance_to(1070)


def test_later_accounting_failure_preserves_partial_feedback_and_invalidates_context():
    (
        clock,
        event_queue,
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    prepared = route_bid_place(
        paper_exchange,
        order_store,
        id_generator,
        audit_trail,
        local_time_guard,
    )
    schedule_bid_fill(clock, event_queue, quantity=0.4)
    _ = event_queue.schedule(
        scheduled_at_ms=1060,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=AggressiveTradeEvent(
            symbol=SYMBOL,
            taker_side="SELL",
            price=100.0,
            quantity=0.2,
            exchange_timestamp_ms=1060,
            trade_id="feedback-second-fill-trade",
        ),
    )

    # The first fill costs 40.04; the second costs 20.02, exceeding the remainder.
    accounting_state = make_accounting_state(quote="50")
    initial_audit_count = len(audit_trail.entries())

    with pytest.raises(ValueError, match="^insufficient quote balance for BID fill$"):
        _ = run_paper_feedback_cycle(
            paper_exchange=paper_exchange,
            target_exchange_ms=1060,
            local_processed_at_ms=5001,
            local_time_guard=local_time_guard,
            order_store=order_store,
            processed_fill_ids=frozenset(),
            audit_trail=audit_trail,
            accounting_state=accounting_state,
            fee_schedule=make_fee_schedule(),
        )

    entries = audit_trail.entries()[initial_audit_count:]
    assert len(entries) == 4
    first_response = entries[0].execution_response
    first_order_update = entries[1].order_state
    later_response = entries[2].execution_response
    later_order_update = entries[3].order_state
    assert first_response is not None
    assert first_order_update is not None
    assert later_response is not None
    assert later_order_update is not None
    assert first_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert later_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert first_response.fill_quantity == 0.4
    assert later_response.fill_quantity == 0.2
    assert first_response.exchange_timestamp_ms == 1050
    assert later_response.exchange_timestamp_ms == 1060
    assert first_order_update.status is OrderStatus.PARTIAL
    assert first_order_update.filled_quantity == 0.4
    # Reaching the second OMS update means the first response completed accounting.
    assert later_order_update.filled_quantity == 0.6
    assert order_store.get_by_client_id(prepared.order.client_order_id) == later_order_update

    paper_order = paper_exchange.get_order(prepared.order.client_order_id)
    assert paper_order is not None
    assert paper_order.filled_quantity == 0.6
    assert clock.now_ms() == 1060
    assert local_time_guard.last_local_ms == 5001
    assert paper_exchange.failed is True
    # Local immutable accounting replacements are not returned when the cycle raises.
    assert accounting_state.base_quantity == Decimal("0")
    assert accounting_state.quote_quantity == Decimal("50")

    with pytest.raises(RuntimeError, match="run is invalid"):
        _ = paper_exchange.advance_to(1070)
    with pytest.raises(RuntimeError, match="run is invalid"):
        _ = route_prepared_command(prepared, paper_exchange, LATENCY)
    assert clock.now_ms() == 1060


def test_unmatched_response_invalidates_paper_run():
    (
        clock,
        _,
        paper_exchange,
        order_store,
        _,
        audit_trail,
        local_time_guard,
    ) = make_context()

    _ = paper_exchange.submit_place(
        client_order_id="orphan-order",
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        quantity=1.0,
        arrival_latency_ms=40,
        ack_latency_ms=70,
    )

    with pytest.raises(
        ValueError,
        match="no matching prepared command for execution response",
    ):
        _ = run_paper_feedback_cycle(
            paper_exchange=paper_exchange,
            target_exchange_ms=1070,
            local_processed_at_ms=5001,
            local_time_guard=local_time_guard,
            order_store=order_store,
            processed_fill_ids=frozenset(),
            audit_trail=audit_trail,
            accounting_state=make_accounting_state(),
            fee_schedule=make_fee_schedule(),
        )

    assert audit_trail.entries() == ()
    assert clock.now_ms() == 1070
    assert local_time_guard.last_local_ms == 5001
    assert paper_exchange.failed is True
    with pytest.raises(RuntimeError, match="run is invalid"):
        _ = paper_exchange.advance_to(1080)
