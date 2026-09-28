from oms.oms_files.diff_engine import (
    ActionType,
    OrderAction,
    orders_match,
    diff_orders,
)

from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from dataclasses import replace

def build_desired_order():
    return DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )


def build_actual_order():
    return OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )


def test_keep_action_is_valid():
    desired = build_desired_order()
    actual = build_actual_order()

    action = OrderAction(
        action_type=ActionType.KEEP,
        desired_order=desired,
        actual_order=actual,
    )

    assert action.desired_order == desired
    assert action.actual_order == actual


def test_place_action_is_valid():
    desired = build_desired_order()

    action = OrderAction(
        action_type=ActionType.PLACE,
        desired_order=desired,
        actual_order=None,
    )

    assert action.actual_order is None


def test_cancel_action_is_valid():
    actual = build_actual_order()

    action = OrderAction(
        action_type=ActionType.CANCEL,
        desired_order=None,
        actual_order=actual,
    )

    assert action.desired_order is None


def test_replace_action_is_valid():
    desired = build_desired_order()
    actual = build_actual_order()

    action = OrderAction(
        action_type=ActionType.REPLACE,
        desired_order=desired,
        actual_order=actual,
    )

    assert action.action_type is ActionType.REPLACE


def test_keep_requires_both_orders():
    try:
        OrderAction(
            action_type=ActionType.KEEP,
            desired_order=build_desired_order(),
            actual_order=None,
        )
    except ValueError:
        return

    raise AssertionError(
        "KEEP must require both desired and actual order"
    )


def test_place_rejects_actual_order():
    try:
        OrderAction(
            action_type=ActionType.PLACE,
            desired_order=build_desired_order(),
            actual_order=build_actual_order(),
        )
    except ValueError:
        return

    raise AssertionError(
        "PLACE must not contain an actual order"
    )


def test_cancel_rejects_desired_order():
    try:
        OrderAction(
            action_type=ActionType.CANCEL,
            desired_order=build_desired_order(),
            actual_order=build_actual_order(),
        )
    except ValueError:
        return

    raise AssertionError(
        "CANCEL must not contain a desired order"
    )


def test_replace_requires_both_orders():
    try:
        OrderAction(
            action_type=ActionType.REPLACE,
            desired_order=None,
            actual_order=build_actual_order(),
        )
    except ValueError:
        return

    raise AssertionError(
        "REPLACE must require both desired and actual order"
    )


def test_diff_orders_returns_nothing_when_both_states_are_empty():
    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(),
    )

    result = diff_orders(
        desired,
        (),
    )

    assert result == ()


def test_diff_orders_places_missing_desired_order():
    desired_order = build_desired_order()

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    result = diff_orders(
        desired,
        (),
    )

    assert len(result) == 1
    assert result[0].action_type is ActionType.PLACE
    assert result[0].desired_order == desired_order
    assert result[0].actual_order is None


def test_diff_orders_cancels_unwanted_actual_order():
    actual = build_actual_order()

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(),
    )

    result = diff_orders(
        desired,
        (actual,),
    )

    assert len(result) == 1
    assert result[0].action_type is ActionType.CANCEL
    assert result[0].desired_order is None
    assert result[0].actual_order == actual


def test_diff_orders_keeps_exact_match():
    desired_order = build_desired_order()
    actual = build_actual_order()

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    result = diff_orders(
        desired,
        (actual,),
    )

    assert result[0].action_type is ActionType.KEEP


def test_diff_orders_replaces_non_matching_order():
    desired_order = build_desired_order()

    actual = replace(
        build_actual_order(),
        price=99.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    result = diff_orders(
        desired,
        (actual,),
    )

    assert result[0].action_type is ActionType.REPLACE
    assert result[0].desired_order == desired_order
    assert result[0].actual_order == actual


def build_desired(
    *,
    side: str,
    price: float,
    quantity: float = 1.0,
) -> DesiredOrder:
    return DesiredOrder(
        symbol="BTC/USDT",
        side=side,
        price=price,
        quantity=quantity,
    )


def build_actual(
    *,
    client_order_id: str,
    exchange_order_id: str,
    side: str,
    price: float,
    quantity: float = 1.0,
) -> OrderState:
    return OrderState(
        client_order_id=client_order_id,
        exchange_order_id=exchange_order_id,
        symbol="BTC/USDT",
        side=side,
        price=price,
        original_quantity=quantity,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )


def test_diff_orders_multi_level_keep_and_replace():
    desired_bid_100 = build_desired(
        side="BID",
        price=100.0,
    )
    desired_bid_99 = build_desired(
        side="BID",
        price=99.0,
    )
    desired_ask_102 = build_desired(
        side="ASK",
        price=102.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            desired_bid_100,
            desired_bid_99,
            desired_ask_102,
        ),
    )

    actual_bid_100 = build_actual(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=100.0,
    )
    actual_bid_98 = build_actual(
        client_order_id="client_002",
        exchange_order_id="exchange_002",
        side="BID",
        price=98.0,
    )
    actual_ask_103 = build_actual(
        client_order_id="client_003",
        exchange_order_id="exchange_003",
        side="ASK",
        price=103.0,
    )

    result = diff_orders(
        desired,
        (
            actual_bid_100,
            actual_bid_98,
            actual_ask_103,
        ),
    )

    keep_actions = [
        action
        for action in result
        if action.action_type is ActionType.KEEP
    ]

    replace_actions = [
        action
        for action in result
        if action.action_type is ActionType.REPLACE
    ]

    assert len(result) == 3
    assert len(keep_actions) == 1
    assert len(replace_actions) == 2

    assert keep_actions[0].desired_order == desired_bid_100
    assert keep_actions[0].actual_order == actual_bid_100

    assert any(
        action.desired_order == desired_bid_99
        and action.actual_order == actual_bid_98
        for action in replace_actions
    )

    assert any(
        action.desired_order == desired_ask_102
        and action.actual_order == actual_ask_103
        for action in replace_actions
    )


def test_diff_orders_places_missing_desired_level():
    desired_bid = build_desired(
        side="BID",
        price=100.0,
    )
    desired_ask = build_desired(
        side="ASK",
        price=102.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            desired_bid,
            desired_ask,
        ),
    )

    actual_bid = build_actual(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=100.0,
    )

    result = diff_orders(
        desired,
        (actual_bid,),
    )

    assert len(result) == 2

    assert any(
        action.action_type is ActionType.KEEP
        and action.desired_order == desired_bid
        and action.actual_order == actual_bid
        for action in result
    )

    assert any(
        action.action_type is ActionType.PLACE
        and action.desired_order == desired_ask
        and action.actual_order is None
        for action in result
    )


def test_diff_orders_cancels_extra_actual_level():
    desired_bid = build_desired(
        side="BID",
        price=100.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_bid,),
    )

    actual_bid = build_actual(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=100.0,
    )

    actual_ask = build_actual(
        client_order_id="client_002",
        exchange_order_id="exchange_002",
        side="ASK",
        price=102.0,
    )

    result = diff_orders(
        desired,
        (
            actual_bid,
            actual_ask,
        ),
    )

    assert len(result) == 2

    assert any(
        action.action_type is ActionType.KEEP
        and action.actual_order == actual_bid
        for action in result
    )

    assert any(
        action.action_type is ActionType.CANCEL
        and action.desired_order is None
        and action.actual_order == actual_ask
        for action in result
    )


def test_diff_orders_does_not_replace_across_sides():
    desired_bid = build_desired(
        side="BID",
        price=100.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_bid,),
    )

    actual_ask = build_actual(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="ASK",
        price=100.0,
    )

    result = diff_orders(
        desired,
        (actual_ask,),
    )

    assert len(result) == 2

    assert any(
        action.action_type is ActionType.PLACE
        and action.desired_order == desired_bid
        and action.actual_order is None
        for action in result
    )

    assert any(
        action.action_type is ActionType.CANCEL
        and action.desired_order is None
        and action.actual_order == actual_ask
        for action in result
    )

    assert not any(
        action.action_type is ActionType.REPLACE
        for action in result
    )


def test_diff_orders_is_deterministic_under_actual_input_order():
    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            build_desired(
                side="BID",
                price=100.0,
            ),
            build_desired(
                side="ASK",
                price=102.0,
            ),
        ),
    )

    actual_bid = build_actual(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=99.0,
    )

    actual_ask = build_actual(
        client_order_id="client_002",
        exchange_order_id="exchange_002",
        side="ASK",
        price=103.0,
    )

    first_result = diff_orders(
        desired,
        (
            actual_bid,
            actual_ask,
        ),
    )

    second_result = diff_orders(
        desired,
        (
            actual_ask,
            actual_bid,
        ),
    )

    assert first_result == second_result


def test_diff_orders_keeps_matching_pending_new_instead_of_placing_duplicate():
    desired_order = build_desired(
        side="BID",
        price=100.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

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

    result = diff_orders(
        desired,
        (pending,),
    )

    assert len(result) == 1
    assert result[0].action_type is ActionType.KEEP
    assert result[0].desired_order == desired_order
    assert result[0].actual_order == pending

    assert not any(
        action.action_type is ActionType.PLACE
        for action in result
    )


def test_diff_orders_does_not_duplicate_matching_cancel_pending_order():
    desired_order = build_desired(
        side="BID",
        price=100.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    cancelling = build_actual(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=100.0,
    )

    cancelling = replace(
        cancelling,
        cancel_pending=True,
    )

    result = diff_orders(
        desired,
        (cancelling,),
    )

    assert len(result) == 1
    assert result[0].action_type is ActionType.KEEP

    assert not any(
        action.action_type is ActionType.PLACE
        for action in result
    )


# --- partial fills, input guards ---------------------------------------------

def build_partially_filled(*, original: float, filled: float) -> OrderState:
    return replace(
        build_actual_order(),
        original_quantity=original,
        filled_quantity=filled,
        status=OrderStatus.PARTIAL,
    )


def test_diff_orders_keeps_partially_filled_order_when_desired_unchanged():
    actual = build_partially_filled(original=10.0, filled=4.0)
    desired = DesiredOrderSet(symbol="BTC/USDT", orders=(build_desired(side="BID", price=100.0, quantity=10.0),))

    result = diff_orders(desired, (actual,))

    assert [action.action_type for action in result] == [ActionType.KEEP]
    assert result[0].actual_order == actual


def test_diff_orders_keeps_partially_filled_order_when_desired_between_remaining_and_original():
    actual = build_partially_filled(original=10.0, filled=4.0)
    desired = DesiredOrderSet(symbol="BTC/USDT", orders=(build_desired(side="BID", price=100.0, quantity=8.0),))

    result = diff_orders(desired, (actual,))

    assert [action.action_type for action in result] == [ActionType.KEEP]


def test_diff_orders_replaces_partially_filled_order_when_remaining_exceeds_desired():
    actual = build_partially_filled(original=10.0, filled=4.0)
    desired = DesiredOrderSet(symbol="BTC/USDT", orders=(build_desired(side="BID", price=100.0, quantity=5.0),))

    result = diff_orders(desired, (actual,))

    assert [action.action_type for action in result] == [ActionType.REPLACE]


def test_diff_orders_replaces_order_when_desired_exceeds_original():
    actual = build_partially_filled(original=10.0, filled=4.0)
    desired = DesiredOrderSet(symbol="BTC/USDT", orders=(build_desired(side="BID", price=100.0, quantity=12.0),))

    result = diff_orders(desired, (actual,))

    assert [action.action_type for action in result] == [ActionType.REPLACE]


def test_diff_orders_prefers_exact_match_over_partially_filled_cover():
    partial = replace(build_partially_filled(original=10.0, filled=4.0), client_order_id="client_a")
    exact = replace(build_actual_order(), client_order_id="client_b", exchange_order_id="exchange_b", original_quantity=10.0)
    desired = DesiredOrderSet(symbol="BTC/USDT", orders=(build_desired(side="BID", price=100.0, quantity=10.0),))

    result = diff_orders(desired, (partial, exact))

    keep = [action for action in result if action.action_type is ActionType.KEEP]
    cancel = [action for action in result if action.action_type is ActionType.CANCEL]
    assert [action.actual_order.client_order_id for action in keep] == ["client_b"]
    assert [action.actual_order.client_order_id for action in cancel] == ["client_a"]


def test_diff_orders_rejects_actual_order_of_other_symbol():
    foreign = replace(build_actual_order(), symbol="ETH/USDT")
    desired = DesiredOrderSet(symbol="BTC/USDT", orders=())

    try:
        diff_orders(desired, (foreign,))
    except ValueError:
        return

    raise AssertionError("expected ValueError for foreign symbol")


def test_diff_orders_rejects_terminal_actual_order():
    for status in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED):
        terminal = replace(build_actual_order(), status=status, filled_quantity=1.0 if status is OrderStatus.FILLED else 0.0)
        desired = DesiredOrderSet(symbol="BTC/USDT", orders=())

        try:
            diff_orders(desired, (terminal,))
        except ValueError:
            continue

        raise AssertionError(f"expected ValueError for {status}")
