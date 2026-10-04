from decimal import Decimal
from unittest.mock import patch

import pytest

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.capital_cycle_snapshot import (
    build_capital_cycle_snapshot,
)
from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator, prepare_place_command
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import (
    PaperLatencyConfig,
    create_paper_exchange,
    route_prepared_command,
)
from paper_execution.paper_files.paper_models import PaperOrderStatus
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
    generate_quotes,
)

SYMBOL = "BTC/USDT"


def make_market_state(
    symbol=SYMBOL,
    best_bid=99.95,
    best_ask=100.05,
) -> MarketState:
    return MarketState(
        symbol=symbol,
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=best_bid,
        best_ask=best_ask,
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


def make_quote_config(
    bid_target_notional: float = 100.0,
    ask_target_notional: float = 100.0,
) -> QuoteConfig:
    return QuoteConfig(
        num_levels=1,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=bid_target_notional,
        ask_target_notional=ask_target_notional,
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


def test_paper_decision_cycle_routes_fundable_bid_place():
    market_state = make_market_state()
    accounting_state = make_accounting_state()
    fee_schedule = make_fee_schedule()

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("cycle")

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="cycle-test",
    )

    latency_config = PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )

    result = run_paper_decision_cycle(
        market_state=market_state,
        accounting_state=accounting_state,
        order_store=order_store,
        fee_schedule=fee_schedule,
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        latency_config=latency_config,
        decision_id="cycle-1",
        processed_at_ms=5000,
    )

    assert result.quote_decision.should_quote is True
    assert len(result.quote_decision.bids) == 1
    assert result.quote_decision.asks == ()

    assert len(result.desired_orders.orders) == 1
    assert result.desired_orders.orders[0].side == "BID"

    assert len(result.oms_result.prepared_commands) == 1

    assert len(result.routed_orders) == 1
    assert result.routed_orders[0].side == "BID"
    assert result.routed_orders[0].status is PaperOrderStatus.PENDING_ARRIVAL

    assert clock.now_ms() == 1000


def test_paper_decision_cycle_uses_fee_aware_executable_capacity():
    market_state = make_market_state()
    accounting_state = make_accounting_state()
    fee_schedule = make_fee_schedule()

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("capacity")

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="capacity-test",
    )

    latency_config = PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )

    result = run_paper_decision_cycle(
        market_state=market_state,
        accounting_state=accounting_state,
        order_store=order_store,
        fee_schedule=fee_schedule,
        quote_config=make_quote_config(
            bid_target_notional=1000.0,
            ask_target_notional=1000.0,
        ),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        latency_config=latency_config,
        decision_id="capacity-1",
        processed_at_ms=5000,
    )

    assert result.capital_snapshot.total_inventory.quote_quantity == 1000.0
    assert result.capital_snapshot.executable_capacity.bid_notional < 1000.0

    assert len(result.quote_decision.bids) == 1
    assert result.quote_decision.bids[0].notional < 1000.0

    assert len(result.desired_orders.orders) == 1
    assert result.desired_orders.orders[0].side == "BID"

    assert len(result.oms_result.prepared_commands) == 1
    assert len(result.routed_orders) == 1
    assert result.routed_orders[0].status is PaperOrderStatus.PENDING_ARRIVAL


def test_existing_funded_bid_is_kept_despite_lower_available_balance():
    market_state = make_market_state()
    accounting_state = make_accounting_state()
    fee_schedule = make_fee_schedule()

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()

    existing_order = OrderState(
        client_order_id="existing-bid",
        exchange_order_id="exchange-existing-bid",
        symbol=SYMBOL,
        side="BID",
        price=99.96,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=900,
        updated_at_ms=900,
    )

    order_store.add(existing_order)

    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("keep")

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="keep-test",
    )

    latency_config = PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )

    result = run_paper_decision_cycle(
        market_state=market_state,
        accounting_state=accounting_state,
        order_store=order_store,
        fee_schedule=fee_schedule,
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=id_generator,
        audit_trail=audit_trail,
        paper_exchange=paper_exchange,
        latency_config=latency_config,
        decision_id="keep-1",
        processed_at_ms=5000,
    )

    assert (
        result.capital_snapshot.available_inventory.quote_quantity
        < result.capital_snapshot.total_inventory.quote_quantity
    )

    assert len(result.desired_orders.orders) == 1
    assert result.desired_orders.orders[0].side == "BID"
    assert result.desired_orders.orders[0].price == existing_order.price
    assert result.desired_orders.orders[0].quantity == existing_order.original_quantity

    assert len(result.oms_result.planned_actions) == 1
    assert (
        result.oms_result.planned_actions[0].action.action_type
        is ActionType.KEEP
    )

    assert result.oms_result.prepared_commands == ()
    assert result.routed_orders == ()
    assert event_queue.peek_next() is None


def test_no_quote_produces_no_place_or_paper_routing():
    market_state = make_market_state(best_bid=None)

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="no-quote-test",
    )

    result = run_paper_decision_cycle(
        market_state=market_state,
        accounting_state=make_accounting_state(),
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=ClientOrderIdGenerator("no-quote"),
        audit_trail=AuditTrail(),
        paper_exchange=paper_exchange,
        latency_config=PaperLatencyConfig(
            place_arrival_ms=40,
            place_ack_ms=70,
            cancel_arrival_ms=30,
            cancel_effective_ms=60,
        ),
        decision_id="no-quote-1",
        processed_at_ms=5000,
    )

    assert result.quote_decision.should_quote is False
    assert result.quote_decision.reason == "invalid_market_data"

    assert result.desired_orders.orders == ()
    assert result.oms_result.planned_actions == ()
    assert result.oms_result.prepared_commands == ()
    assert result.routed_orders == ()

    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1000


def test_no_quote_cancels_existing_live_order():
    market_state = make_market_state(best_bid=None)

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="no-quote-cancel-test",
    )

    paper_exchange.submit_place(
        client_order_id="existing-bid",
        symbol=SYMBOL,
        side="BID",
        price=99.96,
        quantity=1.0,
        arrival_latency_ms=0,
        ack_latency_ms=0,
    )

    paper_exchange.advance_to(1000)

    paper_order = paper_exchange.get_order("existing-bid")

    existing_order = OrderState(
        client_order_id="existing-bid",
        exchange_order_id=paper_order.exchange_order_id,
        symbol=SYMBOL,
        side="BID",
        price=99.96,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=900,
        updated_at_ms=900,
    )

    order_store.add(existing_order)

    result = run_paper_decision_cycle(
        market_state=market_state,
        accounting_state=make_accounting_state(),
        order_store=order_store,
        fee_schedule=make_fee_schedule(),
        quote_config=make_quote_config(),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=ClientOrderIdGenerator("no-quote-cancel"),
        audit_trail=AuditTrail(),
        paper_exchange=paper_exchange,
        latency_config=PaperLatencyConfig(
            place_arrival_ms=40,
            place_ack_ms=70,
            cancel_arrival_ms=30,
            cancel_effective_ms=60,
        ),
        decision_id="no-quote-cancel-1",
        processed_at_ms=5000,
    )

    assert result.quote_decision.should_quote is False
    assert result.desired_orders.orders == ()

    assert len(result.oms_result.planned_actions) == 1
    assert (
        result.oms_result.planned_actions[0].action.action_type
        is ActionType.CANCEL
    )

    assert len(result.oms_result.prepared_commands) == 1

    assert len(result.routed_orders) == 1
    assert result.routed_orders[0].status is PaperOrderStatus.CANCEL_PENDING

    assert clock.now_ms() == 1000


def test_capital_snapshot_is_built_exactly_once_per_cycle():
    accounting_state = make_accounting_state()
    fee_schedule = make_fee_schedule()

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="single-snapshot-test",
    )

    with patch(
        "integration.integration_files.paper_decision_cycle.build_capital_cycle_snapshot",
        wraps=build_capital_cycle_snapshot,
    ) as snapshot_builder:
        run_paper_decision_cycle(
            market_state=make_market_state(),
            accounting_state=accounting_state,
            order_store=order_store,
            fee_schedule=fee_schedule,
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("single-snapshot"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            latency_config=PaperLatencyConfig(
                place_arrival_ms=40,
                place_ack_ms=70,
                cancel_arrival_ms=30,
                cancel_effective_ms=60,
            ),
            decision_id="single-snapshot-1",
            processed_at_ms=5000,
        )

    snapshot_builder.assert_called_once_with(
        accounting_state,
        order_store,
        fee_schedule,
    )


def test_quote_engine_receives_total_inventory_and_executable_capacity():
    accounting_state = make_accounting_state()
    fee_schedule = make_fee_schedule()

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="quote-boundary-test",
    )

    with patch(
        "integration.integration_files.paper_decision_cycle.generate_quotes",
        wraps=generate_quotes,
    ) as quote_builder:
        result = run_paper_decision_cycle(
            market_state=make_market_state(),
            accounting_state=accounting_state,
            order_store=order_store,
            fee_schedule=fee_schedule,
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("quote-boundary"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            latency_config=PaperLatencyConfig(
                place_arrival_ms=40,
                place_ack_ms=70,
                cancel_arrival_ms=30,
                cancel_effective_ms=60,
            ),
            decision_id="quote-boundary-1",
            processed_at_ms=5000,
        )

    quote_builder.assert_called_once()

    kwargs = quote_builder.call_args.kwargs

    assert kwargs["inventory"] is result.capital_snapshot.total_inventory
    assert (
        kwargs["executable_capacity"]
        is result.capital_snapshot.executable_capacity
    )

    assert kwargs["inventory"] is not result.capital_snapshot.available_inventory


def test_new_bid_place_waits_when_available_quote_is_insufficient():
    market_state = make_market_state()

    accounting_state = AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("0"),
        quote_quantity=Decimal("1000"),
        average_cost=None,
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )

    fee_schedule = make_fee_schedule()

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()

    existing_order = OrderState(
        client_order_id="large-existing-bid",
        exchange_order_id="paper-exchange-00000001",
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        original_quantity=9.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=900,
        updated_at_ms=900,
    )

    order_store.add(existing_order)

    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="insufficient-capital-test",
    )

    paper_exchange.submit_place(
        client_order_id="large-existing-bid",
        symbol=SYMBOL,
        side="BID",
        price=100.0,
        quantity=9.0,
        arrival_latency_ms=0,
        ack_latency_ms=0,
    )

    paper_exchange.advance_to(1000)

    result = run_paper_decision_cycle(
        market_state=market_state,
        accounting_state=accounting_state,
        order_store=order_store,
        fee_schedule=fee_schedule,
        quote_config=QuoteConfig(
            num_levels=2,
            bid_k=1.0,
            ask_k=1.0,
            bid_step=0.5,
            ask_step=0.5,
            bid_target_notional=1000.0,
            ask_target_notional=0.0,
            bid_size_decay=1.0,
            ask_size_decay=1.0,
            min_spread_bps=0.0,
        ),
        instrument_constraints=instrument_constraints,
        execution_constraints=execution_constraints,
        inventory_config=make_inventory_config(),
        id_generator=ClientOrderIdGenerator("insufficient"),
        audit_trail=AuditTrail(),
        paper_exchange=paper_exchange,
        latency_config=PaperLatencyConfig(
            place_arrival_ms=40,
            place_ack_ms=70,
            cancel_arrival_ms=30,
            cancel_effective_ms=60,
        ),
        decision_id="insufficient-1",
        processed_at_ms=5000,
    )

    assert (
        result.capital_snapshot.available_inventory.quote_quantity
        < 100.0
    )

    waiting_places = [
        planned
        for planned in result.oms_result.planned_actions
        if (
            planned.action.action_type is ActionType.PLACE
            and planned.plan.reason == "insufficient_available_balance"
        )
    ]

    assert len(waiting_places) == 1

    assert all(
        prepared.command.actual_order is not None
        for prepared in result.oms_result.prepared_commands
    )

    assert all(
        routed.status is PaperOrderStatus.CANCEL_PENDING
        for routed in result.routed_orders
    )


def test_symbol_mismatch_fails_before_paper_routing():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="symbol-mismatch-test",
    )

    with pytest.raises(
        ValueError,
        match="inventory symbol must match market_state symbol",
    ):
        run_paper_decision_cycle(
            market_state=make_market_state(symbol="ETH/USDT"),
            accounting_state=make_accounting_state(),
            order_store=order_store,
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("symbol-mismatch"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            latency_config=PaperLatencyConfig(
                place_arrival_ms=40,
                place_ack_ms=70,
                cancel_arrival_ms=30,
                cancel_effective_ms=60,
            ),
            decision_id="symbol-mismatch-1",
            processed_at_ms=5000,
        )

    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1000


def test_first_routing_failure_invalidates_paper_run():
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="routing-failure-test",
    )

    paper_exchange.submit_place(
        client_order_id="route-fail-00000001",
        symbol=SYMBOL,
        side="BID",
        price=101.0,
        quantity=1.0,
        arrival_latency_ms=0,
        ack_latency_ms=0,
    )

    with pytest.raises(
        ValueError,
        match="different immutable terms",
    ):
        run_paper_decision_cycle(
            market_state=make_market_state(),
            accounting_state=make_accounting_state(),
            order_store=order_store,
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("route-fail"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            latency_config=PaperLatencyConfig(
                place_arrival_ms=40,
                place_ack_ms=70,
                cancel_arrival_ms=30,
                cancel_effective_ms=60,
            ),
            decision_id="route-fail-1",
            processed_at_ms=5000,
        )

    assert clock.now_ms() == 1000
    assert paper_exchange.failed is True
    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.advance_to(1000)
    assert clock.now_ms() == 1000


def test_equivalent_fresh_contexts_are_deterministic():
    def run_fresh_cycle():
        instrument_constraints = InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=0.0,
        )

        execution_constraints = ExecutionConstraints(
            quote_constraints=instrument_constraints,
            amount_step=0.1,
            minimum_amount=0.1,
        )

        order_store = OrderStore()
        clock = SimulatedClock(start_time_ms=1000)
        event_queue = EventQueue()

        paper_exchange = create_paper_exchange(
            clock=clock,
            event_queue=event_queue,
            execution_constraints={
                SYMBOL: execution_constraints,
            },
            execution_session_id="determinism-test",
        )

        result = run_paper_decision_cycle(
            market_state=make_market_state(),
            accounting_state=make_accounting_state(),
            order_store=order_store,
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("deterministic"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            latency_config=PaperLatencyConfig(
                place_arrival_ms=40,
                place_ack_ms=70,
                cancel_arrival_ms=30,
                cancel_effective_ms=60,
            ),
            decision_id="determinism-1",
            processed_at_ms=5000,
        )

        return result

    first = run_fresh_cycle()
    second = run_fresh_cycle()

    assert first.capital_snapshot == second.capital_snapshot
    assert first.quote_decision == second.quote_decision
    assert first.desired_orders == second.desired_orders
    assert first.oms_result.planned_actions == second.oms_result.planned_actions
    assert first.oms_result.prepared_commands == second.oms_result.prepared_commands
    assert first.routed_orders == second.routed_orders


def test_second_routing_failure_invalidates_paper_run():
    accounting_state = AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("10"),
        quote_quantity=Decimal("1000"),
        average_cost=Decimal("100"),
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )

    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )

    order_store = OrderStore()
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()

    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={
            SYMBOL: execution_constraints,
        },
        execution_session_id="batch-preflight-test",
    )

    paper_exchange.submit_place(
        client_order_id="batch-00000002",
        symbol=SYMBOL,
        side="BID",
        price=101.0,
        quantity=1.0,
        arrival_latency_ms=0,
        ack_latency_ms=0,
    )

    paper_exchange.advance_to(1000)

    assert event_queue.peek_next() is None
    existing_order = paper_exchange.get_order("batch-00000002")

    with pytest.raises(
        ValueError,
        match="different immutable terms",
    ):
        run_paper_decision_cycle(
            market_state=make_market_state(),
            accounting_state=accounting_state,
            order_store=order_store,
            fee_schedule=make_fee_schedule(),
            quote_config=make_quote_config(),
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=make_inventory_config(),
            id_generator=ClientOrderIdGenerator("batch"),
            audit_trail=AuditTrail(),
            paper_exchange=paper_exchange,
            latency_config=PaperLatencyConfig(
                place_arrival_ms=40,
                place_ack_ms=70,
                cancel_arrival_ms=30,
                cancel_effective_ms=60,
            ),
            decision_id="batch-preflight-1",
            processed_at_ms=5000,
        )

    first_order = paper_exchange.get_order("batch-00000001")
    assert first_order is not None
    assert first_order.status is PaperOrderStatus.PENDING_ARRIVAL
    assert paper_exchange.get_order("batch-00000002") == existing_order
    pending_event = event_queue.peek_next()
    assert pending_event is not None
    assert pending_event.client_order_id == first_order.client_order_id
    assert paper_exchange.failed is True
    assert clock.now_ms() == 1000

    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.advance_to(1070)
    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.submit_place(
            client_order_id="after-batch-failure",
            symbol=SYMBOL,
            side="BID",
            price=99.0,
            quantity=1.0,
            arrival_latency_ms=40,
            ack_latency_ms=70,
        )
    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.submit_cancel(
            client_order_id=first_order.client_order_id,
            arrival_latency_ms=30,
            effective_latency_ms=60,
        )

    assert clock.now_ms() == 1000
    assert event_queue.peek_next() == pending_event
    assert paper_exchange.get_order("after-batch-failure") is None
    assert paper_exchange.get_order(first_order.client_order_id) == first_order


def test_later_oms_preparation_failure_invalidates_paper_with_partial_state():
    accounting_state = AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("10"),
        quote_quantity=Decimal("1000"),
        average_cost=Decimal("100"),
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )
    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("partial-oms")
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()
    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="partial-oms-test",
    )
    latency_config = PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )
    original_error = ValueError("second OMS preparation failed")
    preparation_count = 0

    def fail_second_preparation(**kwargs):
        nonlocal preparation_count
        preparation_count += 1
        if preparation_count == 2:
            raise original_error
        return prepare_place_command(**kwargs)

    # Keep the real first preparation so OMS mutates both store and audit.
    with patch(
        "oms.oms_files.oms_engine.prepare_place_command",
        side_effect=fail_second_preparation,
    ) as prepare:
        with pytest.raises(ValueError, match="second OMS preparation failed") as caught:
            run_paper_decision_cycle(
                market_state=make_market_state(),
                accounting_state=accounting_state,
                order_store=order_store,
                fee_schedule=make_fee_schedule(),
                quote_config=make_quote_config(),
                instrument_constraints=instrument_constraints,
                execution_constraints=execution_constraints,
                inventory_config=make_inventory_config(),
                id_generator=id_generator,
                audit_trail=audit_trail,
                paper_exchange=paper_exchange,
                latency_config=latency_config,
                decision_id="partial-oms-decision",
                processed_at_ms=5000,
            )

    assert prepare.call_count == 2
    assert caught.value is original_error
    active_orders = order_store.active_orders(SYMBOL)
    assert len(active_orders) == 1
    first_order = active_orders[0]
    assert first_order.status is OrderStatus.PENDING_NEW
    assert first_order.client_order_id == "partial-oms-00000001"
    assert id_generator.next_sequence == 2
    entries = audit_trail.entries_for_decision("partial-oms-decision")
    assert tuple(entry.event_type for entry in entries) == (
        AuditEventType.ACTION_PLANNED,
        AuditEventType.COMMAND_PREPARED,
        AuditEventType.ORDER_STATE_UPDATED,
        AuditEventType.ACTION_PLANNED,
    )
    prepared_command = entries[1].prepared_command
    assert prepared_command is not None
    assert prepared_command.order == first_order
    assert entries[2].order_state == first_order

    # Routing never started, but the partial OMS state is not rolled back.
    assert paper_exchange.get_order(first_order.client_order_id) is None
    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1000
    assert paper_exchange.failed is True
    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.advance_to(1070)
    with pytest.raises(RuntimeError, match="run is invalid"):
        route_prepared_command(prepared_command, paper_exchange, latency_config)
    assert order_store.active_orders(SYMBOL) == active_orders
    assert audit_trail.entries() == entries
    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1000


def test_oms_preparation_interrupt_preserves_partial_state_and_invalidates_paper():
    accounting_state = AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("10"),
        quote_quantity=Decimal("1000"),
        average_cost=Decimal("100"),
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )
    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("oms-interrupt")
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()
    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="oms-interrupt-test",
    )
    latency_config = PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )
    original_interrupt = KeyboardInterrupt("second OMS preparation interrupted")
    preparation_count = 0

    def interrupt_second_preparation(**kwargs):
        nonlocal preparation_count
        preparation_count += 1
        if preparation_count == 2:
            raise original_interrupt
        return prepare_place_command(**kwargs)

    # The first preparation is real; the second interrupts its partial OMS batch.
    with patch(
        "oms.oms_files.oms_engine.prepare_place_command",
        side_effect=interrupt_second_preparation,
    ) as prepare:
        with pytest.raises(KeyboardInterrupt) as caught:
            run_paper_decision_cycle(
                market_state=make_market_state(),
                accounting_state=accounting_state,
                order_store=order_store,
                fee_schedule=make_fee_schedule(),
                quote_config=make_quote_config(),
                instrument_constraints=instrument_constraints,
                execution_constraints=execution_constraints,
                inventory_config=make_inventory_config(),
                id_generator=id_generator,
                audit_trail=audit_trail,
                paper_exchange=paper_exchange,
                latency_config=latency_config,
                decision_id="oms-interrupt-decision",
                processed_at_ms=5000,
            )

    assert prepare.call_count == 2
    assert caught.value is original_interrupt
    active_orders = order_store.active_orders(SYMBOL)
    assert len(active_orders) == 1
    first_order = active_orders[0]
    assert first_order.status is OrderStatus.PENDING_NEW
    assert first_order.client_order_id == "oms-interrupt-00000001"
    assert id_generator.next_sequence == 2
    entries = audit_trail.entries_for_decision("oms-interrupt-decision")
    assert tuple(entry.event_type for entry in entries) == (
        AuditEventType.ACTION_PLANNED,
        AuditEventType.COMMAND_PREPARED,
        AuditEventType.ORDER_STATE_UPDATED,
        AuditEventType.ACTION_PLANNED,
    )
    prepared_command = entries[1].prepared_command
    assert prepared_command is not None
    assert prepared_command.order == first_order
    assert entries[2].order_state == first_order
    assert paper_exchange.get_order(first_order.client_order_id) is None
    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1000
    assert paper_exchange.failed is True

    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.advance_to(1070)
    with pytest.raises(RuntimeError, match="run is invalid"):
        route_prepared_command(prepared_command, paper_exchange, latency_config)
    assert order_store.active_orders(SYMBOL) == active_orders
    assert audit_trail.entries() == entries
    assert event_queue.peek_next() is None
    assert clock.now_ms() == 1000


def test_routing_interrupt_preserves_prepared_and_routed_state_and_invalidates_paper():
    accounting_state = AccountingState(
        symbol=SYMBOL,
        base_quantity=Decimal("10"),
        quote_quantity=Decimal("1000"),
        average_cost=Decimal("100"),
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )
    instrument_constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )
    execution_constraints = ExecutionConstraints(
        quote_constraints=instrument_constraints,
        amount_step=0.1,
        minimum_amount=0.1,
    )
    order_store = OrderStore()
    audit_trail = AuditTrail()
    id_generator = ClientOrderIdGenerator("routing-interrupt")
    clock = SimulatedClock(start_time_ms=1000)
    event_queue = EventQueue()
    paper_exchange = create_paper_exchange(
        clock=clock,
        event_queue=event_queue,
        execution_constraints={SYMBOL: execution_constraints},
        execution_session_id="routing-interrupt-test",
    )
    latency_config = PaperLatencyConfig(
        place_arrival_ms=40,
        place_ack_ms=70,
        cancel_arrival_ms=30,
        cancel_effective_ms=60,
    )
    original_interrupt = KeyboardInterrupt("second routing interrupted")
    routing_count = 0

    def interrupt_second_route(**kwargs):
        nonlocal routing_count
        routing_count += 1
        if routing_count == 2:
            raise original_interrupt
        return route_prepared_command(**kwargs)

    # OMS completes and the first command reaches Paper before routing interrupts.
    with patch(
        "integration.integration_files.paper_decision_cycle.route_prepared_command",
        side_effect=interrupt_second_route,
    ) as route:
        with pytest.raises(KeyboardInterrupt) as caught:
            run_paper_decision_cycle(
                market_state=make_market_state(),
                accounting_state=accounting_state,
                order_store=order_store,
                fee_schedule=make_fee_schedule(),
                quote_config=make_quote_config(),
                instrument_constraints=instrument_constraints,
                execution_constraints=execution_constraints,
                inventory_config=make_inventory_config(),
                id_generator=id_generator,
                audit_trail=audit_trail,
                paper_exchange=paper_exchange,
                latency_config=latency_config,
                decision_id="routing-interrupt-decision",
                processed_at_ms=5000,
            )

    assert route.call_count == 2
    assert caught.value is original_interrupt
    active_orders = order_store.active_orders(SYMBOL)
    assert len(active_orders) == 2
    assert all(order.status is OrderStatus.PENDING_NEW for order in active_orders)
    assert id_generator.next_sequence == 3
    entries = audit_trail.entries_for_decision("routing-interrupt-decision")
    assert tuple(entry.event_type for entry in entries) == (
        AuditEventType.ACTION_PLANNED,
        AuditEventType.COMMAND_PREPARED,
        AuditEventType.ORDER_STATE_UPDATED,
        AuditEventType.ACTION_PLANNED,
        AuditEventType.COMMAND_PREPARED,
        AuditEventType.ORDER_STATE_UPDATED,
    )
    first_prepared = entries[1].prepared_command
    second_prepared = entries[4].prepared_command
    assert first_prepared is not None
    assert second_prepared is not None
    assert (
        order_store.get_by_client_id(first_prepared.order.client_order_id)
        == first_prepared.order
    )
    assert (
        order_store.get_by_client_id(second_prepared.order.client_order_id)
        == second_prepared.order
    )
    first_paper_order = paper_exchange.get_order(first_prepared.order.client_order_id)
    assert first_paper_order is not None
    assert first_paper_order.status is PaperOrderStatus.PENDING_ARRIVAL
    assert paper_exchange.get_order(second_prepared.order.client_order_id) is None
    pending_event = event_queue.peek_next()
    assert pending_event is not None
    assert pending_event.client_order_id == first_prepared.order.client_order_id
    assert clock.now_ms() == 1000
    assert paper_exchange.failed is True

    with pytest.raises(RuntimeError, match="run is invalid"):
        paper_exchange.advance_to(1070)
    with pytest.raises(RuntimeError, match="run is invalid"):
        route_prepared_command(second_prepared, paper_exchange, latency_config)
    assert order_store.active_orders(SYMBOL) == active_orders
    assert audit_trail.entries() == entries
    assert (
        paper_exchange.get_order(first_prepared.order.client_order_id)
        == first_paper_order
    )
    assert paper_exchange.get_order(second_prepared.order.client_order_id) is None
    assert event_queue.peek_next() == pending_event
    assert clock.now_ms() == 1000
