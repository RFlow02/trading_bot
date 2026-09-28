import pytest

from oms.oms_files.command_preparer import ClientOrderIdGenerator

from oms.oms_files.action_planner import (
    CommandType,
    ExecutionCommand,
    PlanStatus,
)

from oms.oms_files.oms_engine import build_oms_plan

from oms.oms_files.order_models import OrderStatus, OrderState

from oms.oms_files.order_normalizer import (
    DesiredOrder,
    DesiredOrderSet,
)

from oms.oms_files.order_store import OrderStore

from oms.oms_files.command_preparer import (
    ClientOrderIdGenerator,
    prepare_place_command,
    prepare_cancel_command
)


def test_client_order_id_generator_produces_deterministic_sequence():
    generator = ClientOrderIdGenerator(
        prefix="stark-session1"
    )

    assert generator.next_id() == "stark-session1-00000001"
    assert generator.next_id() == "stark-session1-00000002"
    assert generator.next_id() == "stark-session1-00000003"


def test_client_order_id_generator_respects_custom_start_sequence():
    generator = ClientOrderIdGenerator(
        prefix="stark-session1",
        next_sequence=42,
    )

    assert generator.next_id() == "stark-session1-00000042"
    assert generator.next_id() == "stark-session1-00000043"


def test_client_order_id_generator_rejects_empty_prefix():
    with pytest.raises(ValueError):
        ClientOrderIdGenerator(
            prefix=""
        )


def test_client_order_id_generator_rejects_invalid_sequence():
    with pytest.raises(ValueError):
        ClientOrderIdGenerator(
            prefix="stark",
            next_sequence=0,
        )

    with pytest.raises(ValueError):
        ClientOrderIdGenerator(
            prefix="stark",
            next_sequence=True,
        )


def test_prepare_place_command_creates_pending_new_in_store():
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

    store = OrderStore()

    generator = ClientOrderIdGenerator(
        prefix="stark-test"
    )

    prepared = prepare_place_command(
        command=command,
        store=store,
        id_generator=generator,
        processed_at_ms=1000,
    )

    order = prepared.order

    assert order.client_order_id == "stark-test-00000001"
    assert order.exchange_order_id is None
    assert order.status is OrderStatus.PENDING_NEW
    assert order.symbol == "BTC/USDT"
    assert order.side == "BID"
    assert order.price == 100.0
    assert order.original_quantity == 1.0

    assert store.get_by_client_id(
        "stark-test-00000001"
    ) == order


def test_prepared_place_prevents_duplicate_place_on_next_oms_cycle():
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

    first_plan = build_oms_plan(
        desired,
        store,
    )

    first_command = first_plan[0].plan.commands[0]

    generator = ClientOrderIdGenerator(
        prefix="stark-test"
    )

    prepare_place_command(
        command=first_command,
        store=store,
        id_generator=generator,
        processed_at_ms=1000,
    )

    second_plan = build_oms_plan(
        desired,
        store,
    )

    assert len(second_plan) == 1
    assert second_plan[0].plan.status is PlanStatus.NOOP
    assert second_plan[0].plan.commands == ()


def test_prepare_cancel_command_marks_order_cancel_pending():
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

    command = ExecutionCommand(
        command_type=CommandType.CANCEL,
        desired_order=None,
        actual_order=actual,
    )

    store = OrderStore()
    store.add(actual)

    prepared = prepare_cancel_command(
        command=command,
        store=store,
        processed_at_ms=1100,
    )

    assert prepared.order.cancel_pending is True
    assert prepared.order.status is OrderStatus.OPEN
    assert prepared.order.updated_at_ms == 1100

    stored = store.get_by_client_id(
        "client_001"
    )

    assert stored == prepared.order
    assert stored.cancel_pending is True


def test_prepared_cancel_prevents_duplicate_cancel_on_next_oms_cycle():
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

    desired = DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(),
    )

    store = OrderStore()
    store.add(actual)

    first_plan = build_oms_plan(
        desired,
        store,
    )

    assert first_plan[0].plan.status is PlanStatus.READY

    command = first_plan[0].plan.commands[0]

    prepare_cancel_command(
        command=command,
        store=store,
        processed_at_ms=1100,
    )

    second_plan = build_oms_plan(
        desired,
        store,
    )

    assert len(second_plan) == 1
    assert second_plan[0].plan.status is PlanStatus.WAIT
    assert second_plan[0].plan.commands == ()
    assert second_plan[0].plan.reason == "cancel_already_pending"


def test_prepare_cancel_uses_latest_order_state_from_store():
    original = OrderState(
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

    command = ExecutionCommand(
        command_type=CommandType.CANCEL,
        desired_order=None,
        actual_order=original,
    )

    store = OrderStore()
    store.add(original)

    partially_filled = OrderState(
        client_order_id="client_001",
        exchange_order_id="exchange_001",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.4,
        status=OrderStatus.PARTIAL,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1050,
        last_exchange_event_ms=1040,
    )

    store.update(partially_filled)

    prepared = prepare_cancel_command(
        command=command,
        store=store,
        processed_at_ms=1100,
    )

    assert prepared.order.status is OrderStatus.PARTIAL
    assert prepared.order.filled_quantity == 0.4
    assert prepared.order.remaining_quantity == 0.6
    assert prepared.order.cancel_pending is True
    assert prepared.order.updated_at_ms == 1100