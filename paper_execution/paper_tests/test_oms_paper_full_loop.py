from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet, ExecutionConstraints
from oms.oms_files.order_store import OrderStore

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
    create_paper_exchange,
    route_prepared_command,
)

from quote_engine.quote_files.quote_engine import InstrumentConstraints

from oms.oms_files.action_planner import CommandType, PlanStatus
from oms.oms_files.audit_trail import AuditEventType
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.order_models import OrderStatus

from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
    PaperOrderStatus,
)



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

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: constraints,
        },
        execution_session_id="full-loop-session",
    )

    store = OrderStore()

    id_generator = ClientOrderIdGenerator(
        prefix="full-loop",
    )

    audit_trail = AuditTrail()
    local_time_guard = LocalTimeGuard()

    return (
        clock,
        event_queue,
        paper,
        store,
        id_generator,
        audit_trail,
        local_time_guard,
    )


def desired_bid(price: float, quantity: float = 1.0):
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


def test_full_loop_place_replace_cancel_and_new_place():
    (
        clock,
        event_queue,
        paper,
        store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    processed_fill_ids = frozenset()

    # ------------------------------------------------------------------
    # 1. Desired BID @100 -> OMS prepares PLACE
    # ------------------------------------------------------------------

    local_time_guard.accept(5000)

    first_cycle = run_oms_cycle(
        desired=desired_bid(100.0),
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-001",
        processed_at_ms=5000,
    )

    assert len(first_cycle.prepared_commands) == 1

    first_place = first_cycle.prepared_commands[0]

    assert first_place.command.command_type is CommandType.PLACE
    assert first_place.order.client_order_id == "full-loop-00000001"
    assert first_place.order.price == 100.0
    assert first_place.order.original_quantity == 1.0
    assert first_place.order.status is OrderStatus.PENDING_NEW

    route_prepared_command(
        prepared_command=first_place,
        exchange=paper,
        latency_config=LATENCY,
    )

    paper_order = paper.get_order(
        first_place.order.client_order_id,
    )

    assert paper_order is not None
    assert paper_order.price == 100.0
    assert paper_order.quantity == 1.0
    assert paper_order.status is PaperOrderStatus.PENDING_ARRIVAL

    # Arrival @1040, ACK @1070.
    paper_result = paper.advance_to(1070)

    assert len(paper_result.execution_responses) == 1

    ack_response = paper_result.execution_responses[0]

    assert ack_response.response_type is ExecutionResponseType.ORDER_ACCEPTED
    assert ack_response.exchange_timestamp_ms is None

    local_ack = local_time_guard.remap(
        ack_response,
        local_processed_at_ms=5001,
    )

    applied = apply_execution_response_with_audit(
        response=local_ack,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-001",
    )

    processed_fill_ids = applied.processed_fill_ids

    first_open = store.get_by_client_id(
        first_place.order.client_order_id,
    )

    current_paper_order = paper.get_order(
    first_place.order.client_order_id,
)

    assert first_open.status is OrderStatus.OPEN
    assert current_paper_order is not None
    assert current_paper_order.exchange_order_id is not None
    assert first_open.exchange_order_id == current_paper_order.exchange_order_id
    assert first_open.updated_at_ms == 5001
    assert first_open.last_exchange_event_ms is None
    assert processed_fill_ids == frozenset()

    # ------------------------------------------------------------------
    # 2. Desired changes to BID @101 -> cancel-first replacement
    # ------------------------------------------------------------------

    local_time_guard.accept(5002)

    replace_cycle = run_oms_cycle(
        desired=desired_bid(101.0),
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-002",
        processed_at_ms=5002,
    )

    assert len(replace_cycle.planned_actions) == 1

    replacement_plan = replace_cycle.planned_actions[0]

    assert replacement_plan.action.action_type is ActionType.REPLACE
    assert replacement_plan.plan.status is PlanStatus.READY

    # REPLACE currently means CANCEL first.
    assert len(replace_cycle.prepared_commands) == 1

    cancel_command = replace_cycle.prepared_commands[0]

    assert cancel_command.command.command_type is CommandType.CANCEL
    assert cancel_command.order.client_order_id == first_place.order.client_order_id
    assert cancel_command.order.cancel_pending is True

    # Critically: no replacement PLACE has been created yet.
    assert id_generator.next_sequence == 2

    route_prepared_command(
        prepared_command=cancel_command,
        exchange=paper,
        latency_config=LATENCY,
    )

    # Paper was at 1070:
    # cancel arrival @1100
    # cancel effective @1130
    cancel_result = paper.advance_to(1130)

    assert len(cancel_result.execution_responses) == 1

    cancel_response = cancel_result.execution_responses[0]

    assert cancel_response.response_type is ExecutionResponseType.CANCEL_CONFIRMED
    assert cancel_response.exchange_timestamp_ms is None

    local_cancel = local_time_guard.remap(
        cancel_response,
        local_processed_at_ms=5003,
    )

    cancelled = apply_execution_response_with_audit(
        response=local_cancel,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-002",
    )

    processed_fill_ids = cancelled.processed_fill_ids

    old_order = store.get_by_client_id(
        first_place.order.client_order_id,
    )

    assert old_order.status is OrderStatus.CANCELLED
    assert old_order.cancel_pending is False
    assert old_order.price == 100.0

    assert (
        paper.get_order(first_place.order.client_order_id).status
        is PaperOrderStatus.REMOVED
    )

    # ------------------------------------------------------------------
    # 3. Old order is gone -> next OMS cycle may finally PLACE @101
    # ------------------------------------------------------------------

    local_time_guard.accept(5004)

    second_place_cycle = run_oms_cycle(
        desired=desired_bid(101.0),
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-003",
        processed_at_ms=5004,
    )

    assert len(second_place_cycle.prepared_commands) == 1

    second_place = second_place_cycle.prepared_commands[0]

    assert second_place.command.command_type is CommandType.PLACE
    assert second_place.order.client_order_id == "full-loop-00000002"
    assert second_place.order.price == 101.0
    assert second_place.order.original_quantity == 1.0
    assert second_place.order.status is OrderStatus.PENDING_NEW

    route_prepared_command(
        prepared_command=second_place,
        exchange=paper,
        latency_config=LATENCY,
    )

    # Paper clock was 1130 -> arrival 1170 -> ACK 1200.
    second_paper_result = paper.advance_to(1200)

    assert len(second_paper_result.execution_responses) == 1

    second_ack = second_paper_result.execution_responses[0]

    assert second_ack.response_type is ExecutionResponseType.ORDER_ACCEPTED

    local_second_ack = local_time_guard.remap(
        second_ack,
        local_processed_at_ms=5005,
    )

    applied_second = apply_execution_response_with_audit(
        response=local_second_ack,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-003",
    )

    processed_fill_ids = applied_second.processed_fill_ids

    new_order = store.get_by_client_id(
        second_place.order.client_order_id,
    )

    assert old_order.status is OrderStatus.CANCELLED
    assert new_order.status is OrderStatus.OPEN

    assert old_order.price == 100.0
    assert new_order.price == 101.0

    assert old_order.client_order_id != new_order.client_order_id
    assert old_order.exchange_order_id != new_order.exchange_order_id

    assert store.active_orders(SYMBOL) == (new_order,)
    assert processed_fill_ids == frozenset()


def test_full_loop_fill_before_ack_feeds_back_into_next_oms_cycle():
    (
        clock,
        event_queue,
        paper,
        store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    processed_fill_ids = frozenset()

    desired = desired_bid(
        price=100.0,
        quantity=1.0,
    )

    # ------------------------------------------------------------------
    # 1. OMS prepares PLACE.
    # ------------------------------------------------------------------

    local_time_guard.accept(5000)

    cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-fill",
        processed_at_ms=5000,
    )

    assert len(cycle.prepared_commands) == 1

    place = cycle.prepared_commands[0]

    route_prepared_command(
        prepared_command=place,
        exchange=paper,
        latency_config=LATENCY,
    )

    # ------------------------------------------------------------------
    # 2. Make queue knowledge explicit.
    #
    # Book says the level is empty at 1010.
    # Order arrives at 1040.
    # Aggressive SELL hits our BID at 1050.
    # ACK is only at 1070.
    # ------------------------------------------------------------------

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
        trade_id="trade-fill-before-ack",
    )

    event_queue.schedule(
        scheduled_at_ms=1050,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=trade,
    )

    # ------------------------------------------------------------------
    # 3. Advance only to fill, not ACK.
    # ------------------------------------------------------------------

    fill_result = paper.advance_to(1050)

    assert len(fill_result.execution_responses) == 1

    fill_response = fill_result.execution_responses[0]

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert fill_response.fill_quantity == 0.4
    assert fill_response.fill_price == 100.0
    assert fill_response.exchange_timestamp_ms == 1050

    local_fill = local_time_guard.remap(
        fill_response,
        local_processed_at_ms=5001,
    )

    applied_fill = apply_execution_response_with_audit(
        response=local_fill,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-fill",
    )

    processed_fill_ids = applied_fill.processed_fill_ids

    partial = store.get_by_client_id(
        place.order.client_order_id,
    )

    # Fill-before-ACK proves that the exchange accepted the order.
    assert partial.status is OrderStatus.PARTIAL
    assert partial.exchange_order_id == fill_response.exchange_order_id
    assert partial.filled_quantity == 0.4
    assert partial.remaining_quantity == 0.6
    assert partial.last_exchange_event_ms == 1050

    assert processed_fill_ids == frozenset(
        {fill_response.fill_id}
    )

    paper_order = paper.get_order(
        place.order.client_order_id,
    )

    assert paper_order.status is PaperOrderStatus.RESTING
    assert paper_order.filled_quantity == 0.4

    # ------------------------------------------------------------------
    # 4. Late ACK must be idempotent.
    # ------------------------------------------------------------------

    ack_result = paper.advance_to(1070)

    assert len(ack_result.execution_responses) == 1

    ack_response = ack_result.execution_responses[0]

    assert ack_response.response_type is ExecutionResponseType.ORDER_ACCEPTED
    assert ack_response.exchange_timestamp_ms is None

    local_ack = local_time_guard.remap(
        ack_response,
        local_processed_at_ms=5002,
    )

    applied_ack = apply_execution_response_with_audit(
        response=local_ack,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-fill",
    )

    processed_fill_ids = applied_ack.processed_fill_ids

    after_ack = store.get_by_client_id(
        place.order.client_order_id,
    )

    assert after_ack.status is OrderStatus.PARTIAL
    assert after_ack.filled_quantity == 0.4
    assert after_ack.exchange_order_id == partial.exchange_order_id
    assert after_ack.last_exchange_event_ms == 1050

    assert processed_fill_ids == frozenset(
        {fill_response.fill_id}
    )

    # ------------------------------------------------------------------
    # 5. Feedback loop:
    # same desired quantity should KEEP the partially filled order.
    #
    # Original order was 1.0 and still covers desired target 1.0.
    # We preserve its queue position instead of cancelling/replacing it.
    # ------------------------------------------------------------------

    local_time_guard.accept(5003)

    feedback_cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-feedback",
        processed_at_ms=5003,
    )

    assert len(feedback_cycle.planned_actions) == 1

    feedback_action = feedback_cycle.planned_actions[0]

    assert feedback_action.action.action_type is ActionType.KEEP
    assert feedback_action.plan.status is PlanStatus.NOOP
    assert feedback_action.plan.reason == "desired_matches_actual"

    assert feedback_cycle.prepared_commands == ()

    # No extra ID was consumed, therefore no churn.
    assert id_generator.next_sequence == 2

    assert store.active_orders(SYMBOL) == (
        after_ack,
    )


def run_deterministic_fill_story():
    (
        clock,
        event_queue,
        paper,
        store,
        id_generator,
        audit_trail,
        local_time_guard,
    ) = make_context()

    processed_fill_ids = frozenset()
    response_trace = []
    command_trace = []

    desired = desired_bid(
        price=100.0,
        quantity=1.0,
    )

    local_time_guard.accept(5000)

    cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-001",
        processed_at_ms=5000,
    )

    place = cycle.prepared_commands[0]

    command_trace.append(
        (
            place.command.command_type.value,
            place.order.client_order_id,
            place.order.price,
            place.order.original_quantity,
        )
    )

    route_prepared_command(
        prepared_command=place,
        exchange=paper,
        latency_config=LATENCY,
    )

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
        trade_id="deterministic-trade",
    )

    event_queue.schedule(
        scheduled_at_ms=1050,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=trade,
    )

    fill_response = paper.advance_to(
        1050
    ).execution_responses[0]

    local_fill = local_time_guard.remap(
        fill_response,
        5001,
    )

    response_trace.append(
        (
            local_fill.response_type.value,
            local_fill.client_order_id,
            local_fill.exchange_order_id,
            local_fill.processed_at_ms,
            local_fill.exchange_timestamp_ms,
            local_fill.fill_id,
            local_fill.fill_quantity,
            local_fill.fill_price,
        )
    )

    fill_apply = apply_execution_response_with_audit(
        response=local_fill,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-001",
    )

    processed_fill_ids = fill_apply.processed_fill_ids

    ack_response = paper.advance_to(
        1070
    ).execution_responses[0]

    local_ack = local_time_guard.remap(
        ack_response,
        5002,
    )

    response_trace.append(
        (
            local_ack.response_type.value,
            local_ack.client_order_id,
            local_ack.exchange_order_id,
            local_ack.processed_at_ms,
            local_ack.exchange_timestamp_ms,
            local_ack.fill_id,
            local_ack.fill_quantity,
            local_ack.fill_price,
        )
    )

    ack_apply = apply_execution_response_with_audit(
        response=local_ack,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision-001",
    )

    processed_fill_ids = ack_apply.processed_fill_ids

    local_time_guard.accept(5003)

    feedback = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision-002",
        processed_at_ms=5003,
    )

    final_order = store.get_by_client_id(
        place.order.client_order_id,
    )

    audit_trace = tuple(
        (
            entry.decision_id,
            entry.event_type.value,
            entry.recorded_at_ms,
        )
        for entry in audit_trail.entries()
    )

    final_snapshot = (
        final_order.client_order_id,
        final_order.exchange_order_id,
        final_order.symbol,
        final_order.side,
        final_order.price,
        final_order.original_quantity,
        final_order.filled_quantity,
        final_order.remaining_quantity,
        final_order.status.value,
        final_order.cancel_pending,
        final_order.created_at_ms,
        final_order.updated_at_ms,
        final_order.last_exchange_event_ms,
    )

    feedback_snapshot = tuple(
        (
            planned.action.action_type.value,
            planned.plan.status.value,
            planned.plan.reason,
        )
        for planned in feedback.planned_actions
    )

    return (
        tuple(command_trace),
        tuple(response_trace),
        tuple(sorted(processed_fill_ids)),
        final_snapshot,
        feedback_snapshot,
        audit_trace,
    )


def test_full_loop_is_deterministic_from_fresh_state():
    first = run_deterministic_fill_story()
    second = run_deterministic_fill_story()

    assert first == second

    (
        command_trace,
        response_trace,
        processed_fill_ids,
        final_snapshot,
        feedback_snapshot,
        audit_trace,
    ) = first

    assert command_trace == (
        (
            "PLACE",
            "full-loop-00000001",
            100.0,
            1.0,
        ),
    )

    assert len(response_trace) == 2
    assert response_trace[0][0] == "FILL_RECEIVED"
    assert response_trace[1][0] == "ORDER_ACCEPTED"

    assert processed_fill_ids == (
        "paper:full-loop-session:fill-00000001",
    )

    assert final_snapshot[6] == 0.4
    assert final_snapshot[7] == 0.6
    assert final_snapshot[8] == "PARTIAL"

    assert feedback_snapshot == (
        (
            "KEEP",
            "NOOP",
            "desired_matches_actual",
        ),
    )

    assert tuple(
        event_type
        for _, event_type, _ in audit_trace
    ) == (
        "ACTION_PLANNED",
        "COMMAND_PREPARED",
        "ORDER_STATE_UPDATED",
        "EXECUTION_RESPONSE_RECEIVED",
        "ORDER_STATE_UPDATED",
        "EXECUTION_RESPONSE_RECEIVED",
        "ORDER_STATE_UPDATED",
        "ACTION_PLANNED",
    )