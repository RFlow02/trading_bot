"""Protocol Q02 (arithmetic) and Q11 (Health/venue) across barriers, checked against the independent oracle.

Q02: exchange drift 0/62/100 ppm and local drift 0/62 ppm (assumptions declared in the policy) give journals
the independent oracle accepts and reproduces exactly; the expiry gate holds at the exact boundary and one
nanosecond past it. Q11: a market snapshot received before a barrier keeps its A0 receipt time after it, so
its age keeps growing and Risk sees exactly what a Q0-only session sees (no freshness reset by the renewal).
"""
from dataclasses import replace
from unittest.mock import patch

from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests import epoch_fixture
from recovery.recovery_tests.epoch_fixture import MS, barrier_samples, cycle_samples, observation, q0
from recovery.recovery_tests.test_multi_epoch_session import STANDARD, _MultiEpoch
from recovery.recovery_tests.test_supervised_session import private_session
from recovery.recovery_tests.test_timed_session import timed_market
from research.ER05_MULTI_EPOCH_CLOCK.clock_oracle import interpret
from risk.risk_files.risk_models import ControlInputs


class ArithmeticTests(_MultiEpoch):
    def test_declared_drift_bounds_are_reproduced_by_the_independent_oracle(self):
        for drift, local_drift in ((0, 0), (62, 62), (100, 0), (100, 62)):
            with self.subTest(drift=drift, local_drift=local_drift), \
                    patch.dict(epoch_fixture.ASSUMPTIONS, drift_ppm=drift, local_drift_ppm=local_drift):
                owner = self.standard(name=f"d{drift}-{local_drift}")
                session = private_session(owner)
                session._close()
                state, _ = interpret(session.path)
                replay = replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
                self.assertEqual(state, replay.clock)
                self.assertEqual((state["transitions"], state["cycles"]), (1, 5))

    def boundary_session(self, name, width_ns):
        """Q0 expires at 700 ms; feedback 100 ms + margin 10 ms: a decision ending exactly at 590 ms still runs."""
        decision = observation(590, width_ns=width_ns)
        samples = (observation(90), *cycle_samples(100), observation(589), decision,
                   *(observation(590 + offset) for offset in (10, 15, 20, 30)))
        owner = self.boot(*samples, name=name, q0_expires_ms=700)
        self.cycle(owner, 100)
        return owner, self.cycle(owner, 590)

    def test_expiry_gate_at_the_exact_boundary_and_one_nanosecond_past_it(self):
        owner, result = self.boundary_session("exact", 0)
        self.assertIsNone(getattr(result, "reason", None))  # ran: decision.after + 110 ms == expiry
        owner, result = self.boundary_session("plus1ns", 1)
        self.assertEqual(getattr(result, "reason", None), "QUALIFICATION_EXPIRING")


class HealthAcrossBarrierTests(_MultiEpoch):
    def outcome(self, owner, market):
        try:
            step = owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False))
            decision = step.step.decision_result.risk_result.risk_decision
            return ("RAN", decision.action.name, tuple(decision.reason_codes))
        except FreshSessionError as error:
            decision = getattr(error, "risk_decision", None)
            return ("REFUSED", str(error), None if decision is None else tuple(decision.reason_codes))

    def test_a_snapshot_received_before_the_barrier_ages_exactly_as_without_renewal(self):
        seen = set()
        for received_at in (400, 300):  # fresh enough at D = 500, and stale (STALE_* veto) at D = 500
            with self.subTest(received_at=received_at):
                outcomes = {}
                for renew in (False, True):
                    samples = (observation(90), *cycle_samples(100), *cycle_samples(300),
                               *(barrier_samples(360) if renew else ()), *cycle_samples(500))
                    owner = self.boot(*samples, name=f"h{received_at}{renew}", q0_expires_ms=700 if renew else 50_000)
                    for at in (100, 300):
                        self.cycle(owner, at)
                    if renew:
                        self.renew(owner)
                    local = q0().local_ms(observation(received_at))  # A0 time of the original receipt
                    stale = replace(timed_market(500), ticker_received_ms=local, depth_received_ms=local,
                                    trade_received_ms=local, volatility_updated_ms=local)
                    outcomes[renew] = self.outcome(owner, stale)
                self.assertEqual(outcomes[True], outcomes[False])
                seen.add(outcomes[True][1])
        self.assertEqual(seen, {"ALLOW", "VETO_NEW_ORDERS"})  # both a fresh and a stale snapshot were exercised


if __name__ == "__main__":
    import unittest
    unittest.main()
