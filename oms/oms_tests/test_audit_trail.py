import pytest

from oms.oms_files.action_planner import (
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