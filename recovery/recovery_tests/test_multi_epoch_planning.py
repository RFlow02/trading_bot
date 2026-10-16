"""B5 checks the whole procedure against original deadlines, absolute slots and the stop reserve."""
from contextlib import closing
from dataclasses import asdict
import json
import sqlite3

from integration.integration_files.epoch_clock import EpochQualification, ExchangeEpoch, epoch_id
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.epoch_journal import TRANSITION, campaign_sha256
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_bridge import RecoveryStateError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests.epoch_fixture import candidate, campaign, closure, observation, MS
from recovery.recovery_tests.test_multi_epoch_carry import _Carry, barrier_at, decision
from risk.risk_files.risk_models import ControlInputs


class BoundaryPlanningTests(_Carry):
    def pending(self, name, **changes):
        session = self.boot(name, **changes)
        for index in range(3):
            self.step(index)
        return session

    def test_forecast_uses_the_next_absolute_slot_and_actual_pending_effects(self):
        session = self.pending("absolute")
        value = campaign(533, 555, width=20)
        cursor = session._cursor()
        successor = ExchangeEpoch(1, candidate(value, 1700), campaign_sha256(value), cursor.active_id)
        view = EpochQualification(cursor.local, successor, epoch_id(session.session_id, cursor.root, successor))
        forecast = session._segment_forecast(view, observation(561))
        self.assertTrue(forecast["sufficient"])
        self.assertEqual(forecast["first_decision_monotonic_ns"], 700 * MS)
        self.assertEqual(forecast["last_feedback_deadline_monotonic_ns"], 1400 * MS)
        self.assertTrue(forecast["reserve_fits"])
        self.assertEqual(len(forecast["pending_effects"]), 2)
        self.assertTrue(all(p["effect"] == "CANCEL_EFFECTIVE" and p["fits"] and p["age_ms"] == 200
                            for p in forecast["pending_effects"]))

    def test_time_spent_building_the_manifest_cannot_hide_a_pending_timeout(self):
        session = self.pending("late-ready", cancel_ms=100)
        at = barrier_at(2)
        value = campaign(at - 27, at - 5, width=20)
        self.clock.set(*(observation(at + offset) for offset in (0, 1, 2, 103, 105)))
        before = self.payloads(session)
        with self.assertRaises(FreshSessionError) as caught:
            self.owner.renew_clock_epoch(market_state=self.markets[2], risk_control=ControlInputs(False),
                candidate=candidate(value, 5000), campaign=value,
                closure=closure(at - 4, at - 3))
        self.assertIn("CANCEL_PENDING_TIMEOUT", caught.exception.risk_decision.reason_codes)
        self.assertEqual(caught.exception.risk_inputs.evaluated_at_ms, session.timed_profile.local.local_ms(observation(at + 103)))
        self.assertEqual(before, self.payloads(session))
        self.assertIs(self.owner.state, RecoveryState.HALTED)

    def test_candidate_cannot_rescue_an_active_epoch_with_no_stop_reserve(self):
        session = self.pending("no-old-reserve", q0_expires_ms=800)
        before = self.payloads(session)
        with self.assertRaisesRegex(FreshSessionError, "no time left for the barrier COMMIT"):
            self.renew(2, 50_000)
        self.assertEqual(before, self.payloads(session))
        self.assertTrue(session.openings_closed)

    def test_previous_cycle_completion_is_persisted_and_verified_even_in_a_control_tail(self):
        session = self.pending("previous-completion")
        self.renew(2, 2000)
        row, value = self.payloads(session, TRANSITION)[0]
        self.assertEqual(value["boundary"]["previous_completion"], asdict(observation(decision(2) + 30)))
        session._close()
        value["boundary"]["previous_completion"]["monotonic_after_ns"] = (decision(2) + 100) * MS + 1
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?", (_canonical_payload(value), row.sequence))
            connection.commit()
        with self.assertRaisesRegex(RecoveryStateError, "previous completion or reconciliation is invalid"):
            replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)

    def test_a_cycle_budget_cannot_extend_beyond_the_total_session_duration(self):
        session = self.pending("duration-deadline", q0_expires_ms=50_000, policy=dict(max_session_duration_ms=700))
        before = self.payloads(session)
        with self.assertRaisesRegex(RecoveryStateError, "cycle deadline exceeds session duration"):
            self.step(3)
        self.assertEqual(before, self.payloads(session))
        self.assertIs(self.owner.state, RecoveryState.HALTED)

