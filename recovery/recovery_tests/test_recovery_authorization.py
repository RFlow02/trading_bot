"""Risk results and caller-built values cannot replace missing Recovery sources."""

from itertools import product
import unittest

from integration.integration_files.risk_session_state import RiskSessionState
from integration.integration_tests.test_risk_paper_closed_loop import carry, runtime, step
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import (
    RecoveryAuthorizationUnavailableError, RecoveryGate, RecoveryGateClosedError,
    RecoveryState, RecoveryTransitionError,
)
from recovery.recovery_tests.test_recovery_coordinator import arguments, owner_snapshot
from recovery.recovery_tests.test_recovery_gate import move_to
from risk.risk_files.risk_models import HealthSignal, HealthState, RiskAction, UnavailablePolicy


class RecoveryAuthorizationTests(unittest.TestCase):
    def test_risk_allow_with_record_only_health_cannot_authorize_recovery(self):
        values = runtime()
        initial = values["risk_session"]
        result = step(values)
        risk = result.decision_result.risk_result
        self.assertIs(risk.risk_decision.action, RiskAction.ALLOW)
        for source in ("stream_health", "reconciliation", "exchange_clock_skew"):
            self.assertEqual(getattr(risk.risk_inputs.health, source),
                             HealthSignal(HealthState.UNAVAILABLE, "NOT_WIRED"))
        for rule in ("stream_failure", "reconciliation_mismatch", "exchange_clock_anomaly"):
            self.assertIs(getattr(initial.risk_config, rule).unavailable_policy,
                          UnavailablePolicy.RECORD_ONLY)
        values = carry(values, result)
        session = values["risk_session"]
        before = owner_snapshot(values)
        owner = move_to(RecoveryCoordinator(), RecoveryState.READY_BLOCKED)
        with self.assertRaisesRegex(RecoveryAuthorizationUnavailableError, "authoritative"):
            owner.transition_to(RecoveryState.RUNNING)
        with self.assertRaises(RecoveryGateClosedError):
            owner.run_paper_step(**arguments(values))
        self.assertIs(owner.state, RecoveryState.READY_BLOCKED)
        self.assertFalse(owner.is_open)
        self.assertEqual(owner_snapshot(values), before)
        self.assertIs(values["risk_session"], session)
        self.assertIs(session.latch, risk.risk_decision.next_latch)
        self.assertIs(session.baseline_realized_pnl, initial.baseline_realized_pnl)
        self.assertIs(session.baseline_equity_quote, initial.baseline_equity_quote)
        self.assertIs(session.risk_config, initial.risk_config)

    def test_domain_dtos_and_arbitrary_tokens_are_not_authorization_evidence(self):
        values = runtime()
        result = step(values)
        session = values["risk_session"]
        constructed = RiskSessionState(session.risk_config, session.latch,
                                       session.baseline_realized_pnl, session.baseline_equity_quote)
        self.assertIsNot(constructed, session)
        self.assertEqual(constructed, session)
        # The synthetic OK is deliberately unverified and is tested only as a refusal.
        candidates = (constructed, result.decision_result.risk_result.risk_decision,
                      HealthSignal(HealthState.OK, None), ("restore", "reconciliation", "ownership"),
                      "arbitrary-token", object())
        before = owner_snapshot(values)
        for factory, index in product((RecoveryGate, RecoveryCoordinator), range(len(candidates))):
            with self.subTest(factory=factory.__name__, candidate=index):
                owner = move_to(factory(), RecoveryState.READY_BLOCKED)
                with self.assertRaises(RecoveryTransitionError):
                    owner.transition_to(candidates[index])
                with self.assertRaises(TypeError):
                    owner.transition_to(RecoveryState.RUNNING, evidence=candidates[index])
                with self.assertRaisesRegex(RecoveryAuthorizationUnavailableError, "authoritative"):
                    owner.transition_to(RecoveryState.RUNNING)
                self.assertIs(owner.state, RecoveryState.READY_BLOCKED)
                self.assertFalse(owner.is_open)
                self.assertEqual(owner_snapshot(values), before)
