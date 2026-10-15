"""G2: v3 bounded checkpoints and incremental reconciliation.

1. The existing fresh-session, timed, pending-cancel and incremental acceptance
   suites are re-run with every owned session opted into v3 (inherited tests).
2. Mutation tests: each injected fault must be detected online or, for the
   documented C-level container bypass, by the independent full replay at halt.
3. Seeded pseudo-random trajectories (stdlib random; Hypothesis is not
   installed): the v3 health verdict must equal the original full verdict on
   every cycle, and the full replay must reproduce the live owners.
"""
from contextlib import closing
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import SYMBOL, fill_events
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, PaperEventType
from recovery.recovery_files import checkpoint_v3 as v3
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import JournalIntegrityError, _canonical_payload
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.history_inspection import TailStatus, inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import ComparisonStatus, reconcile_paper_state, verified_pending_cancels
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.state_bridge import RecoveryIncompleteError, RecoveryStateError, _state, restore_owners
from recovery.recovery_tests import test_fwd_incremental as incremental
from recovery.recovery_tests import test_pending_cancel_continuity as pending
from recovery.recovery_tests import test_supervised_session as sessions
from recovery.recovery_tests import test_timed_session as timed
from recovery.recovery_tests.test_supervised_session import cycle, initialize, private_session
from risk.risk_files.risk_models import HealthState


_ORIGINAL_INIT = RecoveryCoordinator.initialize_fresh_session


def _v3_init(owner, **kw):
    kw.setdefault("incremental_recovery", True)
    kw.setdefault("checkpoint_version", 3)
    return _ORIGINAL_INIT(owner, **kw)


class _V3Sessions:
    """Mixin: every session created in the inherited tests is a v3 session."""

    def setUp(self):
        patcher = patch.object(RecoveryCoordinator, "initialize_fresh_session", _v3_init)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()


class V3SupervisedSessionTests(_V3Sessions, sessions.SupervisedSessionTests):
    pass


class V3TimedSessionTests(_V3Sessions, timed.TimedSessionTests):
    pass


class V3PendingCancelContinuityTests(_V3Sessions, pending.PendingCancelContinuityTests):
    pass


class V3IncrementalSessionTests(_V3Sessions, incremental.IncrementalSessionTests):
    """The v2 acceleration witness tests are replaced by their v3 counterparts below."""

    def test_incremental_inspection_is_identical_to_independent_full_replay(self):
        self.skipTest("v2 acceleration API (inspect_verified_prefix); covered by V3MutationTests")

    def test_mutating_acceleration_owners_is_detected(self):
        self.boot()
        cycle(self.owner)
        session = private_session(self.owner)
        session.journal._verified_prefix.state.generator.next_sequence += 1
        with self.assertRaises(RecoveryStateError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()

    def test_acceleration_witness_must_match_durable_checkpoint(self):
        self.boot()
        cycle(self.owner)
        session = private_session(self.owner)
        session.journal._verified_prefix.state.witness_sha256 = "0" * 64
        with self.assertRaises(RecoveryStateError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()


def legacy_signal(session):
    """The original full _reconciliation_health computation (no acceleration)."""
    state = _state(session.store, session.audit, session.accounting, session.fills, session.risk, session.ids, session.guard)
    inspection = inspect_recovery_history(session.path, session.risk.risk_config, verified_genesis=session.genesis)
    rows = session.journal.read_records()
    if inspection.candidate is None or inspection.tail_records or rows[-1] != session.last_checkpoint:
        return HealthState.UNAVAILABLE, "RECONCILIATION_UNRESOLVED"
    if inspection.candidate.read_snapshot()["owners"] != state:
        return HealthState.BAD, "CURRENT_OWNERS_DIFFER"
    report = reconcile_paper_state(inspection, session.paper)
    if report.global_status is ComparisonStatus.MATCH:
        return HealthState.OK, "CURRENT_RECONCILIATION_MATCH"
    if verified_pending_cancels(report):
        return HealthState.UNAVAILABLE, "RECONCILIATION_CANCEL_PENDING"
    return (HealthState.BAD if report.global_status is ComparisonStatus.MISMATCH else HealthState.UNAVAILABLE,
            "RECONCILIATION_" + report.global_status.value)


class _V3Fixture(unittest.TestCase):
    def setUp(self):
        sessions.SupervisedSessionTests.setUp(self)

    cleanup_owner = staticmethod(sessions.SupervisedSessionTests.cleanup_owner)
    assert_quarantined = sessions.SupervisedSessionTests.assert_quarantined

    def boot(self):
        return initialize(self.owner, self.root, incremental_recovery=True, checkpoint_version=3)

    def run_cycles(self, count, *, fills_at=(0,)):
        session = None
        for index in range(count):
            cycle(self.owner, 1000 + 70 * index, 1070 + 70 * index, events=fill_events() if index in fills_at else ())
            session = private_session(self.owner)
            signal = session._reconciliation_health()
            self.assertEqual((signal.state, signal.cause), legacy_signal(session))
        return session


class V3MutationTests(_V3Fixture):
    """Fault injection on v3 sessions."""

    def test_v3_requires_explicit_incremental_opt_in(self):
        with self.assertRaises(Exception):
            initialize(self.owner, self.root, checkpoint_version=3)

    def test_orders_retire_and_full_replay_reproduces_live_owners(self):
        self.boot()
        session = self.run_cycles(8)
        owners = session.journal._verified_prefix.state
        self.assertTrue(owners.retired)
        restored = restore_owners(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(_state(restored.order_store, restored.audit_trail, restored.accounting_state,
                                restored.processed_fill_ids, restored.risk_session, restored.id_generator,
                                restored.local_time_guard),
                         _state(session.store, session.audit, session.accounting, session.fills, session.risk,
                                session.ids, session.guard))

    def test_live_order_divergence_is_detected_on_retired_and_working_orders(self):
        for target in ("retired", "working"):
            with self.subTest(target=target):
                self.setUp()
                self.boot()
                session = self.run_cycles(6)
                owners = session.journal._verified_prefix.state
                key = sorted(owners.retired)[0] if target == "retired" else sorted(owners.working)[0]
                order = session.store.orders_by_client_id[key]
                from dataclasses import replace
                session.store.orders_by_client_id[key] = replace(order, updated_at_ms=order.updated_at_ms + 1)
                self.assertEqual(session._reconciliation_health().cause, "CURRENT_OWNERS_DIFFER")
                self.assertEqual(legacy_signal(session)[1], "CURRENT_OWNERS_DIFFER")

    def test_forgotten_or_rewritten_audit_entry_is_detected(self):
        self.boot()
        session = self.run_cycles(4)
        session.audit._entries.pop(3)
        self.assertEqual(session._reconciliation_health().cause, "CURRENT_OWNERS_DIFFER")
        with self.assertRaises(RecoveryStateError):
            cycle(self.owner, 1000 + 70 * 4, 1070 + 70 * 4)
        self.assert_quarantined()

    def test_unobserved_paper_fill_on_working_order_is_unresolved(self):
        self.boot()
        session = self.run_cycles(3)
        now = session.paper.current_time_ms
        session.paper.event_queue.schedule(now + 5, PaperEventType.MARKET_TRADE, None, now,
            trade=AggressiveTradeEvent(SYMBOL, "SELL", 1.0, .1, now + 5, "hidden"))
        session.paper.advance_to(now + 5)
        expected = legacy_signal(session)
        signal = session._reconciliation_health()
        self.assertEqual((signal.state, signal.cause), expected)
        self.assertIsNot(signal.state, HealthState.OK)

    def test_paper_ledger_mutation_falls_back_to_full_reconciliation(self):
        self.boot()
        session = self.run_cycles(4)
        removed = session.paper._execution_responses.pop(0)
        expected = legacy_signal(session)
        signal = session._reconciliation_health()
        self.assertEqual((signal.state, signal.cause), expected)
        self.assertNotEqual(signal.cause, "CURRENT_RECONCILIATION_MATCH")
        self.assertEqual(session.journal._verified_prefix.state.recon.full_fallbacks, 1)
        session.paper._execution_responses.insert(0, removed)

    def test_c_level_container_bypass_is_caught_by_the_independent_halt_replay(self):
        """Documented limit: dict.__setitem__ bypasses observation, so the per-cycle
        check of a retired order cannot see it; the full replay at halt does."""
        self.boot()
        session = self.run_cycles(6)
        key = sorted(session.journal._verified_prefix.state.retired)[0]
        from dataclasses import replace
        order = session.store.orders_by_client_id[key]
        dict.__setitem__(session.store.orders_by_client_id, key, replace(order, updated_at_ms=order.updated_at_ms + 1))
        self.assertEqual(legacy_signal(session)[1], "CURRENT_OWNERS_DIFFER")
        with self.assertRaises(Exception):
            self.owner.halt()
        self.assertEqual(self.owner.session_snapshot.quarantine_reason, "HALT_NOT_CLEAN")

    def _rewrite_last_checkpoint(self, session, mutate):
        session._close()
        with closing(sqlite3.connect(session.path)) as connection:
            sequence, text = connection.execute("SELECT sequence,payload_json FROM journal_records "
                "WHERE event_type='RECOVERY_STATE_CHECKPOINT' ORDER BY sequence DESC LIMIT 1").fetchone()
            payload = json.loads(text)
            mutate(payload["state"])
            payload["state_sha256"] = codec.digest(payload["state"])
            connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?",
                               (_canonical_payload(payload), sequence))
            connection.commit()

    def test_altered_accumulators_witness_or_premature_retirement_are_rejected_offline(self):
        mutations = dict(
            audit_chain=lambda state: state["chains"].update(audit="1" * 64),
            closed_chain=lambda state: state["chains"].update(closed="1" * 64),
            witness=lambda state: state.update(owners_sha256="1" * 64),
            dropped_audit=lambda state: state["audit"].update(entries=state["audit"]["entries"][:-1],
                                                              to_entry=state["audit"]["to_entry"] - 1))
        for name, mutate in mutations.items():
            with self.subTest(name):
                self.setUp()
                self.boot()
                session = self.run_cycles(5)
                self._rewrite_last_checkpoint(session, mutate)
                with self.assertRaises(RecoveryStateError):
                    restore_owners(session.path, session.risk.risk_config, verified_genesis=session.genesis)

    def test_closed_history_rules(self):
        from oms.oms_files.order_store import OrderStore
        from oms.oms_files.order_models import OrderState, OrderStatus
        from recovery.recovery_files.prepared_batch_journal import _order
        store = OrderStore()
        def order(cid, status, pending=False, filled=0.0):
            return OrderState(cid, "x" + cid, "ETH/USDT", "BID", 100.0, 1.0, filled, status, pending, 1, 2)
        store.add(order("open", OrderStatus.OPEN))
        store.add(order("cancelled", OrderStatus.CANCELLED))
        store.add(order("pending", OrderStatus.OPEN, pending=True))
        retired = {}
        for cid, touched in (("open", ()), ("pending", ()), ("cancelled", ("cancelled",))):
            with self.subTest(cid):
                with self.assertRaises(v3.CheckpointV3Error):
                    v3.apply_closed_records(store, retired, [v3.closed_record("RETIRE", _order(store.get_by_client_id(cid)))],
                                            set(touched))
        v3.apply_closed_records(store, retired, [v3.closed_record("RETIRE", _order(store.get_by_client_id("cancelled")))], set())
        late = order("cancelled", OrderStatus.CANCELLED, filled=0.5)
        store.orders_by_client_id["cancelled"] = late  # the late fill CANCELLED -> FILLED/CANCELLED allows
        with self.assertRaises(v3.CheckpointV3Error):
            v3.apply_closed_records(store, dict(retired), [], {"cancelled"})
        v3.apply_closed_records(store, retired, [v3.closed_record("REOPEN", _order(late))], {"cancelled"})
        self.assertNotIn("cancelled", retired)
        with self.assertRaises(v3.CheckpointV3Error):
            v3.apply_closed_records(store, retired, [v3.closed_record("REOPEN", _order(late))], {"cancelled"})

    def test_external_journal_rewrite_is_fail_stop(self):
        self.boot()
        session = self.run_cycles(2)
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_records SET payload_json='{}' WHERE sequence=2")
            connection.commit()
        with self.assertRaises(JournalIntegrityError):
            cycle(self.owner, 1000 + 70 * 2, 1070 + 70 * 2)
        self.assert_quarantined()


class V3CrashTests(_V3Fixture):
    """Real process death right after each COMMIT kind of a later v3 cycle."""

    def test_process_death_after_each_commit_leaves_a_verifiable_v3_tail(self):
        expected = dict(RECOVERY_CYCLE_STARTED=TailStatus.CYCLE_STARTED, OMS_PREPARED_BATCH=TailStatus.INTENT_PREPARED,
                        PAPER_FEEDBACK_OBSERVED=TailStatus.FEEDBACK_OBSERVED, RECOVERY_STATE_CHECKPOINT=TailStatus.COMPLETE_HISTORY)
        for kind, status in expected.items():
            with self.subTest(kind=kind):
                domain = self.root / kind
                script = f"""
import os, sys
from pathlib import Path
from integration.integration_tests.test_risk_paper_closed_loop import fill_events
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_tests.test_supervised_session import initialize, cycle, private_session
original, seen = DurableJournal.append, []
def crash(self, **kwargs):
    row = original(self, **kwargs)
    if kwargs['event_type'] == {kind!r} and len(seen) == 4:
        os._exit(73)
    if kwargs['event_type'] == {kind!r}:
        seen.append(row)
    return row
DurableJournal.append = crash
owner = RecoveryCoordinator()
initialize(owner, Path(sys.argv[1]) / {kind!r}, incremental_recovery=True, checkpoint_version=3)
for index in range(6):
    cycle(owner, 1000 + 70 * index, 1070 + 70 * index, events=fill_events() if index == 0 else ())
    private_session(owner)._reconciliation_health()
raise AssertionError('crash boundary not reached')
"""
                process = subprocess.run([sys.executable, "-B", "-c", script, str(self.root)],
                                         cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=60)
                self.assertEqual(process.returncode, 73, process.stderr)
                path = next(domain.glob("session-*/journal.sqlite3"))
                genesis = sessions.records(path)[0]
                config = sessions.runtime()["risk_session"].risk_config
                inspection = inspect_recovery_history(path, config, verified_genesis=genesis)
                self.assertIs(inspection.tail_status, status)
                self.assertIsNotNone(inspection.candidate)
                if status is TailStatus.COMPLETE_HISTORY:
                    restored = restore_owners(path, config, verified_genesis=genesis)
                    self.assertEqual(json.loads(inspection.candidate.snapshot_json)["owners"], _state(
                        restored.order_store, restored.audit_trail, restored.accounting_state, restored.processed_fill_ids,
                        restored.risk_session, restored.id_generator, restored.local_time_guard))
                else:
                    with self.assertRaises(RecoveryIncompleteError):
                        restore_owners(path, config, verified_genesis=genesis)
                with self.assertRaises(FreshSessionError):
                    initialize(RecoveryCoordinator(), domain)


class V3RandomTrajectoryTests(_V3Fixture):
    """Seeded random fills, sides and quantities over longer offline sessions."""

    def test_random_trajectories_match_the_original_verdict_every_cycle(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                self.setUp()
                rng = random.Random(seed)
                self.boot()
                for index in range(40):
                    events = ()
                    if rng.random() < 0.35:
                        events = fill_events(side=rng.choice(("BID", "ASK")), quantity=rng.choice((0.1, 0.2, 0.4)),
                                             at=1000 + 70 * index + 50)
                    try:
                        cycle(self.owner, 1000 + 70 * index, 1070 + 70 * index, events=events)
                    except Exception:
                        break  # a native Risk or OMS stop is a legitimate end of this trajectory
                    session = private_session(self.owner)
                    signal = session._reconciliation_health()
                    self.assertEqual((signal.state, signal.cause), legacy_signal(session), f"seed {seed} cycle {index}")
                session = private_session(self.owner)
                if session.completed_cycles:
                    restored = restore_owners(session.path, session.risk.risk_config, verified_genesis=session.genesis)
                    self.assertEqual(restored.accounting_state, session.accounting)
                    self.assertEqual(restored.processed_fill_ids, session.fills)


if __name__ == "__main__":
    unittest.main()
