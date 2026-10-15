"""One logical active snapshot reaches Capital and Risk before OMS entry."""

from dataclasses import replace
from unittest.mock import patch

import pytest

from integration.integration_files import capital_cycle_snapshot as capital_module, paper_decision_cycle as paper_module, risk_gate
from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
from integration.integration_files.risk_inputs_builder import build_risk_inputs
from integration.integration_tests.test_risk_gate import cancel_entry, order_snapshot
from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL, decision, owners, runtime
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_models import OrderStatus
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from risk.risk_files.risk_engine import evaluate_risk


def test_explicit_empty_snapshot_never_reads_nonempty_store():
    values = runtime("4", "600", "100")
    values["order_store"].add(order_snapshot())
    with patch.object(values["order_store"], "active_orders", side_effect=AssertionError("unexpected read")):
        result = build_capital_cycle_snapshot(values["accounting_state"], values["order_store"], values["fee_schedule"], ())
    assert result.available_inventory == result.total_inventory


def test_explicit_snapshot_preserves_balance_arithmetic_and_reservations():
    for status, filled, pending in ((OrderStatus.OPEN, 0.0, False), (OrderStatus.PARTIAL, 0.2, False),
                                    (OrderStatus.PARTIAL, 0.2, True)):
        values = runtime("4", "600", "100")
        order = order_snapshot(status=status, filled_quantity=filled, cancel_pending=pending)
        values["order_store"].add(order)
        expected = build_capital_cycle_snapshot(values["accounting_state"], values["order_store"], values["fee_schedule"])
        captured = (order,)
        with patch.object(values["order_store"], "active_orders", side_effect=AssertionError("unexpected read")), \
                patch.object(capital_module, "calculate_available_balance", wraps=capital_module.calculate_available_balance) as balance:
            actual = build_capital_cycle_snapshot(values["accounting_state"], values["order_store"], values["fee_schedule"], captured)
        assert actual == expected
        assert balance.call_args.args[1] is captured
        assert actual.available_inventory.quote_quantity < actual.total_inventory.quote_quantity


def test_legacy_capital_still_reads_store_once_with_none_default():
    values = runtime()
    with patch.object(values["order_store"], "active_orders", wraps=values["order_store"].active_orders) as read:
        build_capital_cycle_snapshot(values["accounting_state"], values["order_store"], values["fee_schedule"])
    read.assert_called_once_with(SYMBOL)


def test_explicit_snapshot_validates_tuple_elements_symbols_and_active_status():
    values = runtime()
    for invalid in ([], [order_snapshot()], (object(),), (order_snapshot(symbol="ETH/USDT"),),
                    (order_snapshot(status=OrderStatus.CANCELLED),)):
        with patch.object(values["order_store"], "active_orders") as read:
            with pytest.raises(ValueError):
                build_capital_cycle_snapshot(values["accounting_state"], values["order_store"], values["fee_schedule"], invalid)
        read.assert_not_called()


def test_snapshot_identity_and_phase_order_for_open_partial_cancel_pending_and_empty():
    for orders in ((), (order_snapshot(),), (order_snapshot(status=OrderStatus.PARTIAL, filled_quantity=0.2),),
                   (order_snapshot(cancel_pending=True),)):
        values = runtime("4", "600", "100")
        for order in orders:
            values["order_store"].add(order)
            if order.cancel_pending:
                values["audit_trail"].append(cancel_entry(order))
        before = owners(values)
        captured = {}
        events = []
        original_read = values["order_store"].active_orders
        def read(symbol):
            if "oms" not in events:
                events.append("snapshot")
                captured["orders"] = original_read(symbol)
                return captured["orders"]
            return original_read(symbol)
        def capital(*args, **kwargs):
            events.append("capital")
            assert kwargs["active_orders"] is captured["orders"]
            return build_capital_cycle_snapshot(*args, **kwargs)
        def inputs(**kwargs):
            events.append("inputs")
            assert kwargs["active_orders"] is captured["orders"]
            assert owners(values) == before
            return build_risk_inputs(**kwargs)
        def evaluate(*args):
            events.append("evaluate")
            return evaluate_risk(*args)
        def oms(**kwargs):
            events.append("oms")
            return run_oms_cycle(**kwargs)
        book = DesiredOrderSet(SYMBOL, tuple(DesiredOrder(o.symbol, o.side, o.price, o.remaining_quantity) for o in orders))
        with patch.object(values["order_store"], "active_orders", side_effect=read), \
                patch.object(paper_module, "build_capital_cycle_snapshot", side_effect=capital), \
                patch.object(paper_module, "normalize_quote_decision", return_value=book), \
                patch.object(risk_gate, "build_risk_inputs", side_effect=inputs), \
                patch.object(risk_gate, "evaluate_risk", side_effect=evaluate), \
                patch.object(risk_gate, "run_oms_cycle", side_effect=oms):
            result = decision(values)
        assert events == ["snapshot", "capital", "inputs", "evaluate", "oms"]
        assert result.risk_result.risk_inputs.orders.active_order_count.value == len(orders)
        assert result.oms_result.prepared_commands == ()


def test_complete_reject_and_audit_snapshots_are_acquired_before_risk_without_retention():
    # G2 (authorized contract change): the audit snapshot is the indexed CANCEL
    # provenance subset, acquired once; the complete audit only when the index
    # cannot prove equivalence (test_g2_risk_audit_subset covers RiskInputs identity).
    values = runtime()
    rejected = order_snapshot("rejected", status=OrderStatus.REJECTED, exchange_order_id=None, created_at_ms=0, updated_at_ms=1)
    values["order_store"].add(rejected)
    read = values["order_store"].rejected_since
    trail = values["audit_trail"]
    with patch.object(values["order_store"], "rejected_since", wraps=read) as rejects, \
            patch.object(trail, "latest_cancel_entries", wraps=trail.latest_cancel_entries) as indexed, \
            patch.object(trail, "entries", wraps=trail.entries) as audit:
        result = decision(values)
    assert rejects.call_args_list[0].args == (SYMBOL, 0)
    indexed.assert_called_once_with(SYMBOL, ())
    audit.assert_not_called()
    assert result.risk_result.risk_inputs.orders.recent_reject_timestamps_ms.value == (1,)


def test_complete_audit_snapshot_is_acquired_when_the_index_cannot_prove_equivalence():
    values = runtime()
    trail = values["audit_trail"]
    trail._entries.clear()  # any non-append mutation disables the provenance index
    with patch.object(trail, "entries", wraps=trail.entries) as audit:
        decision(values)
    audit.assert_called_once_with()
