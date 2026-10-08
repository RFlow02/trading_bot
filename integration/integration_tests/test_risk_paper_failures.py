"""Quote absence, safe Risk diagnostics and precise Paper fail-stop boundaries."""

from dataclasses import replace
from unittest.mock import patch

import pytest

from integration.integration_files import paper_closed_loop as loop_module, paper_decision_cycle as paper_module, paper_feedback_cycle as feedback_module, risk_gate
from integration.integration_files.risk_gate import DesiredOrdersUnavailableError, RiskOmsCycleResult
from integration.integration_tests.test_risk_gate import cycle_kwargs
from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL, carry, decision, owners, runtime, step
from oms.oms_files.action_planner import CommandType
from oms.oms_files.audit_trail import AuditEventType
from oms.oms_files.oms_engine import run_oms_cycle
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.oms_paper_adapter import route_prepared_command
from risk.risk_files.risk_models import ControlInputs, LatchPhase, Reading, RiskAction


def test_quote_exception_without_risk_cancel_preserves_original_error_and_no_oms():
    values = runtime()
    before = owners(values)
    original = RuntimeError("quote feed lost: original details")
    with patch.object(paper_module, "generate_quotes", side_effect=original), \
            patch.object(risk_gate, "evaluate_risk", wraps=risk_gate.evaluate_risk) as risk, \
            patch.object(risk_gate, "run_oms_cycle") as oms:
        with pytest.raises(RuntimeError) as caught:
            decision(values)
    assert caught.value is original and str(caught.value) == "quote feed lost: original details"
    risk.assert_called_once()
    oms.assert_not_called()
    assert risk.call_args.args[0].orders.max_proposed_order_notional_by_side == Reading.unavailable("QUOTE_UNAVAILABLE")
    assert owners(values) == before
    assert not values["paper_exchange"].failed


def test_normalization_exception_without_risk_cancel_preserves_original_error():
    values = runtime()
    original = ValueError("normalization original details")
    with patch.object(paper_module, "normalize_quote_decision", side_effect=original), \
            patch.object(risk_gate, "run_oms_cycle") as oms:
        with pytest.raises(ValueError) as caught:
            decision(values)
    assert caught.value is original
    oms.assert_not_called()
    assert not values["paper_exchange"].failed


def test_quote_exception_with_real_observability_pull_cancels_resting_orders():
    values = runtime("4", "600", "100")
    first = step(values)
    current = carry(values, first)
    current["market_state"] = replace(values["market_state"], depth_received_ms=700)
    with patch.object(paper_module, "generate_quotes", side_effect=RuntimeError("quote unavailable")):
        result = step(current, 1, 1130)
    gate = result.decision_result.risk_result
    assert result.decision_result.quote_decision is None and result.decision_result.desired_orders is None
    assert gate.risk_decision.action is RiskAction.VETO_NEW_ORDERS
    assert gate.risk_decision.cancel_resting and not gate.risk_decision.cancel_all
    assert "RISK_EVALUATION_ERROR" not in gate.risk_decision.reason_codes
    assert gate.risk_error is None
    assert len(gate.oms_result.prepared_commands) == 2
    assert all(p.command.command_type is CommandType.CANCEL for p in gate.oms_result.prepared_commands)
    assert values["order_store"].active_orders(SYMBOL) == ()


def test_normalization_failure_still_allows_risk_requested_pull():
    values = runtime()
    first = step(values)
    current = carry(values, first)
    current["market_state"] = replace(values["market_state"], ticker_received_ms=700)
    with patch.object(paper_module, "normalize_quote_decision", side_effect=ValueError("bad quote")):
        result = step(current, 1, 1130)
    assert result.decision_result.quote_decision is not None
    assert result.decision_result.desired_orders is None
    assert result.decision_result.risk_result.risk_error is None
    assert [p.command.command_type for p in result.decision_result.oms_result.prepared_commands] == [CommandType.CANCEL]


def test_quote_base_exceptions_propagate_without_risk_oms_or_invalidation():
    for original in (KeyboardInterrupt("quote interrupted"), SystemExit(3)):
        values = runtime()
        before = owners(values)
        with patch.object(paper_module, "generate_quotes", side_effect=original), \
                patch.object(paper_module, "run_risk_oms_cycle") as gate:
            with pytest.raises(type(original)) as caught:
                decision(values)
        assert caught.value is original
        gate.assert_not_called()
        assert owners(values) == before and not values["paper_exchange"].failed


def test_legitimate_no_quote_is_present_empty_book_with_known_zero_proposals():
    values = runtime()
    first = step(values)
    current = carry(values, first)
    result = step(current, 1, 1130, quote_config=replace(values["quote_config"], min_spread_bps=50.0))
    gate = result.decision_result.risk_result
    assert result.decision_result.quote_decision is not None
    assert result.decision_result.desired_orders is not None
    assert result.decision_result.desired_orders.orders == ()
    assert gate.risk_inputs.orders.max_proposed_order_notional_by_side.value.BID == 0
    assert gate.risk_inputs.orders.max_proposed_order_notional_by_side.value.ASK == 0
    assert gate.risk_decision.action is RiskAction.ALLOW
    assert not gate.risk_decision.cancel_resting and not gate.risk_decision.cancel_all
    assert len(result.decision_result.routed_orders) == 1  # intentional strategy cancel


def test_desired_unavailable_error_retains_risk_inputs_decision_and_valueerror_contract():
    values = cycle_kwargs(desired_orders=None)
    with patch.object(risk_gate, "run_oms_cycle") as oms:
        with pytest.raises(DesiredOrdersUnavailableError) as caught:
            risk_gate.run_risk_oms_cycle(**values)
    assert isinstance(caught.value, ValueError)
    assert caught.value.risk_inputs.orders.max_proposed_order_notional_by_side == Reading.unavailable("QUOTE_UNAVAILABLE")
    assert len(caught.value.risk_decision.evaluation) == 22
    assert "RISK_EVALUATION_ERROR" not in caught.value.risk_decision.reason_codes
    oms.assert_not_called()


def assert_risk_fault(function, phase):
    values = runtime("4", "600", "100")
    first = step(values)
    current = carry(values, first)
    original = RuntimeError("password=FAKE_SECRET_DO_NOT_REPORT private-account-id")
    with patch.object(risk_gate, function, side_effect=original) as fault, \
            patch.object(risk_gate, "synthesize_error_decision", wraps=risk_gate.synthesize_error_decision) as synthetic, \
            patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms:
        result = step(current, 1, 1130)
    fault.assert_called_once()
    synthetic.assert_called_once()
    oms.assert_called_once()
    gate = result.decision_result.risk_result
    assert gate.risk_error == f"{phase}: RuntimeError"
    assert "FAKE_SECRET" not in gate.risk_error and "private-account" not in gate.risk_error
    assert (gate.risk_inputs is None) == (phase == "construction")
    assert gate.risk_decision.action is RiskAction.HARD_STOP
    assert "RISK_EVALUATION_ERROR" in gate.risk_decision.reason_codes
    assert gate.risk_decision.evaluation == ()
    assert gate.risk_decision.next_latch is result.next_risk_session.latch
    assert gate.risk_decision.next_latch.phase is LatchPhase.HARD_STOP_CANCELLING
    assert gate.risk_decision.next_latch.last_evaluated_at_ms == 5002
    assert len(gate.oms_result.prepared_commands) == 2
    assert len(result.decision_result.routed_orders) == 2
    assert all(p.command.command_type is CommandType.CANCEL for p in gate.oms_result.prepared_commands)


def test_risk_construction_failure_is_safe_diagnostic_hard_stop():
    assert_risk_fault("build_risk_inputs", "construction")


def test_risk_evaluation_failure_is_safe_diagnostic_hard_stop():
    assert_risk_fault("evaluate_risk", "evaluation")


def test_risk_translation_failure_is_safe_diagnostic_hard_stop_without_translator_retry():
    assert_risk_fault("apply_risk_decision", "translation")


def test_result_construction_backwards_compatibility_defaults_risk_error_to_none():
    result = risk_gate.run_risk_oms_cycle(**cycle_kwargs())
    old = RiskOmsCycleResult(result.decision_id, result.risk_inputs, result.risk_decision,
        result.original_desired_orders, result.effective_desired_orders, result.place_gate, result.oms_result)
    assert old == result and old.risk_error is None


def test_risk_base_exceptions_before_oms_remain_pure_and_recoverable():
    for function in ("build_risk_inputs", "evaluate_risk", "apply_risk_decision"):
        for original in (KeyboardInterrupt("risk interrupted"), SystemExit(4)):
            values = runtime()
            before = owners(values)
            with patch.object(risk_gate, function, side_effect=original), \
                    patch.object(risk_gate, "run_oms_cycle") as oms:
                with pytest.raises(type(original)) as caught:
                    decision(values)
            assert caught.value is original
            oms.assert_not_called()
            assert owners(values) == before and not values["paper_exchange"].failed


def test_synthesis_and_emergency_mapping_failure_propagate_without_paper_side_effects():
    for function in ("synthesize_error_decision", "_emergency_mapping"):
        values = runtime()
        before = owners(values)
        original = ValueError("emergency unavailable")
        with patch.object(risk_gate, "evaluate_risk", side_effect=RuntimeError("trigger")), \
                patch.object(risk_gate, function, side_effect=original), \
                patch.object(risk_gate, "run_oms_cycle") as oms:
            with pytest.raises(ValueError) as caught:
                decision(values)
        assert caught.value is original
        oms.assert_not_called()
        assert owners(values) == before and not values["paper_exchange"].failed


def assert_oms_mutation_failure(original):
    values = runtime("4", "600", "100")
    append = values["audit_trail"].append
    def fail_after_real_place(entry):
        if entry.event_type is AuditEventType.COMMAND_PREPARED:
            raise original
        return append(entry)
    with patch.object(values["audit_trail"], "append", side_effect=fail_after_real_place), \
            patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms, \
            patch.object(risk_gate, "synthesize_error_decision") as synthetic, \
            patch.object(paper_module, "route_prepared_command") as route:
        with pytest.raises(type(original)) as caught:
            decision(values)
    assert caught.value is original
    assert caught.value.oms_preparation_started is True
    oms.assert_called_once()
    synthetic.assert_not_called()
    route.assert_not_called()
    active = values["order_store"].active_orders(SYMBOL)
    assert len(active) == 1 and active[0].status is OrderStatus.PENDING_NEW
    assert values["id_generator"].next_sequence == 2
    assert len(values["audit_trail"].entries()) == 1
    assert values["paper_exchange"].failed
    with patch.object(risk_gate, "run_oms_cycle") as retry:
        with pytest.raises(RuntimeError, match="run is invalid"):
            decision(values, processed=5002)
    retry.assert_not_called()
    with pytest.raises(RuntimeError, match="run is invalid"):
        values["paper_exchange"].advance_to(1070)


def test_real_oms_mutation_error_invalidates_paper_preserving_original_and_no_retry():
    assert_oms_mutation_failure(RuntimeError("failed after place"))


def test_real_oms_mutation_keyboardinterrupt_invalidates_paper_and_no_retry():
    assert_oms_mutation_failure(KeyboardInterrupt("failed after place"))


def test_real_oms_mutation_systemexit_invalidates_paper_and_no_retry():
    assert_oms_mutation_failure(SystemExit(5))


def test_later_routing_error_preserves_real_prepared_and_partially_routed_state():
    for original in (RuntimeError("second route failed"), KeyboardInterrupt(), SystemExit(6)):
        values = runtime("4", "600", "100")
        calls = []
        def route(**kwargs):
            calls.append(kwargs["prepared_command"])
            if len(calls) == 2:
                raise original
            return route_prepared_command(**kwargs)
        with patch.object(paper_module, "route_prepared_command", side_effect=route), \
                patch.object(risk_gate, "run_oms_cycle", wraps=run_oms_cycle) as oms:
            with pytest.raises(type(original)) as caught:
                decision(values)
        assert caught.value is original
        oms.assert_called_once()
        assert len(calls) == 2
        assert len(values["order_store"].active_orders(SYMBOL)) == 2
        assert values["paper_exchange"].get_order(calls[0].order.client_order_id) is not None
        assert values["paper_exchange"].get_order(calls[1].order.client_order_id) is None
        assert values["paper_exchange"].failed


def test_advance_failure_after_decision_invalidates_and_propagates_without_feedback_retry():
    for original in (RuntimeError("advance failed"), KeyboardInterrupt(), SystemExit(7)):
        values = runtime()
        with patch.object(values["paper_exchange"], "advance_to", side_effect=original) as advance:
            with pytest.raises(type(original)) as caught:
                step(values)
        assert caught.value is original
        advance.assert_called_once()
        assert values["paper_exchange"].failed
        assert len(values["order_store"].active_orders(SYMBOL)) == 1
        assert values["risk_session"].latch.last_evaluated_at_ms is None


def test_accounting_feedback_failure_after_real_oms_ack_invalidates_original_runtime():
    for original in (RuntimeError("accounting failed"), KeyboardInterrupt(), SystemExit(8)):
        values = runtime()
        with patch.object(feedback_module, "apply_execution_result", side_effect=original) as apply:
            with pytest.raises(type(original)) as caught:
                step(values)
        assert caught.value is original
        apply.assert_called_once()
        assert values["order_store"].active_orders(SYMBOL)[0].status is OrderStatus.OPEN
        assert values["paper_exchange"].current_time_ms == 1070
        assert values["paper_exchange"].failed
        assert values["risk_session"].latch.last_evaluated_at_ms is None


def test_session_carry_failure_after_decision_is_fail_stop_without_feedback_or_reset():
    values = runtime()
    original = RuntimeError("cannot return next latch")
    with patch.object(loop_module, "replace", side_effect=original), \
            patch.object(loop_module, "run_paper_feedback_cycle") as feedback:
        with pytest.raises(RuntimeError) as caught:
            step(values)
    assert caught.value is original
    feedback.assert_not_called()
    assert values["paper_exchange"].failed
    assert values["risk_session"].latch.phase is LatchPhase.NORMAL
    assert len(values["order_store"].active_orders(SYMBOL)) == 1
