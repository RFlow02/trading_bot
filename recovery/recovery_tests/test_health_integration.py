"""D1.3.4: native evidence -> native Health -> actual Risk, no network or orders."""
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import json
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
from recovery.recovery_files.fresh_session import FreshSessionError, TimedCycleSkipped
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import reconcile_paper_state, ComparisonStatus
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.health_fixture import FeedFixture, initialize, POLICY
from recovery.recovery_tests.test_timed_session import cycle_samples, profile, timed_market, Samples
from recovery.recovery_tests.test_supervised_session import private_session, records, TYPES
from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import HealthInputs, HealthSignal, HealthState, RiskAction, ControlInputs, UnavailablePolicy


def private_session_cleanup(owner):
    if private_session(owner) is not None:
        private_session(owner)._close()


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
        marker = json.loads((Path(snapshot.journal_path).parent / 'quarantine.json').read_text())
        self.assertEqual(marker['risk_decision'], fresh._risk(caught.exception.risk_decision))
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        return caught.exception

    def skipped_without_cycle_effects(self, snapshot):
        session = private_session(self.owner)
        before = (records(snapshot.journal_path), session.snapshot(), session.risk,
                  session.paper.event_queue.peek_next())
        with patch.object(fresh, 'evaluate_risk', wraps=evaluate_risk) as risk, \
             patch.object(fresh, 'run_paper_closed_loop_step') as loop:
            result = self.cycle()
            loop.assert_not_called()
            risk.assert_called_once()
        self.assertIs(type(result), TimedCycleSkipped)
        self.assertEqual(result.reason, 'HEALTH_VETO')
        self.assertEqual(result.deferred_events, ())
        self.assertEqual(before, (records(snapshot.journal_path), session.snapshot(), session.risk,
                                session.paper.event_queue.peek_next()))
        inputs = risk.call_args.args[0]
        self.assertIs(evaluate_risk(inputs, session.risk.risk_config).action, RiskAction.VETO_NEW_ORDERS)
        self.assertIs(self.owner.state, RecoveryState.RUNNING)
        self.assertEqual(session.stage, 'IDLE')
        session.require_operational()
        self.assertFalse((Path(snapshot.journal_path).parent / 'quarantine.json').exists())
        self.owner.halt()  # no carried latch/evaluation time can spoil a clean flat stop
        self.assertTrue((Path(snapshot.journal_path).parent / 'clean_halt.json').exists())
        return inputs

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
        inputs = self.skipped_without_cycle_effects(snapshot)
        self.assertIs(inputs.health.stream_health.state, HealthState.BAD)

    def test_missing_source_stays_unavailable_and_cannot_use_offline_defaults(self):
        snapshot = self.boot(*cycle_samples(100), market_data_source=None)
        inputs = self.skipped_without_cycle_effects(snapshot)
        self.assertEqual(inputs.health.stream_health, HealthSignal(HealthState.UNAVAILABLE, 'FEED_SOURCE_MISSING'))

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
        inputs = self.skipped_without_cycle_effects(snapshot)
        self.assertIs(inputs.health.stream_health.state, HealthState.BAD)
        self.assertIs(inputs.health.exchange_clock_skew.state, HealthState.BAD)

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


    def test_health_veto_with_owned_orders_and_pending_effects_remains_terminal(self):
        snapshot = self.boot(*cycle_samples(100), *cycle_samples(300))
        self.cycle()
        session = private_session(self.owner)
        self.assertTrue(session.store.active_orders('ETH/USDT'))
        self.assertTrue(session.paper.orders_snapshot())
        self.assertIsNotNone(session.paper.event_queue.peek_next())
        self.feed.driver._context_transport_healthy = False
        error = self.denied_without_cycle_effects(snapshot, 300)
        self.assertIs(error.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertTrue(error.risk_decision.cancel_resting)

    def test_health_veto_with_coherent_initial_inventory_remains_terminal(self):
        from decimal import Decimal
        from recovery.recovery_tests.health_fixture import runtime
        from integration.integration_files.risk_session_state import start_risk_session
        values = runtime()
        accounting = replace(values['accounting_state'], base_quantity=Decimal('1'), average_cost=Decimal('100'))
        risk = start_risk_session(accounting, values['market_state'],
            values['risk_session'].risk_config, values['risk_session'].latch)
        snapshot = self.boot(*cycle_samples(100), accounting_state=accounting,
                             risk_session=risk, market_data_source=None, empty=True)
        self.assertIs(private_session(self.owner)._reconciliation_health().state, HealthState.OK)
        error = self.denied_without_cycle_effects(snapshot)
        self.assertIs(error.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertEqual(private_session(self.owner).accounting.base_quantity, Decimal('1'))

    def test_hard_stop_preserves_native_codes_persistently_even_when_flat(self):
        snapshot = self.boot(*cycle_samples(100), market_data_source=None)
        with self.assertRaisesRegex(FreshSessionError, 'timed Health denied') as caught:
            self.owner.run_timed_cycle(market_state=timed_market(), risk_control=ControlInputs(True))
        error = caught.exception
        self.assertIs(error.risk_decision.action, RiskAction.HARD_STOP)
        self.assertIn('MANUAL_KILL_SWITCH', error.risk_decision.reason_codes)
        marker = json.loads((Path(snapshot.journal_path).parent / 'quarantine.json').read_text())
        self.assertEqual(marker['risk_decision'], fresh._risk(error.risk_decision))
        self.assertEqual([record.event_type for record in records(snapshot.journal_path)], [TYPES[0]])
        self.assertIs(self.owner.state, RecoveryState.HALTED)

    def test_causal_feed_faults_cannot_become_flat_veto_skips(self):
        source, original = self.feed.driver, self.feed.driver._health_book
        for name in ('binding', 'receive-availability', 'availability-decision', 'source-terminal', 'source-closed'):
            with self.subTest(name):
                self.owner = RecoveryCoordinator()
                self.addCleanup(private_session_cleanup, self.owner)
                self.root = self.root.parent / name
                source._health_book, source.failure, source._intentional_close = original, None, False
                if name == 'binding':
                    source._health_book = replace(original, frame=replace(original.frame,
                        receipt=replace(original.frame.receipt, source_id='wrong-source')))
                elif name == 'receive-availability':
                    source._health_book = replace(original, frame=replace(original.frame,
                        available_at=replace(original.frame.available_at, wall_ns=original.frame.available_at.wall_ns + MS)))
                elif name == 'availability-decision':
                    clock = original.frame.receipt.clock
                    source._health_book = replace(original, frame=replace(original.frame,
                        receipt=replace(original.frame.receipt, clock=replace(clock, wall_ns=clock.wall_ns + MS)),
                        available_at=replace(original.frame.available_at, wall_ns=original.frame.available_at.wall_ns + MS)))
                elif name == 'source-terminal':
                    source.failure = 'MONOTONIC_REGRESSION'
                else:
                    source._intentional_close = True
                snapshot = self.boot(*cycle_samples(100))
                error = self.denied_without_cycle_effects(snapshot)
                expected = 'FEED_BINDING_DIFFERS' if name == 'binding' else (
                    'FEED_SOURCE_INVALID' if name in ('source-terminal', 'source-closed') else 'FEED_CLOCK_INCOHERENT')
                self.assertEqual(error.risk_inputs.health.stream_health.cause, expected)
        source._health_book, source.failure, source._intentional_close = original, None, False

    def test_late_event_is_terminal_before_a_missing_health_veto(self):
        from recovery.recovery_tests.health_fixture import fill_events
        from recovery.recovery_tests.test_timed_session import timed_event
        snapshot = self.boot(*cycle_samples(100), market_data_source=None)
        late = timed_event(fill_events(at=1000)[1])
        with patch.object(fresh, 'evaluate_risk') as risk:
            with self.assertRaisesRegex(ValueError, 'LATE'):
                self.owner.run_timed_cycle(market_state=timed_market(), risk_control=ControlInputs(False), market_events=(late,))
            risk.assert_not_called()
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        self.assertEqual([record.event_type for record in records(snapshot.journal_path)], [TYPES[0]])

    def test_reconciliation_storage_error_remains_terminal_without_synthetic_risk(self):
        from recovery.recovery_files.durable_journal import JournalStorageError
        snapshot = self.boot(*cycle_samples(100), market_data_source=None)
        error = JournalStorageError('injected storage failure')
        with patch.object(private_session(self.owner).journal, 'read_records', side_effect=error):
            with self.assertRaises(JournalStorageError) as caught:
                self.cycle()
        self.assertIs(caught.exception, error)
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        marker = json.loads((Path(snapshot.journal_path).parent / 'quarantine.json').read_text())
        self.assertNotIn('risk_decision', marker)
        self.assertEqual(marker['reason'], 'CYCLE_FAILED')

    def test_available_market_book_mismatch_is_terminal_with_persistent_native_diagnostics(self):
        from recovery.recovery_tests.health_fixture import fill_events
        from recovery.recovery_tests.test_timed_session import timed_event
        source, original = self.feed.driver, self.feed.driver.health_book()
        offered = (timed_event(fill_events(at=1005)[1]), timed_event(fill_events(at=1500)[1]))
        domain = self.root
        # Both a strictly earlier publication and the inclusive cutoff boundary
        # bind the immutable top to this decision; neither is future superseding.
        for available in (99, 100):
            for field, value in (('best_bid', 99.94), ('best_ask', 100.06),
                                 ('bid_quantity', 11.), ('ask_quantity', 11.)):
                with self.subTest(available=available, field=field):
                    self.owner = RecoveryCoordinator()
                    self.addCleanup(private_session_cleanup, self.owner)
                    self.root = domain / f'{available}-{field}'
                    source._health_book = replace(original, frame=replace(original.frame,
                        available_at=observation(available)))
                    proof = source.health_book()
                    self.assertLessEqual(proof.frame.available_at.monotonic_after_ns,
                                         observation(100).monotonic_before_ns)
                    snapshot = self.boot(*cycle_samples(100))
                    session = private_session(self.owner)
                    market = replace(timed_market(), **{field: value})
                    original_market, original_risk = replace(market), session.risk
                    before = (records(snapshot.journal_path), session.paper.current_time_ms,
                              session.paper.event_queue.peek_next(), session.paper.execution_responses_snapshot())
                    before_state = json.loads(session.snapshot().state_json)
                    with patch.object(fresh, 'evaluate_risk', wraps=evaluate_risk) as risk, \
                         patch.object(session, '_cycle') as cycle, \
                         patch.object(session, '_skipped', wraps=session._skipped) as skipped:
                        with self.assertRaisesRegex(FreshSessionError, 'timed Health denied: STREAM_FAILURE') as caught:
                            self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False),
                                                       market_events=offered)
                        risk.assert_called_once()
                        cycle.assert_not_called()
                        skipped.assert_not_called()
                    error = caught.exception
                    self.assertIs(error.risk_inputs, risk.call_args.args[0])
                    self.assertEqual(error.risk_inputs.health.stream_health,
                        HealthSignal(HealthState.BAD, 'MARKET_BOOK_OBSERVATION_DIFFERS'))
                    self.assertIs(error.risk_inputs.health.reconciliation.state, HealthState.OK)
                    self.assertIs(error.risk_inputs.health.exchange_clock_skew.state, HealthState.OK)
                    self.assertIs(error.risk_decision.action, RiskAction.VETO_NEW_ORDERS)
                    self.assertEqual(error.risk_decision.reason_codes, ('STREAM_FAILURE',))
                    self.assertEqual(session.risk, replace(original_risk, latch=error.risk_decision.next_latch))
                    after_state = json.loads(session.snapshot().state_json)
                    before_state.pop('risk_session')
                    after_state.pop('risk_session')
                    self.assertEqual(before_state, after_state)
                    self.assertEqual(before, (records(snapshot.journal_path), session.paper.current_time_ms,
                        session.paper.event_queue.peek_next(), session.paper.execution_responses_snapshot()))
                    self.assertEqual(market, original_market)
                    self.assertIs(source.health_book(), proof)
                    self.assertIs(self.owner.state, RecoveryState.HALTED)
                    self.assertTrue(session.paper.failed)
                    marker = json.loads((Path(snapshot.journal_path).parent / 'quarantine.json').read_text())
                    self.assertEqual((marker['reason'], marker['stage']), ('CYCLE_FAILED', 'PREFLIGHT'))
                    self.assertEqual(marker['risk_decision'], fresh._risk(error.risk_decision))
                    self.assertFalse((Path(snapshot.journal_path).parent / 'clean_halt.json').exists())
        source._health_book = original

    def test_concurrent_superseding_skips_without_future_authorization_and_retries(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event, get_ident
        from market_data.market_tests.test_mexc_causal_driver import send_depth, drain
        from recovery.recovery_tests.health_fixture import fill_events
        from recovery.recovery_tests.test_timed_session import timed_event
        source = self.feed.driver
        original = source.health_book()
        cutoff_observed, published = Event(), Event()
        samples = Samples(observation(90), observation(99), observation(100), *cycle_samples(300))
        offered = (timed_event(fill_events(at=1005)[1]), timed_event(fill_events(at=1500)[1]))

        def sample():
            value = samples()
            if value == observation(100):
                # D is observed before publication, while the feed owner remains
                # free to publish. This barrier fixes the ordering without sleeps.
                cutoff_observed.set()
                if not published.wait(10):
                    raise AssertionError('publisher did not complete')
            return value

        def worker():
            owner = RecoveryCoordinator()
            try:
                snapshot = initialize(owner, self.root, timed_profile=profile(clock_sampler=sample),
                    market_data_source=source, health_policy=POLICY, empty=True)
                session = private_session(owner)
                before = (records(snapshot.journal_path), session.snapshot(), session.risk,
                          session.paper.event_queue.peek_next())
                with patch.object(fresh, 'evaluate_risk', wraps=evaluate_risk) as risk, \
                     patch.object(fresh, 'run_paper_closed_loop_step', wraps=fresh.run_paper_closed_loop_step) as loop, \
                     patch.object(fresh, 'stream_health', wraps=fresh.stream_health) as stream:
                    result = owner.run_timed_cycle(market_state=timed_market(), risk_control=ControlInputs(False),
                                                   market_events=offered)
                    self.assertIs(type(result), TimedCycleSkipped)
                    self.assertEqual(result.reason, 'HEALTH_VETO')
                    self.assertIs(result.deferred_events, offered)
                    self.assertEqual(before, (records(snapshot.journal_path), session.snapshot(), session.risk,
                                             session.paper.event_queue.peek_next()))
                    risk.assert_called_once()
                    inputs = risk.call_args.args[0]
                    self.assertEqual(inputs.health.stream_health,
                        HealthSignal(HealthState.UNAVAILABLE, 'FEED_NOT_AVAILABLE_AT_CUTOFF'))
                    self.assertEqual(inputs.evaluated_at_ms, 1_000_070)
                    self.assertEqual(stream.call_args.args[1].bid_quantity, original.top[2])
                    self.assertIs(evaluate_risk(inputs, session.risk.risk_config).action, RiskAction.VETO_NEW_ORDERS)
                    loop.assert_not_called()
                    self.assertIs(owner.state, RecoveryState.RUNNING)
                    session.require_operational()
                    self.assertEqual(session.stage, 'IDLE')
                    self.assertFalse((Path(snapshot.journal_path).parent / 'quarantine.json').exists())
                    # At a later cutoff the same published proof becomes usable;
                    # the retained events are reoffered, never backdated.
                    next_result = owner.run_timed_cycle(market_state=replace(timed_market(300), bid_quantity=11.),
                        risk_control=ControlInputs(False), market_events=result.deferred_events)
                    loop.assert_called_once()
                    self.assertIs(next_result.step.decision_result.risk_result.risk_decision.action, RiskAction.ALLOW)
                    self.assertIs(next_result.step.decision_result.risk_result.risk_inputs.health.stream_health.state, HealthState.OK)
                    self.assertEqual(next_result.deferred_events, (offered[1],))
                owner.halt()
                self.assertTrue((Path(snapshot.journal_path).parent / 'clean_halt.json').exists())
                return get_ident()
            finally:
                private_session_cleanup(owner)

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(worker)
            try:
                self.assertTrue(cutoff_observed.wait(10), 'Recovery did not observe D')
                self.assertIs(source.health_book(), original)
                source.clock_sampler = lambda: observation(101)
                send_depth(source, self.feed.client, 106, 108, bids=(('99.95', '11'),))
                drain(source)
                self.assertIsNot(source.health_book(), original)
                self.assertEqual(source.health_book().top[2], 11.)
                self.assertGreater(source.health_book().frame.available_at.monotonic_after_ns,
                                   observation(100).monotonic_before_ns)
            finally:
                published.set()
            self.assertNotEqual(future.result(timeout=30), source._health_thread)


if __name__ == '__main__':
    unittest.main()
