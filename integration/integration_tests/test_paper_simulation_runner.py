from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from integration.integration_files.paper_simulation_runner import (
    PaperSimulationStep,
    _schedule_step_market_events,
    _validate_simulation_step,
    run_paper_simulation,
)
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    LocalTimeGuard,
    PaperLatencyConfig,
    create_paper_exchange,
)
from paper_execution.paper_files.paper_models import AggressiveTradeEvent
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


def test_runner_executes_multiple_steps_and_carries_state_forward():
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
        execution_session_id="simulation-runner-test",
    )

    steps = (
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(),
            decision_id="simulation-step-1",
            decision_processed_at_ms=5000,
            feedback_processed_at_ms=5001,
            target_exchange_ms=1040,
        ),
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(),
            decision_id="simulation-step-2",
            decision_processed_at_ms=5002,
            feedback_processed_at_ms=5003,
            target_exchange_ms=1070,
        ),
    )

    result = run_paper_simulation(
        steps=steps,
        initial_accounting_state=make_accounting_state(),
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=OrderStore(),
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=ClientOrderIdGenerator("simulation"),
        audit_trail=AuditTrail(),
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=LocalTimeGuard(),
    )

    assert len(result.step_results) == 2

    first_step = result.step_results[0]
    second_step = result.step_results[1]

    assert first_step.feedback_result.advance_result.final_time_ms == 1040

    assert second_step.feedback_result.advance_result.final_time_ms == 1070

    assert result.final_accounting_state == make_accounting_state()
    assert result.final_processed_fill_ids == frozenset()

    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


def test_runner_rejects_invalid_steps_before_scheduling():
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
        execution_session_id="pure-step-validation-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("pure-step-validation")
    local_time_guard = LocalTimeGuard()
    market_event = AggressiveTradeEvent(
        symbol=SYMBOL,
        taker_side="SELL",
        price=99.95,
        quantity=0.4,
        exchange_timestamp_ms=1050,
        trade_id="pure-validation-event",
    )
    step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(market_event,),
        decision_id="pure-validation-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )
    invalid_steps = (
        (None, "step must be a PaperSimulationStep"),
        (replace(step, market_state=None), "market_state must be a MarketState"),
        (
            replace(step, market_state=replace(step.market_state, symbol=" ")),
            "market_state symbol must be a non-empty string",
        ),
        (replace(step, market_events=[market_event]), "market_events must be a tuple"),
        (replace(step, decision_id=" "), "decision_id must be a non-empty string"),
        (
            replace(step, decision_processed_at_ms=-1),
            "decision_processed_at_ms must be a non-negative integer",
        ),
        (
            replace(step, feedback_processed_at_ms=True),
            "feedback_processed_at_ms must be a non-negative integer",
        ),
        (
            replace(step, target_exchange_ms="1070"),
            "target_exchange_ms must be a non-negative integer",
        ),
        (
            replace(step, feedback_processed_at_ms=4999),
            "feedback_processed_at_ms must be >= decision_processed_at_ms",
        ),
        (
            replace(step, target_exchange_ms=999),
            "target_exchange_ms must be >= current_exchange_ms",
        ),
        (
            replace(step, market_events=(SimpleNamespace(symbol=SYMBOL),)),
            "unsupported Paper market event",
        ),
        (
            replace(step, market_events=(replace(market_event, symbol="ETH/USDT"),)),
            "market event symbol must match step market_state symbol",
        ),
        (
            replace(
                step,
                market_events=(replace(market_event, exchange_timestamp_ms=999),),
            ),
            "market event cannot occur before current exchange time",
        ),
        (
            replace(
                step,
                market_events=(replace(market_event, exchange_timestamp_ms=1100),),
            ),
            "market event cannot occur after target_exchange_ms",
        ),
    )
    run_kwargs = dict(
        initial_accounting_state=make_accounting_state(),
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=local_time_guard,
    )
    for invalid_step, expected_message in invalid_steps:
        with patch.object(event_queue, "schedule", wraps=event_queue.schedule) as schedule:
            with patch(
                "integration.integration_files.paper_simulation_runner.run_paper_closed_loop_step",
            ) as closed_loop:
                with pytest.raises(ValueError) as caught:
                    run_paper_simulation(steps=(invalid_step,), **run_kwargs)
        assert str(caught.value) == expected_message
        schedule.assert_not_called()
        closed_loop.assert_not_called()
        assert event_queue.peek_next() is None
        assert order_store.active_orders(SYMBOL) == ()
        assert audit_trail.entries() == ()
        assert id_generator.next_sequence == 1
        assert local_time_guard.last_local_ms is None
        assert clock.now_ms() == 1000
        assert paper_exchange.failed is False

    # Local time can be numerically earlier than exchange time in its own domain.
    valid_step = replace(step, decision_processed_at_ms=10, feedback_processed_at_ms=11)
    result = run_paper_simulation(steps=(valid_step,), **run_kwargs)
    assert len(result.step_results) == 1
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


def test_runner_rejects_initial_exchange_time_mismatch_before_mutation():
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
        execution_session_id="initial-time-validation-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("initial-time-validation")
    local_time_guard = LocalTimeGuard()
    step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(
            AggressiveTradeEvent(
                symbol=SYMBOL,
                taker_side="SELL",
                price=99.95,
                quantity=0.4,
                exchange_timestamp_ms=1050,
                trade_id="initial-time-validation-event",
            ),
        ),
        decision_id="initial-time-validation-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )
    run_kwargs = dict(
        steps=(step,),
        initial_accounting_state=make_accounting_state(),
        initial_processed_fill_ids=frozenset(),
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=local_time_guard,
    )
    for initial_exchange_ms in (999, 1001, True, 1000.0, "1000"):
        with pytest.raises(
            ValueError,
            match="^initial_exchange_ms must match PaperExchange current_time_ms$",
        ):
            run_paper_simulation(initial_exchange_ms=initial_exchange_ms, **run_kwargs)
        assert event_queue.peek_next() is None
        assert order_store.active_orders(SYMBOL) == ()
        assert audit_trail.entries() == ()
        assert id_generator.next_sequence == 1
        assert local_time_guard.last_local_ms is None
        assert paper_exchange.current_time_ms == 1000
        assert paper_exchange.failed is False

    with pytest.raises(AttributeError):
        paper_exchange.current_time_ms = 1001
    result = run_paper_simulation(initial_exchange_ms=1000, **run_kwargs)
    assert len(result.step_results) == 1
    assert paper_exchange.current_time_ms == 1070
    assert type(paper_exchange.current_time_ms) is int
    assert paper_exchange.failed is False


def test_partial_market_event_scheduling_failure_invalidates_paper():
    for original_error in (
        RuntimeError("second event scheduling failed"),
        KeyboardInterrupt("second event scheduling interrupted"),
        SystemExit(2),
    ):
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
            execution_session_id="partial-event-scheduling-test",
        )
        order_store = OrderStore()
        audit_trail = AuditTrail()
        id_generator = ClientOrderIdGenerator("partial-event-scheduling")
        local_time_guard = LocalTimeGuard()
        first_event = AggressiveTradeEvent(
            symbol=SYMBOL,
            taker_side="SELL",
            price=99.95,
            quantity=0.4,
            exchange_timestamp_ms=1050,
            trade_id="first-scheduled-event",
        )
        step = PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(
                first_event,
                replace(first_event, exchange_timestamp_ms=1060, trade_id="second-event"),
            ),
            decision_id="partial-event-scheduling-decision",
            decision_processed_at_ms=5000,
            feedback_processed_at_ms=5001,
            target_exchange_ms=1070,
        )
        real_schedule = event_queue.schedule
        scheduling_count = 0

        def fail_second_schedule(**kwargs):
            nonlocal scheduling_count
            scheduling_count += 1
            if scheduling_count == 2:
                raise original_error
            return real_schedule(**kwargs)

        with patch.object(
            event_queue, "schedule", side_effect=fail_second_schedule
        ) as schedule:
            with patch(
                "integration.integration_files.paper_simulation_runner.run_paper_closed_loop_step",
            ) as closed_loop:
                with pytest.raises(type(original_error)) as caught:
                    run_paper_simulation(
                        steps=(step,),
                        initial_accounting_state=make_accounting_state(),
                        initial_processed_fill_ids=frozenset(),
                        initial_exchange_ms=1000,
                        order_store=order_store,
                        fee_schedule=make_fee_schedule(),
                        quote_config=make_quote_config(),
                        instrument_constraints=instrument_constraints,
                        execution_constraints=execution_constraints,
                        inventory_config=make_inventory_config(),
                        id_generator=id_generator,
                        audit_trail=audit_trail,
                        paper_exchange=paper_exchange,
                        event_queue=event_queue,
                        latency_config=make_latency_config(),
                        local_time_guard=local_time_guard,
                    )
        assert schedule.call_count == 2
        closed_loop.assert_not_called()
        assert caught.value is original_error
        assert type(caught.value) is type(original_error)
        queued_event = event_queue.peek_next()
        assert queued_event is not None
        assert queued_event.trade is first_event
        assert order_store.active_orders(SYMBOL) == ()
        assert audit_trail.entries() == ()
        assert id_generator.next_sequence == 1
        assert local_time_guard.last_local_ms is None
        assert clock.now_ms() == 1000
        assert paper_exchange.failed is True
        with pytest.raises(RuntimeError, match="run is invalid"):
            paper_exchange.advance_to(1070)
        with pytest.raises(RuntimeError, match="run is invalid"):
            paper_exchange.submit_place(
                client_order_id="after-partial-scheduling",
                symbol=SYMBOL,
                side="BID",
                price=99.95,
                quantity=1.0,
                arrival_latency_ms=40,
                ack_latency_ms=70,
            )
        assert event_queue.peek_next() == queued_event
        assert clock.now_ms() == 1000
        assert paper_exchange.get_order("after-partial-scheduling") is None


def test_runner_schedules_trade_and_carries_fill_into_final_accounting():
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
        execution_session_id="simulation-fill-test",
    )

    steps = (
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(),
            decision_id="simulation-fill-step-1",
            decision_processed_at_ms=5000,
            feedback_processed_at_ms=5001,
            target_exchange_ms=1040,
        ),
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(
                AggressiveTradeEvent(
                    symbol=SYMBOL,
                    taker_side="SELL",
                    price=99.95,
                    quantity=0.4,
                    exchange_timestamp_ms=1050,
                    trade_id="simulation-fill-1",
                ),
            ),
            decision_id="simulation-fill-step-2",
            decision_processed_at_ms=5002,
            feedback_processed_at_ms=5003,
            target_exchange_ms=1070,
        ),
    )

    result = run_paper_simulation(
        steps=steps,
        initial_accounting_state=make_accounting_state(),
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=OrderStore(),
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=ClientOrderIdGenerator("simulation-fill"),
        audit_trail=AuditTrail(),
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=LocalTimeGuard(),
    )

    assert len(result.step_results) == 2

    second_step = result.step_results[1]

    assert len(second_step.feedback_result.remapped_responses) == 2

    fill_response = second_step.feedback_result.remapped_responses[0]
    ack_response = second_step.feedback_result.remapped_responses[1]

    assert fill_response.response_type is ExecutionResponseType.FILL_RECEIVED
    assert fill_response.fill_quantity == 0.4
    assert fill_response.fill_price == 99.96

    assert ack_response.response_type is ExecutionResponseType.ORDER_ACCEPTED

    assert result.final_accounting_state.base_quantity == Decimal("0.4")
    assert result.final_accounting_state.quote_quantity == Decimal("959.976016")
    assert result.final_accounting_state.fees_paid_quote == Decimal("0.039984")

    assert len(result.final_processed_fill_ids) == 1

    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


def test_runner_uses_fill_state_to_change_next_decision():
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
    order_store = OrderStore()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="simulation-reaction-test",
    )

    steps = (
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(),
            decision_id="simulation-reaction-1",
            decision_processed_at_ms=5000,
            feedback_processed_at_ms=5001,
            target_exchange_ms=1040,
        ),
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(
                AggressiveTradeEvent(
                    symbol=SYMBOL,
                    taker_side="SELL",
                    price=99.95,
                    quantity=0.4,
                    exchange_timestamp_ms=1050,
                    trade_id="simulation-reaction-fill-1",
                ),
            ),
            decision_id="simulation-reaction-2",
            decision_processed_at_ms=5002,
            feedback_processed_at_ms=5003,
            target_exchange_ms=1070,
        ),
        PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(),
            decision_id="simulation-reaction-3",
            decision_processed_at_ms=5004,
            feedback_processed_at_ms=5005,
            target_exchange_ms=1130,
        ),
    )

    result = run_paper_simulation(
        steps=steps,
        initial_accounting_state=make_accounting_state(),
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=ClientOrderIdGenerator("simulation-reaction"),
        audit_trail=AuditTrail(),
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=LocalTimeGuard(),
    )

    assert len(result.step_results) == 3

    second_step = result.step_results[1]
    third_step = result.step_results[2]

    # Step 2 receives the fill.
    assert (
        second_step.feedback_result.accounting_state.base_quantity
        == Decimal("0.4")
    )

    assert (
        second_step.feedback_result.accounting_state.quote_quantity
        == Decimal("959.976016")
    )

    # Updated inventory changes the next desired quote.
    assert third_step.decision_result.quote_decision.bids[0].price == 99.95

    assert len(third_step.decision_result.oms_result.planned_actions) == 1

    assert (
        third_step.decision_result.oms_result.planned_actions[0].action.action_type
        is ActionType.REPLACE
    )

    # REPLACE is cancel-first.
    assert len(third_step.decision_result.routed_orders) == 1

    assert len(third_step.feedback_result.remapped_responses) == 1

    cancel_response = third_step.feedback_result.remapped_responses[0]

    assert cancel_response.response_type is ExecutionResponseType.CANCEL_CONFIRMED

    # No new fill in step 3.
    assert (
        result.final_accounting_state
        == second_step.feedback_result.accounting_state
    )

    assert len(result.final_processed_fill_ids) == 1

    assert order_store.active_orders(SYMBOL) == ()

    assert clock.now_ms() == 1130
    assert paper_exchange.failed is False


def test_invalid_step_does_not_partially_schedule_market_events():
    event_queue = EventQueue()

    step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(
            AggressiveTradeEvent(
                symbol=SYMBOL,
                taker_side="SELL",
                price=99.95,
                quantity=0.4,
                exchange_timestamp_ms=1050,
                trade_id="valid-first-event",
            ),
            AggressiveTradeEvent(
                symbol=SYMBOL,
                taker_side="SELL",
                price=99.95,
                quantity=0.4,
                exchange_timestamp_ms=1100,
                trade_id="invalid-second-event",
            ),
        ),
        decision_id="invalid-step",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )

    with pytest.raises(
        ValueError,
        match="market event cannot occur after target_exchange_ms",
    ):
        _validate_simulation_step(step=step, current_exchange_ms=1000)
        _schedule_step_market_events(
            event_queue=event_queue,
            step=step,
            current_exchange_ms=1000,
        )

    assert event_queue.peek_next() is None


def test_unsupported_event_does_not_partially_schedule_market_events():
    event_queue = EventQueue()
    step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(
            AggressiveTradeEvent(
                symbol=SYMBOL,
                taker_side="SELL",
                price=99.95,
                quantity=0.4,
                exchange_timestamp_ms=1050,
                trade_id="valid-before-unsupported-event",
            ),
            SimpleNamespace(symbol=SYMBOL, exchange_timestamp_ms=1060),
        ),
        decision_id="unsupported-event-step",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )

    with pytest.raises(ValueError, match="unsupported Paper market event"):
        _validate_simulation_step(step=step, current_exchange_ms=1000)
        _schedule_step_market_events(
            event_queue=event_queue,
            step=step,
            current_exchange_ms=1000,
        )

    assert event_queue.peek_next() is None


def test_step_failure_after_scheduling_invalidates_paper_and_preserves_exception():
    for original_error in (
        ValueError("step execution failed"),
        KeyboardInterrupt("step interrupted"),
        SystemExit(2),
    ):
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
            execution_session_id="runner-step-failure-test",
        )
        order_store = OrderStore()
        audit_trail = AuditTrail()
        id_generator = ClientOrderIdGenerator("runner-step-failure")
        local_time_guard = LocalTimeGuard()
        market_event = AggressiveTradeEvent(
            symbol=SYMBOL,
            taker_side="SELL",
            price=99.95,
            quantity=0.4,
            exchange_timestamp_ms=1050,
            trade_id="scheduled-before-step-failure",
        )
        step = PaperSimulationStep(
            market_state=make_market_state(),
            market_events=(market_event,),
            decision_id="runner-step-failure-decision",
            decision_processed_at_ms=5000,
            feedback_processed_at_ms=5001,
            target_exchange_ms=1070,
        )
        with patch(
            "integration.integration_files.paper_simulation_runner.run_paper_closed_loop_step",
            side_effect=original_error,
        ) as closed_loop:
            with pytest.raises(type(original_error)) as caught:
                run_paper_simulation(
                    steps=(step,),
                    initial_accounting_state=make_accounting_state(),
                    initial_processed_fill_ids=frozenset(),
                    initial_exchange_ms=1000,
                    order_store=order_store,
                    fee_schedule=make_fee_schedule(),
                    quote_config=make_quote_config(),
                    instrument_constraints=instrument_constraints,
                    execution_constraints=execution_constraints,
                    inventory_config=make_inventory_config(),
                    id_generator=id_generator,
                    audit_trail=audit_trail,
                    paper_exchange=paper_exchange,
                    event_queue=event_queue,
                    latency_config=make_latency_config(),
                    local_time_guard=local_time_guard,
                )

        closed_loop.assert_called_once()
        assert caught.value is original_error
        assert type(caught.value) is type(original_error)
        queued_event = event_queue.peek_next()
        assert queued_event is not None
        assert queued_event.trade is market_event
        assert order_store.active_orders(SYMBOL) == ()
        assert audit_trail.entries() == ()
        assert id_generator.next_sequence == 1
        assert local_time_guard.last_local_ms is None
        assert clock.now_ms() == 1000
        assert paper_exchange.failed is True

        with pytest.raises(RuntimeError, match="run is invalid"):
            paper_exchange.advance_to(1070)
        with pytest.raises(RuntimeError, match="run is invalid"):
            paper_exchange.submit_place(
                client_order_id="after-runner-step-failure",
                symbol=SYMBOL,
                side="BID",
                price=99.95,
                quantity=1.0,
                arrival_latency_ms=40,
                ack_latency_ms=70,
            )
        assert event_queue.peek_next() == queued_event
        assert clock.now_ms() == 1000
        assert paper_exchange.get_order("after-runner-step-failure") is None


def test_runner_rejects_different_event_queue_before_mutation():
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
    owned_queue = EventQueue()
    supplied_queue = EventQueue()
    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=owned_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="runner-queue-mismatch-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("queue-mismatch")
    local_time_guard = LocalTimeGuard()
    step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(
            AggressiveTradeEvent(
                symbol=SYMBOL,
                taker_side="SELL",
                price=99.95,
                quantity=0.4,
                exchange_timestamp_ms=1050,
                trade_id="queue-mismatch-event",
            ),
        ),
        decision_id="queue-mismatch-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )

    with pytest.raises(
        ValueError,
        match="^event_queue must be the PaperExchange event_queue$",
    ):
        run_paper_simulation(
            steps=(step,),
            initial_accounting_state=make_accounting_state(),
            initial_processed_fill_ids=frozenset(),
            initial_exchange_ms=1000,
            order_store=order_store,
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=id_generator,
            audit_trail=audit_trail,
            paper_exchange=paper_exchange,
            event_queue=supplied_queue,
            latency_config=make_latency_config(),
            local_time_guard=local_time_guard,
        )

    assert paper_exchange.event_queue is owned_queue
    assert paper_exchange.event_queue is not supplied_queue
    with pytest.raises(AttributeError):
        paper_exchange.event_queue = supplied_queue
    assert owned_queue.peek_next() is None
    assert supplied_queue.peek_next() is None
    assert order_store.active_orders(SYMBOL) == ()
    assert audit_trail.entries() == ()
    assert id_generator.next_sequence == 1
    assert local_time_guard.last_local_ms is None
    assert paper_exchange.get_order("queue-mismatch-00000001") is None
    assert clock.now_ms() == 1000
    assert paper_exchange.failed is False


def test_runner_event_preflight_failure_is_recoverable():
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
        execution_session_id="runner-preflight-recovery-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("preflight-recovery")
    local_time_guard = LocalTimeGuard()
    market_event = AggressiveTradeEvent(
        symbol=SYMBOL,
        taker_side="SELL",
        price=99.95,
        quantity=0.4,
        exchange_timestamp_ms=1050,
        trade_id="preflight-valid-event",
    )
    step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(
            market_event,
            replace(market_event, exchange_timestamp_ms=1100, trade_id="too-late"),
        ),
        decision_id="preflight-recovery-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )
    run_kwargs = dict(
        initial_accounting_state=make_accounting_state(),
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=local_time_guard,
    )
    with pytest.raises(ValueError, match="market event cannot occur after target_exchange_ms"):
        run_paper_simulation(steps=(step,), **run_kwargs)

    assert event_queue.peek_next() is None
    assert order_store.active_orders(SYMBOL) == ()
    assert audit_trail.entries() == ()
    assert id_generator.next_sequence == 1
    assert local_time_guard.last_local_ms is None
    assert clock.now_ms() == 1000
    assert paper_exchange.failed is False

    corrected_step = replace(step, market_events=(market_event,))
    result = run_paper_simulation(steps=(corrected_step,), **run_kwargs)
    assert len(result.step_results) == 1
    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False


def test_invalid_later_step_is_rejected_before_any_plan_execution():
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
        execution_session_id="whole-plan-preflight-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("whole-plan-preflight")
    local_time_guard = LocalTimeGuard()
    accounting_state = make_accounting_state()
    accounting_snapshot = replace(accounting_state)
    processed_fill_ids = frozenset({"previous-fill"})
    market_event = AggressiveTradeEvent(
        symbol=SYMBOL,
        taker_side="SELL",
        price=99.95,
        quantity=0.4,
        exchange_timestamp_ms=1050,
        trade_id="whole-plan-first-step-fill",
    )
    first_step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(market_event,),
        decision_id="whole-plan-first-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )
    second_step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(),
        decision_id="whole-plan-second-decision",
        decision_processed_at_ms=5002,
        feedback_processed_at_ms=5003,
        target_exchange_ms=1140,
    )
    invalid_later_steps = (
        (
            replace(second_step, feedback_processed_at_ms=5001),
            "feedback_processed_at_ms must be >= decision_processed_at_ms",
        ),
        (
            replace(second_step, target_exchange_ms=1069),
            "target_exchange_ms must be >= current_exchange_ms",
        ),
        (
            replace(second_step, market_events=(market_event,)),
            "market event cannot occur before current exchange time",
        ),
        (
            replace(
                second_step,
                market_events=(replace(market_event, exchange_timestamp_ms=1141),),
            ),
            "market event cannot occur after target_exchange_ms",
        ),
    )
    run_kwargs = dict(
        initial_accounting_state=accounting_state,
        initial_processed_fill_ids=processed_fill_ids,
        initial_exchange_ms=1000,
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=local_time_guard,
    )

    for invalid_step, expected_message in invalid_later_steps:
        with patch.object(event_queue, "schedule", wraps=event_queue.schedule) as schedule:
            with patch(
                "integration.integration_files.paper_simulation_runner.run_paper_closed_loop_step",
                wraps=run_paper_closed_loop_step,
            ) as closed_loop:
                with pytest.raises(ValueError) as caught:
                    run_paper_simulation(steps=(first_step, invalid_step), **run_kwargs)
        assert str(caught.value) == expected_message
        schedule.assert_not_called()
        closed_loop.assert_not_called()
        assert clock.now_ms() == 1000
        assert paper_exchange.failed is False
        assert event_queue.peek_next() is None
        assert paper_exchange.get_order("whole-plan-preflight-00000001") is None
        assert order_store.active_orders(SYMBOL) == ()
        assert audit_trail.entries() == ()
        assert id_generator.next_sequence == 1
        assert local_time_guard.last_local_ms is None
        assert accounting_state == accounting_snapshot
        assert processed_fill_ids == frozenset({"previous-fill"})

    # The rejected batch's first step really would create an order and apply a fill.
    result = run_paper_simulation(steps=(first_step,), **run_kwargs)
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False
    assert paper_exchange.get_order("whole-plan-preflight-00000001") is not None
    assert order_store.active_orders(SYMBOL)
    assert audit_trail.entries()
    assert id_generator.next_sequence > 1
    assert local_time_guard.last_local_ms == 5001
    assert result.final_accounting_state.base_quantity == Decimal("0.4")
    assert result.final_accounting_state != accounting_snapshot
    assert processed_fill_ids < result.final_processed_fill_ids


def test_plan_preflight_checks_local_time_from_guard_and_previous_feedback():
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
        execution_session_id="plan-local-time-preflight-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("plan-local-time")
    local_time_guard = LocalTimeGuard()
    local_time_guard.accept(5000)
    accounting_state = make_accounting_state()
    first_step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(),
        decision_id="plan-local-first-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5003,
        target_exchange_ms=1070,
    )
    second_step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(),
        decision_id="plan-local-second-decision",
        decision_processed_at_ms=5004,
        feedback_processed_at_ms=5005,
        target_exchange_ms=1140,
    )
    invalid_plans = (
        (
            (replace(first_step, decision_processed_at_ms=4999), second_step),
            "local time 4999 is earlier than the last accepted 5000",
        ),
        (
            (first_step, replace(second_step, decision_processed_at_ms=5002)),
            "local time 5002 is earlier than the last accepted 5003",
        ),
    )
    run_kwargs = dict(
        initial_accounting_state=accounting_state,
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=local_time_guard,
    )
    for steps, expected_message in invalid_plans:
        with patch.object(
            local_time_guard, "accept", wraps=local_time_guard.accept
        ) as accept:
            with patch(
                "integration.integration_files.paper_simulation_runner.run_paper_closed_loop_step",
                wraps=run_paper_closed_loop_step,
            ) as closed_loop:
                with pytest.raises(ValueError) as caught:
                    run_paper_simulation(steps=steps, **run_kwargs)
        assert str(caught.value) == expected_message
        accept.assert_not_called()
        closed_loop.assert_not_called()
        assert clock.now_ms() == 1000
        assert paper_exchange.failed is False
        assert event_queue.peek_next() is None
        assert paper_exchange.get_order("plan-local-time-00000001") is None
        assert order_store.active_orders(SYMBOL) == ()
        assert audit_trail.entries() == ()
        assert id_generator.next_sequence == 1
        assert local_time_guard.last_local_ms == 5000
        assert accounting_state == make_accounting_state()

    # Equality with the guard and between steps remains valid in the local domain.
    second_step = replace(
        second_step, decision_processed_at_ms=5003, feedback_processed_at_ms=5003
    )
    result = run_paper_simulation(steps=(first_step, second_step), **run_kwargs)
    assert len(result.step_results) == 2
    assert clock.now_ms() == 1140
    assert local_time_guard.last_local_ms == 5003
    assert paper_exchange.failed is False


def test_defensive_step_validation_failure_after_execution_is_fail_stop():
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
        execution_session_id="defensive-step-validation-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("defensive-step-validation")
    local_time_guard = LocalTimeGuard()
    first_step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(),
        decision_id="defensive-first-decision",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )
    second_step = replace(
        first_step,
        decision_id="defensive-second-decision",
        decision_processed_at_ms=5002,
        feedback_processed_at_ms=5003,
        target_exchange_ms=1140,
    )
    original_error = KeyboardInterrupt("defensive step validation interrupted")

    def interrupt_validation_after_first_step(step, current_exchange_ms):
        if step is second_step and paper_exchange.current_time_ms == 1070:
            raise original_error
        _validate_simulation_step(step, current_exchange_ms)

    with patch(
        "integration.integration_files.paper_simulation_runner._validate_simulation_step",
        side_effect=interrupt_validation_after_first_step,
    ):
        with pytest.raises(KeyboardInterrupt) as caught:
            run_paper_simulation(
                steps=(first_step, second_step),
                initial_accounting_state=make_accounting_state(),
                initial_processed_fill_ids=frozenset(),
                initial_exchange_ms=1000,
                order_store=order_store,
                fee_schedule=make_fee_schedule(),
                quote_config=make_quote_config(),
                instrument_constraints=instrument_constraints,
                execution_constraints=execution_constraints,
                inventory_config=make_inventory_config(),
                id_generator=id_generator,
                audit_trail=audit_trail,
                paper_exchange=paper_exchange,
                event_queue=event_queue,
                latency_config=make_latency_config(),
                local_time_guard=local_time_guard,
            )

    assert caught.value is original_error
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is True
    assert paper_exchange.get_order("defensive-step-validation-00000001") is not None
    assert order_store.active_orders(SYMBOL)
    assert audit_trail.entries()
    assert id_generator.next_sequence > 1
    assert local_time_guard.last_local_ms == 5001
    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.advance_to(1140)


def test_runner_accepts_ticker_snapshots_in_the_step_paper_clock_domain():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01, minimum_order_notional=0.0
    )
    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints, amount_step=0.1, minimum_amount=0.1
    )
    for initial_ticker_ms in (0, 999, 1000):
        clock = SimulatedClock(start_time_ms=1000)
        event_queue = EventQueue()
        paper_exchange = create_paper_exchange(
            clock=clock,
            event_queue=event_queue,
            execution_constraints={SYMBOL: execution_constraints},
            execution_session_id="same-exchange-clock-test",
        )
        first_step = PaperSimulationStep(
            market_state=replace(make_market_state(), ticker_timestamp_ms=initial_ticker_ms),
            market_events=(),
            decision_id="same-clock-first",
            decision_processed_at_ms=10,
            feedback_processed_at_ms=11,
            target_exchange_ms=1040,
        )
        second_step = replace(
            first_step,
            market_state=replace(make_market_state(), ticker_timestamp_ms=1040),
            decision_id="same-clock-second",
            decision_processed_at_ms=12,
            feedback_processed_at_ms=13,
            target_exchange_ms=1070,
        )
        local_time_guard = LocalTimeGuard()
        result = run_paper_simulation(
            steps=(first_step, second_step),
            initial_accounting_state=make_accounting_state(),
            initial_processed_fill_ids=frozenset(),
            initial_exchange_ms=1000,
            order_store=OrderStore(),
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("same-clock"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            event_queue=event_queue,
            latency_config=make_latency_config(),
            local_time_guard=local_time_guard,
        )
        assert len(result.step_results) == 2
        assert clock.now_ms() == 1070
        assert local_time_guard.last_local_ms == 13
        assert paper_exchange.failed is False


def test_runner_rejects_invalid_or_foreign_ticker_times_before_any_batch_mutation():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01, minimum_order_notional=0.0
    )
    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints, amount_step=0.1, minimum_amount=0.1
    )
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()
    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="foreign-ticker-clock-test",
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("foreign-ticker-clock")
    local_time_guard = LocalTimeGuard()
    accounting_state = make_accounting_state()
    first_step = PaperSimulationStep(
        market_state=make_market_state(),
        market_events=(
            AggressiveTradeEvent(
                symbol=SYMBOL, taker_side="SELL", price=99.95, quantity=0.4,
                exchange_timestamp_ms=1050, trade_id="first-step-would-fill",
            ),
        ),
        decision_id="foreign-clock-first",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5001,
        target_exchange_ms=1070,
    )
    second_step = replace(
        first_step,
        market_events=(),
        decision_id="foreign-clock-second",
        decision_processed_at_ms=5002,
        feedback_processed_at_ms=5003,
        target_exchange_ms=1140,
    )
    run_kwargs = dict(
        initial_accounting_state=accounting_state,
        initial_processed_fill_ids=frozenset(),
        initial_exchange_ms=1000,
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        event_queue=event_queue,
        latency_config=make_latency_config(),
        local_time_guard=local_time_guard,
    )
    for bad_step_index, expected_exchange_ms in ((0, 1000), (1, 1070)):
        for bad_ticker_ms in (
            -1, True, 1000.0, "1000", None, 1_700_000_000_000, expected_exchange_ms + 1
        ):
            steps = [first_step, second_step]
            steps[bad_step_index] = replace(
                steps[bad_step_index],
                market_state=replace(make_market_state(), ticker_timestamp_ms=bad_ticker_ms),
            )
            with patch.object(event_queue, "schedule", wraps=event_queue.schedule) as schedule:
                with patch(
                    "integration.integration_files.paper_simulation_runner.run_paper_closed_loop_step",
                    wraps=run_paper_closed_loop_step,
                ) as closed_loop:
                    with pytest.raises(ValueError) as caught:
                        run_paper_simulation(steps=tuple(steps), **run_kwargs)
            if type(bad_ticker_ms) is not int or bad_ticker_ms < 0:
                assert str(caught.value) == (
                    "market_state.ticker_timestamp_ms must be a non-negative built-in integer"
                )
            else:
                assert str(caught.value) == (
                    "market_state.ticker_timestamp_ms cannot be after current exchange time"
                )
            schedule.assert_not_called()
            closed_loop.assert_not_called()
            assert clock.now_ms() == 1000
            assert paper_exchange.failed is False
            assert event_queue.peek_next() is None
            assert paper_exchange.get_order("foreign-ticker-clock-00000001") is None
            assert order_store.active_orders(SYMBOL) == ()
            assert audit_trail.entries() == ()
            assert id_generator.next_sequence == 1
            assert local_time_guard.last_local_ms is None
            assert accounting_state == make_accounting_state()

    # The valid first step would mutate both order state and accounting if executed.
    result = run_paper_simulation(steps=(first_step,), **run_kwargs)
    assert result.final_accounting_state.base_quantity == Decimal("0.4")
    assert order_store.active_orders(SYMBOL)
    assert clock.now_ms() == 1070
    assert paper_exchange.failed is False
