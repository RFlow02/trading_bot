"""Explicit startup baselines, immutable ownership and additive Paper contracts."""

from dataclasses import FrozenInstanceError, fields, replace
from decimal import Decimal
import inspect

import pytest

from integration.integration_files.paper_closed_loop import PaperClosedLoopStepResult, run_paper_closed_loop_step
from integration.integration_files.paper_decision_cycle import PaperDecisionCycleResult, run_paper_decision_cycle
from integration.integration_files.paper_simulation_runner import PaperSimulationResult, PaperSimulationStep, run_paper_simulation
from integration.integration_files.risk_session_state import RiskSessionState, start_risk_session
from integration.integration_tests.test_risk_paper_closed_loop import runtime
from risk.risk_files.risk_models import Reading


def test_startup_uses_initial_pnl_and_canonical_mid_equity():
    values = runtime("4", "600", "100", "17")
    session = values["risk_session"]
    assert session.baseline_realized_pnl is values["accounting_state"].realized_pnl
    assert session.baseline_equity_quote == Reading.available(Decimal("1000"))
    assert tuple(f.name for f in fields(session)) == (
        "risk_config", "latch", "baseline_realized_pnl", "baseline_equity_quote")


def test_missing_initial_mark_stays_unavailable_even_with_no_base():
    for base, cost in (("0", None), ("4", "100")):
        values = runtime(base, "600", cost)
        session = start_risk_session(values["accounting_state"],
            replace(values["market_state"], best_ask=0.0),
            values["risk_session"].risk_config, values["risk_session"].latch)
        assert session.baseline_equity_quote == Reading.unavailable("NO_VALID_MARK")


def test_initial_latch_is_required_and_preserved_for_explicit_session_start():
    values = runtime()
    session = values["risk_session"]
    assert start_risk_session(values["accounting_state"], values["market_state"], session.risk_config, session.latch).latch is session.latch
    with pytest.raises(TypeError):
        start_risk_session(values["accounting_state"], values["market_state"], session.risk_config)
    with pytest.raises(ValueError):
        start_risk_session(values["accounting_state"], values["market_state"], session.risk_config, None)


def test_startup_rejects_foreign_symbols_and_wrong_sources():
    values = runtime()
    session = values["risk_session"]
    for accounting, market in ((object(), values["market_state"]), (values["accounting_state"], object()),
        (replace(values["accounting_state"], symbol="ETH/USDT"), values["market_state"])):
        with pytest.raises(ValueError):
            start_risk_session(accounting, market, session.risk_config, session.latch)


def test_session_rejects_wrong_config_latch_and_invalid_baselines():
    session = runtime()["risk_session"]
    for changes in (dict(risk_config=None), dict(latch=None), dict(baseline_realized_pnl=0),
        dict(baseline_realized_pnl=Decimal("NaN")), dict(baseline_equity_quote=Reading.available(1)),
        dict(baseline_equity_quote=Reading.available(Decimal("-1")))):
        with pytest.raises(ValueError):
            replace(session, **changes)


def test_session_is_frozen_and_replace_changes_only_explicit_latch():
    session = runtime()["risk_session"]
    with pytest.raises(FrozenInstanceError):
        session.baseline_realized_pnl = Decimal("100")
    updated = replace(session, latch=replace(session.latch, last_evaluated_at_ms=5000))
    assert updated.risk_config is session.risk_config
    assert updated.baseline_equity_quote is session.baseline_equity_quote
    assert updated.baseline_realized_pnl is session.baseline_realized_pnl
    assert session.latch.last_evaluated_at_ms is None


def test_paper_public_signatures_add_only_trailing_optional_risk_parameters():
    for function in (run_paper_decision_cycle, run_paper_closed_loop_step):
        parameters = inspect.signature(function).parameters
        trailing = ("risk_session", "risk_control", "before_route")
        names = tuple(parameters)
        assert names[-1] == "health_inputs"
        assert parameters["health_inputs"].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters["health_inputs"].default is None
        names = names[:-1]  # retain every legacy and Clock-prefix assertion below
        if function is run_paper_closed_loop_step:
            trailing += ("before_apply_feedback",)
            assert parameters["before_apply_feedback"].default is None
            # D1.3.3B: one optional keyword-only Clock context after the legacy prefix.
            assert names[-1] == "feedback_clock"
            assert parameters["feedback_clock"].kind is inspect.Parameter.KEYWORD_ONLY
            assert parameters["feedback_clock"].default is None
            names = names[:-1]
        assert names[-len(trailing):] == trailing
        assert parameters["risk_session"].default is None
        assert parameters["risk_control"].default is None
        assert parameters["before_route"].default is None
    parameters = inspect.signature(run_paper_simulation).parameters
    assert tuple(parameters)[-1] == "initial_risk_session"
    assert parameters["initial_risk_session"].default is None


def test_paper_results_and_steps_preserve_old_fields_with_optional_additions():
    for kind, old, addition in (
        (PaperDecisionCycleResult, ("capital_snapshot", "quote_decision", "desired_orders", "oms_result", "routed_orders"), "risk_result"),
        (PaperClosedLoopStepResult, ("decision_result", "feedback_result"), "next_risk_session"),
        (PaperSimulationResult, ("step_results", "final_accounting_state", "final_processed_fill_ids"), "final_risk_session"),
        (PaperSimulationStep, ("market_state", "market_events", "decision_id", "decision_processed_at_ms", "feedback_processed_at_ms", "target_exchange_ms"), "risk_control"),
    ):
        actual = fields(kind)
        assert tuple(f.name for f in actual) == old + (addition,)
        assert actual[-1].default is None
