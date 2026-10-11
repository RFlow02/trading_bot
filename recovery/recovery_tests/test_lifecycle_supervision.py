"""D1.3.5: real Paper/OMS/Accounting, native Risk and real SQLite; no live I/O."""
import asyncio
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_tests.test_causal_clock import observation, qualification, MS
from integration.integration_tests.test_risk_paper_closed_loop import fill_events
from market_data.market_tests.test_mexc_scoped_recovery import make_owner
from oms.oms_files.execution_response import ExecutionResponseType as Response
from oms.oms_files.order_models import OrderStatus
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.durable_journal import JournalStorageError
from recovery.recovery_files.fresh_session import FreshSessionError, TimedCycleSkipped
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryGateError, RecoveryState
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, initialize as timed_initialize
from recovery.recovery_tests.test_supervised_session import initialize, cycle, private_session, records
from recovery.recovery_tests.test_timed_session import profile, cycle_samples, timed_market
from risk.risk_files.risk_models import ControlInputs, HealthState, LatchPhase, RiskAction


class LifecycleSupervisionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='stark-d135-')
        self.addCleanup(temporary.cleanup)
        self.domain = Path(temporary.name)
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)

    def owner(self, name):
        owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        return owner, self.domain / name

    def timed(self, name, *decisions, empty=False, expiry=100000):
        owner, root = self.owner(name)
        values = tuple(sample for at in decisions for sample in cycle_samples(at))
        snapshot = timed_initialize(owner, root, timed_profile=profile(*values,
            qualification=qualification(expires_monotonic_ns=expiry*MS)),
            market_data_source=self.feed.driver, health_policy=POLICY, empty=empty)
        return owner, root, snapshot

    def run_timed(self, owner, at, kill=False):
        return owner.run_timed_cycle(market_state=timed_market(at), risk_control=ControlInputs(kill))

    def marker(self, owner):
        snapshot = owner.session_snapshot
        directory = Path(snapshot.journal_path).parent
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertFalse(directory.joinpath('clean_halt.json').exists())
        self.assertTrue(snapshot.paper_failed)
        marker = json.loads(directory.joinpath('quarantine.json').read_text())
        if 'session_snapshot' in marker:
            self.assertEqual(marker['session_snapshot']['state_json'], snapshot.state_json)
            self.assertEqual(len(marker['session_snapshot']['paper_orders']), len(snapshot.paper_orders))
            self.assertEqual(len(marker['session_snapshot']['execution_responses']), len(snapshot.execution_responses))
        with self.assertRaises(RecoveryGateError):
            self.run_timed(owner, 600)
        return marker

    def test_both_clock_skips_with_and_without_orders_never_ignore_manual_control(self):
        for reason in ('NO_ADVANCE', 'QUALIFICATION_EXPIRING'):
            for active in (False, True):
                for kill in (False, True):
                    with self.subTest(reason=reason, active=active, kill=kill):
                        owner, root, snap = self.timed(f'{reason}-{active}-{kill}', 100, 300, 450,
                            empty=not active, expiry=500 if reason == 'QUALIFICATION_EXPIRING' else 100000)
                        self.run_timed(owner, 100)
                        self.run_timed(owner, 300)
                        session = private_session(owner)
                        self.assertEqual(bool(session.store.active_orders('ETH/USDT')), active)
                        if active:
                            self.assertTrue(all(o.status is OrderStatus.OPEN for o in session.store.active_orders('ETH/USDT')))
                        if reason == 'NO_ADVANCE':
                            # Inject a completeness bound that cannot move F; use
                            # the genuine skip arithmetic, without fake Clock times.
                            session.timed_profile = replace(session.timed_profile, publication_delay_ms=2000)
                        before = (records(snap.journal_path), session.paper.current_time_ms,
                                  session.paper.orders_snapshot(), session.paper.execution_responses_snapshot())
                        prior = session.risk
                        with patch.object(session, '_cycle') as execution:
                            if kill:
                                with self.assertRaisesRegex(FreshSessionError, 'manual stop during Clock skip: '+reason) as caught:
                                    self.run_timed(owner, 450, True)
                                decision = caught.exception.risk_decision
                                self.assertIs(decision.action, RiskAction.HARD_STOP)
                                self.assertIs(decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)
                                self.assertEqual(decision.evaluated_at_ms, session.timed_profile.qualification.local_ms(observation(450)))
                                self.assertEqual(session.risk, replace(prior, latch=decision.next_latch))
                                health = caught.exception.risk_inputs.health
                                self.assertTrue(all(s.state is HealthState.UNAVAILABLE for s in
                                    (health.stream_health, health.reconciliation, health.exchange_clock_skew)))
                                marker = self.marker(owner)
                                self.assertTrue(marker['manual_stop_requested'])
                                self.assertEqual(marker['risk_decision'], fresh._risk(decision))
                                with self.assertRaises(FreshSessionError):
                                    timed_initialize(RecoveryCoordinator(), root, timed_profile=profile(*cycle_samples(100)),
                                        market_data_source=self.feed.driver, health_policy=POLICY, empty=True)
                            else:
                                result = self.run_timed(owner, 450)
                                self.assertIs(type(result), TimedCycleSkipped)
                                self.assertEqual(result.reason, reason)
                                self.assertEqual(session.risk, prior)
                                self.assertIs(owner.state, RecoveryState.RUNNING)
                            execution.assert_not_called()
                        self.assertEqual(before, (records(snap.journal_path), session.paper.current_time_ms,
                            session.paper.orders_snapshot(), session.paper.execution_responses_snapshot()))

    def test_expired_exchange_interval_uses_only_coherent_local_observation_to_stop(self):
        owner, _, _ = self.timed('expired', 100, 300, 600, expiry=500)
        self.run_timed(owner, 100)
        self.run_timed(owner, 300)
        with self.assertRaises(ValueError):
            private_session(owner).timed_profile.qualification.exchange_interval(600*MS)
        with self.assertRaises(FreshSessionError) as caught:
            self.run_timed(owner, 600, True)
        self.assertEqual(caught.exception.risk_decision.evaluated_at_ms, 1_000_570)
        self.assertTrue(self.marker(owner)['manual_stop_requested'])

    def test_unavailable_or_incoherent_local_clock_records_intent_without_inventing_latch(self):
        for kind in ('missing', 'incoherent'):
            with self.subTest(kind=kind):
                owner, _, _ = self.timed(kind, 100, 300, 450, expiry=500)
                self.run_timed(owner, 100)
                self.run_timed(owner, 300)
                session, error = private_session(owner), RuntimeError('original sampler failure')
                prior = session.risk
                samples = iter((observation(449), replace(observation(450), wall_ns=observation(450).wall_ns+MS)))
                def sample():
                    if kind == 'missing':
                        raise error
                    return next(samples)
                session.timed_profile = replace(session.timed_profile, clock_sampler=sample)
                with self.assertRaises(RuntimeError) as caught:
                    self.run_timed(owner, 450, True)
                if kind == 'missing':
                    self.assertIs(caught.exception, error)
                self.assertEqual(session.risk, prior)
                marker = self.marker(owner)
                self.assertTrue(marker['manual_stop_requested'])
                self.assertNotIn('risk_decision', marker)

    def test_feed_failure_with_resting_orders_is_terminal_without_emergency_cancel(self):
        owner, _, snap = self.timed('feed', 100, 300, 450)
        self.run_timed(owner, 100)
        self.run_timed(owner, 300)
        session = private_session(owner)
        before = (records(snap.journal_path), session.paper.orders_snapshot(), session.paper.current_time_ms)
        self.feed.driver._context_transport_healthy = False
        with self.assertRaises(FreshSessionError):
            self.run_timed(owner, 450)
        marker = self.marker(owner)
        self.assertEqual(before, (records(snap.journal_path), session.paper.orders_snapshot(), session.paper.current_time_ms))
        self.assertEqual(marker['risk_decision']['action'], 'VETO_NEW_ORDERS')
        self.assertTrue(json.loads(marker['session_snapshot']['state_json'])['orders'])

    def test_timed_hard_stop_routes_only_normal_cancel_and_retains_unconfirmed_pending(self):
        owner, _, _ = self.timed('pending-cancel', 100, 300, 450)
        self.run_timed(owner, 100)
        self.run_timed(owner, 300)
        result = self.run_timed(owner, 450, True)
        decision = result.step.decision_result
        self.assertTrue(decision.oms_result.prepared_commands)
        self.assertTrue(all(p.command.command_type.value == 'CANCEL' for p in decision.oms_result.prepared_commands))
        session = private_session(owner)
        self.assertTrue(all(o.cancel_pending for o in session.store.active_orders('ETH/USDT')))
        self.assertFalse(any(r.response_type is Response.CANCEL_CONFIRMED for r in result.step.feedback_result.remapped_responses))
        marker = self.marker(owner)
        self.assertTrue(marker['paper_events_pending'])
        self.assertEqual(marker['risk_decision'], fresh._risk(decision.risk_result.risk_decision))
        self.assertIs(session.risk.latch.phase, LatchPhase.HARD_STOP_CANCELLING)

    def test_pending_new_waits_for_ack_and_is_not_falsely_cancelled_on_stop(self):
        owner, _, _ = self.timed('pending-new', 100, 140)
        self.run_timed(owner, 100)
        result = self.run_timed(owner, 140, True)
        self.assertEqual(result.step.decision_result.oms_result.prepared_commands, ())
        self.assertTrue(all(o.status is OrderStatus.PENDING_NEW for o in private_session(owner).store.active_orders('ETH/USDT')))
        self.assertTrue(self.marker(owner)['paper_events_pending'])

    def test_partial_fill_and_fill_cancel_race_preserve_actual_feedback_and_accounting(self):
        for full in (False, True):
            with self.subTest(full=full):
                owner, root = self.owner(f'race-{full}')
                initialize(owner, root)
                cycle(owner)
                session = private_session(owner)
                quantity = session.store.active_orders('BTC/USDT')[0].original_quantity if full else 0.4
                result = cycle(owner, 1070, 1130, kill=True, events=fill_events(quantity=quantity, at=1115))
                responses = result.feedback_result.remapped_responses
                self.assertEqual(sum(r.response_type is Response.FILL_RECEIVED for r in responses), 1)
                self.assertTrue(any(r.response_type is (Response.CANCEL_REJECTED if full else Response.CANCEL_CONFIRMED)
                                    for r in responses))
                self.assertEqual(session.accounting.base_quantity, Decimal(str(quantity)))
                self.assertEqual(len(session.fills), 1)
                self.assertFalse(session.store.active_orders('BTC/USDT'))
                marker = self.marker(owner)
                self.assertEqual(json.loads(marker['session_snapshot']['state_json'])['accounting']['base_quantity'], str(quantity))

    def test_residual_inventory_after_normal_cancel_denies_clean_halt(self):
        owner, root = self.owner('inventory')
        initialize(owner, root)
        cycle(owner, events=fill_events())
        cycle(owner, 1070, 1130)
        session = private_session(owner)
        self.assertFalse(session.store.active_orders('BTC/USDT'))
        self.assertEqual(session.accounting.base_quantity, Decimal('0.4'))
        with self.assertRaises(FreshSessionError):
            owner.halt()
        self.assertEqual(self.marker(owner)['reason'], 'HALT_NOT_CLEAN')

    def test_hard_stop_decision_survives_before_and_after_persistence_faults(self):
        for boundary in ('OMS_PREPARED_BATCH', 'PAPER_FEEDBACK_OBSERVED', 'RECOVERY_STATE_CHECKPOINT'):
            for after in (False, True):
                with self.subTest(boundary=boundary, after=after):
                    owner, root = self.owner(f'{boundary}-{after}')
                    initialize(owner, root)
                    cycle(owner)
                    session = private_session(owner)
                    original, error = session.journal.append, JournalStorageError('injected persistence failure')
                    def append(*args, **kwargs):
                        if kwargs['event_type'] == boundary:
                            if after:
                                original(*args, **kwargs)
                            raise error
                        return original(*args, **kwargs)
                    with patch.object(session.journal, 'append', side_effect=append):
                        with self.assertRaises(JournalStorageError) as caught:
                            cycle(owner, 1070, 1130, kill=True, events=fill_events(at=1115))
                    self.assertIs(caught.exception, error)
                    self.assertIs(session.risk.latch.phase, LatchPhase.HARD_STOP_CANCELLING)
                    marker = self.marker(owner)
                    self.assertEqual(marker['risk_decision'], fresh._risk(error.risk_decision))
                    self.assertTrue(marker['manual_stop_requested'])
                    ledger = [r for r in session.paper.execution_responses_snapshot() if r.response_type is Response.FILL_RECEIVED]
                    self.assertEqual(len(ledger), 0 if boundary == 'OMS_PREPARED_BATCH' else 1)
                    self.assertEqual(len(session.fills), 1 if boundary == 'RECOVERY_STATE_CHECKPOINT' else 0)
                    self.assertEqual(session.accounting.base_quantity, Decimal('0.4') if boundary == 'RECOVERY_STATE_CHECKPOINT' else Decimal('0'))
                    self.assertEqual(sum(r['response_type'] == 'FILL_RECEIVED' for r in marker['session_snapshot']['execution_responses']), len(ledger))
                    with self.assertRaises(FreshSessionError):
                        initialize(RecoveryCoordinator(), root)

    def test_snapshot_failure_does_not_prevent_essential_stop_marker(self):
        owner, _, _ = self.timed('diagnostic-fault', 100, 300, 450, expiry=500)
        self.run_timed(owner, 100)
        self.run_timed(owner, 300)
        with patch.object(private_session(owner), 'snapshot', side_effect=ValueError('unavailable diagnostic')):
            with self.assertRaises(FreshSessionError):
                self.run_timed(owner, 450, True)
        marker = self.marker(owner)
        self.assertEqual(marker['snapshot_unavailable'], 'ValueError')
        self.assertTrue(marker['manual_stop_requested'])
        self.assertEqual(marker['risk_decision']['action'], 'HARD_STOP')

    def test_flat_timed_shutdown_has_real_clean_certificate_and_releases_lease(self):
        owner, root, snap = self.timed('flat', 100, empty=True)
        self.run_timed(owner, 100)
        owner.halt()
        self.assertTrue(Path(snap.journal_path).parent.joinpath('clean_halt.json').exists())
        self.assertIsNone(private_session(owner).lease._descriptor)
        successor, _ = self.owner('unused')
        timed_initialize(successor, root, timed_profile=profile(*cycle_samples(100)),
            market_data_source=self.feed.driver, health_policy=POLICY, empty=True)
        successor.halt()

    def test_marker_write_failure_keeps_terminal_state_and_blocks_restart(self):
        owner, root, snap = self.timed('marker-storage-fault', 100, 300, 450, expiry=500)
        self.run_timed(owner, 100)
        self.run_timed(owner, 300)
        with patch.object(fresh, '_save_new', side_effect=OSError('injected marker storage failure')):
            with self.assertRaisesRegex(FreshSessionError, 'manual stop during Clock skip'):
                self.run_timed(owner, 450, True)
        self.assertIs(owner.state, RecoveryState.HALTED)
        self.assertIs(private_session(owner).risk.latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        directory = Path(snap.journal_path).parent
        self.assertFalse(directory.joinpath('clean_halt.json').exists())
        self.assertFalse(directory.joinpath('quarantine.json').exists())
        with self.assertRaises(FreshSessionError):
            timed_initialize(RecoveryCoordinator(), root, timed_profile=profile(*cycle_samples(100)),
                market_data_source=self.feed.driver, health_policy=POLICY, empty=True)

    def test_supervisor_shutdown_awaits_tasks_and_closes_clients_without_reseed(self):
        async def run():
            supervisor, _ = make_owner()
            await supervisor.start()
            await supervisor.wait_active()
            tasks = [t for stream in supervisor.streams.values() for t in stream['tasks']]
            maintenance, exchange = supervisor._maintenance_task, supervisor.exchange
            await supervisor.close()
            self.assertTrue(all(t.done() for t in tasks))
            self.assertTrue(maintenance.done())
            self.assertTrue(exchange.fake_client.closed())
            self.assertEqual(supervisor.streams, {})
            self.assertNotIn(supervisor._transition, supervisor.book_supervisor.listeners)
            self.assertEqual(len(supervisor.contexts), 1)
            self.assertEqual(supervisor.recovery_history, [])
            await supervisor.close()
        asyncio.run(run())
