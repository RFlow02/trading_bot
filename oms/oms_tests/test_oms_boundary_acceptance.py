"""Acceptance gaps: complete transition matrix, in-flight hooks and cancel-all."""

from dataclasses import replace
from decimal import Decimal

import pytest

from oms.oms_files.action_planner import CommandType, ExecutionCommand, PlanResult, PlanStatus
from oms.oms_files.audit_trail import AuditEntry, AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator, PreparedCommand
from oms.oms_files.diff_engine import ActionType, OrderAction
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response, apply_execution_response_with_audit
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_state_machine import accept_order, apply_fill, confirm_cancel, reject_cancel, reject_order, request_cancel
from oms.oms_files.order_store import OrderStore
from oms.oms_tests.test_oms_replay import run_deterministic_oms_scenario

S = OrderStatus
SYMBOL = "BTC/USDT"


def _order(status, client="boundary", cancel_pending=False):
    return OrderState(client, None if status in (S.PENDING_NEW, S.REJECTED) else "exchange-" + client,
                      SYMBOL, "BID", 100.0, 1.0,
                      1.0 if status is S.FILLED else .25 if status in (S.PARTIAL, S.CANCELLED) else 0.0,
                      status, cancel_pending, 1000, 1000)


def test_complete_lifecycle_transition_matrix():
    orders = [_order(S.PENDING_NEW), _order(S.OPEN), _order(S.OPEN, cancel_pending=True),
              _order(S.PARTIAL), _order(S.PARTIAL, cancel_pending=True),
              _order(S.FILLED), _order(S.CANCELLED), _order(S.REJECTED)]
    # Columns: pending, open, open/cancel, partial, partial/cancel, filled, cancelled, rejected.
    # Each expected tuple is (status, cancel_pending, cumulative fill); None means rejection.
    operations = (
        (lambda o: accept_order(o, "exchange-boundary", 1001),
         ((S.OPEN, False, 0), (S.OPEN, False, 0), (S.OPEN, True, 0), (S.PARTIAL, False, .25),
          (S.PARTIAL, True, .25), (S.FILLED, False, 1), (S.CANCELLED, False, .25), None)),
        (lambda o: reject_order(o, 1001),
         ((S.REJECTED, False, 0), None, None, None, None, None, None, None)),
        (lambda o: apply_fill(o, .25, 1001),
         (None, (S.PARTIAL, False, .25), (S.PARTIAL, True, .25), (S.PARTIAL, False, .5),
          (S.PARTIAL, True, .5), None, (S.CANCELLED, False, .5), None)),
        (lambda o: request_cancel(o, 1001),
         (None, (S.OPEN, True, 0), (S.OPEN, True, 0), (S.PARTIAL, True, .25),
          (S.PARTIAL, True, .25), None, None, None)),
        (lambda o: confirm_cancel(o, 1001),
         (None, None, (S.CANCELLED, False, 0), None, (S.CANCELLED, False, .25),
          (S.FILLED, False, 1), (S.CANCELLED, False, .25), None)),
        (lambda o: reject_cancel(o, 1001),
         (None, (S.OPEN, False, 0), (S.OPEN, False, 0), (S.PARTIAL, False, .25),
          (S.PARTIAL, False, .25), (S.FILLED, False, 1), (S.CANCELLED, False, .25), None)),
    )
    for operation, expected_results in operations:
        for order, expected in zip(orders, expected_results, strict=True):
            if expected is None:
                with pytest.raises(ValueError):
                    operation(order)
            else:
                result = operation(order)
                assert (result.status, result.cancel_pending, result.filled_quantity) == expected
                assert Decimal(str(result.remaining_quantity)) + Decimal(str(result.filled_quantity)) == Decimal("1")


def test_no_response_contract_and_cancel_age_survive_a_fill():
    store, audit, ids = OrderStore(), AuditTrail(), ClientOrderIdGenerator("inflight")
    desired = DesiredOrderSet(SYMBOL, (DesiredOrder(SYMBOL, "BID", 100.0, 1.0),))
    first = run_oms_cycle(desired, store, ids, audit, "place", 1000)
    pending = first.prepared_commands[0].order
    assert pending.status is S.PENDING_NEW
    assert pending.exchange_order_id is None and pending.last_exchange_event_ms is None
    assert pending.created_at_ms == 1000
    waiting = run_oms_cycle(DesiredOrderSet(SYMBOL, ()), store, ids, audit, "waiting", 1100)
    assert waiting.prepared_commands == ()
    assert waiting.planned_actions[0].plan.reason == "pending_new_exchange_ack"
    assert store.get_by_client_id(pending.client_order_id) == pending
    apply_execution_response_with_audit(
        ExecutionResponse(ExecutionResponseType.ORDER_ACCEPTED, pending.client_order_id, "inflight-exchange", 1200),
        store, frozenset(), audit, "place")
    cancelling = run_oms_cycle(DesiredOrderSet(SYMBOL, ()), store, ids, audit, "cancel", 1300)
    cancel = cancelling.prepared_commands[0]
    assert cancel.order.cancel_pending and cancel.order.status is S.OPEN
    result = apply_execution_response_with_audit(
        ExecutionResponse(ExecutionResponseType.FILL_RECEIVED, pending.client_order_id, "inflight-exchange", 1400,
                          exchange_timestamp_ms=50, fill_id="inflight-fill", fill_quantity=.25, fill_price=100.0),
        store, frozenset(), audit, "place")
    assert result.order.cancel_pending and result.order.updated_at_ms == 1400
    cancel_entries = [e for e in audit.entries() if e.event_type is AuditEventType.COMMAND_PREPARED
                      and e.prepared_command.command.command_type is CommandType.CANCEL]
    assert len(cancel_entries) == 1 and cancel_entries[0].recorded_at_ms == 1300
    assert result.order.updated_at_ms != cancel_entries[0].recorded_at_ms
    assert ids.next_sequence == 2


def test_cancel_all_uses_oms_primitives_without_a_quote_decision():
    store, audit, ids = OrderStore(), AuditTrail(), ClientOrderIdGenerator("cancel-all")
    for order in (_order(S.OPEN, "open"), _order(S.PARTIAL, "partial"), _order(S.PENDING_NEW, "pending"),
                  _order(S.OPEN, "already-cancelling", True), _order(S.CANCELLED, "cancelled"), _order(S.FILLED, "filled")):
        store.add(order)
    empty = DesiredOrderSet(SYMBOL, ())
    result = run_oms_cycle(empty, store, ids, audit, "risk-cancel-all", 1100)
    assert {p.order.client_order_id for p in result.prepared_commands} == {"open", "partial"}
    assert all(p.command.command_type is CommandType.CANCEL and p.order.cancel_pending for p in result.prepared_commands)
    assert {p.plan.reason for p in result.planned_actions if p.plan.status is PlanStatus.WAIT} == {
        "pending_new_exchange_ack", "cancel_already_pending"}
    assert run_oms_cycle(empty, store, ids, audit, "risk-cancel-all-retry", 1101).prepared_commands == ()
    assert ids.next_sequence == 1
    assert store.get_by_client_id("pending").exchange_order_id is None


def test_recorded_replay_matches_complete_logical_reference():
    """Both hash-seed runs compare every typed audit payload to one fixed reference."""
    store, audit, fill_ids = run_deterministic_oms_scenario()
    c1, c2 = "stark-replay-00000001", "stark-replay-00000002"
    pending1 = OrderState(c1, None, SYMBOL, "BID", 100.0, 1.0, 0.0, S.PENDING_NEW, False, 1000, 1000)
    open1 = replace(pending1, exchange_order_id="exchange_001", status=S.OPEN, updated_at_ms=1050, last_exchange_event_ms=1040)
    cancelling1 = replace(open1, cancel_pending=True, updated_at_ms=1100)
    cancelled1 = replace(cancelling1, status=S.CANCELLED, cancel_pending=False, updated_at_ms=1150, last_exchange_event_ms=1140)
    pending2 = OrderState(c2, None, SYMBOL, "BID", 101.0, 1.0, 0.0, S.PENDING_NEW, False, 1200, 1200)
    open2 = replace(pending2, exchange_order_id="exchange_002", status=S.OPEN, updated_at_ms=1250, last_exchange_event_ms=1240)
    partial2 = replace(open2, status=S.PARTIAL, filled_quantity=.4, updated_at_ms=1300, last_exchange_event_ms=1290)
    d1, d2 = DesiredOrder(SYMBOL, "BID", 100.0, 1.0), DesiredOrder(SYMBOL, "BID", 101.0, 1.0)
    place1 = ExecutionCommand(CommandType.PLACE, d1, None)
    cancel1 = ExecutionCommand(CommandType.CANCEL, None, open1)
    place2 = ExecutionCommand(CommandType.PLACE, d2, None)
    E, R = AuditEventType, ExecutionResponseType
    expected = (
        AuditEntry("decision_001", E.ACTION_PLANNED, 1000, action=OrderAction(ActionType.PLACE, d1, None), plan=PlanResult(PlanStatus.READY, (place1,), "place_required")),
        AuditEntry("decision_001", E.COMMAND_PREPARED, 1000, prepared_command=PreparedCommand(place1, pending1)),
        AuditEntry("decision_001", E.ORDER_STATE_UPDATED, 1000, order_state=pending1),
        AuditEntry("decision_001", E.EXECUTION_RESPONSE_RECEIVED, 1050, execution_response=ExecutionResponse(R.ORDER_ACCEPTED, c1, "exchange_001", 1050, 1040)),
        AuditEntry("decision_001", E.ORDER_STATE_UPDATED, 1050, order_state=open1),
        AuditEntry("decision_002", E.ACTION_PLANNED, 1100, action=OrderAction(ActionType.REPLACE, d2, open1), plan=PlanResult(PlanStatus.READY, (cancel1,), "replace_cancel_required")),
        AuditEntry("decision_002", E.COMMAND_PREPARED, 1100, prepared_command=PreparedCommand(cancel1, cancelling1)),
        AuditEntry("decision_002", E.ORDER_STATE_UPDATED, 1100, order_state=cancelling1),
        AuditEntry("decision_002", E.EXECUTION_RESPONSE_RECEIVED, 1150, execution_response=ExecutionResponse(R.CANCEL_CONFIRMED, c1, "exchange_001", 1150, 1140)),
        AuditEntry("decision_002", E.ORDER_STATE_UPDATED, 1150, order_state=cancelled1),
        AuditEntry("decision_003", E.ACTION_PLANNED, 1200, action=OrderAction(ActionType.PLACE, d2, None), plan=PlanResult(PlanStatus.READY, (place2,), "place_required")),
        AuditEntry("decision_003", E.COMMAND_PREPARED, 1200, prepared_command=PreparedCommand(place2, pending2)),
        AuditEntry("decision_003", E.ORDER_STATE_UPDATED, 1200, order_state=pending2),
        AuditEntry("decision_003", E.EXECUTION_RESPONSE_RECEIVED, 1250, execution_response=ExecutionResponse(R.ORDER_ACCEPTED, c2, "exchange_002", 1250, 1240)),
        AuditEntry("decision_003", E.ORDER_STATE_UPDATED, 1250, order_state=open2),
        AuditEntry("decision_003", E.EXECUTION_RESPONSE_RECEIVED, 1300, execution_response=ExecutionResponse(R.FILL_RECEIVED, c2, "exchange_002", 1300, 1290, fill_id="fill_001", fill_quantity=.4, fill_price=101.0)),
        AuditEntry("decision_003", E.ORDER_STATE_UPDATED, 1300, order_state=partial2),
    )
    assert audit.entries() == expected
    assert store.orders_by_client_id == {c1: cancelled1, c2: partial2}
    assert store.client_id_by_exchange_id == {"exchange_001": c1, "exchange_002": c2}
    assert fill_ids == frozenset({"fill_001"})


def test_unknown_order_events_fail_closed_without_store_mutation():
    store, audit = OrderStore(), AuditTrail()
    store.add(_order(S.OPEN, "known"))
    before_clients, before_exchange = dict(store.orders_by_client_id), dict(store.client_id_by_exchange_id)
    seen = frozenset({"already-seen"})
    for client in ("previous-session-00000001", "manual-external"):
        for kind in ExecutionResponseType:
            fields = dict(response_type=kind, client_order_id=client, exchange_order_id="unknown-exchange", processed_at_ms=1100)
            if kind is ExecutionResponseType.FILL_RECEIVED:
                fields.update(exchange_timestamp_ms=50, fill_id="orphan-fill", fill_quantity=.25, fill_price=100.0)
            response = ExecutionResponse(**fields)
            with pytest.raises(ValueError, match="^client_order_id does not exist in store$"):
                apply_execution_response(response, store, seen)
            count = len(audit.entries())
            with pytest.raises(ValueError, match="^client_order_id does not exist in store$"):
                apply_execution_response_with_audit(response, store, seen, audit, "unknown-event")
            assert store.orders_by_client_id == before_clients
            assert store.client_id_by_exchange_id == before_exchange
            assert len(audit.entries()) == count + 1
            assert audit.entries()[-1].execution_response == response
