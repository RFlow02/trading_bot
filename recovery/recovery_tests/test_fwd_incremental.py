"""Differential checks for the opt-in FWD verified acceleration path."""
from dataclasses import replace
from contextlib import closing
import json
import sqlite3
from unittest.mock import patch

from integration.integration_tests.test_risk_paper_closed_loop import fill_events
from recovery.recovery_files import state_bridge as bridge
from recovery.recovery_files.durable_journal import JournalIntegrityError
from recovery.recovery_files.history_inspection import inspect_verified_prefix, inspect_recovery_history
from recovery.recovery_tests import test_state_bridge as legacy
from recovery.recovery_tests import test_supervised_session as sessions
from recovery.recovery_tests.test_supervised_session import private_session, cycle, initialize


class IncrementalBridgeTests(legacy.StateBridgeTests):
    """All inherited frozen state, corruption, duplicate and crash trajectories."""
    def setUp(self):
        super().setUp()
        self.journal.enable_verified_prefix()


class IncrementalSessionTests(sessions.SupervisedSessionTests):
    """Repeat the full fresh-session fault and ownership acceptance on FWD mode."""
    def boot(self, **changes):
        return initialize(self.owner, self.root, incremental_recovery=True, **changes)

    def test_incremental_inspection_is_identical_to_independent_full_replay(self):
        self.boot()
        for index in range(12):
            cycle(self.owner, 1000+70*index, 1070+70*index, events=fill_events() if index == 0 else ())
            session = private_session(self.owner)
            full = inspect_recovery_history(session.path, session.risk.risk_config, verified_genesis=session.genesis)
            fast = inspect_verified_prefix(session.journal, session.risk.risk_config, verified_genesis=session.genesis)
            self.assertEqual(full, fast)

    def test_mutating_acceleration_owners_is_detected(self):
        self.boot()
        cycle(self.owner)
        session = private_session(self.owner)
        restored = session.journal._verified_prefix.restore[0]
        restored.id_generator.next_sequence += 1
        with self.assertRaises(bridge.RecoveryStateError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()

    def test_external_prefix_mutation_is_fail_stop(self):
        self.boot()
        cycle(self.owner)
        session = private_session(self.owner)
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_records SET payload_json='{}' WHERE sequence=2")
            connection.commit()
        with self.assertRaises(JournalIntegrityError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()

    def test_same_connection_bypass_mutation_is_fail_stop(self):
        self.boot()
        cycle(self.owner)
        session = private_session(self.owner)
        session.journal._connection.execute("UPDATE journal_records SET payload_json='{}' WHERE sequence=2")
        with self.assertRaises(JournalIntegrityError):
            cycle(self.owner, 1070, 1140)
        self.assert_quarantined()

    def test_acceleration_witness_must_match_durable_checkpoint(self):
        self.boot()
        cycle(self.owner)
        session=private_session(self.owner)
        previous,cycles,audit_count,witness=session.journal._verified_prefix.restore
        session.journal._verified_prefix.restore=(previous,cycles,audit_count,'0'*64)
        with self.assertRaises(bridge.RecoveryStateError):
            cycle(self.owner,1070,1140)
        self.assert_quarantined()

    def test_prefix_budget_fail_stop_happens_before_the_next_durable_append(self):
        self.boot()
        session=private_session(self.owner)
        session.journal._verified_prefix.MAX_PAYLOAD_BYTES=1
        with self.assertRaises(JournalIntegrityError):
            cycle(self.owner)
        self.assert_quarantined()
