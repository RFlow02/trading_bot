import pytest

from oms.oms_files.action_planner import (
    PlanResult,
    PlanStatus,
)

from oms.oms_files.action_planner import (
    CommandType,
    ExecutionCommand,
    PlanResult,
    PlanStatus,
)

from oms.oms_files.audit_trail import (
    AuditEntry,
    AuditEventType,
    AuditTrail,
)

from oms.oms_files.diff_engine import (
    ActionType,
    OrderAction,
)

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from oms.oms_files.order_normalizer import DesiredOrder


def build_action_and_plan():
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

    plan = PlanResult(
        status=PlanStatus.NOOP,
        commands=(),
        reason="desired_matches_actual",
    )

    return action, plan


def test_audit_trail_appends_entries_in_order():
    action, plan = build_action_and_plan()

    first = AuditEntry(
        decision_id="decision_001",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1000,
        action=action,
        plan=plan,
    )

    second = AuditEntry(
        decision_id="decision_002",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1100,
        action=action,
        plan=plan,
    )

    trail = AuditTrail()

    trail.append(first)
    trail.append(second)

    assert trail.entries() == (
        first,
        second,
    )


def test_audit_trail_allows_same_timestamp():
    action, plan = build_action_and_plan()

    first = AuditEntry(
        decision_id="decision_001",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1000,
        action=action,
        plan=plan,
    )

    second = AuditEntry(
        decision_id="decision_002",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1000,
        action=action,
        plan=plan,
    )

    trail = AuditTrail()

    trail.append(first)
    trail.append(second)

    assert len(trail.entries()) == 2


def test_audit_trail_rejects_timestamp_moving_backward():
    action, plan = build_action_and_plan()

    first = AuditEntry(
        decision_id="decision_001",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1100,
        action=action,
        plan=plan,
    )

    second = AuditEntry(
        decision_id="decision_002",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1000,
        action=action,
        plan=plan,
    )

    trail = AuditTrail()
    trail.append(first)

    with pytest.raises(ValueError):
        trail.append(second)


def test_audit_trail_filters_by_decision_id():
    action, plan = build_action_and_plan()

    first = AuditEntry(
        decision_id="decision_001",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1000,
        action=action,
        plan=plan,
    )

    second = AuditEntry(
        decision_id="decision_002",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1100,
        action=action,
        plan=plan,
    )

    third = AuditEntry(
        decision_id="decision_001",
        event_type=AuditEventType.ACTION_PLANNED,
        recorded_at_ms=1200,
        action=action,
        plan=plan,
    )

    trail = AuditTrail()

    trail.append(first)
    trail.append(second)
    trail.append(third)

    assert trail.entries_for_decision(
        "decision_001"
    ) == (
        first,
        third,
    )


def build_prepared_place(
    client_order_id: str = "client_001",
) -> PreparedCommand:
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

    order = OrderState(
        client_order_id=client_order_id,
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

    return PreparedCommand(
        command=command,
        order=order,
    )


def build_prepared_cancel(
    client_order_id: str = "client_001",
) -> PreparedCommand:
    actual = OrderState(
        client_order_id=client_order_id,
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1100,
        last_exchange_event_ms=None,
    )

    prepared_order = OrderState(
        client_order_id=client_order_id,
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=True,
        created_at_ms=1000,
        updated_at_ms=1200,
        last_exchange_event_ms=None,
    )

    command = ExecutionCommand(
        command_type=CommandType.CANCEL,
        desired_order=None,
        actual_order=actual,
    )

    return PreparedCommand(
        command=command,
        order=prepared_order,
    )


def test_resolve_response_decision_id_uses_place_for_order_accepted():
    trail = AuditTrail()

    prepared_place = build_prepared_place()

    trail.append(
        AuditEntry(
            decision_id="decision-place",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1000,
            prepared_command=prepared_place,
        )
    )

    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id=prepared_place.order.client_order_id,
        exchange_order_id="exchange_001",
        processed_at_ms=1100,
    )

    assert (
        trail.resolve_response_decision_id(response)
        == "decision-place"
    )

def test_resolve_response_decision_id_uses_place_for_fill_after_cancel():
    trail = AuditTrail()

    prepared_place = build_prepared_place()
    prepared_cancel = build_prepared_cancel()

    trail.append(
        AuditEntry(
            decision_id="decision-place",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1000,
            prepared_command=prepared_place,
        )
    )

    trail.append(
        AuditEntry(
            decision_id="decision-cancel",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1100,
            prepared_command=prepared_cancel,
        )
    )

    response = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id=prepared_place.order.client_order_id,
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
        exchange_timestamp_ms=1150,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=100.0,
    )

    assert (
        trail.resolve_response_decision_id(response)
        == "decision-place"
    )

def test_resolve_response_decision_id_uses_cancel_for_cancel_confirmed():
    trail = AuditTrail()

    prepared_place = build_prepared_place()
    prepared_cancel = build_prepared_cancel()

    trail.append(
        AuditEntry(
            decision_id="decision-place",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1000,
            prepared_command=prepared_place,
        )
    )

    trail.append(
        AuditEntry(
            decision_id="decision-cancel",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1100,
            prepared_command=prepared_cancel,
        )
    )

    response = ExecutionResponse(
        response_type=ExecutionResponseType.CANCEL_CONFIRMED,
        client_order_id=prepared_cancel.order.client_order_id,
        exchange_order_id="exchange_001",
        processed_at_ms=1200,
    )

    assert (
        trail.resolve_response_decision_id(response)
        == "decision-cancel"
    )

def test_resolve_response_decision_id_rejects_unmatched_response():
    trail = AuditTrail()

    response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id="missing-client",
        exchange_order_id="exchange_999",
        processed_at_ms=1000,
    )

    with pytest.raises(
        ValueError,
        match="no matching prepared command for execution response",
    ):
        trail.resolve_response_decision_id(response)

def test_resolve_response_decision_id_uses_most_recent_matching_cancel():
    trail = AuditTrail()

    prepared_place = build_prepared_place()
    first_cancel = build_prepared_cancel()
    second_cancel = build_prepared_cancel()

    trail.append(
        AuditEntry(
            decision_id="decision-place",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1000,
            prepared_command=prepared_place,
        )
    )

    trail.append(
        AuditEntry(
            decision_id="decision-cancel-old",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1100,
            prepared_command=first_cancel,
        )
    )

    trail.append(
        AuditEntry(
            decision_id="decision-cancel-new",
            event_type=AuditEventType.COMMAND_PREPARED,
            recorded_at_ms=1200,
            prepared_command=second_cancel,
        )
    )

    response = ExecutionResponse(
        response_type=ExecutionResponseType.CANCEL_REJECTED,
        client_order_id=second_cancel.order.client_order_id,
        exchange_order_id="exchange_001",
        processed_at_ms=1300,
    )

    assert (
        trail.resolve_response_decision_id(response)
        == "decision-cancel-new"
    )