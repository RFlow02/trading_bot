"""Closed supervision on real execution owners, including populated runtimes."""

import copy
from unittest.mock import patch

import pytest

from integration.integration_tests.test_risk_paper_closed_loop import (
    carry, fill_events, runtime, schedule, step,
)
from oms.oms_files.action_planner import CommandType
from oms.oms_files.order_models import OrderStatus
from recovery.recovery_files import recovery_coordinator as coordinator_module
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateClosedError, RecoveryState
from recovery.recovery_tests.test_recovery_gate import CLOSED_PHASES, move_to
from risk.risk_files.risk_models import LatchPhase


def real_runtime(kind):
    """Reuse existing deterministic fixtures; execute real OMS/Paper/Accounting/Risk."""
    values = runtime()
    if kind == "empty":
        return values
    if kind == "pending_new":
        values = carry(values, step(values, target=1040))
        assert values["order_store"].active_orders("BTC/USDT")[0].status is OrderStatus.PENDING_NEW
        assert values["paper_exchange"].event_queue.peek_next() is not None
        return values
    schedule(values, fill_events())
    values = carry(values, step(values))
    assert values["order_store"].active_orders("BTC/USDT")[0].status is OrderStatus.PARTIAL
    assert values["processed_fill_ids"]
    assert values["accounting_state"].base_quantity > 0
    if kind == "cancel_pending":
        values = carry(values, step(values, index=1, target=1100, kill=True))
        assert values["order_store"].active_orders("BTC/USDT")[0].cancel_pending
        assert values["risk_session"].latch.phase is LatchPhase.HARD_STOP_CANCELLING
    elif kind == "failed":
        values["paper_exchange"].invalidate_run()
    else:
        assert kind == "partial"
    # A refusal must also preserve queued market events, not just an empty queue.
    schedule(values, fill_events(at=1200))
    return values


def owner_snapshot(values):
    """Read all current fields; private state is inspected only in these tests.

    This is an assertion helper, not a persistence/export/restore format.
    Paper's three nested owners are expanded to compare values, not identity.
    """
    paper = values["paper_exchange"]
    paper_state = dict(vars(paper))
    nested = {name: vars(paper_state.pop(name)) for name in ("_clock", "_event_queue", "_book_state")}
    return copy.deepcopy(dict(
        store=vars(values["order_store"]), audit=vars(values["audit_trail"]),
        generator=vars(values["id_generator"]), paper=paper_state, nested=nested,
        local_time=vars(values["local_time_guard"]), accounting=values["accounting_state"],
        fills=values["processed_fill_ids"], risk=values["risk_session"],
    ))


def arguments(values):
    return dict(values, decision_id="supervised-refusal", decision_processed_at_ms=5100,
                feedback_processed_at_ms=5101, target_exchange_ms=1270)


@pytest.mark.parametrize("state", CLOSED_PHASES)
@pytest.mark.parametrize("kind", ("empty", "pending_new", "partial", "cancel_pending", "failed"))
def test_closed_supervised_step_preserves_every_real_owner(state, kind):
    values = real_runtime(kind)
    before = owner_snapshot(values)
    identities = {name: id(value) for name, value in values.items()}
    owner = move_to(RecoveryCoordinator(), state)
    for _ in range(2):
        with pytest.raises(RecoveryGateClosedError, match=state.value):
            owner.run_paper_step(**arguments(values))
        assert owner.state is state
        assert owner.is_open is False
        assert owner_snapshot(values) == before
        assert {name: id(value) for name, value in values.items()} == identities


@pytest.mark.parametrize("state", CLOSED_PHASES)
def test_gate_refusal_precedes_risk_validation_and_frozen_loop_entry(state):
    values = real_runtime("partial")
    before = owner_snapshot(values)
    owner = move_to(RecoveryCoordinator(), state)
    with patch.object(coordinator_module, "_validate_risk_mode", side_effect=AssertionError("Risk preflight entered")) as preflight, \
            patch.object(coordinator_module._paper_closed_loop, "run_paper_closed_loop_step", side_effect=AssertionError("execution entered")) as execution:
        with pytest.raises(RecoveryGateClosedError):
            owner.run_paper_step(**arguments(values))
    preflight.assert_not_called()
    execution.assert_not_called()
    assert owner_snapshot(values) == before


@pytest.mark.parametrize("risk_pair", ((None, None), (True, True), (object(), object())))
def test_unverified_risk_inputs_never_authorize_operation(risk_pair):
    values = real_runtime("cancel_pending")
    before = owner_snapshot(values)
    owner = move_to(RecoveryCoordinator(), RecoveryState.READY_BLOCKED)
    supplied = dict(arguments(values), risk_session=risk_pair[0], risk_control=risk_pair[1])
    with pytest.raises(RecoveryGateClosedError):
        owner.run_paper_step(**supplied)
    assert owner_snapshot(values) == before


@pytest.mark.parametrize("omitted", ("risk_session", "risk_control"))
def test_supervised_signature_requires_explicit_risk_session_and_control(omitted):
    values = real_runtime("empty")
    before = owner_snapshot(values)
    supplied = arguments(values)
    supplied.pop(omitted)
    owner = RecoveryCoordinator()
    with pytest.raises(TypeError, match=omitted):
        owner.run_paper_step(**supplied)
    assert owner.state is RecoveryState.BOOT_SAFE
    assert owner_snapshot(values) == before


@pytest.mark.parametrize("flag", ("force", "authorized", "risk_enabled", "reconciled"))
def test_supervised_operation_has_no_flag_bypass(flag):
    values = real_runtime("empty")
    before = owner_snapshot(values)
    owner = RecoveryCoordinator()
    with pytest.raises(TypeError):
        owner.run_paper_step(**arguments(values), **{flag: True})
    assert owner.state is RecoveryState.BOOT_SAFE
    assert owner_snapshot(values) == before


def test_real_legacy_path_remains_callable_outside_coordinator_contract():
    values = runtime()
    values.pop("risk_session")
    values.pop("risk_control")
    owner = RecoveryCoordinator()
    result = step(values)
    prepared = result.decision_result.oms_result.prepared_commands
    assert [command.command.command_type for command in prepared] == [CommandType.PLACE]
    assert len(result.decision_result.routed_orders) == 1
    assert values["order_store"].active_orders("BTC/USDT")[0].status is OrderStatus.OPEN
    assert values["id_generator"].next_sequence == 2
    assert owner.state is RecoveryState.BOOT_SAFE
    assert owner.is_open is False
