from oms.oms_files.action_planner import (
    CommandType,
    PlanStatus,
    plan_action,
    PlanResult,
    ExecutionCommand
)

from oms.oms_files.diff_engine import (
    ActionType,
    OrderAction,
)

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_normalizer import DesiredOrder

import pytest

def test_plan_action_cancel_pending_new_returns_wait():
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

    action = OrderAction(
        action_type=ActionType.CANCEL,
        desired_order=None,
        actual_order=pending,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.WAIT
    assert result.commands == ()
    assert result.reason == "pending_new_exchange_ack"


def test_plan_action_cancel_already_pending_returns_wait():
    actual = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=True,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    action = OrderAction(
        action_type=ActionType.CANCEL,
        desired_order=None,
        actual_order=actual,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.WAIT
    assert result.commands == ()
    assert result.reason == "cancel_already_pending"


def test_plan_action_cancel_open_returns_ready_cancel_command():
    actual = OrderState(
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

    action = OrderAction(
        action_type=ActionType.CANCEL,
        desired_order=None,
        actual_order=actual,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.READY
    assert result.reason == "cancel_required"
    assert len(result.commands) == 1

    command = result.commands[0]

    assert command.command_type is CommandType.CANCEL
    assert command.desired_order is None
    assert command.actual_order == actual


def test_plan_action_replace_pending_new_returns_wait():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    pending = OrderState(
        client_order_id="client_001",
        exchange_order_id=None,
        symbol="BTC/USDT",
        side="BID",
        price=99.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.PENDING_NEW,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    action = OrderAction(
        action_type=ActionType.REPLACE,
        desired_order=desired,
        actual_order=pending,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.WAIT
    assert result.commands == ()
    assert result.reason == "pending_new_exchange_ack"


def test_plan_action_replace_cancel_already_pending_returns_wait():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    actual = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=99.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=True,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    action = OrderAction(
        action_type=ActionType.REPLACE,
        desired_order=desired,
        actual_order=actual,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.WAIT
    assert result.commands == ()
    assert result.reason == "replace_cancel_already_pending"


def test_plan_action_replace_open_returns_ready_cancel_command():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    actual = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=99.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    action = OrderAction(
        action_type=ActionType.REPLACE,
        desired_order=desired,
        actual_order=actual,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.READY
    assert result.reason == "replace_cancel_required"
    assert len(result.commands) == 1

    command = result.commands[0]

    assert command.command_type is CommandType.CANCEL
    assert command.desired_order is None
    assert command.actual_order == actual


def test_plan_action_keep_returns_noop():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    actual = OrderState(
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

    action = OrderAction(
        action_type=ActionType.KEEP,
        desired_order=desired,
        actual_order=actual,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.NOOP
    assert result.commands == ()
    assert result.reason == "desired_matches_actual"


def test_plan_action_place_returns_ready_place_command():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="ASK",
        price=102.0,
        quantity=1.0,
    )

    action = OrderAction(
        action_type=ActionType.PLACE,
        desired_order=desired,
        actual_order=None,
    )

    result = plan_action(action)

    assert result.status is PlanStatus.READY
    assert result.reason == "place_required"
    assert len(result.commands) == 1

    command = result.commands[0]

    assert command.command_type is CommandType.PLACE
    assert command.desired_order == desired
    assert command.actual_order is None


def test_plan_result_noop_rejects_commands():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    command = ExecutionCommand(
        command_type=CommandType.PLACE,
        desired_order=desired,
        actual_order=None,
    )

    with pytest.raises(ValueError):
        PlanResult(
            status=PlanStatus.NOOP,
            commands=(command,),
            reason="invalid_noop",
        )


def test_plan_result_wait_rejects_commands():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    command = ExecutionCommand(
        command_type=CommandType.PLACE,
        desired_order=desired,
        actual_order=None,
    )

    with pytest.raises(ValueError):
        PlanResult(
            status=PlanStatus.WAIT,
            commands=(command,),
            reason="invalid_wait",
        )


def test_plan_result_ready_requires_command():
    with pytest.raises(ValueError):
        PlanResult(
            status=PlanStatus.READY,
            commands=(),
            reason="invalid_ready",
        )


def test_plan_result_rejects_empty_reason():
    with pytest.raises(ValueError):
        PlanResult(
            status=PlanStatus.NOOP,
            commands=(),
            reason="",
        )


def test_execution_command_place_requires_desired_order():
    with pytest.raises(ValueError):
        ExecutionCommand(
            command_type=CommandType.PLACE,
            desired_order=None,
            actual_order=None,
        )


def test_execution_command_place_rejects_actual_order():
    actual = OrderState(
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

    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    with pytest.raises(ValueError):
        ExecutionCommand(
            command_type=CommandType.PLACE,
            desired_order=desired,
            actual_order=actual,
        )


def test_execution_command_cancel_requires_actual_order():
    with pytest.raises(ValueError):
        ExecutionCommand(
            command_type=CommandType.CANCEL,
            desired_order=None,
            actual_order=None,
        )


def test_execution_command_cancel_rejects_desired_order():
    desired = DesiredOrder(
        symbol="BTC/USDT",
        side="ASK",
        price=102.0,
        quantity=1.0,
    )

    actual = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="ASK",
        price=103.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    with pytest.raises(ValueError):
        ExecutionCommand(
            command_type=CommandType.CANCEL,
            desired_order=desired,
            actual_order=actual,
        )


def test_plan_action_keep_with_cancel_pending_returns_wait():
    desired = DesiredOrder(symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0)
    actual = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=True,
        created_at_ms=1000,
        updated_at_ms=1000,
        last_exchange_event_ms=None,
    )

    result = plan_action(OrderAction(action_type=ActionType.KEEP, desired_order=desired, actual_order=actual))

    assert result.status is PlanStatus.WAIT
    assert result.commands == ()
    assert result.reason == "cancel_already_pending"
