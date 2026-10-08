"""Whole-plan Risk preflight and deterministic real multi-cycle state carry."""

import copy
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

import pytest

from integration.integration_files import paper_decision_cycle as paper_module, paper_simulation_runner as runner
from integration.integration_files.paper_simulation_runner import PaperSimulationStep, run_paper_simulation
from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL, fill_events, owners, runtime
from oms.oms_files.action_planner import CommandType
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskAction


def plan(values):
    return tuple(PaperSimulationStep(values["market_state"], events, f"decision-{i}", 5000 + 2*i,
                                     5001 + 2*i, target, ControlInputs(kill))
                 for i, (target, kill, events) in enumerate((
                     (1070, False, fill_events()), (1130, False, ()), (1200, False, ()),
                     (1230, True, ()), (1260, False, ()), (1330, False, ()), (1400, False, ()),
                 )))


def simulation(values, steps, **changes):
    args = {key: value for key, value in values.items()
            if key not in ("market_state", "accounting_state", "processed_fill_ids", "risk_session", "risk_control")}
    args.update(steps=steps, initial_accounting_state=values["accounting_state"],
                initial_processed_fill_ids=values["processed_fill_ids"], initial_exchange_ms=1000,
                event_queue=values["paper_exchange"].event_queue, initial_risk_session=values["risk_session"])
    args.update(changes)
    return run_paper_simulation(**args)


def test_simulation_carries_partial_fill_accounting_fixed_baselines_and_final_drained_latch():
    values = runtime()
    initial = values["risk_session"]
    steps = plan(values)
    result = simulation(values, steps)
    assert len(result.step_results) == 7
    actions = [r.decision_result.risk_result.risk_decision.action for r in result.step_results]
    assert actions == [RiskAction.ALLOW]*3 + [RiskAction.HARD_STOP]*4
    phases = [r.next_risk_session.latch.phase for r in result.step_results]
    assert phases == [LatchPhase.NORMAL]*3 + [LatchPhase.HARD_STOP_CANCELLING]*2 + [LatchPhase.HARD_STOP_DRAINED]*2
    for i, outcome in enumerate(result.step_results):
        previous = initial if i == 0 else result.step_results[i-1].next_risk_session
        gate = outcome.decision_result.risk_result
        assert gate.risk_inputs.latch is previous.latch
        assert outcome.next_risk_session.latch is gate.risk_decision.next_latch
        assert outcome.next_risk_session.risk_config is initial.risk_config
        assert outcome.next_risk_session.baseline_realized_pnl is initial.baseline_realized_pnl
        assert outcome.next_risk_session.baseline_equity_quote is initial.baseline_equity_quote
        assert gate.risk_inputs.control is steps[i].risk_control
    commands = [[p.command.command_type for p in r.decision_result.oms_result.prepared_commands]
                for r in result.step_results]
    assert commands == [[CommandType.PLACE], [CommandType.CANCEL], [CommandType.PLACE],
                        [CommandType.CANCEL], [], [], []]
    assert [len(r.decision_result.routed_orders) for r in result.step_results] == [1, 1, 1, 1, 0, 0, 0]
    assert result.final_accounting_state.base_quantity == Decimal("0.4")
    assert result.final_accounting_state.quote_quantity == Decimal("959.976016")
    assert result.final_accounting_state.average_cost == Decimal("100.05996")
    assert result.final_accounting_state.realized_pnl == 0
    assert result.final_accounting_state.fees_paid_quote == Decimal("0.039984")
    assert len(result.final_processed_fill_ids) == 1
    assert result.final_risk_session is result.step_results[-1].next_risk_session
    assert result.final_risk_session.latch is result.step_results[-1].decision_result.risk_result.risk_decision.next_latch
    assert result.final_risk_session.latch.phase is LatchPhase.HARD_STOP_DRAINED
    assert result.final_risk_session.latch.triggered_at_ms == 5006
    assert result.final_risk_session.latch.last_evaluated_at_ms == 5012
    assert "RECONCILIATION_UNAVAILABLE" in result.step_results[-1].decision_result.risk_result.risk_decision.reason_codes
    assert values["order_store"].active_orders(SYMBOL) == ()
    assert not values["paper_exchange"].failed


def test_identical_simulations_match_complete_results_oms_audit_and_input_values_remain_unchanged():
    left, right = runtime(), runtime()
    left_plan, right_plan = plan(left), plan(right)
    originals = copy.deepcopy((left_plan, left["accounting_state"], left["risk_session"], left["processed_fill_ids"]))
    left_result = simulation(left, left_plan)
    right_result = simulation(right, right_plan)
    assert left_result == right_result
    assert owners(left) == owners(right)
    assert left["order_store"].client_id_by_exchange_id == right["order_store"].client_id_by_exchange_id
    for order in left["order_store"].orders_by_client_id.values():
        assert left["paper_exchange"].get_order(order.client_order_id) == right["paper_exchange"].get_order(order.client_order_id)
    assert (left_plan, left["accounting_state"], left["risk_session"], left["processed_fill_ids"]) == originals


def assert_pure_invalid_plan(values, steps, **changes):
    before = owners(values)
    with patch.object(runner, "_schedule_step_market_events") as schedule, \
            patch.object(runner, "run_paper_closed_loop_step") as loop:
        with pytest.raises(ValueError):
            simulation(values, steps, **changes)
    schedule.assert_not_called()
    loop.assert_not_called()
    assert owners(values) == before
    assert not values["paper_exchange"].failed


def test_missing_control_in_later_risk_step_fails_whole_plan_before_mutations():
    values = runtime()
    steps = plan(values)
    assert_pure_invalid_plan(values, steps[:1] + (replace(steps[1], risk_control=None),))


def test_control_without_initial_session_in_later_legacy_step_fails_whole_plan():
    values = runtime()
    steps = plan(values)
    assert_pure_invalid_plan(values, (replace(steps[0], risk_control=None), steps[1]), initial_risk_session=None)


def test_invalid_later_control_type_is_not_converted_to_false():
    values = runtime()
    steps = plan(values)
    for control in (False, True, object()):
        assert_pure_invalid_plan(values, steps[:1] + (replace(steps[1], risk_control=control),))


def test_initial_session_and_baselines_are_validated_even_for_empty_plan():
    values = runtime()
    assert_pure_invalid_plan(values, (), initial_risk_session=object())
    for field, value in (("baseline_realized_pnl", 0), ("baseline_equity_quote", None), ("risk_config", None), ("latch", None)):
        invalid = copy.copy(values["risk_session"])
        object.__setattr__(invalid, field, value)
        assert_pure_invalid_plan(values, (), initial_risk_session=invalid)


def test_foreign_symbol_in_later_step_is_rejected_before_scheduling_first():
    values = runtime()
    steps = plan(values)
    foreign = replace(steps[1], market_state=replace(steps[1].market_state, symbol="ETH/USDT"))
    assert_pure_invalid_plan(values, steps[:1] + (foreign,))


def test_separate_local_and_exchange_clock_regressions_are_pure_plan_failures():
    values = runtime()
    steps = plan(values)
    for invalid in (replace(steps[1], decision_processed_at_ms=4999),
                    replace(steps[1], target_exchange_ms=1060),
                    replace(steps[1], feedback_processed_at_ms=5000)):
        assert_pure_invalid_plan(values, steps[:1] + (invalid,))


def test_initial_latch_clock_is_carried_and_regression_is_risk_veto_not_rebased():
    values = runtime()
    values["risk_session"] = replace(values["risk_session"], latch=replace(values["risk_session"].latch, last_evaluated_at_ms=6000))
    result = simulation(values, plan(values)[:1])
    gate = result.step_results[0].decision_result.risk_result
    assert gate.risk_decision.action is RiskAction.VETO_NEW_ORDERS
    assert "CLOCK_REGRESSION" in gate.risk_decision.reason_codes
    assert result.final_risk_session.latch.last_evaluated_at_ms == 6000
    assert gate.oms_result.prepared_commands == ()


def test_empty_simulation_retains_explicit_initial_session_identity():
    values = runtime()
    before = owners(values)
    result = simulation(values, ())
    assert result.step_results == ()
    assert result.final_risk_session is values["risk_session"]
    assert result.final_accounting_state is values["accounting_state"]
    assert owners(values) == before


def test_legacy_simulation_matches_risk_allow_paper_and_accounting_without_hidden_control():
    legacy, risk = runtime(), runtime()
    legacy_steps = tuple(replace(s, risk_control=None) for s in plan(legacy)[:3])
    risk_steps = plan(risk)[:3]
    with patch.object(paper_module, "run_risk_oms_cycle") as gate:
        left = simulation(legacy, legacy_steps, initial_risk_session=None)
    gate.assert_not_called()
    right = simulation(risk, risk_steps)
    assert left.final_risk_session is None
    assert left.final_accounting_state == right.final_accounting_state
    assert left.final_processed_fill_ids == right.final_processed_fill_ids
    for old, new in zip(left.step_results, right.step_results):
        assert old.decision_result.risk_result is None
        assert old.decision_result.oms_result == new.decision_result.oms_result
        assert old.decision_result.routed_orders == new.decision_result.routed_orders
        assert old.feedback_result == new.feedback_result


def test_simulation_execution_failure_retains_frozen_fail_stop_after_event_scheduling():
    values = runtime()
    original = KeyboardInterrupt("execution interrupted")
    with patch.object(runner, "run_paper_closed_loop_step", side_effect=original) as loop:
        with pytest.raises(KeyboardInterrupt) as caught:
            simulation(values, plan(values))
    loop.assert_called_once()
    assert caught.value is original
    assert values["paper_exchange"].failed


def test_missing_next_session_after_real_step_is_fail_stop_without_fallback_to_legacy():
    values = runtime()
    actual = runner.run_paper_closed_loop_step
    def missing_session(**kwargs):
        return replace(actual(**kwargs), next_risk_session=None)
    with patch.object(runner, "run_paper_closed_loop_step", side_effect=missing_session) as loop:
        with pytest.raises(ValueError, match="must return next_risk_session"):
            simulation(values, plan(values))
    loop.assert_called_once()
    assert values["paper_exchange"].failed
    assert values["order_store"].active_orders(SYMBOL)[0].filled_quantity == 0.4


def test_final_result_failure_after_completed_steps_invalidates_runtime_and_preserves_original():
    values = runtime()
    original = SystemExit(9)
    with patch.object(runner, "PaperSimulationResult", side_effect=original):
        with pytest.raises(SystemExit) as caught:
            simulation(values, plan(values)[:1])
    assert caught.value is original
    assert values["paper_exchange"].failed
    assert values["order_store"].active_orders(SYMBOL)[0].filled_quantity == 0.4
