"""One immutable set of capital views from one active-order read."""

from dataclasses import FrozenInstanceError, fields, replace
from decimal import Decimal
from unittest.mock import patch

import pytest

from accounting.accounting_files.balance_engine import calculate_available_balance
from integration.integration_files.oms_capital_bridge import build_pre_trade_capital_budget
from integration.integration_files.quote_inventory_bridge import (
    build_quote_executable_capacity,
    build_quote_inventory_states,
)
from integration.integration_tests.test_quote_inventory_bridge import (
    make_fee_schedule,
    make_order,
    make_state,
)
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_store import OrderStore


def build_snapshot(state=None, store=None, fees=None):
    from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
    return build_capital_cycle_snapshot(
        make_state() if state is None else state,
        OrderStore() if store is None else store,
        make_fee_schedule() if fees is None else fees,
    )


def test_empty_store_returns_total_available_and_fee_aware_capacity():
    state, fees = make_state(), make_fee_schedule()
    snapshot = build_snapshot(state, fees=fees)
    assert snapshot.total_inventory == snapshot.available_inventory
    assert snapshot.total_inventory.base_quantity == 2.0
    assert snapshot.total_inventory.quote_quantity == 1000.0
    assert 999.0 < snapshot.executable_capacity.bid_notional < 1000.0
    assert snapshot.executable_capacity.ask_base_quantity == 2.0
    budget = snapshot.pre_trade_capital_budget
    assert budget.base_quantity == state.base_quantity
    assert budget.quote_quantity == state.quote_quantity
    assert budget.maker_fee_rate == fees.maker_rate
    assert all(isinstance(value, Decimal) for value in (
        budget.base_quantity, budget.quote_quantity, budget.maker_fee_rate,
    ))


def test_bid_reservation_changes_only_available_quote_and_budget():
    state, fees, store = make_state(), make_fee_schedule(), OrderStore()
    store.add(make_order(side="BID", quantity=1.0))
    snapshot = build_snapshot(state, store, fees)
    assert snapshot.total_inventory.quote_quantity == 1000.0
    assert snapshot.executable_capacity == build_quote_executable_capacity(state, fees)
    assert snapshot.available_inventory.quote_quantity == 899.9
    assert snapshot.pre_trade_capital_budget.quote_quantity == Decimal("899.9")
    assert snapshot.available_inventory.base_quantity == snapshot.total_inventory.base_quantity


def test_ask_reservation_changes_only_available_base_and_budget():
    state, fees, store = make_state(), make_fee_schedule(), OrderStore()
    store.add(make_order(side="ASK", quantity=0.5))
    snapshot = build_snapshot(state, store, fees)
    assert snapshot.total_inventory.base_quantity == 2.0
    assert snapshot.executable_capacity.ask_base_quantity == 2.0
    assert snapshot.executable_capacity == build_quote_executable_capacity(state, fees)
    assert snapshot.available_inventory.base_quantity == 1.5
    assert snapshot.pre_trade_capital_budget.base_quantity == Decimal("1.5")
    assert snapshot.available_inventory.quote_quantity == snapshot.total_inventory.quote_quantity


def test_cancel_pending_orders_keep_bid_and_ask_reservations():
    for side in ("BID", "ASK"):
        store = OrderStore()
        store.add(replace(make_order(side=side, quantity=1.0), cancel_pending=True))
        snapshot = build_snapshot(store=store)
        assert snapshot.total_inventory.base_quantity == 2.0
        assert snapshot.total_inventory.quote_quantity == 1000.0
        budget = snapshot.pre_trade_capital_budget
        assert budget.base_quantity == (Decimal("1") if side == "ASK" else Decimal("2"))
        assert budget.quote_quantity == (Decimal("899.9") if side == "BID" else Decimal("1000"))


def test_mixed_reservations_share_one_available_balance():
    store = OrderStore()
    store.add(make_order(side="BID", quantity=1.0, client_order_id="bid"))
    store.add(make_order(side="ASK", quantity=0.5, client_order_id="ask"))
    snapshot = build_snapshot(store=store)
    assert snapshot.total_inventory.base_quantity == 2.0
    assert snapshot.total_inventory.quote_quantity == 1000.0
    assert snapshot.executable_capacity.ask_base_quantity == 2.0
    assert snapshot.available_inventory.base_quantity == 1.5
    assert snapshot.available_inventory.quote_quantity == 899.9
    assert snapshot.pre_trade_capital_budget.base_quantity == Decimal("1.5")
    assert snapshot.pre_trade_capital_budget.quote_quantity == Decimal("899.9")


def test_active_orders_and_available_balance_are_read_exactly_once():
    from integration.integration_files import capital_cycle_snapshot as module
    state, fees, store = make_state(), make_fee_schedule(), OrderStore()
    store.add(make_order(side="BID", quantity=1.0))
    orders = store.active_orders(state.symbol)
    with (
        patch.object(store, "active_orders", side_effect=[orders, AssertionError("second read")]) as read,
        patch.object(module, "calculate_available_balance", wraps=calculate_available_balance) as available,
    ):
        snapshot = module.build_capital_cycle_snapshot(state, store, fees)
    read.assert_called_once_with(state.symbol)
    available.assert_called_once_with(state, orders, fees)
    assert available.call_args.args[1] is orders
    assert snapshot.pre_trade_capital_budget.quote_quantity == Decimal("899.9")


def test_over_reserved_capital_fails_closed_on_either_side():
    for side, quantity in (("BID", 10.0), ("ASK", 3.0)):
        store = OrderStore()
        store.add(make_order(side=side, quantity=quantity))
        with pytest.raises(ValueError, match="reserved .* exceeds"):
            build_snapshot(store=store)


def test_invalid_boundary_inputs_fail_before_reading_orders():
    from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
    state, store, fees = make_state(), OrderStore(), make_fee_schedule()
    for index, name in enumerate(("state", "order_store", "fee_schedule")):
        for invalid in (None, object(), {}, True):
            inputs = [state, store, fees]
            inputs[index] = invalid
            with patch.object(store, "active_orders") as read:
                with pytest.raises(ValueError, match=name):
                    build_capital_cycle_snapshot(*inputs)
                read.assert_not_called()


def test_snapshot_and_all_contained_views_are_immutable():
    snapshot = build_snapshot()
    for field in fields(snapshot):
        value = getattr(snapshot, field.name)
        with pytest.raises(FrozenInstanceError):
            setattr(snapshot, field.name, value)
        with pytest.raises(FrozenInstanceError):
            value.symbol = "ETH/USDT"


def test_snapshot_contains_only_four_typed_views_with_one_symbol():
    snapshot = build_snapshot()
    assert tuple(field.name for field in fields(snapshot)) == (
        "total_inventory", "available_inventory", "executable_capacity", "pre_trade_capital_budget",
    )
    assert {getattr(snapshot, field.name).symbol for field in fields(snapshot)} == {"BTC/USDT"}
    for field in fields(snapshot):
        mismatched = replace(getattr(snapshot, field.name), symbol="ETH/USDT")
        with pytest.raises(ValueError, match="symbol"):
            replace(snapshot, **{field.name: mismatched})


def test_snapshot_matches_legacy_bridges_on_static_state():
    state, fees = make_state(), make_fee_schedule()
    for status in (OrderStatus.OPEN, OrderStatus.PENDING_NEW, OrderStatus.PARTIAL):
        store = OrderStore()
        bid = make_order(
            side="BID", quantity=1.0, client_order_id="bid",
            status=OrderStatus.OPEN if status is OrderStatus.PARTIAL else status,
        )
        if status is OrderStatus.PARTIAL:
            bid = replace(bid, status=status, filled_quantity=0.5)
        store.add(bid)
        store.add(make_order(side="ASK", quantity=0.5, client_order_id="ask"))
        snapshot = build_snapshot(state, store, fees)
        total, available = build_quote_inventory_states(state, store, fees)
        assert snapshot.total_inventory == total
        assert snapshot.available_inventory == available
        assert snapshot.executable_capacity == build_quote_executable_capacity(state, fees)
        assert snapshot.pre_trade_capital_budget == build_pre_trade_capital_budget(state, store, fees)
        assert build_snapshot(state, store, fees) == snapshot


def test_snapshot_rejects_invalid_contained_view_types():
    snapshot = build_snapshot()
    for field in fields(snapshot):
        for invalid in (None, object(), {}):
            with pytest.raises(ValueError, match=field.name):
                replace(snapshot, **{field.name: invalid})


def test_float_boundary_rejects_unrepresentable_total_instead_of_rounding():
    for state in (make_state(base="0.123456789012345678901"), make_state(quote="1e400")):
        with pytest.raises(ValueError, match="cannot be represented exactly"):
            build_snapshot(state)


def test_snapshot_rejects_incoherent_available_budget_or_physical_capacity():
    snapshot = build_snapshot()
    for changed in (
        {"available_inventory": replace(snapshot.available_inventory, base_quantity=3.0)},
        {"available_inventory": replace(snapshot.available_inventory, quote_quantity=1001.0)},
        {"executable_capacity": replace(snapshot.executable_capacity, bid_notional=1001.0)},
        {"executable_capacity": replace(snapshot.executable_capacity, ask_base_quantity=3.0)},
        {"pre_trade_capital_budget": replace(snapshot.pre_trade_capital_budget, base_quantity=Decimal("1"))},
        {"pre_trade_capital_budget": replace(snapshot.pre_trade_capital_budget, quote_quantity=Decimal("999"))},
    ):
        with pytest.raises(ValueError):
            replace(snapshot, **changed)


def test_later_order_store_changes_do_not_mutate_captured_views():
    state, fees, store = make_state(), make_fee_schedule(), OrderStore()
    before = build_snapshot(state, store, fees)
    store.add(make_order(side="BID", quantity=1.0))
    after = build_snapshot(state, store, fees)
    assert before.available_inventory.quote_quantity == 1000.0
    assert before.pre_trade_capital_budget.quote_quantity == Decimal("1000")
    assert after.available_inventory.quote_quantity == 899.9
    assert after.pre_trade_capital_budget.quote_quantity == Decimal("899.9")
    assert before.total_inventory == after.total_inventory
    assert before.executable_capacity == after.executable_capacity
