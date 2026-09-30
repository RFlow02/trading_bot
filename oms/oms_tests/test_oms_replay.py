from oms.oms_files.audit_trail import AuditTrail

from oms.oms_files.command_preparer import (
    ClientOrderIdGenerator,
)

from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from oms.oms_files.execution_response_handler import (
    apply_execution_response_with_audit,
)

from oms.oms_files.oms_engine import run_oms_cycle

from oms.oms_files.order_models import OrderStatus

from oms.oms_files.order_normalizer import (
    DesiredOrder,
    DesiredOrderSet,
)

from oms.oms_files.order_store import OrderStore


def run_deterministic_oms_scenario():
    store = OrderStore()

    id_generator = ClientOrderIdGenerator(
        prefix="stark-replay"
    )

    audit_trail = AuditTrail()

    processed_fill_ids = frozenset()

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

    # 1. PLACE @100
    first_cycle = run_oms_cycle(
        desired=desired_100,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision_001",
        processed_at_ms=1000,
    )

    first_order = first_cycle.prepared_commands[0].order

    # 2. Exchange accepts first order
    accepted_response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id=first_order.client_order_id,
        exchange_order_id="exchange_001",
        processed_at_ms=1050,
        exchange_timestamp_ms=1040,
    )

    accepted_result = apply_execution_response_with_audit(
        response=accepted_response,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision_001",
    )

    processed_fill_ids = accepted_result.processed_fill_ids

    # 3. Desired price changes -> REPLACE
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

    run_oms_cycle(
        desired=desired_101,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision_002",
        processed_at_ms=1100,
    )

    # 4. Exchange confirms cancellation
    cancel_response = ExecutionResponse(
        response_type=ExecutionResponseType.CANCEL_CONFIRMED,
        client_order_id=first_order.client_order_id,
        exchange_order_id="exchange_001",
        processed_at_ms=1150,
        exchange_timestamp_ms=1140,
    )

    cancel_result = apply_execution_response_with_audit(
        response=cancel_response,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision_002",
    )

    processed_fill_ids = cancel_result.processed_fill_ids

    # 5. Desired @101 can now be placed
    second_place_cycle = run_oms_cycle(
        desired=desired_101,
        store=store,
        id_generator=id_generator,
        audit_trail=audit_trail,
        decision_id="decision_003",
        processed_at_ms=1200,
    )

    second_order = second_place_cycle.prepared_commands[0].order

    # 6. Exchange accepts second order
    second_accept_response = ExecutionResponse(
        response_type=ExecutionResponseType.ORDER_ACCEPTED,
        client_order_id=second_order.client_order_id,
        exchange_order_id="exchange_002",
        processed_at_ms=1250,
        exchange_timestamp_ms=1240,
    )

    second_accept_result = apply_execution_response_with_audit(
        response=second_accept_response,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision_003",
    )

    processed_fill_ids = second_accept_result.processed_fill_ids

    # 7. Partial fill
    fill_response = ExecutionResponse(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id=second_order.client_order_id,
        exchange_order_id="exchange_002",
        processed_at_ms=1300,
        exchange_timestamp_ms=1290,
        fill_id="fill_001",
        fill_quantity=0.4,
        fill_price=101.0,
    )

    fill_result = apply_execution_response_with_audit(
        response=fill_response,
        store=store,
        processed_fill_ids=processed_fill_ids,
        audit_trail=audit_trail,
        decision_id="decision_003",
    )

    processed_fill_ids = fill_result.processed_fill_ids

    return (
        store,
        audit_trail,
        processed_fill_ids,
    )


def test_oms_replay_is_deterministic():
    first_store, first_audit, first_fill_ids = (
        run_deterministic_oms_scenario()
    )

    second_store, second_audit, second_fill_ids = (
        run_deterministic_oms_scenario()
    )

    assert (
        first_store.orders_by_client_id
        == second_store.orders_by_client_id
    )

    assert (
        first_store.client_id_by_exchange_id
        == second_store.client_id_by_exchange_id
    )

    assert (
        first_audit.entries()
        == second_audit.entries()
    )

    assert first_fill_ids == second_fill_ids


def test_oms_replay_reaches_expected_final_state():
    store, audit_trail, processed_fill_ids = (
        run_deterministic_oms_scenario()
    )

    first_order = store.get_by_client_id(
        "stark-replay-00000001"
    )

    second_order = store.get_by_client_id(
        "stark-replay-00000002"
    )

    assert first_order.status is OrderStatus.CANCELLED

    assert second_order.status is OrderStatus.PARTIAL
    assert second_order.price == 101.0
    assert second_order.filled_quantity == 0.4
    assert second_order.remaining_quantity == 0.6

    assert processed_fill_ids == frozenset(
        {"fill_001"}
    )

    assert len(audit_trail.entries()) > 0