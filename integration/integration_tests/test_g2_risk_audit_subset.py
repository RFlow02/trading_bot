"""G2: the indexed CANCEL-provenance subset yields byte-identical Risk inputs/decisions.

Seeded random audits (PLACE/CANCEL prepared commands, repeated CANCELs, other
symbols, entries with prepared commands under other event types) and random
cancel-pending active sets. For each case build_risk_inputs and evaluate_risk
run on the complete audit and on AuditTrail.latest_cancel_entries; results
must be equal. A malformed prepared command disables the subset (None).
"""
from dataclasses import asdict, replace
import random

import pytest

from integration.integration_files.risk_inputs_builder import build_risk_inputs
from integration.integration_tests.test_risk_inputs_builder import SYMBOL, inputs_kwargs, order_snapshot
from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.audit_trail import AuditEntry, AuditEventType, AuditTrail
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from risk.risk_files.risk_engine import evaluate_risk


def prepared(order, kind):
    command = (ExecutionCommand(CommandType.CANCEL, None, order) if kind is CommandType.CANCEL
               else ExecutionCommand(CommandType.PLACE, DesiredOrder(order.symbol, order.side, order.price,
                                                                     order.original_quantity), None))
    return PreparedCommand(command, order)


def _test_subset_and_full_audit_give_identical_risk_inputs_and_decisions_case(seed):
    rng = random.Random(seed)
    trail, at = AuditTrail(), 4000
    ids = [f"o{n:02d}" for n in range(12)]
    for step in range(rng.randint(0, 120)):
        at += rng.randint(0, 3)
        cid = rng.choice(ids)
        symbol = SYMBOL if rng.random() < 0.85 else "OTHER/USDT"
        order = order_snapshot(cid, symbol=symbol, exchange_order_id="x" + cid)
        kind = rng.choice((CommandType.PLACE, CommandType.CANCEL))
        event = AuditEventType.COMMAND_PREPARED if rng.random() < 0.9 else AuditEventType.ORDER_STATE_UPDATED
        trail.append(AuditEntry(f"d{step}", event, min(at, 5100), prepared_command=prepared(order, kind),
                                order_state=order if event is AuditEventType.ORDER_STATE_UPDATED else None))
    active = tuple(sorted((order_snapshot(cid, cancel_pending=rng.random() < 0.6, exchange_order_id="x" + cid)
                           for cid in rng.sample(ids, rng.randint(0, 6))), key=lambda o: o.client_order_id))
    pending = tuple(order.client_order_id for order in active if order.cancel_pending)
    subset = trail.latest_cancel_entries(SYMBOL, pending)
    assert subset is not None
    for evaluated in (4500, 5050, 6000):
        full = build_risk_inputs(**inputs_kwargs(active_orders=active, audit_entries=trail.entries(), evaluated_at_ms=evaluated))
        fast = build_risk_inputs(**inputs_kwargs(active_orders=active, audit_entries=subset, evaluated_at_ms=evaluated))
        assert asdict(full) == asdict(fast)
        config = risk_config()  # E3B-4 / B3 Risk configuration (CANCEL-pending timeout enabled)
        assert evaluate_risk(full, config) == evaluate_risk(fast, config)


def test_subset_and_full_audit_give_identical_risk_inputs_and_decisions():
    for seed in range(25):  # plain function: run_tests.py runs it without pytest parameters
        _test_subset_and_full_audit_give_identical_risk_inputs_and_decisions_case(seed)


def test_malformed_prepared_command_disables_the_subset():
    trail = AuditTrail()
    order = order_snapshot("bad", exchange_order_id="xbad")
    other = order_snapshot("other", exchange_order_id="xother")
    trail.append(AuditEntry("d", AuditEventType.COMMAND_PREPARED, 4000,
                            prepared_command=PreparedCommand(ExecutionCommand(CommandType.CANCEL, None, other), order)))
    assert trail.latest_cancel_entries(SYMBOL, ("bad",)) is None
    with pytest.raises(ValueError):
        build_risk_inputs(**inputs_kwargs(active_orders=(), audit_entries=trail.entries()))
