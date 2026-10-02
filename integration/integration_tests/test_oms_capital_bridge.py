from dataclasses import replace
from decimal import Decimal

import pytest

from accounting.accounting_files.balance_engine import calculate_order_reservation
from integration.integration_files.oms_capital_bridge import build_pre_trade_capital_budget
from integration.integration_tests.test_quote_inventory_bridge import (
    make_fee_schedule,
    make_order,
    make_state,
)
from oms.oms_files.action_planner import PlanStatus
from oms.oms_files.diff_engine import ActionType
from oms.oms_files.oms_engine import build_oms_plan
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from oms.oms_files.pre_trade_capital import consume_place_budget


def test_capital_bridge_preserves_decimal_balances_and_maker_fee():
    state = make_state(
        base="0.12345678901234567890123",
        quote="1000.000000000000000000001",
    )
    fees = make_fee_schedule()
    funds = build_pre_trade_capital_budget(state, OrderStore(), fees)

    assert funds.symbol == state.symbol
    assert funds.base_quantity == state.base_quantity
    assert funds.quote_quantity == state.quote_quantity
    assert funds.maker_fee_rate == fees.maker_rate
    assert all(isinstance(value, Decimal) for value in (
        funds.base_quantity, funds.quote_quantity, funds.maker_fee_rate,
    ))


def test_active_and_cancel_pending_bid_reservations_prevent_double_funding():
    for cancel_pending in (False, True):
        state = make_state(base="0", quote="99.099")
        existing = replace(
            make_order(side="BID", quantity=1.0, price=99.0),
            cancel_pending=cancel_pending,
        )
        store = OrderStore()
        store.add(existing)
        funds = build_pre_trade_capital_budget(state, store, make_fee_schedule())
        desired = DesiredOrderSet(state.symbol, (
            DesiredOrder(state.symbol, "BID", 99.0, 1.0),
            DesiredOrder(state.symbol, "BID", 100.0, 0.1),
        ))

        plans = build_oms_plan(desired, store, capital_budget=funds)

        assert funds.quote_quantity == Decimal("0")
        assert plans[0].action.action_type is ActionType.KEEP
        assert plans[1].action.action_type is ActionType.PLACE
        assert plans[1].plan.status is PlanStatus.WAIT
        assert plans[1].plan.commands == ()
        assert plans[1].plan.reason == "insufficient_available_balance"
        assert store.active_orders(state.symbol) == (existing,)


def test_cancel_pending_ask_reservation_prevents_double_funding():
    state = make_state(base="1", quote="1000")
    existing = replace(
        make_order(side="ASK", quantity=1.0, price=99.0),
        cancel_pending=True,
    )
    store = OrderStore()
    store.add(existing)
    funds = build_pre_trade_capital_budget(state, store, make_fee_schedule())
    desired = DesiredOrderSet(state.symbol, (
        DesiredOrder(state.symbol, "ASK", 99.0, 1.0),
        DesiredOrder(state.symbol, "ASK", 100.0, 0.1),
    ))

    plans = build_oms_plan(desired, store, capital_budget=funds)

    assert funds.base_quantity == Decimal("0")
    assert funds.quote_quantity == state.quote_quantity
    assert plans[0].action.action_type is ActionType.KEEP
    assert plans[1].plan.status is PlanStatus.WAIT
    assert plans[1].plan.commands == ()
    assert plans[1].plan.reason == "insufficient_available_balance"
    assert store.active_orders(state.symbol) == (existing,)


def test_capital_bridge_propagates_over_reserved_balance_error():
    store = OrderStore()
    store.add(make_order(side="BID", quantity=1.0))
    with pytest.raises(ValueError):
        build_pre_trade_capital_budget(
            make_state(base="0", quote="100"), store, make_fee_schedule(),
        )


def test_capital_bridge_rejects_invalid_boundary_inputs():
    inputs = [make_state(), OrderStore(), make_fee_schedule()]
    for index, name in enumerate(("state", "order_store", "fee_schedule")):
        for invalid in (None, object()):
            invalid_inputs = inputs.copy()
            invalid_inputs[index] = invalid
            with pytest.raises(ValueError, match=name):
                build_pre_trade_capital_budget(*invalid_inputs)


def test_bid_gate_consumption_matches_accounting_reservation_with_maker_fee():
    fees = make_fee_schedule()
    for quantity, price in ((1.0, 100.0), (0.3, 99.95)):
        actual = make_order(side="BID", quantity=quantity, price=price)
        desired = DesiredOrder(actual.symbol, actual.side, actual.price, actual.original_quantity)
        funds = build_pre_trade_capital_budget(make_state(), OrderStore(), fees)
        remaining = consume_place_budget(funds, desired)

        assert remaining is not None
        consumed = (
            funds.base_quantity - remaining.base_quantity,
            funds.quote_quantity - remaining.quote_quantity,
        )
        assert consumed == calculate_order_reservation(actual, fees)
        notional = Decimal(str(quantity)) * Decimal(str(price))
        assert consumed == (Decimal("0"), notional + notional * fees.maker_rate)
        assert consumed[1] > notional


def test_ask_gate_consumption_matches_accounting_reservation_for_fractional_terms():
    fees = make_fee_schedule()
    actual = make_order(side="ASK", quantity=0.375, price=101.25)
    desired = DesiredOrder(actual.symbol, actual.side, actual.price, actual.original_quantity)
    funds = build_pre_trade_capital_budget(make_state(), OrderStore(), fees)
    remaining = consume_place_budget(funds, desired)

    assert remaining is not None
    consumed = (
        funds.base_quantity - remaining.base_quantity,
        funds.quote_quantity - remaining.quote_quantity,
    )
    assert consumed == calculate_order_reservation(actual, fees)
    assert consumed == (Decimal("0.375"), Decimal("0"))


def test_fee_aware_bid_crosses_real_quote_normalizer_and_funding_boundary():
    from integration.integration_files.quote_inventory_bridge import (
        build_quote_inventory_states, build_quote_executable_capacity,
    )
    from quote_engine.quote_files.inventory import InventoryConfig, calculate_base_ratio
    from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig, generate_quotes
    from quote_engine.quote_tests.test_quote_engine import make_market_state
    from oms.oms_files.order_normalizer import ExecutionConstraints, normalize_quote_decision

    state, fees, store = make_state(base="0", quote="1000"), make_fee_schedule(), OrderStore()
    total, available = build_quote_inventory_states(state, store, fees)
    capacity = build_quote_executable_capacity(state, fees)
    assert total.quote_quantity == available.quote_quantity == 1000.0
    assert calculate_base_ratio(total, 100.0) == 0.0
    assert 0 < capacity.bid_notional < total.quote_quantity
    constraints = InstrumentConstraints(1.0, 1.0)
    config = QuoteConfig(1, 1.0, 1.0, 1.0, 1.0, 1000.0, 0.0, 1.0, 1.0, 0.0)
    inventory_config = InventoryConfig(0.5, 0.0, 0.0, 1.0)
    market = make_market_state(state.symbol, best_bid=99.0, best_ask=101.0)
    kwargs = dict(inventory=total, inventory_config=inventory_config)
    legacy = generate_quotes(market, config, constraints, **kwargs)
    decision = generate_quotes(market, config, constraints, executable_capacity=capacity, **kwargs)
    assert decision.should_quote and len(decision.bids) == 1 and not decision.asks
    assert decision.bids[0].notional == capacity.bid_notional
    assert decision.bids[0].price == legacy.bids[0].price
    funds = build_pre_trade_capital_budget(state, store, fees)
    assert funds.quote_quantity == state.quote_quantity
    execution = ExecutionConstraints(constraints, 0.000001, 0.000001)
    legacy_desired = normalize_quote_decision(legacy, execution)
    assert build_oms_plan(legacy_desired, store, capital_budget=funds)[0].plan.status is PlanStatus.WAIT
    desired = normalize_quote_decision(decision, execution)
    planned, = build_oms_plan(desired, store, capital_budget=funds)
    assert planned.action.action_type is ActionType.PLACE
    assert planned.plan.status is PlanStatus.READY
    assert planned.plan.commands[0].desired_order == desired.orders[0]
    actual = make_order(side="BID", quantity=desired.orders[0].quantity, price=desired.orders[0].price)
    assert calculate_order_reservation(actual, fees)[1] <= state.quote_quantity
