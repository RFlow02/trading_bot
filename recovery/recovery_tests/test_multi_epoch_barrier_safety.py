"""Barrier denials keep native Risk evidence; caller policy mutations cannot change GENESIS authority."""
from contextlib import ExitStack
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
import json
import sqlite3
from unittest.mock import patch

from recovery.recovery_files import fresh_session
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.health_evidence import signal
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.epoch_journal import TRANSITION, manifest_digest
from recovery.recovery_files.state_bridge import RecoveryStateError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests.epoch_fixture import barrier_samples, cycle_samples, observation, owner_values, profile
from recovery.recovery_tests.health_fixture import initialize, POLICY
from recovery.recovery_tests.test_multi_epoch_session import _MultiEpoch, STANDARD
from recovery.recovery_tests.test_supervised_session import private_session
from recovery.recovery_tests.test_multi_epoch_carry import _Carry, deferred_trade
from recovery.recovery_tests.test_timed_session import timed_event
from paper_execution.paper_files.paper_models import AggressiveTradeEvent
from risk.risk_files.risk_models import AgeReading, ControlInputs, HealthState, LatchPhase, RiskAction, UnavailablePolicy


class BarrierRiskProvenanceTests(_MultiEpoch):
    def assert_denial(self, owner, control):
        session = private_session(owner)
        before = self.payloads(owner)
        with self.assertRaises(FreshSessionError) as caught:
            self.renew(owner, risk_control=control)
        decision = caught.exception.risk_decision
        self.assertIs(decision.action, RiskAction.HARD_STOP)
        self.assertEqual(session.risk.latch, decision.next_latch)
        self.assertIsNot(session.risk.latch.phase, LatchPhase.NORMAL)
        self.assertEqual(before, self.payloads(owner))
        self.assertIs(owner.state, RecoveryState.HALTED)
        marker = json.loads((session.directory / "quarantine.json").read_text())
        self.assertEqual(marker["risk_decision"]["action"], "HARD_STOP")
        self.assertEqual(marker["risk_decision"]["next_latch"]["trigger_codes"], list(decision.next_latch.trigger_codes))
        return decision, marker

    def test_manual_kill_at_barrier_preserves_native_latch_and_marker(self):
        owner = self.boot(*STANDARD)
        for at in (100, 300):
            self.cycle(owner, at)
        decision, marker = self.assert_denial(owner, ControlInputs(True))
        self.assertIn("MANUAL_KILL_SWITCH", decision.next_latch.trigger_codes)
        self.assertTrue(marker["manual_stop_requested"])

    def test_unavailable_clock_hard_stop_at_barrier_keeps_the_risk_provenance(self):
        initial = owner_values()["risk_session"]
        config = initial.risk_config
        config = replace(config, exchange_clock_anomaly=replace(config.exchange_clock_anomaly,
                         unavailable_policy=UnavailablePolicy.HARD_STOP))
        owner = self.boot(*STANDARD, risk_session=replace(initial, risk_config=config))
        for at in (100, 300):
            self.cycle(owner, at)
        with patch.object(fresh_session, "clock_health", return_value=signal(HealthState.UNAVAILABLE, "TEST_CLOCK_MISSING")):
            self.assert_denial(owner, ControlInputs(False))


class PolicyOwnershipTests(_MultiEpoch):
    def test_caller_mutating_the_profile_policy_does_not_change_the_owned_session(self):
        timed = profile(observation(90), *cycle_samples(100), *cycle_samples(300), q0_expires_ms=50_000)
        owner = self.owner()
        initialize(owner, self.base / "external-policy", timed_profile=timed, market_data_source=self.feed().driver,
                   health_policy=POLICY, incremental_recovery=True, checkpoint_version=4, **owner_values())
        session = private_session(owner)
        original = dict(session._cursor().policy)
        timed.policy.update(max_total_cycles=1, max_session_duration_ms=1, stop_reserve_ms=50_000)
        self.cycle(owner, 100)
        self.cycle(owner, 300)
        self.assertEqual(session._cursor().policy, original)
        self.assertEqual(session.timed_profile.policy, original)
        self.assertIsNot(session.timed_profile.policy, timed.policy)


class PendingBarrierAdversarialTests(_Carry):
    def pending(self, name, **options):
        session = self.boot(name, **options)
        for index in range(3):
            self.step(index)
        return session

    def assert_refused(self, session):
        before = [(r.record_id, r.payload_json) for r, _ in self.payloads(session)]
        with self.assertRaises(FreshSessionError) as caught:
            self.renew(2, 2000)
        self.assertEqual(before, [(r.record_id, r.payload_json) for r, _ in self.payloads(session)])
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        self.assertEqual(session.quarantine_reason, "EPOCH_TRANSITION_FAILED")
        return caught.exception

    def test_other_reconciliation_causes_cannot_use_a_pending_cancel_barrier(self):
        for cause in ("RECONCILIATION_UNRESOLVED", "RECONCILIATION_NOT_AVAILABLE_AT_CUTOFF",
                      "RECONCILIATION_CANCEL_PENDING_EXTRA", "CURRENT_OWNERS_DIFFER"):
            with self.subTest(cause=cause):
                session = self.pending(cause)
                state = HealthState.BAD if cause == "CURRENT_OWNERS_DIFFER" else HealthState.UNAVAILABLE
                with patch.object(type(session), "_reconciliation_health", return_value=signal(state, cause)):
                    error = self.assert_refused(session)
                self.assertEqual(error.risk_inputs.health.reconciliation.cause, cause)

    def test_non_ok_feed_or_clock_cannot_cross_a_pending_cancel_barrier(self):
        for field in ("stream_health", "clock_health"):
            for state in (HealthState.BAD, HealthState.UNAVAILABLE):
                with self.subTest(field=field, state=state):
                    session = self.pending(field + state.name)
                    with patch.object(fresh_session, field, return_value=signal(state, "INJECTED_NON_OK")):
                        self.assert_refused(session)

    def test_expired_disabled_or_unavailable_cancel_age_cannot_renew(self):
        for mode in ("expired", "disabled", "unaged"):
            with self.subTest(mode=mode), ExitStack() as stack:
                session = self.pending(mode, cancel_ms=50 if mode == "expired" else 1000,
                                       cancel_enabled=mode != "disabled")
                if mode == "unaged":
                    native = fresh_session.build_risk_inputs
                    def unaged(**kwargs):
                        inputs = native(**kwargs)
                        return replace(inputs, orders=replace(inputs.orders,
                            oldest_cancel_pending_age_ms=AgeReading.unavailable("MISSING_CANCEL_PROVENANCE")))
                    stack.enter_context(patch.object(fresh_session, "build_risk_inputs", side_effect=unaged))
                error = self.assert_refused(session)
                if mode != "disabled":
                    # Refused by the owner's native Risk gate itself, with its provenance (not only by the replay).
                    decision = getattr(error, "risk_decision", None)
                    self.assertIsNotNone(decision, str(error))
                    self.assertIn("CANCEL_PENDING_TIMEOUT" if mode == "expired" else "CANCEL_PENDING_AGE_UNAVAILABLE",
                                  decision.reason_codes)

    def test_bad_source_state_cannot_hide_behind_ok_feed_health(self):
        for mode in ("missing", "closed", "fault"):
            with self.subTest(mode=mode), ExitStack() as stack:
                session = self.pending(mode)
                stack.enter_context(patch.object(fresh_session, "stream_health", return_value=signal(HealthState.OK, None)))
                if mode == "missing":
                    stack.enter_context(patch.object(session, "market_data_source", None))
                elif mode == "closed":
                    stack.enter_context(patch.object(self.feed.driver, "_intentional_close", True))
                else:
                    stack.enter_context(patch.object(self.feed.driver, "failure", "INJECTED_SOURCE_FAULT"))
                self.assert_refused(session)


class FillAcrossBarrierTests(_Carry):
    def test_full_or_partial_fill_during_pending_cancel_is_applied_once_under_q1(self):
        for full in (False, True):
            for exchange_ms in (1500, 1560):
                with self.subTest(full=full, exchange_ms=exchange_ms):
                    session = self.boot(f"fill-{full}-{exchange_ms}")
                    for index in range(3):
                        self.step(index)
                    bid = next(o for o in session.store.active_orders("ETH/USDT") if o.side == "BID")
                    initial = session.accounting.base_quantity
                    quantity = bid.original_quantity if full else .4
                    self.renew(2, 2000)
                    event = timed_event(AggressiveTradeEvent("ETH/USDT", "SELL", 99., quantity,
                                        exchange_ms, f"fill-{full}-{exchange_ms}"), 680, 685)
                    result = self.step(3, (event,)).step
                    responses = result.feedback_result.remapped_responses
                    self.assertEqual(sum(r.response_type.value == "FILL_RECEIVED" for r in responses), 1)
                    self.assertEqual(sum(r.response_type.value == "CANCEL_REJECTED" for r in responses), int(full))
                    self.assertEqual(sum(r.response_type.value == "CANCEL_CONFIRMED" for r in responses), 1 if full else 2)
                    self.assertEqual(session.accounting.base_quantity, initial + Decimal(str(quantity)))
                    self.assertFalse(session.store.active_orders("ETH/USDT"))
                    self.assertFalse([p for p in result.decision_result.oms_result.prepared_commands
                                      if p.command.command_type.value == "PLACE"])
                    with self.assertRaises(FreshSessionError):
                        self.owner.halt()
                    self.assertEqual(session.quarantine_reason, "HALT_NOT_CLEAN")


class CertificateReplayTests(_Carry):
    def test_rehashing_a_forged_public_certificate_does_not_make_a_control_tail_valid(self):
        for mode in ("epoch", "upper", "future"):
            with self.subTest(mode=mode):
                session = self.boot(mode)
                self.step(0)
                self.step(1)
                held = self.step(2, (deferred_trade(),)).deferred_events
                self.renew(2, 2000, pending=held)
                session._close()
                replayed = replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
                self.assertEqual(len(replayed.control_tail), 1)
                row, payload = self.payloads(session, TRANSITION)[0]
                carry = payload["carry"]
                certificate = carry["public_events"][0]
                if mode == "epoch":
                    certificate["receipt_epoch"][0] = 1
                elif mode == "upper":
                    certificate["receipt_upper_ms"] += 1
                else:
                    certificate["available"] = payload["boundary"]["ready"] | {
                        "monotonic_before_ns": payload["boundary"]["ready"]["monotonic_before_ns"] + 1,
                        "monotonic_after_ns": payload["boundary"]["ready"]["monotonic_after_ns"] + 1}
                carry["digest"] = manifest_digest(carry["orders"], carry["paper_events"], carry["public_events"])
                with closing(sqlite3.connect(session.path)) as connection:
                    connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?",
                                       (_canonical_payload(payload), row.sequence))
                    connection.commit()
                with self.assertRaisesRegex(RecoveryStateError, "public event certificate"):
                    replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)

