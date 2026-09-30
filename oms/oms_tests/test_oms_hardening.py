"""Regression tests for OMS boundary validation and stale snapshots."""

from dataclasses import replace
from itertools import permutations

import pytest

from oms.oms_files.order_models import OrderState, OrderStatus, FillEvent
from oms.oms_files.order_normalizer import (
    DesiredOrder,
    DesiredOrderSet,
    ExecutionConstraints,
    quantize_amount_down,
)
from oms.oms_files.order_state_machine import (
    apply_fill,
    apply_fill_event,
    confirm_cancel,
)
from oms.oms_files.order_store import OrderStore
from oms.oms_files.diff_engine import diff_orders, covered_after_fills
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import (
    apply_execution_response,
    apply_execution_response_with_audit,
)
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.oms_engine import run_oms_cycle
from quote_engine.quote_files.quote_engine import InstrumentConstraints


def order(**changes):
    values = dict(
        client_order_id="client",
        exchange_order_id="exchange",
        symbol="BTC/USDT",
        side="BID",
        price=100.0,
        original_quantity=1.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1100,
    )
    values.update(changes)
    return OrderState(**values)


def response(**changes):
    values = dict(
        response_type=ExecutionResponseType.FILL_RECEIVED,
        client_order_id="client",
        exchange_order_id="exchange",
        processed_at_ms=1200,
        exchange_timestamp_ms=900,
        fill_id="fill",
        fill_quantity=0.2,
        fill_price=100.0,
    )
    values.update(changes)
    return ExecutionResponse(**values)


INVALID_NUMBERS = (
    None,
    True,
    False,
    "1",
    [],
    float("nan"),
    float("inf"),
    -float("inf"),
    10**1000,
)


def test_order_numeric_fields_reject_invalid_types_with_value_error():
    for field in ("price", "original_quantity", "filled_quantity"):
        for value in INVALID_NUMBERS:
            with pytest.raises(ValueError):
                order(**{field: value})


def test_fill_event_and_transition_reject_invalid_quantities_with_value_error():
    for value in INVALID_NUMBERS:
        with pytest.raises(ValueError):
            FillEvent("fill", "exchange", value, 900, price=100.0)
        with pytest.raises(ValueError):
            apply_fill(order(), value, 1200)


def test_desired_numeric_fields_reject_invalid_types_with_value_error():
    for field in ("price", "quantity"):
        for value in INVALID_NUMBERS:
            values = dict(symbol="BTC/USDT", side="BID", price=100.0, quantity=1.0)
            values[field] = value
            with pytest.raises(ValueError):
                DesiredOrder(**values)


def test_normalizer_numeric_inputs_reject_invalid_types_with_value_error():
    constraints = InstrumentConstraints(tick_size=0.01, minimum_order_notional=0.0)
    for value in INVALID_NUMBERS:
        for kwargs in (
            dict(amount_step=value, minimum_amount=0),
            dict(amount_step=0.1, minimum_amount=value),
        ):
            with pytest.raises(ValueError):
                ExecutionConstraints(constraints, **kwargs)
        with pytest.raises(ValueError):
            quantize_amount_down(value, 0.1)
        with pytest.raises(ValueError):
            quantize_amount_down(1.0, value)


def test_response_rejects_unrepresentable_fill_quantity_with_value_error():
    with pytest.raises(ValueError):
        response(fill_quantity=10**1000)


def test_response_ids_match_order_and_fill_whitespace_contract():
    for field in ("client_order_id", "exchange_order_id", "fill_id"):
        for value in (" id", "id "):
            with pytest.raises(ValueError):
                response(**{field: value})


def test_generator_rejects_prefix_that_would_generate_invalid_client_id():
    with pytest.raises(ValueError):
        ClientOrderIdGenerator(prefix=" invalid")


def test_audited_handler_rejects_invalid_response_without_mutation():
    store, trail = OrderStore(), AuditTrail()
    store.add(order())
    with pytest.raises(ValueError):
        apply_execution_response_with_audit(None, store, frozenset(), trail, "decision")
    assert trail.entries() == ()
    assert store.get_by_client_id("client") == order()


def assert_update_rejected(current, replacement):
    store = OrderStore()
    store.add(current)
    orders_before = store.orders_by_client_id.copy()
    index_before = store.client_id_by_exchange_id.copy()
    with pytest.raises(ValueError):
        store.update(replacement)
    assert store.orders_by_client_id == orders_before
    assert store.client_id_by_exchange_id == index_before


def test_store_rejects_older_local_snapshot_atomically():
    current = order()
    assert_update_rejected(current, replace(current, updated_at_ms=1000))


def test_store_rejects_changed_order_terms_atomically():
    current = order()
    for changes in (
        dict(symbol="ETH/USDT"),
        dict(side="ASK"),
        dict(price=99.0),
        dict(original_quantity=2.0),
        dict(created_at_ms=999),
    ):
        assert_update_rejected(current, replace(current, updated_at_ms=1200, **changes))


def test_store_rejects_fill_regression_even_with_newer_timestamp():
    current = order(status=OrderStatus.PARTIAL, filled_quantity=0.5)
    assert_update_rejected(
        current, replace(current, filled_quantity=0.4, updated_at_ms=1200)
    )


def test_store_rejects_exchange_clock_regression_without_comparing_local_clock():
    current = order(last_exchange_event_ms=1000000)
    for exchange_time in (None, 999999):
        assert_update_rejected(
            current,
            replace(current, last_exchange_event_ms=exchange_time, updated_at_ms=1200),
        )
    store = OrderStore()
    store.add(current)
    later = replace(current, last_exchange_event_ms=1000001, updated_at_ms=1200)
    store.update(later)
    assert store.get_by_client_id("client") == later


def test_store_rejects_terminal_lifecycle_regression():
    for current in (
        order(status=OrderStatus.CANCELLED),
        order(status=OrderStatus.REJECTED, exchange_order_id=None),
    ):
        assert_update_rejected(current, order(updated_at_ms=1200))
    assert_update_rejected(
        order(status=OrderStatus.OPEN),
        order(status=OrderStatus.REJECTED, updated_at_ms=1200),
    )


def test_store_preserves_cancelled_late_fills_and_same_time_transitions():
    store = OrderStore()
    current = order(cancel_pending=True)
    store.add(current)
    cancelled = confirm_cancel(current, 1100)
    store.update(cancelled)
    partial = apply_fill(cancelled, 0.4, 1100, 900)
    store.update(partial)
    full = apply_fill(partial, 0.6, 1100, 800)
    store.update(full)
    store.update(full)
    assert store.active_orders("BTC/USDT") == ()
    assert store.get_by_exchange_id("exchange") == full
    assert full.status is OrderStatus.FILLED
    assert full.last_exchange_event_ms == 900


def test_store_failed_first_exchange_assignment_does_not_change_index():
    pending = order(status=OrderStatus.PENDING_NEW, exchange_order_id=None)
    assert_update_rejected(pending, order(price=101.0, updated_at_ms=1200))


def test_duplicate_fill_cannot_hide_wrong_exchange_identity():
    store = OrderStore()
    store.add(order())
    first = apply_execution_response(response(), store, frozenset())
    with pytest.raises(ValueError):
        apply_execution_response(
            response(exchange_order_id="wrong"), store, first.processed_fill_ids
        )
    assert store.get_by_client_id("client") == first.order


def test_seen_fill_cannot_accept_an_unrelated_pending_order():
    store = OrderStore()
    pending = order(status=OrderStatus.PENDING_NEW, exchange_order_id=None)
    store.add(pending)
    with pytest.raises(ValueError):
        apply_execution_response(response(), store, frozenset({"fill"}))
    assert store.get_by_client_id("client") == pending
    assert store.client_id_by_exchange_id == {}


def test_fill_event_rejects_invalid_dedup_ids():
    event = FillEvent("fill", "exchange", 0.2, 900, price=100.0)
    for ids in (
        frozenset({None}),
        frozenset({1}),
        frozenset({""}),
        frozenset({" bad"}),
    ):
        with pytest.raises(ValueError):
            apply_fill_event(order(), event, ids, 1200)


def test_diff_rejects_repeated_actual_identity():
    desired_order = DesiredOrder("BTC/USDT", "BID", 100.0, 1.0)
    desired = DesiredOrderSet("BTC/USDT", (desired_order, desired_order))
    current = order()
    for duplicate in (
        current,
        replace(current, price=99.0),
        replace(current, client_order_id="another"),
    ):
        with pytest.raises(ValueError):
            diff_orders(desired, (current, duplicate))


def test_coverage_helper_does_not_match_other_symbol():
    desired = DesiredOrder("ETH/USDT", "BID", 100.0, 1.0)
    assert not covered_after_fills(desired, order())


def test_coverage_helper_validates_input_types():
    desired = DesiredOrder("BTC/USDT", "BID", 100.0, 1.0)
    with pytest.raises(ValueError):
        covered_after_fills(None, order())
    with pytest.raises(ValueError):
        covered_after_fills(desired, None)


def test_diff_is_deterministic_under_both_input_permutations():
    desired = (
        DesiredOrder("BTC/USDT", "BID", 100.0, 1.0),
        DesiredOrder("BTC/USDT", "BID", 99.0, 1.0),
        DesiredOrder("BTC/USDT", "ASK", 102.0, 1.0),
    )
    actual = (
        order(),
        order(client_order_id="b", exchange_order_id="b", price=98.0),
        order(client_order_id="c", exchange_order_id="c", side="ASK", price=103.0),
    )
    expected = diff_orders(DesiredOrderSet("BTC/USDT", desired), actual)
    for desired_ordering in permutations(desired):
        for actual_ordering in permutations(actual):
            result = diff_orders(
                DesiredOrderSet("BTC/USDT", desired_ordering), actual_ordering
            )
            assert result == expected
            ids = [
                action.actual_order.client_order_id
                for action in result
                if action.actual_order
            ]
            assert len(ids) == len(set(ids))


def test_empty_cycle_validates_dependencies_and_processing_timestamp():
    store, trail, generator = OrderStore(), AuditTrail(), ClientOrderIdGenerator("test")
    values = dict(
        desired=DesiredOrderSet("BTC/USDT", ()),
        store=store,
        id_generator=generator,
        audit_trail=trail,
        decision_id="decision",
        processed_at_ms=1200,
    )
    for changes in (
        dict(id_generator=None),
        dict(audit_trail=None),
        dict(decision_id=None),
        dict(decision_id=" "),
        dict(processed_at_ms=None),
        dict(processed_at_ms=True),
    ):
        with pytest.raises(ValueError):
            run_oms_cycle(**(values | changes))
    assert trail.entries() == ()
    assert store.orders_by_client_id == {}
    assert generator.next_sequence == 1


def test_replace_waits_then_places_latest_desired_after_confirmation():
    store, trail, generator = OrderStore(), AuditTrail(), ClientOrderIdGenerator("test")
    store.add(order())

    def cycle(price, timestamp):
        return run_oms_cycle(
            DesiredOrderSet("BTC/USDT", (DesiredOrder("BTC/USDT", "BID", price, 1.0),)),
            store,
            generator,
            trail,
            str(timestamp),
            timestamp,
        )

    first = cycle(101.0, 1200)
    assert len(first.prepared_commands) == 1
    assert first.prepared_commands[0].order.cancel_pending
    waiting = cycle(102.0, 1300)
    assert waiting.prepared_commands == ()
    cancel = response(
        response_type=ExecutionResponseType.CANCEL_CONFIRMED,
        processed_at_ms=1400,
        fill_id=None,
        fill_quantity=None,
        fill_price=None,
    )
    apply_execution_response_with_audit(cancel, store, frozenset(), trail, "1200")
    final = cycle(103.0, 1500)
    assert len(final.prepared_commands) == 1
    assert final.prepared_commands[0].order.price == 103.0
    assert final.prepared_commands[0].order.status is OrderStatus.PENDING_NEW
