"""D1.3.4: native evidence -> native Health -> actual Risk, no network or orders."""
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_files import risk_gate
from integration.integration_files.risk_inputs_builder import build_health_inputs
from integration.integration_tests.test_causal_clock import observation, qualification, MS
from integration.integration_tests.test_risk_paper_closed_loop import runtime as legacy_runtime, step, owners
from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.health_evidence import TimedHealthPolicy, clock_health, stream_health, compose_health
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import reconcile_paper_state, ComparisonStatus
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.health_fixture import FeedFixture, initialize, POLICY
from recovery.recovery_tests.test_timed_session import cycle_samples, profile, timed_market, Samples
from recovery.recovery_tests.test_supervised_session import private_session, records, TYPES
from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import HealthInputs, HealthSignal, HealthState, RiskAction, ControlInputs, UnavailablePolicy


class HealthIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='stark-d134-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'domain'
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)
        self.owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(self.owner) is not None and private_session(self.owner)._close())

    def boot(self, *samples, **changes):
        values = dict(timed_profile=profile(*samples), market_data_source=self.feed.driver, health_policy=POLICY)
        values.update(changes)
        return initialize(self.owner, self.root, **values)

    def cycle(self, decision=100):
        return self.owner.run_timed_cycle(market_state=timed_market(decision), risk_control=ControlInputs(False))

    def denied_without_cycle_effects(self, snapshot, decision=100):
        session = private_session(self.owner)
        before = (records(snapshot.journal_path), session.paper.current_time_ms, session.ids.next_sequence,
                  session.audit.entries(), session.guard.last_local_ms, session.paper.orders_snapshot())
        with patch.object(fresh, 'run_paper_closed_loop_step') as loop:
            with self.assertRaisesRegex(FreshSessionError, 'timed Health denied') as caught:
                self.cycle(decision)
            loop.assert_not_called()
        after = (records(snapshot.journal_path), session.paper.current_time_ms, session.ids.next_sequence,
                 session.audit.entries(), session.guard.last_local_ms, session.paper.orders_snapshot())
        self.assertEqual(before, after)
        self.assertTrue(session.paper.failed)  # quarantine is intentional; no routing/advance followed denial
        self.assertGreaterEqual(caught.exception.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        return caught.exception

    def test_native_driver_evidence_reaches_risk_and_healthy_cycle_routes(self):
        self.boot(*cycle_samples(100))
        self.assertIsNone(private_session(self.owner).initial_risk_decision)  # bootstrap is not authorization
        with patch.object(risk_gate, 'evaluate_risk', wraps=evaluate_risk) as risk:
            result = self.cycle()
        risk.assert_called_once()
        inputs = result.step.decision_result.risk_result.risk_inputs
        self.assertTrue(all(signal.state is HealthState.OK for signal in
            (inputs.health.stream_health, inputs.health.reconciliation, inputs.health.exchange_clock_skew)))
        self.assertIs(risk.call_args.args[0].health, inputs.health)
        self.assertNotIn('NOT_WIRED', repr(inputs.health))
        self.assertTrue(private_session(self.owner).paper.orders_snapshot())

    def test_feed_interruption_denies_via_risk_before_start_or_oms(self):
        snapshot = self.boot(*cycle_samples(100))
        self.feed.driver._context_transport_healthy = False
        error = self.denied_without_cycle_effects(snapshot)
        self.assertIs(error.risk_inputs.health.stream_health.state, HealthState.BAD)
        self.assertIs(error.risk_decision.action, RiskAction.VETO_NEW_ORDERS)

    def test_missing_source_stays_unavailable_and_cannot_use_offline_defaults(self):
        snapshot = self.boot(*cycle_samples(100), market_data_source=None)
        error = self.denied_without_cycle_effects(snapshot)
        self.assertEqual(error.risk_inputs.health.stream_health, HealthSignal(HealthState.UNAVAILABLE, 'FEED_SOURCE_MISSING'))

    def test_current_feed_checks_freshness_future_binding_book_and_thread(self):
        source = self.feed.driver
        original = source._health_book
        q, d, market = qualification(), observation(100), timed_market()
        self.assertIs(stream_health(source, market, q, d, POLICY).state, HealthState.OK)
        cases = (
            ('stale', {}, POLICY.__class__(0, POLICY.max_exchange_skew_ms), HealthState.BAD),
            ('future', {'available_at': observation(101)}, POLICY, HealthState.UNAVAILABLE),
            ('source', {'receipt': replace(original.frame.receipt, source_id='another-source')}, POLICY, HealthState.BAD),
        )
        for name, changes, policy, state in cases:
            with self.subTest(name):
                source._health_book = replace(original, frame=replace(original.frame, **changes))
                self.assertIs(stream_health(source, market, q, d, policy).state, state)
        source._health_book = original
        with self.assertRaises(FrozenInstanceError):
            original.top = ()
        self.assertIs(stream_health(source, replace(market, bid_quantity=11.), q, d, POLICY).state, HealthState.BAD)
        status = source.book_supervisor.books[market.symbol]
        status.state = BookValidity.VALIDATING
        self.assertIs(stream_health(source, market, q, d, POLICY).state, HealthState.BAD)
        status.state = BookValidity.ACTIVE
        status.nonce += 1
        self.assertIs(stream_health(source, market, q, d, POLICY).state, HealthState.UNAVAILABLE)
        status.nonce -= 1
        self.feed.client.connection.closed = True
        self.assertIs(stream_health(source, market, q, d, POLICY).state, HealthState.BAD)
        self.feed.client.connection.closed = False
        with patch('market_data.market_files.mexc_causal_driver.get_ident', return_value=-1):
            self.assertIs(stream_health(source, market, q, d, POLICY).state, HealthState.OK)

    def test_stale_feed_and_excess_clock_skew_deny_the_actual_owner(self):
        snapshot = self.boot(*cycle_samples(100), health_policy=TimedHealthPolicy(0, 0))
        error = self.denied_without_cycle_effects(snapshot)
        self.assertIs(error.risk_inputs.health.stream_health.state, HealthState.BAD)
        self.assertIs(error.risk_inputs.health.exchange_clock_skew.state, HealthState.BAD)

    def test_clock_uses_real_wall_bounds_and_rejects_expiry_anomaly_missing_limits(self):
        q, d = qualification(), observation(100)
        for name, at, policy, expected in (
            ('qualified', d, POLICY, HealthState.OK),
            ('limit', d, TimedHealthPolicy(1000, 10), HealthState.BAD),
            ('expiry', observation(301), POLICY, HealthState.UNAVAILABLE),
            ('wall anomaly', replace(d, wall_ns=d.wall_ns + MS), POLICY, HealthState.BAD),
            ('unqualified', d, None, HealthState.UNAVAILABLE),
        ):
            with self.subTest(name):
                self.assertIs(clock_health(q, at, policy).state, expected)
        for value in (-1, True, 1.5, None):
            with self.subTest(value), self.assertRaises(ValueError):
                TimedHealthPolicy(value, 1)

    def test_genesis_attestation_does_not_promote_historical_unresolved_to_match(self):
        snapshot = self.boot(*cycle_samples(100))
        session = private_session(self.owner)
        inspection = inspect_recovery_history(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis)
        historical = reconcile_paper_state(inspection, session.paper)
        self.assertIs(historical.global_status, ComparisonStatus.UNRESOLVED)
        self.assertEqual(session._reconciliation_health(), HealthSignal(HealthState.OK, 'FRESH_OWNERS_VERIFIED'))
        self.assertIs(historical.global_status, ComparisonStatus.UNRESOLVED)

    def test_current_checkpoint_match_is_recomputed_and_changed_owners_hard_stop(self):
        snapshot = self.boot(*cycle_samples(100), *cycle_samples(300), empty=True)
        self.cycle()
        session = private_session(self.owner)
        self.assertEqual(session._reconciliation_health(), HealthSignal(HealthState.OK, 'CURRENT_RECONCILIATION_MATCH'))
        session.accounting = replace(session.accounting, quote_quantity=session.accounting.quote_quantity + 1)
        error = self.denied_without_cycle_effects(snapshot, 300)
        self.assertIs(error.risk_inputs.health.reconciliation.state, HealthState.BAD)
        self.assertIs(error.risk_decision.action, RiskAction.HARD_STOP)

    def test_unresolved_native_comparison_stays_unavailable_on_the_next_cycle(self):
        snapshot = self.boot(*cycle_samples(100), *cycle_samples(300), empty=True)
        self.cycle()
        session = private_session(self.owner)
        inspection = inspect_recovery_history(snapshot.journal_path, session.risk.risk_config, verified_genesis=session.genesis)
        report = reconcile_paper_state(inspection, session.paper)
        with patch.object(fresh, 'reconcile_paper_state', return_value=replace(report, global_status=ComparisonStatus.UNRESOLVED)):
            error = self.denied_without_cycle_effects(snapshot, 300)
        self.assertIs(error.risk_inputs.health.reconciliation.state, HealthState.UNAVAILABLE)

    def test_future_reconciliation_cannot_authorize_at_an_earlier_cutoff(self):
        snapshot = self.boot(observation(101), observation(100))
        error = self.denied_without_cycle_effects(snapshot)
        self.assertEqual(error.risk_inputs.health.reconciliation.cause, 'RECONCILIATION_NOT_AVAILABLE_AT_CUTOFF')

    def test_timed_policy_rejects_disabled_and_record_only_gates_before_owners(self):
        from recovery.recovery_tests.health_fixture import runtime
        from recovery.recovery_tests.test_supervised_session import NAMES
        base = runtime()
        for name in ('stream_failure', 'reconciliation_mismatch', 'exchange_clock_anomaly'):
            for changes in (dict(enabled=False), dict(unavailable_policy=UnavailablePolicy.RECORD_ONLY)):
                with self.subTest(name, changes=changes):
                    owner = RecoveryCoordinator()
                    cfg = base['risk_session'].risk_config
                    cfg = replace(cfg, **{name: replace(getattr(cfg, name), **changes)})
                    values = {key: base[key] for key in NAMES}
                    values['risk_session'] = replace(base['risk_session'], risk_config=cfg)
                    with self.assertRaisesRegex(FreshSessionError, 'timed Health requires'):
                        owner.initialize_fresh_session(session_root=self.root, initial_exchange_ms=1000,
                            timed_profile=profile(), **values)
                    self.assertFalse(self.root.exists())

    def test_explicit_health_is_structurally_checked_before_legacy_effects(self):
        values = legacy_runtime()
        before = owners(values)
        with self.assertRaises(ValueError):
            step(values, health_inputs=object())
        self.assertEqual(before, owners(values))
        health = build_health_inputs()
        self.assertEqual(health.stream_health.cause, 'NOT_WIRED')
        legacy = step(values)
        self.assertIs(legacy.decision_result.risk_result.risk_decision.action, RiskAction.ALLOW)

    def test_old_snapshot_ages_are_measured_at_the_owned_decision_cutoff(self):
        self.boot(*cycle_samples(100), *cycle_samples(300))
        self.cycle()
        old = timed_market(100)
        result = self.owner.run_timed_cycle(market_state=old, risk_control=ControlInputs(False))
        inputs = result.step.decision_result.risk_result.risk_inputs
        self.assertEqual(inputs.market.ticker_age_ms.value, 200)
        self.assertEqual(inputs.market.depth_age_ms.value, 200)
        self.assertIs(inputs.health.stream_health.state, HealthState.OK)
        self.assertGreaterEqual(result.step.decision_result.risk_result.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertEqual(old.local_timestamp_ms, 1_000_070)  # caller source times remain unchanged

    def test_direct_timed_integration_rejects_missing_health_and_permissive_config_before_effects(self):
        from integration.integration_tests.test_causal_clock import timing
        for missing in (True, False):
            with self.subTest(missing=missing):
                values = legacy_runtime()
                before = owners(values)
                health = HealthInputs(*(HealthSignal(HealthState.OK, "CONTROLLED_TEST") for _ in range(3)))
                changes = dict(feedback_clock=timing(), feedback_processed_at_ms=None)
                if not missing:
                    changes['health_inputs'] = health
                with self.assertRaisesRegex(ValueError, 'timed execution requires|timed Health requires'):
                    step(values, **changes)
                self.assertEqual(before, owners(values))

    def test_one_serial_worker_consumes_immutable_feed_proof_without_reading_mutable_book(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import get_ident
        source = self.feed.driver
        proof = source.health_book()
        source.orderbooks = {}  # a worker must not inspect this mutable owner
        source.book_supervisor.books = {}
        def worker():
            owner = RecoveryCoordinator()
            try:
                initialize(owner, self.root, timed_profile=profile(*cycle_samples(100), *cycle_samples(300)),
                    market_data_source=source, health_policy=POLICY, empty=True)
                results = [owner.run_timed_cycle(market_state=timed_market(at), risk_control=ControlInputs(False))
                           for at in (100, 300)]
                owner.halt()
                return get_ident(), tuple(result.step.decision_result.risk_result.risk_inputs.health for result in results)
            finally:
                if private_session(owner) is not None:
                    private_session(owner)._close()
        with ThreadPoolExecutor(max_workers=1) as executor:
            worker_thread, health = executor.submit(worker).result(timeout=30)
        self.assertNotEqual(worker_thread, source._health_thread)
        self.assertIs(source._health_book, proof)
        self.assertTrue(all(value.stream_health.state is HealthState.OK for value in health))
        self.assertEqual(health[-1].reconciliation.cause, 'CURRENT_RECONCILIATION_MATCH')

    def test_actual_integration_maps_native_bad_health_without_placing(self):
        values = legacy_runtime()
        healthy = HealthSignal(HealthState.OK, 'CONTROLLED_TEST_EVIDENCE')
        bad = HealthSignal(HealthState.BAD, 'CONTROLLED_TEST_FAULT')
        result = step(values, health_inputs=HealthInputs(bad, healthy, healthy))
        gated = result.decision_result.risk_result
        self.assertIs(gated.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertEqual(gated.effective_desired_orders.orders, ())
        self.assertEqual(values['paper_exchange'].orders_snapshot(), ())


if __name__ == '__main__':
    unittest.main()
