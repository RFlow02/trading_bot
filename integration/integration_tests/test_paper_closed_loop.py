from decimal import Decimal
from unittest.mock import patch

import pytest

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.paper_closed_loop import (
    run_paper_closed_loop_step,
)
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
    create_paper_exchange,
)
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    PaperEventType,
)
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
)

SYMBOL = "BTC/USDT"


def make_market_state() -> MarketState:
    return MarketState(
        symbol=SYMBOL,
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )


def make_accounting_state() -> AccountingState:
    return AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("0"),
        quote_quantity=Decimal("1000"),
        average_cost=None,
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )


def make_fee_schedule() -> FeeSchedule:
    return FeeSchedule(
        maker_rate=Decimal("0.001"),
        taker_rate=Decimal("0.002"),
    )


def make_quote_config() -> QuoteConfig:
    return QuoteConfig(
        num_levels=1,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=100.0,
        ask_target_notional=100.0,
        bid_size_decay=1.0,
        ask_size_decay=1.0,
        min_spread_bps=0.0,
    )


def make_inventory_config() -> InventoryConfig:
    return InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.2,
        min_base_ratio=0.2,
        max_base_ratio=0.8,
    )


def make_latency_config() -> PaperLatencyConfig:
    return PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )


def test_closed_loop_step_feeds_execution_state_into_next_decision():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="closed-loop-test",
    )

    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("closed-loop")
    local_time_guard = LocalTimeGuard()

    fee_schedule = make_fee_schedule()
    quote_config = make_quote_config()
    inventory_config = make_inventory_config()
    latency_config = make_latency_config()

    # ------------------------------------------------------------------
    # STEP 1
    #
    # Initial inventory is entirely quote currency.
    # QuoteEngine produces a BID at 99.96.
    #
    # An aggressive SELL at 99.95 crosses our resting BID.
    # Paper generates a 0.4 maker fill, then the late ACK.
    #
    # Feedback updates OMS and Accounting.
    # ------------------------------------------------------------------

    event_queue.schedule(
        scheduled_at_ms=1010,
        event_type=PaperEventType.BOOK_UPDATE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        book_update=BookLevelUpdate(
            symbol=SYMBOL,
            side="BID",
            price=99.95,
            displayed_quantity=0.0,
            exchange_timestamp_ms=1010,
        ),
    )

    event_queue.schedule(
        scheduled_at_ms=1050,
        event_type=PaperEventType.MARKET_TRADE,
        client_order_id=None,
        current_time_ms=clock.now_ms(),
        trade=AggressiveTradeEvent(
            symbol=SYMBOL,
            taker_side="SELL",
            price=99.95,
            quantity=0.4,
            exchange_timestamp_ms=1050,
            trade_id="closed-loop-fill-1",
        ),
    )

    first_result = run_paper_closed_loop_step(
        market_state=make_market_state(),
        accounting_state=make_accounting_state(),
        processed_fill_ids=frozenset(),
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
        decision_id="closed-loop-decision-1",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )

    assert len(first_result.decision_result.routed_orders) == 1
    assert len(first_result.feedback_result.remapped_responses) == 2

    fill_response = first_result.feedback_result.remapped_responses[0]
    ack_response = first_result.feedback_result.remapped_responses[1]

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert fill_response.fill_quantity == 0.4
    assert fill_response.fill_price == 99.96

    assert ack_response.response_type is ExecutionResponseType.ORDER_ACCEPTED

    first_accounting_state = first_result.feedback_result.accounting_state

    assert first_accounting_state.base_quantity == Decimal("0.4")
    assert first_accounting_state.quote_quantity == Decimal("959.976016")
    assert first_accounting_state.average_cost == Decimal("100.05996")
    assert first_accounting_state.fees_paid_quote == Decimal("0.039984")
    assert first_accounting_state.realized_pnl == Decimal("0")

    assert len(first_result.feedback_result.processed_fill_ids) == 1

    active_orders = order_store.active_orders(SYMBOL)

    assert len(active_orders) == 1

    first_order = active_orders[0]

    assert first_order.status is OrderStatus.PARTIAL
    assert first_order.price == 99.96
    assert first_order.filled_quantity == 0.4
    assert first_order.remaining_quantity == 0.6

    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False

    # ------------------------------------------------------------------
    # STEP 2
    #
    # Feed AccountingState₁ and processed_fill_ids₁ into the next cycle.
    #
    # The fill changed inventory composition, therefore inventory skew
    # changes the desired BID from 99.96 to 99.95.
    #
    # OMS sees that the old partially filled order no longer matches the
    # desired state and starts the cancel-first REPLACE policy.
    # ------------------------------------------------------------------

    second_result = run_paper_closed_loop_step(
        market_state=make_market_state(),
        accounting_state=first_accounting_state,
        processed_fill_ids=first_result.feedback_result.processed_fill_ids,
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
        decision_id="closed-loop-decision-2",
        decision_processed_at_ms=5002,
        feedback_processed_at_ms=5003,
        target_exchange_ms=1130,
    )

    assert (
        second_result.decision_result.capital_snapshot.total_inventory.base_quantity
        == 0.4
    )

    assert (
        second_result.decision_result.capital_snapshot.total_inventory.quote_quantity
        == float(first_accounting_state.quote_quantity)
    )

    assert second_result.decision_result.quote_decision.bids[0].price == 99.95

    assert len(second_result.decision_result.oms_result.planned_actions) == 1

    assert (
        second_result.decision_result.oms_result.planned_actions[0].action.action_type
        is ActionType.REPLACE
    )

    # REPLACE currently uses cancel-first execution.
    assert len(second_result.decision_result.routed_orders) == 1

    assert len(second_result.feedback_result.remapped_responses) == 1

    cancel_response = second_result.feedback_result.remapped_responses[0]

    assert cancel_response.response_type is ExecutionResponseType.CANCEL_CONFIRMED

    # No new fill happened during the cancel cycle.
    assert (
        second_result.feedback_result.accounting_state
        == first_accounting_state
    )

    assert (
        second_result.feedback_result.processed_fill_ids
        == first_result.feedback_result.processed_fill_ids
    )

    cancelled_order = order_store.get_by_client_id(first_order.client_order_id)

    assert cancelled_order is not None
    assert cancelled_order.status is OrderStatus.CANCELLED

    assert order_store.active_orders(SYMBOL) == ()

    assert clock.now_ms() == 1130
    assert paper_exchange.failed is False

    # ------------------------------------------------------------------
    # STEP 3
    #
    # The previous order is now CANCELLED.
    #
    # The updated inventory still produces a desired BID at 99.95.
    # With no active BID remaining, OMS can finally PLACE the replacement.
    #
    # Paper accepts it and the new order becomes OPEN.
    # ------------------------------------------------------------------

    third_result = run_paper_closed_loop_step(
        market_state=make_market_state(),
        accounting_state=second_result.feedback_result.accounting_state,
        processed_fill_ids=second_result.feedback_result.processed_fill_ids,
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
        decision_id="closed-loop-decision-3",
        decision_processed_at_ms=5004,
        feedback_processed_at_ms=5005,
        target_exchange_ms=1200,
    )

    assert third_result.decision_result.quote_decision.bids[0].price == 99.95

    assert len(third_result.decision_result.oms_result.planned_actions) == 1

    assert (
        third_result.decision_result.oms_result.planned_actions[0].action.action_type
        is ActionType.PLACE
    )

    assert len(third_result.decision_result.routed_orders) == 1

    assert len(third_result.feedback_result.remapped_responses) == 1

    third_ack = third_result.feedback_result.remapped_responses[0]

    assert third_ack.response_type is ExecutionResponseType.ORDER_ACCEPTED

    # ACK only: Accounting and exactly-once fill state do not change.
    assert (
        third_result.feedback_result.accounting_state
        == first_accounting_state
    )

    assert (
        third_result.feedback_result.processed_fill_ids
        == first_result.feedback_result.processed_fill_ids
    )

    active_orders = order_store.active_orders(SYMBOL)

    assert len(active_orders) == 1

    replacement_order = active_orders[0]

    assert replacement_order.client_order_id == "closed-loop-00000002"
    assert replacement_order.status is OrderStatus.OPEN
    assert replacement_order.price == 99.95
    assert replacement_order.filled_quantity == 0.0

    assert replacement_order.client_order_id != first_order.client_order_id

    assert clock.now_ms() == 1200
    assert paper_exchange.failed is False


def test_closed_loop_invalidates_paper_if_feedback_fails_after_decision():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="closed-loop-failure-test",
    )

    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("closed-loop")
    local_time_guard = LocalTimeGuard()

    with pytest.raises(
        ValueError,
        match="target_ms must be an integer greater than or equal to current_time_ms",
    ):
        run_paper_closed_loop_step(
            market_state=make_market_state(),
            accounting_state=make_accounting_state(),
            processed_fill_ids=frozenset(),
            order_store=order_store,
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=id_generator,
            audit_trail=audit_trail,
            paper_exchange=paper_exchange,
            latency_config=make_latency_config(),
            local_time_guard=local_time_guard,
            decision_id="closed-loop-failure-decision",
            decision_processed_at_ms=5000,
            feedback_processed_at_ms=5001,
            target_exchange_ms=999,
        )

    # The decision phase already produced side effects before feedback failed.
    active_orders = order_store.active_orders(SYMBOL)

    assert len(active_orders) == 1
    assert active_orders[0].status is OrderStatus.PENDING_NEW

    # Feedback never advanced exchange time.
    assert clock.now_ms() == 1000

    # The outer closed-loop boundary must therefore fail-stop the runtime.
    assert paper_exchange.failed is True

    with pytest.raises(
        RuntimeError,
        match="PaperExchange stopped after an error",
    ):
        paper_exchange.advance_to(1000)


def test_delayed_ack_in_next_step_correlates_to_originating_decision():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )
    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()
    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="delayed-ack-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("delayed-ack")
    local_time_guard = LocalTimeGuard()
    accounting_state = make_accounting_state()
    fee_schedule = make_fee_schedule()
    quote_config = make_quote_config()
    inventory_config = make_inventory_config()
    latency_config = make_latency_config()

    # Paper arrival is at 1040, but its ACK is not emitted until 1070.
    first_result = run_paper_closed_loop_step(
        market_state=make_market_state(),
        accounting_state=accounting_state,
        processed_fill_ids=frozenset(),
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
        decision_id="delayed-ack-decision-1",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1040,
    )
    assert len(first_result.decision_result.routed_orders) == 1
    assert first_result.feedback_result.remapped_responses == ()
    pending_orders = order_store.active_orders(SYMBOL)
    assert len(pending_orders) == 1
    pending_order = pending_orders[0]
    assert pending_order.status is OrderStatus.PENDING_NEW
    assert clock.now_ms() == 1040
    assert paper_exchange.failed is False
    initial_audit_count = len(audit_trail.entries())

    second_result = run_paper_closed_loop_step(
        market_state=make_market_state(),
        accounting_state=first_result.feedback_result.accounting_state,
        processed_fill_ids=first_result.feedback_result.processed_fill_ids,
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
        decision_id="delayed-ack-decision-2",
        decision_processed_at_ms=5002,
        feedback_processed_at_ms=5003,
        target_exchange_ms=1070,
    )
    assert second_result.decision_result.oms_result.prepared_commands == ()
    assert second_result.decision_result.routed_orders == ()
    assert len(second_result.feedback_result.remapped_responses) == 1
    ack = second_result.feedback_result.remapped_responses[0]
    assert ack.response_type is ExecutionResponseType.ORDER_ACCEPTED
    assert ack.client_order_id == pending_order.client_order_id
    # ACKs have no exchange_timestamp_ms; raw processing uses the Paper clock.
    assert ack.exchange_timestamp_ms is None
    raw_ack = second_result.feedback_result.advance_result.execution_responses[0]
    assert raw_ack.processed_at_ms == 1070
    assert ack.processed_at_ms == 5003

    # The second decision exists, but response and state-update audit retain origin.
    new_entries = audit_trail.entries()[initial_audit_count:]
    assert tuple(entry.event_type for entry in new_entries) == (
        AuditEventType.ACTION_PLANNED,
        AuditEventType.EXECUTION_RESPONSE_RECEIVED,
        AuditEventType.ORDER_STATE_UPDATED,
    )
    assert new_entries[0].decision_id == "delayed-ack-decision-2"
    response_entry, state_entry = new_entries[1:]
    assert response_entry.decision_id == "delayed-ack-decision-1"
    assert response_entry.execution_response == ack
    assert state_entry.decision_id == "delayed-ack-decision-1"
    assert response_entry.recorded_at_ms == state_entry.recorded_at_ms == 5003
    assert audit_trail.resolve_response_decision_id(ack) == "delayed-ack-decision-1"

    open_order = order_store.get_by_client_id(pending_order.client_order_id)
    assert open_order is not None
    assert open_order.status is OrderStatus.OPEN
    assert state_entry.order_state == open_order
    assert order_store.active_orders(SYMBOL) == (open_order,)
    assert second_result.feedback_result.accounting_state == accounting_state
    assert second_result.feedback_result.processed_fill_ids == frozenset()
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


def test_feedback_interrupt_and_exit_invalidate_paper_after_decision():
    for original_error in (KeyboardInterrupt("feedback interrupted"), SystemExit(2)):
        instrument_constraints = InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=0.0,
        )
        execution_constraints = ExecutionConstraints(
            quote_constraints=instrument_constraints,
            amount_step=0.1,
            minimum_amount=0.1,
        )
        clock = SimulatedClock(start_time_ms=1000)
        event_queue = EventQueue()
        paper_exchange = create_paper_exchange(
            clock=clock,
            event_queue=event_queue,
            execution_constraints={SYMBOL: execution_constraints},
            execution_session_id="feedback-interrupt-test",
        )
        order_store = OrderStore()
        with patch(
            "integration.integration_files.paper_closed_loop.run_paper_feedback_cycle",
            side_effect=original_error,
        ) as feedback:
            with pytest.raises(type(original_error)) as caught:
                run_paper_closed_loop_step(
                    market_state=make_market_state(),
                    accounting_state=make_accounting_state(),
                    processed_fill_ids=frozenset(),
                    order_store=order_store,
                    fee_schedule=make_fee_schedule(),
                    quote_config=make_quote_config(),
                    instrument_constraints=instrument_constraints,
                    execution_constraints=execution_constraints,
                    inventory_config=make_inventory_config(),
                    id_generator=ClientOrderIdGenerator("feedback-interrupt"),
                    audit_trail=AuditTrail(),
                    paper_exchange=paper_exchange,
                    latency_config=make_latency_config(),
                    local_time_guard=LocalTimeGuard(),
                    decision_id="feedback-interrupt-decision",
                    decision_processed_at_ms=5000,
                    feedback_processed_at_ms=5001,
                    target_exchange_ms=1070,
                )
        feedback.assert_called_once()
        assert caught.value is original_error
        active_orders = order_store.active_orders(SYMBOL)
        assert len(active_orders) == 1
        assert active_orders[0].status is OrderStatus.PENDING_NEW
        assert paper_exchange.get_order(active_orders[0].client_order_id) is not None
        assert paper_exchange.failed is True
        assert clock.now_ms() == 1000
        with pytest.raises(RuntimeError, match="run is invalid"):
            paper_exchange.advance_to(1070)
