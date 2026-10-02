from decimal import Decimal

import pytest

from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from integration.integration_files.quote_inventory_bridge import (
    build_quote_inventory_states,
)
from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)
from oms.oms_files.order_store import OrderStore

from market_data.market_files.market_state import MarketState

from oms.oms_files.diff_engine import (
    ActionType,
    diff_orders,
)
from oms.oms_files.order_normalizer import (
    ExecutionConstraints,
    normalize_quote_decision,
)

from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
    generate_quotes,
)


D = Decimal


def make_state(
    *,
    base: str = "2",
    quote: str = "1000",
) -> AccountingState:
    return AccountingState(
        symbol="BTC/USDT",
        base_quantity=D(base),
        quote_quantity=D(quote),
        average_cost=D("100") if D(base) > 0 else None,
        realized_pnl=D("0"),
        fees_paid_quote=D("0"),
    )


def make_fee_schedule() -> FeeSchedule:
    return FeeSchedule(
        maker_rate=D("0.001"),
        taker_rate=D("0.002"),
    )


def make_order(
    *,
    side: str,
    quantity: float,
    price: float = 100.0,
    status: OrderStatus = OrderStatus.OPEN,
    client_order_id: str = "order-1",
) -> OrderState:
    exchange_order_id = (
        None
        if status is OrderStatus.PENDING_NEW
        else f"exchange-{client_order_id}"
    )

    return OrderState(
        client_order_id=client_order_id,
        exchange_order_id=exchange_order_id,
        symbol="BTC/USDT",
        side=side,
        price=price,
        original_quantity=quantity,
        filled_quantity=0.0,
        status=status,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )


def test_bridge_without_active_orders_returns_total_as_available():
    state = make_state()
    store = OrderStore()

    total, available = build_quote_inventory_states(
        state,
        store,
        make_fee_schedule(),
    )

    assert total.symbol == "BTC/USDT"
    assert total.base_quantity == 2.0
    assert total.quote_quantity == 1000.0

    assert available == total


def test_bridge_bid_reservation_reduces_available_quote():
    state = make_state()
    store = OrderStore()

    store.add(
        make_order(
            side="BID",
            quantity=2.0,
            price=100.0,
        )
    )

    total, available = build_quote_inventory_states(
        state,
        store,
        make_fee_schedule(),
    )

    assert total.quote_quantity == 1000.0
    assert available.quote_quantity == 799.8

    assert total.base_quantity == 2.0
    assert available.base_quantity == 2.0


def test_bridge_ask_reservation_reduces_available_base():
    state = make_state()
    store = OrderStore()

    store.add(
        make_order(
            side="ASK",
            quantity=0.5,
        )
    )

    total, available = build_quote_inventory_states(
        state,
        store,
        make_fee_schedule(),
    )

    assert total.base_quantity == 2.0
    assert available.base_quantity == 1.5

    assert total.quote_quantity == 1000.0
    assert available.quote_quantity == 1000.0


def test_bridge_pending_new_order_already_reserves_balance():
    state = make_state()
    store = OrderStore()

    store.add(
        make_order(
            side="BID",
            quantity=1.0,
            status=OrderStatus.PENDING_NEW,
        )
    )

    _, available = build_quote_inventory_states(
        state,
        store,
        make_fee_schedule(),
    )

    assert available.quote_quantity == 899.9


def test_bridge_ignores_inactive_orders():
    state = make_state()
    store = OrderStore()

    store.add(
        OrderState(
            client_order_id="cancelled-order",
            exchange_order_id="exchange-cancelled",
            symbol="BTC/USDT",
            side="BID",
            price=100.0,
            original_quantity=1.0,
            filled_quantity=0.0,
            status=OrderStatus.CANCELLED,
            cancel_pending=False,
            created_at_ms=1000,
            updated_at_ms=1000,
        )
    )

    total, available = build_quote_inventory_states(
        state,
        store,
        make_fee_schedule(),
    )

    assert available == total


def test_bridge_rejects_invalid_inputs():
    state = make_state()
    store = OrderStore()
    fees = make_fee_schedule()

    with pytest.raises(ValueError, match="state must be"):
        build_quote_inventory_states(
            object(),
            store,
            fees,
        )

    with pytest.raises(ValueError, match="order_store must be"):
        build_quote_inventory_states(
            state,
            object(),
            fees,
        )

    with pytest.raises(ValueError, match="fee_schedule must be"):
        build_quote_inventory_states(
            state,
            store,
            object(),
        )


def test_bridge_fails_if_decimal_cannot_cross_float_contract():
    state = AccountingState(
        symbol="BTC/USDT",
        base_quantity=D("0.123456789012345678901"),
        quote_quantity=D("1000"),
        average_cost=D("100"),
        realized_pnl=D("0"),
        fees_paid_quote=D("0"),
    )

    with pytest.raises(ValueError, match="cannot be represented exactly"):
        build_quote_inventory_states(
            state,
            OrderStore(),
            make_fee_schedule(),
        )


def test_fully_reserved_active_order_remains_in_desired_book():
    from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
    state = AccountingState(
        symbol="BTC/USDT",
        base_quantity=D("0"),
        quote_quantity=D("99.099"),
        average_cost=None,
        realized_pnl=D("0"),
        fees_paid_quote=D("0"),
    )

    fees = FeeSchedule(
        maker_rate=D("0.001"),
        taker_rate=D("0"),
    )

    store = OrderStore()

    active_bid = OrderState(
        client_order_id="bid-1",
        exchange_order_id="exchange-bid-1",
        symbol="BTC/USDT",
        side="BID",
        price=99.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )

    store.add(active_bid)

    total_inventory, available_inventory = build_quote_inventory_states(
        state,
        store,
        fees,
    )

    # 1 @ 99 plus 0.1% maker fee reserves the entire quote balance.
    assert total_inventory.quote_quantity == 99.099
    assert available_inventory.quote_quantity == 0.0

    market_state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.0,
        best_ask=101.0,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=0.0,
        sell_volume_5s=0.0,
    )

    quote_config = QuoteConfig(
        num_levels=1,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=1.0,
        ask_step=1.0,
        bid_target_notional=99.0,
        ask_target_notional=0.0,
        bid_size_decay=1.0,
        ask_size_decay=1.0,
        min_spread_bps=0.0,
    )

    inventory_config = InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.0,
        min_base_ratio=0.0,
        max_base_ratio=1.0,
    )

    quote_constraints = InstrumentConstraints(
        tick_size=1.0,
        minimum_order_notional=0.0,
    )

    decision = generate_quotes(
        market_state=market_state,
        config=quote_config,
        constraints=quote_constraints,
        inventory=total_inventory,
        inventory_config=inventory_config,
        executable_capacity=build_quote_executable_capacity(state, fees),
    )

    execution_constraints = ExecutionConstraints(
        quote_constraints=quote_constraints,
        amount_step=1.0,
        minimum_amount=1.0,
    )

    desired = normalize_quote_decision(
        decision,
        execution_constraints,
    )

    actions = diff_orders(
        desired,
        store.active_orders("BTC/USDT"),
    )

    # The existing order already owns the reserved capital.
    # Reservation must not make it disappear from the desired total book.
    assert decision.should_quote
    assert len(decision.bids) == 1

    assert len(actions) == 1
    assert actions[0].action_type is ActionType.KEEP
    assert actions[0].actual_order == active_bid


def test_engine_placed_ask_remains_in_desired_book_while_it_reserves_base():
    from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
    # ASK capacity is base * reference price (100) but the level is priced at 101,
    # so the engine never sizes an ask to the whole base. Use the order the engine
    # itself would place, then check that reserving it does not change the book.
    market_state = MarketState(
        symbol="BTC/USDT", local_timestamp_ms=1000, ticker_timestamp_ms=1000,
        ticker_received_ms=1000, depth_timestamp_ms=1000, depth_received_ms=1000,
        trade_timestamp_ms=1000, trade_received_ms=1000, best_bid=99.0, best_ask=101.0,
        bid_quantity=10.0, ask_quantity=10.0, bid_depth=1000.0, ask_depth=1000.0,
        buy_volume_5s=0.0, sell_volume_5s=0.0,
    )
    quote_config = QuoteConfig(
        num_levels=1, bid_k=1.0, ask_k=1.0, bid_step=1.0, ask_step=1.0,
        bid_target_notional=0.0, ask_target_notional=1000.0,
        bid_size_decay=1.0, ask_size_decay=1.0, min_spread_bps=0.0,
    )
    inventory_config = InventoryConfig(
        target_base_ratio=0.5, k_skew_strength=0.0, min_base_ratio=0.0, max_base_ratio=1.0,
    )
    quote_constraints = InstrumentConstraints(tick_size=1.0, minimum_order_notional=0.0)
    execution_constraints = ExecutionConstraints(
        quote_constraints=quote_constraints, amount_step=1.0, minimum_amount=1.0,
    )

    def plan(store):
        state = make_state(base="2", quote="0")
        total, available = build_quote_inventory_states(state, store, make_fee_schedule())
        decision = generate_quotes(
            market_state=market_state, config=quote_config, constraints=quote_constraints,
            inventory=total, inventory_config=inventory_config,
            executable_capacity=build_quote_executable_capacity(state, make_fee_schedule()),
        )
        desired = normalize_quote_decision(decision, execution_constraints)
        return total, available, desired, diff_orders(desired, store.active_orders(state.symbol))

    total, available, desired_free, _ = plan(OrderStore())
    assert available == total
    (placed,) = desired_free.orders
    assert (placed.side, placed.price, placed.quantity) == ("ASK", 101.0, 1.0)

    store = OrderStore()
    active_ask = make_order(
        side="ASK", quantity=placed.quantity, price=placed.price, client_order_id="ask-1",
    )
    store.add(active_ask)
    total, available, desired_reserved, actions = plan(store)

    assert total.base_quantity == 2.0
    assert available.base_quantity == 1.0
    assert desired_reserved == desired_free
    assert len(actions) == 1
    assert actions[0].action_type is ActionType.KEEP
    assert actions[0].actual_order == active_ask


def test_executable_capacity_uses_total_capital_with_fee_aware_bid_only():
    from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
    from decimal import localcontext
    state = make_state()
    capacity = build_quote_executable_capacity(state, make_fee_schedule())
    assert capacity.symbol == state.symbol
    assert capacity.ask_base_quantity == 2.0
    with localcontext() as context:
        context.prec = 100
        assert D(str(capacity.bid_notional)) * D("1.001") <= state.quote_quantity
        assert capacity.bid_notional > 999.0
    zero_fees = FeeSchedule(D("0"), D("0.5"))
    for quote in ("1000", "0.1", "99.099"):
        zero_state = make_state(quote=quote)
        total, _ = build_quote_inventory_states(zero_state, OrderStore(), zero_fees)
        assert build_quote_executable_capacity(zero_state, zero_fees).bid_notional == total.quote_quantity
    assert build_quote_executable_capacity(make_state(base="0", quote="0"), zero_fees).bid_notional == 0.0
    for fees in (make_fee_schedule(), zero_fees):
        store = OrderStore()
        store.add(make_order(side="BID", quantity=1.0))
        store.add(make_order(side="ASK", quantity=1.0, client_order_id="ask"))
        _, available = build_quote_inventory_states(state, store, fees)
        reserved_capacity = build_quote_executable_capacity(state, fees)
        assert reserved_capacity == (capacity if fees == make_fee_schedule() else build_quote_executable_capacity(state, zero_fees))
        assert reserved_capacity.bid_notional > available.quote_quantity
        assert reserved_capacity.ask_base_quantity > available.base_quantity


def test_capacity_decimal_division_is_conservative_even_for_tiny_fee_and_low_precision():
    from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
    from common.quantities import add_quantities
    from decimal import localcontext
    state = make_state(base="0", quote="1000")
    for fee in ("0.001", "1e-40", "2", "1e100"):
        with localcontext() as context:
            context.prec = 6
            fees = FeeSchedule(D(fee), D("0"))
            capacity = build_quote_executable_capacity(state, fees)
        with localcontext() as context:
            context.prec = 300
            denominator = add_quantities(D(1), D(fee))
            assert D(str(capacity.bid_notional)) * denominator <= state.quote_quantity
        assert 0 <= capacity.bid_notional < 1000.0


def test_conservative_capacity_conversion_has_no_epsilon_or_overflow():
    from common.quantities import quantity_to_float_down
    import math
    for amount in (D("0"), D("0.1"), D("999.000999000999000999000999"), D("1e-1000"), D("1.000000000000000000000001")):
        result = quantity_to_float_down(amount)
        assert math.isfinite(result) and 0 <= D(str(result)) <= amount
    assert quantity_to_float_down(D("0.1")) == 0.1
    for amount in (D("-1"), D("NaN"), D("Infinity"), D("1e1000"), 1.0, None):
        with pytest.raises(ValueError):
            quantity_to_float_down(amount)


def test_executable_capacity_rejects_invalid_boundary_inputs():
    from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
    for state, fees in ((None, make_fee_schedule()), (make_state(), None)):
        with pytest.raises(ValueError):
            build_quote_executable_capacity(state, fees)
