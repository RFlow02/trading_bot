"""Public transition matrix and refusal semantics; no test-only opening path."""

from itertools import product
import unittest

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


class RecoveryGateTests(unittest.TestCase):
    def test_initial_state_is_boot_safe_and_closed(self):
        for factory in (RecoveryGate, RecoveryCoordinator):
            with self.subTest(factory=factory.__name__):
                owner = factory()
                assert owner.state is S.BOOT_SAFE
                assert owner.is_open is False

    def test_complete_public_transition_matrix(self):
        for source, target in product(CLOSED_PHASES, S):
            with self.subTest(source=source, target=target):
                gate = move_to(RecoveryGate(), source)
                if (source, target) in LEGAL_EDGES:
                    gate.transition_to(target)
                    assert gate.state is target
                else:
                    error = (RecoveryAuthorizationUnavailableError
                             if target is S.RUNNING and source is not S.HALTED
                             else RecoveryTransitionError)
                    with self.assertRaises(error):
                        gate.transition_to(target)
                    assert gate.state is source
                assert gate.is_open is False

    def test_require_running_refuses_every_reachable_state_without_mutation(self):
        for state in CLOSED_PHASES:
            with self.subTest(state=state):
                gate = move_to(RecoveryGate(), state)
                with self.assertRaisesRegex(RecoveryGateClosedError, state.value):
                    gate.require_running()
                assert gate.state is state
                assert gate.is_open is False

    def test_unverified_transition_input_cannot_open_gate(self):
        for factory, unverified in product(
            (RecoveryGate, RecoveryCoordinator), (True, False, None, "RUNNING", 1, {}, object())
        ):
            with self.subTest(factory=factory.__name__, unverified=unverified):
                owner = move_to(factory(), S.READY_BLOCKED)
                with self.assertRaisesRegex(RecoveryTransitionError, "target must be RecoveryState"):
                    owner.transition_to(unverified)
                assert owner.state is S.READY_BLOCKED
                assert owner.is_open is False

    def test_simple_confirmation_flags_are_not_accepted(self):
        for factory, flag in product(
            (RecoveryGate, RecoveryCoordinator), ("force", "authorized", "restored", "reconciled", "ready")
        ):
            with self.subTest(factory=factory.__name__, flag=flag):
                owner = move_to(factory(), S.READY_BLOCKED)
                with self.assertRaises(TypeError):
                    owner.transition_to(S.RUNNING, **{flag: True})
                with self.assertRaises(TypeError):
                    factory(**{flag: True})
                assert owner.state is S.READY_BLOCKED
                assert owner.is_open is False

    def test_no_initial_state_injection_or_public_state_setters(self):
        for factory in (RecoveryGate, RecoveryCoordinator):
            with self.subTest(factory=factory.__name__):
                with self.assertRaises(TypeError):
                    factory(state=S.RUNNING)
                with self.assertRaises(TypeError):
                    factory(RecoveryGate())
                owner = factory()
                for attribute, value in (("state", S.RUNNING), ("is_open", True), ("gate", RecoveryGate())):
                    with self.assertRaises(AttributeError):
                        setattr(owner, attribute, value)
                assert owner.state is S.BOOT_SAFE
                assert owner.is_open is False

    def test_halted_coordinator_cannot_transition_or_reset_through_public_api(self):
        owner = move_to(RecoveryCoordinator(), S.HALTED)
        for target in S:
            with self.assertRaisesRegex(RecoveryTransitionError, "HALTED is terminal"):
                owner.transition_to(target)
            assert owner.state is S.HALTED
        assert not hasattr(owner, "reset")
        assert not hasattr(owner, "start")
        assert owner.is_open is False

    def test_reinitialization_cannot_reset_an_existing_instance(self):
        for factory, state in product((RecoveryGate, RecoveryCoordinator), CLOSED_PHASES):
            with self.subTest(factory=factory.__name__, state=state):
                owner = move_to(factory(), state)
                with self.assertRaisesRegex(RecoveryTransitionError, "already initialized"):
                    owner.__init__()
                assert owner.state is state
                assert owner.is_open is False
