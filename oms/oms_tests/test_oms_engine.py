from oms.oms_files.action_planner import (
    CommandType,
    PlanStatus,
)

from oms.oms_files.diff_engine import ActionType

from oms.oms_files.oms_engine import build_oms_plan, run_oms_cycle

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_normalizer import (
    DesiredOrder,
    DesiredOrderSet,
)

from oms.oms_files.order_store import OrderStore

from dataclasses import replace

from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator



def build_open_order(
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


def test_build_oms_plan_places_order_when_store_is_empty():
    desired_order = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    store = OrderStore()

    result = build_oms_plan(
        desired,
        store,
    )

    assert len(result) == 1

    planned = result[0]

    assert planned.action.action_type is ActionType.PLACE
    assert planned.plan.status is PlanStatus.READY

    assert len(planned.plan.commands) == 1

    command = planned.plan.commands[0]

    assert command.command_type is CommandType.PLACE
    assert command.desired_order == desired_order
    assert command.actual_order is None


def test_build_oms_plan_keeps_matching_open_order():
    desired_order = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    actual = build_open_order(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=100.0,
    )

    store = OrderStore()
    store.add(actual)

    result = build_oms_plan(
        desired,
        store,
    )

    assert len(result) == 1

    planned = result[0]

    assert planned.action.action_type is ActionType.KEEP
    assert planned.plan.status is PlanStatus.NOOP
    assert planned.plan.commands == ()


def test_build_oms_plan_mixed_keep_and_replace():
    desired_bid = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    desired_ask = DesiredOrder(
        symbol="BTC/USDT",
        side="ASK",
        price=102.0,
        quantity=1.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            desired_bid,
            desired_ask,
        ),
    )

    actual_bid = build_open_order(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=99.0,
    )

    actual_ask = build_open_order(
        client_order_id="client_002",
        exchange_order_id="exchange_002",
        side="ASK",
        price=102.0,
    )

    store = OrderStore()
    store.add(actual_bid)
    store.add(actual_ask)

    result = build_oms_plan(
        desired,
        store,
    )

    assert len(result) == 2

    keep = next(
        planned
        for planned in result
        if planned.action.action_type is ActionType.KEEP
    )

    replace = next(
        planned
        for planned in result
        if planned.action.action_type is ActionType.REPLACE
    )

    assert keep.action.desired_order == desired_ask
    assert keep.action.actual_order == actual_ask

    assert keep.plan.status is PlanStatus.NOOP
    assert keep.plan.commands == ()

    assert replace.action.desired_order == desired_bid
    assert replace.action.actual_order == actual_bid

    assert replace.plan.status is PlanStatus.READY
    assert len(replace.plan.commands) == 1

    command = replace.plan.commands[0]

    assert command.command_type is CommandType.CANCEL
    assert command.actual_order == actual_bid
    assert command.desired_order is None


def test_run_oms_cycle_place_then_pending_new_prevents_duplicate():
    desired_order = DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        quantity=1.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(desired_order,),
    )

    store = OrderStore()
    generator = ClientOrderIdGenerator(
        prefix="stark-e2e"
    )
    audit_trail = AuditTrail()

    first_cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_001",
        processed_at_ms=1000,
    )

    assert len(first_cycle.prepared_commands) == 1

    first_order = first_cycle.prepared_commands[0].order

    assert first_order.status is OrderStatus.PENDING_NEW
    assert first_order.client_order_id == "stark-e2e-00000001"

    second_cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_002",
        processed_at_ms=1100,
    )

    assert len(second_cycle.planned_actions) == 1
    assert second_cycle.planned_actions[0].action.action_type is ActionType.KEEP
    assert second_cycle.planned_actions[0].plan.status is PlanStatus.NOOP
    assert second_cycle.prepared_commands == ()

    assert len(
        audit_trail.entries_for_decision(
            "decision_001"
        )
    ) == 3

    assert len(
        audit_trail.entries_for_decision(
            "decision_002"
        )
    ) == 1


def test_run_oms_cycle_cancel_then_wait_prevents_duplicate():
    actual = build_open_order(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        side="BID",
        price=100.0,
    )

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(),
    )

    store = OrderStore()
    store.add(actual)

    generator = ClientOrderIdGenerator(
        prefix="stark-e2e"
    )
    audit_trail = AuditTrail()

    first_cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_001",
        processed_at_ms=1100,
    )

    assert len(first_cycle.prepared_commands) == 1

    stored = store.get_by_client_id(
        "client_001"
    )

    assert stored.cancel_pending is True

    second_cycle = run_oms_cycle(
        desired=desired,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_002",
        processed_at_ms=1200,
    )

    assert len(second_cycle.planned_actions) == 1
    assert second_cycle.planned_actions[0].action.action_type is ActionType.CANCEL
    assert second_cycle.planned_actions[0].plan.status is PlanStatus.WAIT
    assert second_cycle.planned_actions[0].plan.reason == "cancel_already_pending"
    assert second_cycle.prepared_commands == ()


def test_run_oms_cycle_full_replace_sequence():
    desired_100 = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            DesiredOrder(
                symbol="BTC/USDT",
                side="BID",
                price=100.0,
                quantity=1.0,
            ),
        ),
    )

    store = OrderStore()
    generator = ClientOrderIdGenerator(
        prefix="stark-e2e"
    )
    audit_trail = AuditTrail()

    # 1. No actual order -> PLACE -> PENDING_NEW
    first_cycle = run_oms_cycle(
        desired=desired_100,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_001",
        processed_at_ms=1000,
    )

    pending = first_cycle.prepared_commands[0].order

    assert pending.status is OrderStatus.PENDING_NEW
    assert pending.client_order_id == "stark-e2e-00000001"

    # 2. Simulate exchange ACK -> OPEN
    opened = replace(
        pending,
        exchange_order_id="exchange_001",
        status=OrderStatus.OPEN,
        updated_at_ms=1050,
        last_exchange_event_ms=1040,
    )

    store.update(opened)

    # 3. Desired price changes -> REPLACE -> CANCEL old order
    desired_101 = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            DesiredOrder(
                symbol="BTC/USDT",
                side="BID",
                price=101.0,
                quantity=1.0,
            ),
        ),
    )

    replace_cycle = run_oms_cycle(
        desired=desired_101,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_002",
        processed_at_ms=1100,
    )

    assert len(replace_cycle.planned_actions) == 1
    assert replace_cycle.planned_actions[0].action.action_type is ActionType.REPLACE
    assert replace_cycle.planned_actions[0].plan.status is PlanStatus.READY

    assert len(replace_cycle.prepared_commands) == 1

    cancelling = store.get_by_client_id(
        "stark-e2e-00000001"
    )

    assert cancelling.cancel_pending is True

    # 4. Simulate exchange cancel confirmation
    cancelled = replace(
        cancelling,
        status=OrderStatus.CANCELLED,
        cancel_pending=False,
        updated_at_ms=1200,
        last_exchange_event_ms=1190,
    )

    store.update(cancelled)

    # 5. Old order is terminal -> desired 101 can now be placed
    final_cycle = run_oms_cycle(
        desired=desired_101,
        store=store,
        id_generator=generator,
        audit_trail=audit_trail,
        decision_id="decision_003",
        processed_at_ms=1300,
    )

    assert len(final_cycle.planned_actions) == 1
    assert final_cycle.planned_actions[0].action.action_type is ActionType.PLACE
    assert final_cycle.planned_actions[0].plan.status is PlanStatus.READY

    assert len(final_cycle.prepared_commands) == 1

    new_order = final_cycle.prepared_commands[0].order

    assert new_order.status is OrderStatus.PENDING_NEW
    assert new_order.price == 101.0
    assert new_order.client_order_id == "stark-e2e-00000002"


# --- reject cooldown -------------------------------------------------------------

def build_rejected_order(*, side: str, rejected_at_ms: int) -> OrderState:
    return OrderState(
        client_order_id=f"rejected_{side}",
        exchange_order_id=None,
        symbol="BTC/USDT",
        side=side,
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.REJECTED,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=rejected_at_ms,
        last_exchange_event_ms=None,
    )


def build_two_sided_desired() -> DesiredOrderSet:
    return DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(
            DesiredOrder(symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0),
            DesiredOrder(symbol="BTC/USDT", side="ASK", price=101.0, quantity=1.0),
        ),
    )


def test_build_oms_plan_waits_on_side_rejected_within_cooldown():
    store = OrderStore()
    store.add(build_rejected_order(side="BID", rejected_at_ms=2000))

    planned = build_oms_plan(build_two_sided_desired(), store, now_ms=3000, reject_cooldown_ms=5000)

    by_side = {item.action.desired_order.side: item.plan for item in planned}
    assert by_side["BID"].status is PlanStatus.WAIT
    assert by_side["BID"].reason == "recent_reject_cooldown"
    assert by_side["ASK"].status is PlanStatus.READY


def test_build_oms_plan_places_again_after_cooldown():
    store = OrderStore()
    store.add(build_rejected_order(side="BID", rejected_at_ms=2000))

    planned = build_oms_plan(build_two_sided_desired(), store, now_ms=7001, reject_cooldown_ms=5000)

    assert all(item.plan.status is PlanStatus.READY for item in planned)


def test_build_oms_plan_without_now_ignores_cooldown():
    store = OrderStore()
    store.add(build_rejected_order(side="BID", rejected_at_ms=2000))

    planned = build_oms_plan(build_two_sided_desired(), store)

    assert all(item.plan.status is PlanStatus.READY for item in planned)


def test_run_oms_cycle_does_not_resend_rejected_place_within_cooldown():
    store = OrderStore()
    store.add(build_rejected_order(side="BID", rejected_at_ms=2000))

    result = run_oms_cycle(
        desired=build_two_sided_desired(),
        store=store,
        id_generator=ClientOrderIdGenerator(prefix="test"),
        audit_trail=AuditTrail(),
        decision_id="decision_001",
        processed_at_ms=3000,
    )

    assert [prepared.order.side for prepared in result.prepared_commands] == ["ASK"]
