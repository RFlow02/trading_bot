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