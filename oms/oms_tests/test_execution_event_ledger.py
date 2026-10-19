"""O02/O03: event and cancel-attempt identity. RED tests pin the legacy core's failure modes; GREEN tests show the
envelope closes them for duplicates, stale and reordered outcomes, restarts and discordant payloads."""
from dataclasses import replace
import itertools
import json

import pytest

from oms.oms_files.execution_event_ledger import (
    Admission, EventConflict, ExecutionEvent, ExecutionEventError, ExecutionEventLedger, UnknownCancelAttempt,
    apply_execution_event,
)
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType as T
from oms.oms_files.execution_response_handler import apply_execution_response
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_state_machine import request_cancel
from oms.oms_files.order_store import OrderStore

CID = 'hl-00000001'


def order(status=OrderStatus.PENDING_NEW, cancel_pending=False):
    return OrderState(CID, None if status is OrderStatus.PENDING_NEW else 'oid-1', 'HYPE/USDC', 'BID', 40.0, 1.0, 0.0,
                      status, cancel_pending, 1000, 1000)


def store_with(o):
    store = OrderStore()
    store.add(o)
    return store


def reject(at=2000, reason='post_only_would_cross'):
    return ExecutionResponse(T.ORDER_REJECTED, CID, None, at, reason=reason)


def cancel_reject(at):
    return ExecutionResponse(T.CANCEL_REJECTED, CID, 'oid-1', at, reason='rate_limited')


def cancel_confirm(at):
    return ExecutionResponse(T.CANCEL_CONFIRMED, CID, 'oid-1', at)


def fill(at, fill_id='tid-1', quantity=.4, exchange_ms=1500):
    # A re-delivery keeps the venue time; only the local receipt time (at) differs.
    return ExecutionResponse(T.FILL_RECEIVED, CID, 'oid-1', at, exchange_timestamp_ms=exchange_ms, fill_id=fill_id,
                             fill_quantity=quantity, fill_price=40.0)


# ---------------------------------------------------------------- RED: the legacy core, unchanged on purpose
def test_red_legacy_duplicate_reject_raises():
    store = store_with(order())
    apply_execution_response(reject(), store, frozenset())
    with pytest.raises(ValueError, match='only PENDING_NEW'):
        apply_execution_response(reject(2001), store, frozenset())


def test_red_legacy_stale_cancel_reject_clears_the_newer_attempt():
    store = store_with(order(OrderStatus.OPEN))
    store.update(request_cancel(store.get_by_client_id(CID), 1500))           # attempt A
    apply_execution_response(cancel_reject(1600), store, frozenset())         # A rejected
    store.update(request_cancel(store.get_by_client_id(CID), 1700))           # attempt B
    apply_execution_response(cancel_reject(1800), store, frozenset())         # replay of A's rejection
    assert store.get_by_client_id(CID).cancel_pending is False                # B's pending lost


# ---------------------------------------------------------------- GREEN: the envelope
def test_duplicate_reject_ten_times_applies_once():
    store, ledger = store_with(order()), ExecutionEventLedger()
    outcomes = [apply_execution_event(ExecutionEvent(reject(2000 + i)), ledger, store, frozenset())[0]
                for i in range(10)]
    assert outcomes == [Admission.APPLY] + [Admission.DUPLICATE]*9
    assert store.get_by_client_id(CID).status is OrderStatus.REJECTED


def test_discordant_payload_for_the_same_identity_is_a_conflict_not_last_write_wins():
    store, ledger = store_with(order()), ExecutionEventLedger()
    apply_execution_event(ExecutionEvent(reject()), ledger, store, frozenset())
    with pytest.raises(EventConflict):
        apply_execution_event(ExecutionEvent(reject(2001, reason='insufficient_balance')), ledger, store, frozenset())
    assert ledger.counts == {'APPLY': 1, 'DUPLICATE': 0, 'STALE': 0}


def test_stale_cancel_reject_never_touches_the_current_attempt():
    store, ledger = store_with(order(OrderStatus.OPEN)), ExecutionEventLedger()
    store.update(request_cancel(store.get_by_client_id(CID), 1500))
    a = ledger.register_cancel_attempt(CID)
    assert apply_execution_event(ExecutionEvent(cancel_reject(1600), a), ledger, store, frozenset())[0] is Admission.APPLY
    store.update(request_cancel(store.get_by_client_id(CID), 1700))
    b = ledger.register_cancel_attempt(CID)
    # A's rejection re-delivered with a new receipt time: duplicate of an applied event, no transition.
    assert apply_execution_event(ExecutionEvent(cancel_reject(1800), a), ledger, store, frozenset())[0] is Admission.DUPLICATE
    assert store.get_by_client_id(CID).cancel_pending is True
    # B's own rejection applies.
    assert apply_execution_event(ExecutionEvent(cancel_reject(1900), b), ledger, store, frozenset())[0] is Admission.APPLY
    assert store.get_by_client_id(CID).cancel_pending is False


def test_every_ordering_of_two_cancel_rejections_and_a_duplicate_keeps_the_current_attempt_pending():
    for order_of_events in itertools.permutations(['A', 'A', 'B']):
        store, ledger = store_with(order(OrderStatus.OPEN)), ExecutionEventLedger()
        store.update(request_cancel(store.get_by_client_id(CID), 1500))
        attempts = {'A': ledger.register_cancel_attempt(CID)}
        attempts['B'] = ledger.register_cancel_attempt(CID)      # both in flight; B is current
        for i, name in enumerate(order_of_events):
            apply_execution_event(ExecutionEvent(cancel_reject(1600 + i), attempts[name]), ledger, store, frozenset())
        # Only B's rejection may clear the flag, and it arrives exactly once as new.
        assert store.get_by_client_id(CID).cancel_pending is False
        assert ledger.counts['APPLY'] == 1 and ledger.counts['STALE'] + ledger.counts['DUPLICATE'] == 2


def test_stale_reject_before_the_current_one_keeps_pending():
    store, ledger = store_with(order(OrderStatus.OPEN)), ExecutionEventLedger()
    store.update(request_cancel(store.get_by_client_id(CID), 1500))
    a, _ = ledger.register_cancel_attempt(CID), ledger.register_cancel_attempt(CID)
    assert apply_execution_event(ExecutionEvent(cancel_reject(1600), a), ledger, store, frozenset())[0] is Admission.STALE
    assert store.get_by_client_id(CID).cancel_pending is True


def test_cancel_confirmation_of_an_older_attempt_is_still_final():
    store, ledger = store_with(order(OrderStatus.OPEN)), ExecutionEventLedger()
    store.update(request_cancel(store.get_by_client_id(CID), 1500))
    a, _ = ledger.register_cancel_attempt(CID), ledger.register_cancel_attempt(CID)
    apply_execution_event(ExecutionEvent(cancel_confirm(1600), a), ledger, store, frozenset())
    assert store.get_by_client_id(CID).status is OrderStatus.CANCELLED


def test_unknown_attempt_and_missing_attempt_are_refused():
    store, ledger = store_with(order(OrderStatus.OPEN, True)), ExecutionEventLedger()
    with pytest.raises(UnknownCancelAttempt):
        apply_execution_event(ExecutionEvent(cancel_reject(1600), CID + '/cancel-9'), ledger, store, frozenset())
    with pytest.raises(ExecutionEventError):
        ExecutionEvent(cancel_reject(1600))
    with pytest.raises(ExecutionEventError):
        ExecutionEvent(reject(), 'x')


def test_fill_before_ack_and_duplicate_fill_reordered():
    store, ledger, fills = store_with(order()), ExecutionEventLedger(), frozenset()
    admission, result = apply_execution_event(ExecutionEvent(fill(1500)), ledger, store, fills)
    fills = result.processed_fill_ids
    accept = ExecutionResponse(T.ORDER_ACCEPTED, CID, 'oid-1', 1600)
    assert apply_execution_event(ExecutionEvent(accept), ledger, store, fills)[0] is Admission.APPLY
    assert apply_execution_event(ExecutionEvent(fill(1700)), ledger, store, fills)[0] is Admission.DUPLICATE
    for discordant in (fill(1800, quantity=.5), fill(1800, exchange_ms=1501)):
        with pytest.raises(EventConflict):
            apply_execution_event(ExecutionEvent(discordant), ledger, store, fills)
    assert store.get_by_client_id(CID).filled_quantity == .4


def test_restart_rebuilds_the_ledger_from_its_records():
    store, ledger = store_with(order(OrderStatus.OPEN)), ExecutionEventLedger()
    store.update(request_cancel(store.get_by_client_id(CID), 1500))
    a = ledger.register_cancel_attempt(CID)
    apply_execution_event(ExecutionEvent(cancel_reject(1600), a), ledger, store, frozenset())
    b = ledger.register_cancel_attempt(CID)
    persisted = json.loads(json.dumps(ledger.records))                  # through the journal
    restored = ExecutionEventLedger.from_records(persisted)
    assert restored.records == ledger.records and restored.current_attempt(CID) == b
    assert restored.classify(ExecutionEvent(cancel_reject(9999), a)) is Admission.DUPLICATE
    with pytest.raises(EventConflict):
        restored.classify(ExecutionEvent(replace(cancel_reject(9999), reason='other'), a))
    tampered = persisted[:1] + [dict(persisted[1], admission='DUPLICATE')] + persisted[2:]
    with pytest.raises(ExecutionEventError):
        ExecutionEventLedger.from_records(tampered)


def test_a_failed_core_transition_is_not_recorded_as_applied():
    store, ledger = store_with(order(OrderStatus.CANCELLED)), ExecutionEventLedger()
    with pytest.raises(ValueError):
        apply_execution_event(ExecutionEvent(reject()), ledger, store, frozenset())
    assert ledger.records == [] and ledger.counts['APPLY'] == 0
