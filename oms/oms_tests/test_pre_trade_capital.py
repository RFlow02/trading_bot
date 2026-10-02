"""Funding and orchestration tests; loops also run with run_tests.py."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext
from unittest.mock import patch

import pytest

from oms.oms_files.action_planner import CommandType, PlanStatus
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.diff_engine import ActionType, diff_orders
from oms.oms_files.oms_engine import build_oms_plan, run_oms_cycle
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_store import OrderStore
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget, consume_place_budget
from oms.oms_tests.test_oms_engine import build_open_order


SYMBOL = "BTC/USDT"
D = Decimal


def budget(base="0", quote="0", fee="0"):
    return PreTradeCapitalBudget(SYMBOL, D(base), D(quote), D(fee))


def order(side="BID", price=100.0, quantity=1.0):
    return DesiredOrder(SYMBOL, side, price, quantity)


def desired(*orders):
    return DesiredOrderSet(SYMBOL, orders)


def test_budget_is_immutable_and_accepts_zero_values():
    funds = budget()
    with pytest.raises(FrozenInstanceError):
        funds.quote_quantity = D("1")
    assert funds.base_quantity == funds.quote_quantity == funds.maker_fee_rate == D("0")


def test_budget_rejects_invalid_symbol_decimal_types_and_domains():
    for symbol in (None, True, 1, "", " ", " BTC/USDT", "BTC/USDT "):
        with pytest.raises(ValueError, match="symbol"):
            replace(budget(), symbol=symbol)
    for name in ("base_quantity", "quote_quantity", "maker_fee_rate"):
        for value in (None, True, 1, 1.0, "1", D("-1"), D("NaN"), D("sNaN"), D("Infinity"), D("-Infinity")):
            with pytest.raises(ValueError, match=name):
                replace(budget(), **{name: value})


def test_consumer_returns_exact_residual_without_mutating_budget_or_order():
    funds = budget(base="1", quote="150", fee="0.001")
    bid = order()
    remaining = consume_place_budget(funds, bid)
    assert remaining == budget(base="1", quote="49.9", fee="0.001")
    after_ask = consume_place_budget(remaining, order("ASK", quantity=0.3))
    assert after_ask == budget(base="0.7", quote="49.9", fee="0.001")
    assert funds == budget(base="1", quote="150", fee="0.001")
    assert bid == order()


def test_consumer_insufficient_funds_returns_none_without_resize():
    for funds, placed in ((budget(quote="99"), order()), (budget(base="0.5"), order("ASK"))):
        assert consume_place_budget(funds, placed) is None
        assert placed.quantity == 1.0


def test_consumer_preserves_small_fees_and_decimal_residual_under_low_precision():
    with localcontext() as context:
        context.prec = 6
        assert consume_place_budget(budget(quote="100", fee="1e-40"), order()) is None
        funds = budget(quote="100.0000000000000000000000000000000000000001")
        remaining = consume_place_budget(funds, order())
        assert remaining.quote_quantity == D("1e-40")


def test_consumer_rejects_bad_types_and_symbol_mismatch():
    for funds, placed in ((None, order()), (budget(), None), (budget(), replace(order(), symbol="ETH/USDT"))):
        with pytest.raises(ValueError):
            consume_place_budget(funds, placed)


def test_build_plan_none_budget_preserves_legacy_behavior():
    book = desired(order(), order("ASK"))
    store = OrderStore()
    assert build_oms_plan(book, store, capital_budget=None) == build_oms_plan(book, store)
    assert all(item.plan.status is PlanStatus.READY for item in build_oms_plan(book, store))


def test_run_cycle_none_budget_preserves_legacy_preparation_and_audit():
    results = []
    trails = []
    for kwargs in ({}, {"capital_budget": None}):
        trail = AuditTrail()
        results.append(run_oms_cycle(
            desired(order(), order("ASK")), OrderStore(), ClientOrderIdGenerator("legacy"),
            trail, "decision", 1000, **kwargs,
        ))
        trails.append(trail.entries())
    assert results[0] == results[1]
    assert trails[0] == trails[1]


def test_funded_bid_including_exact_maker_fee_remains_ready():
    placed = order()
    planned, = build_oms_plan(desired(placed), OrderStore(), capital_budget=budget(quote="100.1", fee="0.001"))
    assert planned.plan.status is PlanStatus.READY
    assert planned.plan.reason == "place_required"
    assert planned.plan.commands[0].desired_order is placed
    assert consume_place_budget(budget(quote="100.1", fee="0.001"), placed).quote_quantity == 0


def test_unfunded_bid_waits_without_commands_or_resize():
    placed = order()
    planned, = build_oms_plan(desired(placed), OrderStore(), capital_budget=budget(quote="99"))
    assert planned.plan.status is PlanStatus.WAIT
    assert planned.plan.commands == ()
    assert planned.plan.reason == "insufficient_available_balance"
    assert planned.action.desired_order is placed


def test_maker_fee_prevents_place_when_only_notional_is_available():
    for fee in ("0.001", "1e-40"):
        planned, = build_oms_plan(desired(order()), OrderStore(), capital_budget=budget(quote="100", fee=fee))
        assert planned.plan.status is PlanStatus.WAIT
        assert planned.plan.commands == ()
        assert planned.plan.reason == "insufficient_available_balance"


def test_ask_funding_uses_only_available_base():
    for base, expected in (("1", PlanStatus.READY), ("0.5", PlanStatus.WAIT)):
        placed = order("ASK")
        planned, = build_oms_plan(desired(placed), OrderStore(), capital_budget=budget(base=base, quote="0", fee="0.01"))
        assert planned.plan.status is expected
        if expected is PlanStatus.WAIT:
            assert planned.plan.commands == ()
            assert planned.plan.reason == "insufficient_available_balance"
        else:
            assert planned.plan.commands[0].desired_order is placed


def test_bid_place_funding_prioritizes_nearest_to_touch_without_reordering_diff():
    far = order(
        side="BID",
        price=100.0,
        quantity=1.0,
    )
    near = order(
        side="BID",
        price=101.0,
        quantity=1.0,
    )

    funds = budget(
        quote="101",
    )

    for book in (
        desired(far, near),
        desired(near, far),
    ):
        actions = diff_orders(
            book,
            (),
        )

        # diff_orders keeps its existing deterministic semantics:
        # BID prices are currently emitted low -> high.
        assert tuple(
            action.desired_order
            for action in actions
        ) == (
            far,
            near,
        )

        planned = build_oms_plan(
            book,
            OrderStore(),
            capital_budget=funds,
        )

        # Funding priority must NOT reorder the returned diff actions.
        assert tuple(
            item.action
            for item in planned
        ) == actions

        # But capital must be assigned nearest-to-touch:
        # higher BID price first.
        assert tuple(
            item.plan.status
            for item in planned
        ) == (
            PlanStatus.WAIT,
            PlanStatus.READY,
        )

        assert (
            planned[0].plan.reason
            == "insufficient_available_balance"
        )
        assert planned[0].plan.commands == ()

        assert (
            planned[1].plan.reason
            == "place_required"
        )
        assert len(planned[1].plan.commands) == 1
        assert (
            planned[1].plan.commands[0].desired_order
            is near
        )

        # Same state -> same plan.
        assert build_oms_plan(
            book,
            OrderStore(),
            capital_budget=funds,
        ) == planned

    # Caller-owned immutable budget is unchanged.
    assert funds.quote_quantity == D("101")


def test_ask_place_funding_prioritizes_nearest_to_touch_without_reordering_diff():
    near = order(
        side="ASK",
        price=100.0,
        quantity=1.0,
    )
    far = order(
        side="ASK",
        price=101.0,
        quantity=1.0,
    )

    funds = budget(
        base="1",
    )

    for book in (
        desired(near, far),
        desired(far, near),
    ):
        actions = diff_orders(
            book,
            (),
        )

        # Existing diff semantics already emit ASK low -> high.
        assert tuple(
            action.desired_order
            for action in actions
        ) == (
            near,
            far,
        )

        planned = build_oms_plan(
            book,
            OrderStore(),
            capital_budget=funds,
        )

        assert tuple(
            item.action
            for item in planned
        ) == actions

        # Lower ASK price is nearest to touch and receives capital first.
        assert tuple(
            item.plan.status
            for item in planned
        ) == (
            PlanStatus.READY,
            PlanStatus.WAIT,
        )

        assert (
            planned[0].plan.reason
            == "place_required"
        )
        assert (
            planned[0].plan.commands[0].desired_order
            is near
        )

        assert (
            planned[1].plan.reason
            == "insufficient_available_balance"
        )
        assert planned[1].plan.commands == ()

    assert funds.base_quantity == D("1")


def test_unfunded_wait_does_not_consume_budget_for_later_funded_place():
    planned = build_oms_plan(
        desired(order(quantity=2.0), order(price=200.0, quantity=0.5)), OrderStore(),
        capital_budget=budget(quote="150"),
    )
    assert tuple(item.plan.status for item in planned) == (PlanStatus.WAIT, PlanStatus.READY)
    assert planned[1].plan.commands[0].desired_order.quantity == 0.5


def test_unfundable_nearest_bid_leaves_budget_for_farther_order():
    near, far = order(price=200.0), order(price=100.0)
    funds = budget(quote="100")
    planned = build_oms_plan(desired(near, far), OrderStore(), capital_budget=funds)
    assert tuple(item.action.desired_order for item in planned) == (far, near)
    assert tuple(item.plan.status for item in planned) == (PlanStatus.READY, PlanStatus.WAIT)
    assert planned[1].plan.reason == "insufficient_available_balance"
    assert planned[1].plan.commands == ()
    assert funds.quote_quantity == D("100")


def test_mixed_sides_allocate_independently_in_nearest_priority():
    from itertools import permutations
    far_bid, near_bid = order(), order(price=101.0)
    near_ask, far_ask = order("ASK", 102.0), order("ASK", 103.0)
    funds = budget(base="1", quote="101")
    expected = None
    for orders in permutations((far_bid, near_bid, near_ask, far_ask)):
        book = desired(*orders)
        plan = build_oms_plan(book, OrderStore(), capital_budget=funds)
        assert tuple(item.action for item in plan) == diff_orders(book, ())
        funded = tuple(item.action.desired_order for item in plan if item.plan.status is PlanStatus.READY)
        assert funded == (near_ask, near_bid)
        if expected is None:
            expected = plan
        assert plan == expected
    assert funds == budget(base="1", quote="101")


def test_keep_cancel_replace_and_lifecycle_wait_do_not_consume_budget():
    store = OrderStore()
    for client_id, side, price, pending in (
        ("keep", "BID", 100.0, False), ("replace", "ASK", 100.0, False),
        ("cancel", "ASK", 105.0, False), ("pending", "BID", 105.0, True),
    ):
        actual = build_open_order(client_order_id=client_id, exchange_order_id=client_id, side=side, price=price)
        if pending:
            actual = replace(actual, status=OrderStatus.PENDING_NEW, exchange_order_id=None)
        store.add(actual)
    book = desired(order(), order("ASK", 101.0), order(price=109.0), order(price=200.0))
    with patch("oms.oms_files.oms_engine.consume_place_budget", wraps=consume_place_budget) as consume:
        planned = build_oms_plan(book, store, capital_budget=budget(quote="200"))
    consume.assert_called_once()
    assert consume.call_args.args[1] == order(price=200.0)
    assert tuple(item.action for item in planned) == diff_orders(book, store.active_orders(SYMBOL))
    assert any(item.action.action_type is ActionType.KEEP and item.plan.status is PlanStatus.NOOP for item in planned)
    assert any(item.action.action_type is ActionType.CANCEL and item.plan.status is PlanStatus.READY for item in planned)
    replacements = [item.plan for item in planned if item.action.action_type is ActionType.REPLACE]
    assert any(plan.status is PlanStatus.WAIT for plan in replacements)
    assert any(plan.commands and plan.commands[0].command_type is CommandType.CANCEL for plan in replacements)


def test_reject_cooldown_precedes_capital_check_and_consumes_nothing():
    store = OrderStore()
    rejected = replace(
        build_open_order(client_order_id="rejected", exchange_order_id="rejected", side="BID", price=100.0),
        status=OrderStatus.REJECTED,
    )
    store.add(rejected)
    with patch("oms.oms_files.oms_engine.consume_place_budget", wraps=consume_place_budget) as consume:
        planned, = build_oms_plan(desired(order()), store, now_ms=1100, capital_budget=budget())
    consume.assert_not_called()
    assert planned.plan.status is PlanStatus.WAIT
    assert planned.plan.reason == "recent_reject_cooldown"
    assert planned.plan.commands == ()


def test_run_cycle_preserves_diff_order_but_prepares_nearest_funded_bid():
    store = OrderStore()
    generator = ClientOrderIdGenerator("gated")
    trail = AuditTrail()

    far = order(
        side="BID",
        price=100.0,
        quantity=1.0,
    )
    near = order(
        side="BID",
        price=200.0,
        quantity=0.5,
    )

    book = desired(
        far,
        near,
    )

    expected_actions = diff_orders(
        book,
        (),
    )

    result = run_oms_cycle(
        book,
        store,
        generator,
        trail,
        "decision",
        1000,
        capital_budget=budget(
            quote="150",
        ),
    )

    # Public OMS ordering remains the diff ordering.
    assert tuple(
        item.action
        for item in result.planned_actions
    ) == expected_actions

    assert tuple(
        item.action.desired_order
        for item in result.planned_actions
    ) == (
        far,
        near,
    )

    # Funding nevertheless goes to the higher BID first.
    assert tuple(
        item.plan.status
        for item in result.planned_actions
    ) == (
        PlanStatus.WAIT,
        PlanStatus.READY,
    )

    assert (
        result.planned_actions[0].plan.reason
        == "insufficient_available_balance"
    )
    assert result.planned_actions[0].plan.commands == ()

    prepared, = result.prepared_commands

    assert prepared.order.side == "BID"
    assert prepared.order.price == 200.0
    assert prepared.order.original_quantity == 0.5

    assert store.active_orders(SYMBOL) == (
        prepared.order,
    )

    # Only one PLACE was actually prepared.
    assert generator.next_sequence == 2

    assert any(
        entry.plan is not None
        and entry.plan.reason
        == "insufficient_available_balance"
        for entry in trail.entries()
    )


def test_capital_budget_type_and_symbol_are_checked_even_for_empty_plan():
    for funds in (object(), replace(budget(), symbol="ETH/USDT")):
        with pytest.raises(ValueError, match="capital_budget"):
            build_oms_plan(desired(), OrderStore(), capital_budget=funds)
        trail = AuditTrail()
        with pytest.raises(ValueError, match="capital_budget"):
            run_oms_cycle(desired(), OrderStore(), ClientOrderIdGenerator("invalid"), trail, "decision", 1000, capital_budget=funds)
        assert trail.entries() == ()
