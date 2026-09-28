from dataclasses import replace

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_store import OrderStore


def build_open_order(**overrides):
    data = {
        "client_order_id": "client_001",
        "exchange_order_id": "exchange_001",
        "symbol": "BTC/USDT",
        "side": "BID",
        "price": 100.0,
        "original_quantity": 1.0,
        "filled_quantity": 0.0,
        "status": OrderStatus.OPEN,
        "cancel_pending": False,
        "created_at_ms": 1000,
        "updated_at_ms": 1000,
        "last_exchange_event_ms": None,
    }

    data.update(overrides)

    return OrderState(**data)


def test_update_assigns_exchange_id():
    store = OrderStore()

    pending = OrderState(
        client_order_id="client_001",
        exchange_order_id=None,
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.PENDING_NEW,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    store.add(pending)

    opened = replace(
        pending,
        exchange_order_id="exchange_001",
        status=OrderStatus.OPEN,
        updated_at_ms=1100,
    )

    store.update(opened)

    assert store.get_by_client_id("client_001") == opened
    assert store.get_by_exchange_id("exchange_001") == opened


def test_update_replaces_existing_snapshot():
    store = OrderStore()

    opened = build_open_order()
    store.add(opened)

    partial = replace(
        opened,
        status=OrderStatus.PARTIAL,
        filled_quantity=0.3,
        updated_at_ms=1100,
    )

    store.update(partial)

    assert store.get_by_client_id("client_001") == partial
    assert store.get_by_exchange_id("exchange_001") == partial


def test_update_rejects_exchange_id_owned_by_another_order():
    store = OrderStore()

    first = build_open_order()

    second = OrderState(
        client_order_id="client_002",
        exchange_order_id=None,
        symbol="ETH/USDT",
        side="ASK",
        price=200.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.PENDING_NEW,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    store.add(first)
    store.add(second)

    conflicting = replace(
        second,
        exchange_order_id="exchange_001",
        status=OrderStatus.OPEN,
        updated_at_ms=1100,
    )

    try:
        store.update(conflicting)
    except ValueError:
        return

    raise AssertionError(
        "update must reject exchange_order_id owned by another order"
    )


def test_active_orders_returns_only_active_orders_for_symbol():
    store = OrderStore()

    open_order = build_open_order(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
    )

    partial_order = build_open_order(
        client_order_id="client_002",
        exchange_order_id="exchange_002",
        status=OrderStatus.PARTIAL,
        filled_quantity=0.3,
    )

    filled_order = build_open_order(
        client_order_id="client_003",
        exchange_order_id="exchange_003",
        status=OrderStatus.FILLED,
        filled_quantity=1.0,
    )

    other_symbol = build_open_order(
        client_order_id="client_004",
        exchange_order_id="exchange_004",
        symbol="ETH/USDT",
    )

    store.add(open_order)
    store.add(partial_order)
    store.add(filled_order)
    store.add(other_symbol)

    result = store.active_orders("BTC/USDT")

    assert result == (
        open_order,
        partial_order,
    )


def test_active_orders_are_sorted_by_client_order_id():
    store = OrderStore()

    second = build_open_order(
        client_order_id="client_002",
        exchange_order_id="exchange_002",
    )

    first = build_open_order(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
    )

    store.add(second)
    store.add(first)

    result = store.active_orders("BTC/USDT")

    assert result == (
        first,
        second,
    )