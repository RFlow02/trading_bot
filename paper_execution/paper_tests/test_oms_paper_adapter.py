"""Deterministic adapter contracts, also runnable by the function-style runner."""

from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import (
    ClientOrderIdGenerator,
    PreparedCommand,
    prepare_cancel_command,
    prepare_place_command,
)
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
    create_paper_exchange,
    remap_execution_response,
    route_prepared_command,
)
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
    PaperOrderStatus,
)
from quote_engine.quote_files.quote_engine import InstrumentConstraints


SYMBOL = "BTC/USDT"
LATENCY = PaperLatencyConfig(40, 70, 30, 60)


def _exchange(amount_step=0.1):
    constraints = ExecutionConstraints(InstrumentConstraints(0.01, 0.0), amount_step, 0.0)
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()
    exchange = PaperExchange(clock, queue, amount_steps={SYMBOL: constraints.amount_step})
    return exchange, queue


def _place(side="BID", price=100.0, quantity=1.0, symbol=SYMBOL):
    store = OrderStore()
    command = ExecutionCommand(CommandType.PLACE, DesiredOrder(symbol, side, price, quantity), None)
    prepared = prepare_place_command(command, store, ClientOrderIdGenerator("adapter"), 5000)
    return prepared, store


def _apply(response, store, audit, local_ms, fill_ids=frozenset()):
    return apply_execution_response_with_audit(
        remap_execution_response(response, local_ms), store, fill_ids, audit, "adapter-test"
    )


def _open():
    exchange, queue = _exchange()
    prepared, store = _place()
    audit = AuditTrail()
    route_prepared_command(prepared, exchange, LATENCY)
    response, = exchange.advance_to(1070).execution_responses
    _apply(response, store, audit, 5001)
    return exchange, queue, prepared, store, audit


def _cancel(prepared, store):
    actual = store.get_by_client_id(prepared.order.client_order_id)
    return prepare_cancel_command(ExecutionCommand(CommandType.CANCEL, None, actual), store, 5002)


def _schedule_trade(queue, side, quantity, timestamp=1050, price=100.0):
    trade = AggressiveTradeEvent(
        SYMBOL, "SELL" if side == "BID" else "BUY", price, quantity, timestamp,
        trade_id=f"trade-{timestamp}",
    )
    queue.schedule(timestamp, PaperEventType.MARKET_TRADE, None, 1000, trade=trade)


def _schedule_empty_level(queue, side, timestamp=1010):
    level = BookLevelUpdate(SYMBOL, side, 100.0, 0.0, timestamp)
    queue.schedule(timestamp, PaperEventType.BOOK_UPDATE, None, 1000, book_update=level)


def test_latency_config_is_immutable_and_accepts_zero_equal_delays():
    config = PaperLatencyConfig(0, 0, 0, 0)
    with pytest.raises(FrozenInstanceError):
        config.place_ack_ms = 1
    assert PaperLatencyConfig(2, 2, 3, 3).cancel_effective_ms == 3


def test_latency_config_rejects_invalid_types_values_and_ordering():
    class IntSubclass(int):
        pass

    for name in asdict(LATENCY):
        for value in (None, True, False, -1, 1.0, "1", float("nan"), float("inf"), IntSubclass(1)):
            with pytest.raises(ValueError, match=name):
                replace(LATENCY, **{name: value})
    with pytest.raises(ValueError, match="place_ack_ms"):
        PaperLatencyConfig(2, 1, 0, 0)
    with pytest.raises(ValueError, match="cancel_effective_ms"):
        PaperLatencyConfig(0, 0, 2, 1)


def test_place_routing_preserves_exact_terms_and_submission_delays_on_both_sides():
    for side in ("BID", "ASK"):
        exchange, queue = _exchange(1e-15)
        prepared, _ = _place(side, price=0.0000000123456789, quantity=0.123456789012345)
        order = route_prepared_command(prepared, exchange, LATENCY)
        assert (order.client_order_id, order.symbol, order.side, order.price, order.quantity) == (
            prepared.order.client_order_id, SYMBOL, side,
            prepared.order.price, prepared.order.original_quantity,
        )
        assert order.status is PaperOrderStatus.PENDING_ARRIVAL
        assert order.submitted_at_ms == 1000
        result = exchange.advance_to(1070)
        assert [(event.event_type, event.scheduled_at_ms) for event in result.processed_events] == [
            (PaperEventType.PLACE_ARRIVAL, 1040), (PaperEventType.ORDER_ACK, 1070)
        ]
        assert len(result.execution_responses) == 1
        assert queue.peek_next() is None


def test_place_retry_schedules_no_duplicate_events_before_or_after_ack():
    exchange, queue = _exchange()
    prepared, _ = _place()
    first = route_prepared_command(prepared, exchange, LATENCY)
    assert route_prepared_command(prepared, exchange, LATENCY) is first
    arrival = exchange.advance_to(1040)
    assert len(arrival.processed_events) == 1
    assert route_prepared_command(prepared, exchange, LATENCY) is exchange.get_order(first.client_order_id)
    ack = exchange.advance_to(1070)
    assert len(ack.processed_events) == len(ack.execution_responses) == 1
    assert route_prepared_command(prepared, exchange, LATENCY) is exchange.get_order(first.client_order_id)
    assert queue.peek_next() is None
    assert exchange.advance_to(2000).execution_responses == ()


def test_existing_identical_paper_place_is_recognized_without_adapter_history():
    exchange, queue = _exchange()
    prepared, _ = _place()
    original = exchange.submit_place(prepared.order.client_order_id, SYMBOL, "BID", 100.0, 1.0, 40, 70)
    assert route_prepared_command(prepared, exchange, LATENCY) is original
    result = exchange.advance_to(1070)
    assert len(result.processed_events) == 2
    assert len(result.execution_responses) == 1
    assert queue.peek_next() is None
    # Paper itself still rejects duplicate submission.
    with pytest.raises(ValueError, match="already exists"):
        exchange.submit_place(original.client_order_id, SYMBOL, "BID", 100.0, 1.0, 40, 70)


def test_existing_client_id_with_any_different_immutable_term_is_rejected():
    exchange, queue = _exchange()
    prepared, _ = _place()
    original = route_prepared_command(prepared, exchange, LATENCY)
    for changes in ({"symbol": "ETH/USDT"}, {"side": "ASK"}, {"price": 100.00000000001}, {"quantity": 1.1}):
        conflict, _ = _place(**changes)
        with pytest.raises(ValueError, match="different immutable terms"):
            route_prepared_command(conflict, exchange, LATENCY)
        assert exchange.get_order(original.client_order_id) is original
    assert len(exchange.advance_to(1070).processed_events) == 2
    assert queue.peek_next() is None


def test_cancel_routes_prepared_snapshot_and_applies_confirmation_to_oms():
    exchange, queue, place, store, audit = _open()
    prepared = _cancel(place, store)
    assert not prepared.command.actual_order.cancel_pending
    assert prepared.order.cancel_pending  # Original intent legitimately predates preparation.
    order = route_prepared_command(prepared, exchange, LATENCY)
    assert order.status is PaperOrderStatus.CANCEL_PENDING
    assert order.cancel_submitted_at_ms == 1070
    result = exchange.advance_to(1130)
    assert [(event.event_type, event.scheduled_at_ms) for event in result.processed_events] == [
        (PaperEventType.CANCEL_ARRIVAL, 1100), (PaperEventType.CANCEL_EFFECTIVE, 1130)
    ]
    response, = result.execution_responses
    assert response.response_type is ExecutionResponseType.CANCEL_CONFIRMED
    assert remap_execution_response(response, 5003).exchange_timestamp_ms is None
    applied = _apply(response, store, audit, 5003)
    assert applied.order.status is OrderStatus.CANCELLED
    assert applied.order.last_exchange_event_ms is None
    assert queue.peek_next() is None


def test_cancel_retry_schedules_no_duplicate_events_including_after_completion():
    exchange, queue, place, store, _ = _open()
    prepared = _cancel(place, store)
    first = route_prepared_command(prepared, exchange, LATENCY)
    assert route_prepared_command(prepared, exchange, LATENCY) is first
    assert len(exchange.advance_to(1100).processed_events) == 1
    route_prepared_command(prepared, exchange, LATENCY)
    result = exchange.advance_to(1130)
    assert len(result.processed_events) == len(result.execution_responses) == 1
    current = exchange.get_order(first.client_order_id)
    assert route_prepared_command(prepared, exchange, LATENCY) is current
    assert route_prepared_command(place, exchange, LATENCY) is current
    assert queue.peek_next() is None
    assert exchange.advance_to(2000).execution_responses == ()


def test_cancel_for_missing_paper_order_propagates_paper_validation():
    _, _, place, store, _ = _open()
    prepared = _cancel(place, store)
    exchange, queue = _exchange()
    with pytest.raises(ValueError, match="client_order_id does not exist"):
        route_prepared_command(prepared, exchange, LATENCY)
    assert queue.peek_next() is None


def test_malformed_adapter_inputs_and_inconsistent_prepared_place_are_rejected():
    exchange, queue = _exchange()
    prepared, _ = _place()
    for invalid in (None, prepared.command, PreparedCommand(None, prepared.order), PreparedCommand(prepared.command, None)):
        with pytest.raises(ValueError):
            route_prepared_command(invalid, exchange, LATENCY)
    with pytest.raises(ValueError, match="exchange"):
        route_prepared_command(prepared, None, LATENCY)
    with pytest.raises(ValueError, match="latency_config"):
        route_prepared_command(prepared, exchange, None)
    mismatch = replace(prepared, order=replace(prepared.order, price=101.0))
    with pytest.raises(ValueError, match="prepared PLACE terms"):
        route_prepared_command(mismatch, exchange, LATENCY)
    assert queue.peek_next() is None
    assert exchange.get_order(prepared.order.client_order_id) is None


def test_cancel_rejects_inconsistent_prepared_identity_terms_and_exchange_id():
    exchange, queue, place, store, _ = _open()
    prepared = _cancel(place, store)
    for changes in ({"client_order_id": "other"}, {"price": 101.0}):
        mismatch = replace(prepared, order=replace(prepared.order, **changes))
        with pytest.raises(ValueError, match="prepared CANCEL identity/terms"):
            route_prepared_command(mismatch, exchange, LATENCY)
    wrong_exchange_id = replace(prepared, order=replace(prepared.order, exchange_order_id="other-exchange"))
    with pytest.raises(ValueError, match="exchange_order_id"):
        route_prepared_command(wrong_exchange_id, exchange, LATENCY)
    # A coherent OMS snapshot still must match the venue's immutable terms.
    other_place, other_store = _place(price=101.0)
    other_order = replace(other_place.order, status=OrderStatus.OPEN, exchange_order_id=prepared.order.exchange_order_id)
    other_store.update(other_order)
    with pytest.raises(ValueError, match="different immutable terms"):
        route_prepared_command(_cancel(other_place, other_store), exchange, LATENCY)
    assert exchange.get_order(place.order.client_order_id).cancel_submitted_at_ms is None
    assert queue.peek_next() is None


def test_non_fill_response_remapping_changes_only_local_time_and_preserves_none():
    for response_type in ExecutionResponseType:
        if response_type is ExecutionResponseType.FILL_RECEIVED:
            continue
        for exchange_time in (None, 1005):
            response = ExecutionResponse(response_type, "client", "exchange", 1070, exchange_time, reason="original")
            remapped = remap_execution_response(response, 0)
            assert remapped is not response
            assert asdict(remapped) == {**asdict(response), "processed_at_ms": 0}
            assert response.processed_at_ms == 1070


def test_fill_remapping_preserves_all_exchange_and_economic_fields():
    exchange, queue = _exchange()
    prepared, _ = _place()
    _schedule_empty_level(queue, "BID")
    _schedule_trade(queue, "BID", 0.4)
    route_prepared_command(prepared, exchange, LATENCY)
    response, = exchange.advance_to(1050).execution_responses
    remapped = remap_execution_response(response, 9000)
    assert response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert (remapped.exchange_timestamp_ms, remapped.fill_id, remapped.fill_quantity, remapped.fill_price) == (
        1050, response.fill_id, 0.4, 100.0
    )
    assert asdict(remapped) == {**asdict(response), "processed_at_ms": 9000}
    assert response.processed_at_ms == 1050


def test_remapping_rejects_invalid_response_and_non_builtin_local_time():
    response = ExecutionResponse(ExecutionResponseType.ORDER_ACCEPTED, "client", "exchange", 1)

    class IntSubclass(int):
        pass

    for value in (None, True, False, -1, 1.0, "1", float("nan"), float("inf"), IntSubclass(1)):
        with pytest.raises(ValueError, match="local_processed_at_ms"):
            remap_execution_response(response, value)
    with pytest.raises(ValueError, match="response"):
        remap_execution_response(None, 1)


def test_end_to_end_prepared_place_ack_opens_oms_without_inventing_exchange_time():
    exchange, _ = _exchange()
    prepared, store = _place()
    audit = AuditTrail()
    route_prepared_command(prepared, exchange, LATENCY)
    assert store.get_by_client_id(prepared.order.client_order_id).status is OrderStatus.PENDING_NEW
    assert exchange.advance_to(1040).execution_responses == ()
    response, = exchange.advance_to(1070).execution_responses
    result = _apply(response, store, audit, 5001)
    assert result.order is store.get_by_client_id(prepared.order.client_order_id)
    assert result.order.status is OrderStatus.OPEN
    assert result.order.exchange_order_id == exchange.get_order(prepared.order.client_order_id).exchange_order_id
    assert result.order.updated_at_ms == 5001
    assert result.order.last_exchange_event_ms is None
    received, updated = audit.entries()
    assert received.recorded_at_ms == updated.recorded_at_ms == 5001
    assert received.execution_response.exchange_timestamp_ms is None


def test_fill_before_ack_infers_acceptance_and_late_ack_is_idempotent_on_both_sides():
    for side in ("BID", "ASK"):
        for quantity, status in ((0.4, OrderStatus.PARTIAL), (1.0, OrderStatus.FILLED)):
            exchange, queue = _exchange()
            prepared, store = _place(side)
            audit = AuditTrail()
            _schedule_empty_level(queue, side)
            _schedule_trade(queue, side, quantity)
            route_prepared_command(prepared, exchange, LATENCY)
            fill, = exchange.advance_to(1050).execution_responses
            result = _apply(fill, store, audit, 5001)
            assert result.order.status is status
            assert result.order.filled_quantity == quantity
            assert result.order.last_exchange_event_ms == 1050
            assert result.processed_fill_ids == frozenset({fill.fill_id})
            duplicate = _apply(fill, store, audit, 5002, result.processed_fill_ids)
            assert duplicate.order == result.order
            assert duplicate.processed_fill_ids == result.processed_fill_ids
            assert duplicate.applied_fill is None
            ack, = exchange.advance_to(1070).execution_responses
            accepted = _apply(ack, store, audit, 5003, result.processed_fill_ids)
            assert accepted.order == result.order
            assert accepted.processed_fill_ids == result.processed_fill_ids
            assert accepted.applied_fill is None
            assert store.get_by_client_id(prepared.order.client_order_id) is result.order
            assert audit.entries()[-2].execution_response.exchange_timestamp_ms is None


def test_adapter_does_not_round_off_grid_quantities_or_add_unconfigured_symbols():
    for changes, message in (({"quantity": 0.15}, "not a multiple"), ({"symbol": "ETH/USDT"}, "not configured")):
        exchange, queue = _exchange()
        prepared, _ = _place(**changes)
        with pytest.raises(ValueError, match=message):
            route_prepared_command(prepared, exchange, LATENCY)
        assert exchange.get_order(prepared.order.client_order_id) is None
        assert queue.peek_next() is None
        assert not exchange.failed  # Invalid submission is distinct from a failed processing run.


def test_tiny_grid_valid_fill_and_decimal_completion_remain_exact_through_oms():
    for original, step, deltas in (
        (1e-15, 1e-15, (1e-15,)),
        (0.123456789012345, 1e-15, (0.1, 0.02, 0.003456789012345)),
    ):
        exchange, queue = _exchange(step)
        prepared, store = _place(quantity=original)
        audit = AuditTrail()
        _schedule_empty_level(queue, "BID")
        for index, quantity in enumerate(deltas):
            _schedule_trade(queue, "BID", quantity, timestamp=1050 + index)
        route_prepared_command(prepared, exchange, LATENCY)
        fill_ids = frozenset()
        for index, quantity in enumerate(deltas):
            response, = exchange.advance_to(1050 + index).execution_responses
            assert response.fill_quantity == quantity
            result = _apply(response, store, audit, 5001 + index, fill_ids)
            fill_ids = result.processed_fill_ids
            assert result.order.filled_quantity == exchange.get_order(prepared.order.client_order_id).filled_quantity
            assert result.order.status is (OrderStatus.FILLED if index == len(deltas) - 1 else OrderStatus.PARTIAL)
        assert result.order.filled_quantity == original
        assert exchange.get_order(prepared.order.client_order_id).status is PaperOrderStatus.FILLED
        ack, = exchange.advance_to(1070).execution_responses
        after_ack = _apply(ack, store, audit, 5010, fill_ids,)
        assert after_ack.order == result.order
        assert after_ack.processed_fill_ids == result.processed_fill_ids
        assert after_ack.applied_fill is None


def test_paper_failure_propagates_and_adapter_refuses_new_commands_and_retries():
    exchange, queue, place, store, _ = _open()
    cancel = _cancel(place, store)
    route_prepared_command(cancel, exchange, LATENCY)
    _schedule_trade(queue, "BID", 0.15, timestamp=1080)
    with pytest.raises(ValueError, match="not a multiple"):
        exchange.advance_to(1080)
    assert exchange.failed
    new_place, _ = _place(symbol="ETH/USDT")
    for prepared in (place, cancel, new_place):
        with pytest.raises(RuntimeError, match="run is invalid"):
            route_prepared_command(prepared, exchange, LATENCY)
    with pytest.raises(RuntimeError, match="run is invalid"):
        exchange.advance_to(1130)
    with pytest.raises(RuntimeError, match="run is invalid"):
        exchange.submit_cancel(place.order.client_order_id, 0, 0)


def test_cancel_after_unreported_fill_keeps_paper_race_and_retry_behavior():
    exchange, queue, place, store, audit = _open()
    _schedule_empty_level(queue, "BID", timestamp=1080)
    _schedule_trade(queue, "BID", 1.0, timestamp=1081)
    fill, = exchange.advance_to(1081).execution_responses
    prepared = _cancel(place, store)  # OMS has not received the fill yet.
    route_prepared_command(prepared, exchange, LATENCY)
    route_prepared_command(prepared, exchange, LATENCY)
    result = exchange.advance_to(1141)
    assert len(result.processed_events) == 2
    rejected, = result.execution_responses
    assert rejected.response_type is ExecutionResponseType.CANCEL_REJECTED
    assert rejected.exchange_timestamp_ms is None
    filled = _apply(fill, store, audit, 5003)
    applied = _apply(rejected, store, audit, 5004, filled.processed_fill_ids)
    assert applied.order.status is OrderStatus.FILLED
    assert applied.order.last_exchange_event_ms == 1081
    route_prepared_command(prepared, exchange, LATENCY)
    assert queue.peek_next() is None


def _constraints(amount_step):
    return ExecutionConstraints(InstrumentConstraints(0.01, 0.0), amount_step, 0.0)


def _submit(exchange, client_id, symbol, quantity):
    return exchange.submit_place(
        client_order_id=client_id, symbol=symbol, side="BID", price=100.0,
        quantity=quantity, arrival_latency_ms=0, ack_latency_ms=0,
    )


def test_factory_copies_each_symbol_amount_step_from_oms_constraints():
    exchange = create_paper_exchange(
        SimulatedClock(start_time_ms=1000), EventQueue(),
        {SYMBOL: _constraints(0.1), "ETH/USDT": _constraints(0.001)},
        execution_session_id="adapter-test-session",
    )
    assert _submit(exchange, "a", SYMBOL, 0.3).quantity == 0.3
    assert _submit(exchange, "b", "ETH/USDT", 0.123).quantity == 0.123
    with pytest.raises(ValueError, match="not a multiple"):
        _submit(exchange, "c", SYMBOL, 0.15)
    with pytest.raises(ValueError, match="not configured"):
        _submit(exchange, "d", "SOL/USDT", 1.0)


def test_factory_passes_max_book_age_and_rejects_bad_constraints():
    exchange = create_paper_exchange(
        SimulatedClock(start_time_ms=0), EventQueue(), {SYMBOL: _constraints(0.1)}, max_book_age_ms=250,
        execution_session_id="adapter-test-session",
    )
    assert exchange._max_book_age_ms == 250
    for bad in (None, {}, [(SYMBOL, _constraints(0.1))], {SYMBOL: 0.1}, {SYMBOL: None}):
        with pytest.raises(ValueError, match="execution_constraints"):
            create_paper_exchange(SimulatedClock(start_time_ms=0), EventQueue(), bad, execution_session_id="adapter-test-session",)
    with pytest.raises(ValueError, match="amount_steps"):
        create_paper_exchange(SimulatedClock(start_time_ms=0), EventQueue(), {" BTC": _constraints(0.1)}, execution_session_id="adapter-test-session",)


def test_local_time_guard_allows_equal_times_and_rejects_earlier_without_state_change():
    guard = LocalTimeGuard()
    assert guard.last_local_ms is None
    assert guard.accept(5000) == 5000
    assert guard.accept(5000) == 5000
    with pytest.raises(ValueError, match="earlier"):
        guard.accept(4999)
    assert guard.last_local_ms == 5000

    class IntSubclass(int):
        pass

    for value in (None, True, -1, 5001.0, "5001", IntSubclass(5001)):
        with pytest.raises(ValueError, match="local_ms"):
            guard.accept(value)
    assert guard.last_local_ms == 5000


def test_local_time_guard_remap_shares_the_clock_with_oms_cycles():
    guard = LocalTimeGuard()
    response = ExecutionResponse(ExecutionResponseType.ORDER_ACCEPTED, "client", "exchange", 1070, None)
    guard.accept(5000)  # OMS cycle that prepared the order
    with pytest.raises(ValueError, match="earlier"):
        guard.remap(response, 4000)
    assert guard.last_local_ms == 5000
    with pytest.raises(ValueError, match="response"):
        guard.remap(None, 6000)
    assert guard.last_local_ms == 5000
    first = guard.remap(response, 5001)
    second = guard.remap(response, 5001)
    assert (first.processed_at_ms, second.processed_at_ms, response.processed_at_ms) == (5001, 5001, 1070)
    assert asdict(first) == {**asdict(response), "processed_at_ms": 5001}
    assert guard.last_local_ms == 5001


def _first_fill_id_for_session(execution_session_id: str) -> str:
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()

    exchange = create_paper_exchange(
        clock=clock,
        event_queue=queue,
        execution_constraints={
            SYMBOL: _constraints(0.1),
        },
        execution_session_id=execution_session_id,
    )

    exchange.submit_place(
        client_order_id="order-001",
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        quantity=1.0,
        arrival_latency_ms=40,
        ack_latency_ms=70,
    )

    level = BookLevelUpdate(
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        displayed_quantity=0.0,
        exchange_timestamp_ms=1010,
    )

    queue.schedule(
        scheduled_at_ms=1010,
        event_type=PaperEventType.BOOK_UPDATE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        book_update=level,
    )

    trade = AggressiveTradeEvent(
        symbol=SYMBOL,
        taker_side="SELL",
        price=100.0,
        quantity=0.4,
        exchange_timestamp_ms=1050,
        trade_id="trade-001",
    )

    queue.schedule(
        scheduled_at_ms=1050,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=trade,
    )

    result = exchange.advance_to(1050)

    fill_responses = tuple(
        response
        for response in result.execution_responses
        if response.response_type is ExecutionResponseType.FILL_RECEIVED
    )

    assert len(fill_responses) == 1

    return fill_responses[0].fill_id


def test_same_execution_session_and_same_scenario_produce_same_fill_id():
    first = _first_fill_id_for_session(
        "deterministic-session",
    )

    second = _first_fill_id_for_session(
        "deterministic-session",
    )

    assert first == second

    assert first == (
        "paper:deterministic-session:fill-00000001"
    )


def test_different_execution_sessions_produce_different_fill_ids():
    first = _first_fill_id_for_session(
        "session-a",
    )

    second = _first_fill_id_for_session(
        "session-b",
    )

    assert first != second

    assert first == "paper:session-a:fill-00000001"
    assert second == "paper:session-b:fill-00000001"


def test_factory_rejects_invalid_execution_session_id():
    clock = SimulatedClock(start_time_ms=1000)
    queue = EventQueue()

    for invalid in (
        "",
        " ",
        " session",
        "session ",
        None,
        True,
        123,
    ):
        try:
            create_paper_exchange(
                clock=clock,
                event_queue=queue,
                execution_constraints={
                    SYMBOL: _constraints(0.1),
                },
                execution_session_id=invalid,
            )
        except ValueError:
            continue

        raise AssertionError(
            f"invalid execution_session_id was accepted: {invalid!r}"
        )
