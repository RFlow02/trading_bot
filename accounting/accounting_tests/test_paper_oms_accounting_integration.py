from decimal import Decimal

from accounting.accounting_files.accounting_engine import (
    apply_execution_result,
)
from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)

from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.execution_response_handler import (
    apply_execution_response_with_audit,
)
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
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
)

from quote_engine.quote_files.quote_engine import InstrumentConstraints


D = Decimal

SYMBOL = "BTC/USDT"

LATENCY = PaperLatencyConfig(
    place_arrival_ms=40,
    place_ack_ms=70,
    cancel_arrival_ms=30,
    cancel_effective_ms=60,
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

    clock = SimulatedClock(
        start_time_ms=1000,
    )

    event_queue = EventQueue()

    paper = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: constraints,
        },
        execution_session_id="accounting-integration-session",
    )

    store = OrderStore()

    id_generator = ClientOrderIdGenerator(
        prefix="accounting-integration",
    )

    audit_trail = AuditTrail()

    local_time_guard = LocalTimeGuard()

    accounting_state = AccountingState(
        symbol=SYMBOL,
        base_quantity=D("0"),
        quote_quantity=D("1000"),
        average_cost=None,
        realized_pnl=D("0"),
        fees_paid_quote=D("0"),
    )

    fee_schedule = FeeSchedule(
        maker_rate=D("0.001"),
        taker_rate=D("0.002"),
    )

    return (
        clock,
        event_queue,
        paper,
        store,
        id_generator,
        audit_trail,
        local_time_guard,
        accounting_state,
        fee_schedule,
    )


def desired_bid(
    price: float,
    quantity: float,
) -> DesiredOrderSet:
    return DesiredOrderSet(
        symbol=SYMBOL,
        orders=(
            DesiredOrder(
                symbol=SYMBOL,
                side="BID",
                price=price,
                quantity=quantity,
            ),
        ),
    )


def test_paper_fill_flows_through_oms_into_accounting_exactly_once():
    (
        clock,
        event_queue,
        paper,
        store,
        id_generator,
        audit_trail,
        local_time_guard,
        accounting_state,
        fee_schedule,
    ) = make_context()

    processed_fill_ids = frozenset()

    # --------------------------------------------------------------
    # 1. OMS creates a BID @ 100 for 1.0 BTC.
    # --------------------------------------------------------------

    local_time_guard.accept(5000)

    cycle = run_oms_cycle(
        desired=desired_bid(
            price=100.0,
            quantity=1.0,
        ),
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="accounting-decision-001",
        processed_at_ms=5000,
    )

    assert len(cycle.prepared_commands) == 1

    place = cycle.prepared_commands[0]

    assert place.order.side == "BID"
    assert place.order.price == 100.0
    assert place.order.original_quantity == 1.0
    assert place.order.status is OrderStatus.PENDING_NEW

    # --------------------------------------------------------------
    # 2. Route the OMS command into Paper.
    # --------------------------------------------------------------

    route_prepared_command(
        prepared_command=place,
        exchange=paper,
        latency_config=LATENCY,
    )

    # Paper order arrives at 1040.
    #
    # Tell Paper that there is zero queue ahead at this price,
    # then send an aggressive SELL for 0.4 BTC at 1050.
    #
    # The fill therefore happens before the ACK at 1070.
    # --------------------------------------------------------------

    book_update = BookLevelUpdate(
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        displayed_quantity=0.0,
        exchange_timestamp_ms=1010,
    )

    event_queue.schedule(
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
        quantity=0.4,
        exchange_timestamp_ms=1050,
        trade_id="accounting-integration-trade-001",
    )

    event_queue.schedule(
        scheduled_at_ms=1050,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=trade,
    )

    # --------------------------------------------------------------
    # 3. Paper generates the real fill.
    # --------------------------------------------------------------

    paper_result = paper.advance_to(1050)

    assert len(paper_result.execution_responses) == 1

    fill_response = paper_result.execution_responses[0]

    assert (
        fill_response.response_type
        is ExecutionResponseType.FILL_RECEIVED
    )

    assert fill_response.fill_quantity == 0.4
    assert fill_response.fill_price == 100.0

    assert fill_response.fill_id == (
        "paper:accounting-integration-session:"
        "fill-00000001"
    )

    # --------------------------------------------------------------
    # 4. Remap Paper exchange report onto the local OMS clock.
    # --------------------------------------------------------------

    local_fill = local_time_guard.remap(
        fill_response,
        local_processed_at_ms=5001,
    )

    # --------------------------------------------------------------
    # 5. OMS consumes the fill.
    #
    # Because this fill has never been seen before:
    # applied_fill must be exposed to Accounting.
    # --------------------------------------------------------------

    oms_result = apply_execution_response_with_audit(
        response=local_fill,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="accounting-decision-001",
    )

    processed_fill_ids = oms_result.processed_fill_ids

    assert oms_result.applied_fill is not None

    assert oms_result.applied_fill.fill_id == (
        fill_response.fill_id
    )

    assert processed_fill_ids == frozenset(
        {
            fill_response.fill_id,
        }
    )

    order_after_fill = store.get_by_client_id(
        place.order.client_order_id,
    )

    assert order_after_fill is not None
    assert order_after_fill.status is OrderStatus.PARTIAL
    assert order_after_fill.filled_quantity == 0.4
    assert order_after_fill.remaining_quantity == 0.6

    # --------------------------------------------------------------
    # 6. Accounting consumes only the OMS-approved applied_fill.
    #
    # Fill:
    #     0.4 BTC @ 100 = 40 USDT
    #
    # Maker fee:
    #     40 * 0.001 = 0.04 USDT
    #
    # Expected:
    #     base = 0.4
    #     quote = 1000 - 40 - 0.04 = 959.96
    #     average cost = 40.04 / 0.4 = 100.10
    # --------------------------------------------------------------

    accounting_after_fill = apply_execution_result(
        accounting_state,
        oms_result,
        fee_schedule,
    )

    assert accounting_after_fill.base_quantity == D("0.4")
    assert accounting_after_fill.quote_quantity == D("959.96")

    assert accounting_after_fill.average_cost == D(
        "100.10"
    )

    assert accounting_after_fill.realized_pnl == D("0")

    assert accounting_after_fill.fees_paid_quote == D(
        "0.04"
    )

    # --------------------------------------------------------------
    # 7. Deliver the exact same fill report again.
    #
    # OMS must recognize fill_id as already processed.
    # --------------------------------------------------------------

    duplicate_oms_result = (
        apply_execution_response_with_audit(
            response=local_fill,
            store=store,
            processed_fill_ids=processed_fill_ids,
            audit_trail=audit_trail,
            decision_id="accounting-decision-001",
        )
    )

    assert duplicate_oms_result.applied_fill is None

    assert (
        duplicate_oms_result.processed_fill_ids
        == processed_fill_ids
    )

    # --------------------------------------------------------------
    # 8. Accounting sees applied_fill=None.
    #
    # Therefore the duplicate report must be a strict no-op:
    # no second inventory change,
    # no second fee,
    # no second economic effect.
    # --------------------------------------------------------------

    accounting_after_duplicate = apply_execution_result(
        accounting_after_fill,
        duplicate_oms_result,
        fee_schedule,
    )

    assert accounting_after_duplicate is accounting_after_fill

    assert accounting_after_duplicate.base_quantity == D(
        "0.4"
    )

    assert accounting_after_duplicate.quote_quantity == D(
        "959.96"
    )

    assert accounting_after_duplicate.average_cost == D(
        "100.10"
    )

    assert accounting_after_duplicate.realized_pnl == D("0")

    assert accounting_after_duplicate.fees_paid_quote == D(
        "0.04"
    )

    # --------------------------------------------------------------
    # 9. Paper later emits the ACK.
    #
    # Fill-before-ACK is valid.
    # The late ACK must not generate any accounting event.
    # --------------------------------------------------------------

    ack_result = paper.advance_to(1070)

    assert len(ack_result.execution_responses) == 1

    ack_response = ack_result.execution_responses[0]

    assert (
        ack_response.response_type
        is ExecutionResponseType.ORDER_ACCEPTED
    )

    local_ack = local_time_guard.remap(
        ack_response,
        local_processed_at_ms=5002,
    )

    ack_oms_result = apply_execution_response_with_audit(
        response=local_ack,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="accounting-decision-001",
    )

    assert ack_oms_result.applied_fill is None

    accounting_after_ack = apply_execution_result(
        accounting_after_duplicate,
        ack_oms_result,
        fee_schedule,
    )

    assert accounting_after_ack is accounting_after_duplicate

    # --------------------------------------------------------------
    # 10. Final cross-layer invariants.
    # --------------------------------------------------------------

    final_order = store.get_by_client_id(
        place.order.client_order_id,
    )

    assert final_order is not None

    assert final_order.status is OrderStatus.PARTIAL
    assert final_order.filled_quantity == 0.4
    assert final_order.remaining_quantity == 0.6

    assert accounting_after_ack.base_quantity == D("0.4")
    assert accounting_after_ack.quote_quantity == D("959.96")
    assert accounting_after_ack.average_cost == D("100.10")
    assert accounting_after_ack.realized_pnl == D("0")
    assert accounting_after_ack.fees_paid_quote == D("0.04")