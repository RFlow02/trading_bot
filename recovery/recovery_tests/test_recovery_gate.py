"""Public transition matrix and refusal semantics; no test-only opening path."""

import pytest

from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import (
    RecoveryAuthorizationUnavailableError,
    RecoveryGate,
    RecoveryGateClosedError,
    RecoveryState,
    RecoveryTransitionError,
)

S = RecoveryState
CLOSED_PHASES = (S.BOOT_SAFE, S.RESTORING, S.RECONCILING, S.READY_BLOCKED, S.HALTED)
LEGAL_EDGES = {
    (S.BOOT_SAFE, S.RESTORING),
    (S.RESTORING, S.RECONCILING),
    (S.RECONCILING, S.READY_BLOCKED),
    (S.BOOT_SAFE, S.HALTED),
    (S.RESTORING, S.HALTED),
    (S.RECONCILING, S.HALTED),
    (S.READY_BLOCKED, S.HALTED),
}


def move_to(owner, state):
    """Reach a closed phase only through the production public API."""
    if state is S.HALTED:
        owner.transition_to(S.HALTED)
    else:
        for phase in (S.RESTORING, S.RECONCILING, S.READY_BLOCKED):
            if owner.state is state:
                break
            owner.transition_to(phase)
    assert owner.state is state
    return owner


@pytest.mark.parametrize("factory", (RecoveryGate, RecoveryCoordinator))
def test_initial_state_is_boot_safe_and_closed(factory):
    owner = factory()
    assert owner.state is S.BOOT_SAFE
    assert owner.is_open is False


@pytest.mark.parametrize("source", CLOSED_PHASES)
@pytest.mark.parametrize("target", tuple(S))
def test_complete_public_transition_matrix(source, target):
    gate = move_to(RecoveryGate(), source)
    if (source, target) in LEGAL_EDGES:
        gate.transition_to(target)
        assert gate.state is target
    else:
        error = (RecoveryAuthorizationUnavailableError
                 if target is S.RUNNING and source is not S.HALTED
                 else RecoveryTransitionError)
        with pytest.raises(error):
            gate.transition_to(target)
        assert gate.state is source
    assert gate.is_open is False


@pytest.mark.parametrize("state", CLOSED_PHASES)
def test_require_running_refuses_every_reachable_state_without_mutation(state):
    gate = move_to(RecoveryGate(), state)
    with pytest.raises(RecoveryGateClosedError, match=state.value):
        gate.require_running()
    assert gate.state is state
    assert gate.is_open is False


@pytest.mark.parametrize("factory", (RecoveryGate, RecoveryCoordinator))
@pytest.mark.parametrize("unverified", (True, False, None, "RUNNING", 1, {}, object()))
def test_unverified_transition_input_cannot_open_gate(factory, unverified):
    owner = move_to(factory(), S.READY_BLOCKED)
    with pytest.raises(RecoveryTransitionError, match="target must be RecoveryState"):
        owner.transition_to(unverified)
    assert owner.state is S.READY_BLOCKED
    assert owner.is_open is False


@pytest.mark.parametrize("factory", (RecoveryGate, RecoveryCoordinator))
@pytest.mark.parametrize("flag", ("force", "authorized", "restored", "reconciled", "ready"))
def test_simple_confirmation_flags_are_not_accepted(factory, flag):
    owner = move_to(factory(), S.READY_BLOCKED)
    with pytest.raises(TypeError):
        owner.transition_to(S.RUNNING, **{flag: True})
    with pytest.raises(TypeError):
        factory(**{flag: True})
    assert owner.state is S.READY_BLOCKED
    assert owner.is_open is False


@pytest.mark.parametrize("factory", (RecoveryGate, RecoveryCoordinator))
def test_no_initial_state_injection_or_public_state_setters(factory):
    with pytest.raises(TypeError):
        factory(state=S.RUNNING)
    with pytest.raises(TypeError):
        factory(RecoveryGate())
    owner = factory()
    for attribute, value in (("state", S.RUNNING), ("is_open", True), ("gate", RecoveryGate())):
        with pytest.raises(AttributeError):
            setattr(owner, attribute, value)
    assert owner.state is S.BOOT_SAFE
    assert owner.is_open is False


def test_halted_coordinator_cannot_transition_or_reset_through_public_api():
    owner = move_to(RecoveryCoordinator(), S.HALTED)
    for target in S:
        with pytest.raises(RecoveryTransitionError, match="HALTED is terminal"):
            owner.transition_to(target)
        assert owner.state is S.HALTED
    assert not hasattr(owner, "reset")
    assert not hasattr(owner, "start")
    assert owner.is_open is False
