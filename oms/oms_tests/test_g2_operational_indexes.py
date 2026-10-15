"""G2 Phase 1: indexed OrderStore/AuditTrail queries equal the original full scans.

Seeded pseudo-random sequences (stdlib random; Hypothesis is not installed) mix
public mutations with direct container mutations. After every step the indexed
answers are compared with reference copies of the original scan algorithms.
"""
import copy
import pickle
import random
from dataclasses import replace

import pytest

from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.audit_trail import AuditEntry, AuditEventType, AuditTrail
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.order_models import OrderState, OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder
from oms.oms_files.order_store import OrderStore

SYMBOLS = ("ETH/USDT", "BTC/USDT")
ACTIVE = (OrderStatus.PENDING_NEW, OrderStatus.OPEN, OrderStatus.PARTIAL)


def reference_active(store, symbol):
    orders = [o for o in store.orders_by_client_id.values() if o.symbol == symbol and o.status in ACTIVE]
    return tuple(sorted(orders, key=lambda o: o.client_order_id))


def reference_rejected(store, symbol, since):
    orders = [o for o in store.orders_by_client_id.values()
              if o.symbol == symbol and o.status is OrderStatus.REJECTED and o.updated_at_ms >= since]
    return tuple(sorted(orders, key=lambda o: o.client_order_id))


def reference_resolve(entries, response):
    target = (CommandType.CANCEL if response.response_type in (ExecutionResponseType.CANCEL_CONFIRMED,
              ExecutionResponseType.CANCEL_REJECTED) else CommandType.PLACE)
    for entry in reversed(entries):
        if entry.event_type is AuditEventType.COMMAND_PREPARED and entry.prepared_command is not None:
            prepared = entry.prepared_command
            if prepared.order.client_order_id == response.client_order_id and prepared.command.command_type is target:
                return entry.decision_id
    raise ValueError("no matching prepared command for execution response")


def order(client_id, symbol="ETH/USDT", status=OrderStatus.PENDING_NEW, updated=1000, exchange_id=None, **changes):
    return OrderState(client_order_id=client_id, exchange_order_id=exchange_id, symbol=symbol, side="BID", price=100.0,
                      original_quantity=1.0, filled_quantity=0.0, status=status, cancel_pending=False,
                      created_at_ms=1000, updated_at_ms=updated, **changes)


def variant(current, status, now):
    """A valid OrderState of the requested status, or None when none exists."""
    filled = {OrderStatus.PARTIAL: 0.5, OrderStatus.FILLED: 1.0}.get(status, 0.0)
    exchange_id = None if status in (OrderStatus.PENDING_NEW, OrderStatus.REJECTED) and current.exchange_order_id is None         else current.exchange_order_id or f"x{current.client_order_id}"
    try:
        return replace(current, status=status, filled_quantity=max(filled, current.filled_quantity)
                       if status is not OrderStatus.PENDING_NEW else filled,
                       updated_at_ms=max(now, current.updated_at_ms), exchange_order_id=exchange_id)
    except ValueError:
        return None


def check_store(store, now):
    for symbol in SYMBOLS:
        assert store.active_orders(symbol) == reference_active(store, symbol)
        for since in (0, now - 50, now, now + 1):
            assert store.rejected_since(symbol, since) == reference_rejected(store, symbol, since)


def _test_store_indexes_follow_every_mutation_path_case(seed):
    rng = random.Random(seed)
    store, now = OrderStore(), 1000
    for step in range(400):
        now += rng.randint(0, 3)
        keys = sorted(store.orders_by_client_id)
        choice = rng.random()
        if choice < 0.35 or not keys:
            cid = f"c{step:04d}"
            store.add(order(cid, rng.choice(SYMBOLS), updated=now))
        elif choice < 0.75:
            current = store.orders_by_client_id[rng.choice(keys)]
            candidate = variant(current, rng.choice(list(OrderStatus)), now)
            try:
                if candidate is not None:
                    store.update(candidate)
            except ValueError:
                pass
        elif choice < 0.9:
            # Direct item assignment, as some tests do: indexes must still follow.
            key = rng.choice(keys)
            candidate = variant(store.orders_by_client_id[key], rng.choice(list(OrderStatus)), now)
            if candidate is not None:
                store.orders_by_client_id[key] = candidate
        else:
            store.orders_by_client_id.pop(rng.choice(keys))
        assert store.index_usable
        check_store(store, now)


def test_store_indexes_follow_every_mutation_path():
    for seed in range(12):  # plain function: run_tests.py runs it without pytest parameters
        _test_store_indexes_follow_every_mutation_path_case(seed)


def test_unclassifiable_entry_or_replaced_mapping_falls_back_to_scans():
    store = OrderStore()
    store.add(order("a"))
    store.orders_by_client_id["wrong-key"] = store.orders_by_client_id.pop("a")
    assert not store.index_usable
    check_store(store, 1000)
    other = OrderStore()
    other.add(order("b", status=OrderStatus.REJECTED))
    other.orders_by_client_id = {"c": order("c")}
    assert not other.index_usable
    check_store(other, 1000)


def test_change_tracking_and_plain_copies():
    store = OrderStore()
    store.add(order("a", status=OrderStatus.OPEN, exchange_id="xa"))
    store.orders_by_client_id["b"] = order("b")
    assert store.drain_changed_keys() == (frozenset({"a", "b"}), frozenset({"xa"}))
    assert store.drain_changed_keys() == (frozenset(), frozenset())
    for clone in (copy.copy(store.orders_by_client_id), copy.deepcopy(store.orders_by_client_id),
                  pickle.loads(pickle.dumps(store.orders_by_client_id))):
        assert type(clone) is dict and clone == store.orders_by_client_id
    assert store.drain_changed_keys() == (frozenset(), frozenset())


def prepared_entry(decision, cid, kind, at):
    desired = DesiredOrder("ETH/USDT", "BID", 100.0, 1.0)
    state = order(cid, status=OrderStatus.OPEN, exchange_id="x" + cid)
    command = (ExecutionCommand(CommandType.PLACE, desired, None) if kind is CommandType.PLACE
               else ExecutionCommand(CommandType.CANCEL, None, state))
    return AuditEntry(decision, AuditEventType.COMMAND_PREPARED, at, prepared_command=PreparedCommand(command, state))


def _test_response_provenance_index_equals_reverse_scan_case(seed):
    rng = random.Random(seed)
    trail, at = AuditTrail(), 0
    ids = [f"o{n}" for n in range(15)]
    for step in range(300):
        at += rng.randint(0, 2)
        cid = rng.choice(ids)
        trail.append(prepared_entry(f"d{step}", cid, rng.choice((CommandType.PLACE, CommandType.CANCEL)), at))
        for probe in rng.sample(ids, 4):
            kind = rng.choice(list(ExecutionResponseType))
            response = ExecutionResponse(kind, probe, "x" + probe, at, at, None,
                                         "f" if kind is ExecutionResponseType.FILL_RECEIVED else None,
                                         .1 if kind is ExecutionResponseType.FILL_RECEIVED else None,
                                         100.0 if kind is ExecutionResponseType.FILL_RECEIVED else None)
            try:
                expected = reference_resolve(trail.entries(), response)
            except ValueError as error:
                with pytest.raises(ValueError, match=str(error)):
                    trail.resolve_response_decision_id(response)
            else:
                assert trail.resolve_response_decision_id(response) == expected
    assert trail.index_usable
    assert trail.entries_from(trail.entry_count() - 3) == trail.entries()[-3:]


def test_response_provenance_index_equals_reverse_scan():
    for seed in range(8):  # plain function: run_tests.py runs it without pytest parameters
        _test_response_provenance_index_equals_reverse_scan_case(seed)


def test_audit_list_mutation_disables_index_and_scan_decides():
    trail = AuditTrail()
    trail.append(prepared_entry("first", "a", CommandType.PLACE, 1))
    trail.append(prepared_entry("second", "a", CommandType.PLACE, 2))
    trail._entries.pop()
    assert not trail.index_usable
    response = ExecutionResponse(ExecutionResponseType.ORDER_ACCEPTED, "a", "xa", 3)
    assert trail.resolve_response_decision_id(response) == "first"
