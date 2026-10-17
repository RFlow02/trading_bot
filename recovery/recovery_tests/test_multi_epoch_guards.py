"""Guards named by the frozen mutation list (B0 section 5) that need their own falsifying scenario."""
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

from market_data.market_files.mexc_feed_evidence import ReceiveClock
from recovery.recovery_files.durable_journal import DurableJournal, JournalCompatibilityError, _canonical_payload
from recovery.recovery_files.epoch_journal import TRANSITION
from recovery.recovery_files.state_bridge import RecoveryStateError, restore_owners
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests import epoch_fixture
from recovery.recovery_tests.epoch_fixture import MS, barrier_samples, campaign, candidate, closure, cycle_samples, observation, q0
from recovery.recovery_tests.test_multi_epoch_session import STANDARD, _MultiEpoch
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import timed_market
from risk.risk_files.risk_models import ControlInputs


class GuardTests(_MultiEpoch):
    def test_a_control_record_is_never_ignored_in_a_single_epoch_journal(self):
        owner = self.boot(observation(90), *cycle_samples(100), name="legacy", legacy=True, q0_expires_ms=50_000)
        self.cycle(owner, 100)
        session = private_session(owner)
        session._close()
        last = records(session.path)[-1]
        payload = dict(version=1, session_id=last.session_id, transition_id=f"{last.session_id}:epoch:1")
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("INSERT INTO journal_records (sequence, session_id, record_id, event_type, correlation_id,"
                               " payload_json, schema_version) VALUES (?, ?, ?, ?, ?, ?, 1)",
                               (last.sequence + 1, last.session_id, payload["transition_id"], TRANSITION,
                                payload["transition_id"], _canonical_payload(payload)))
            connection.commit()
        with self.assertRaisesRegex(RecoveryStateError, "unknown control record in a single-epoch session"):
            restore_owners(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        with self.assertRaises(RecoveryStateError):  # the bounded reader refuses it too (its carry differs)
            replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)

    def test_local_time_stays_a0_when_the_successor_anchor_projects_differently(self):
        """Tolerance 10 ms: the successor's own anchor projects local time 5 ms away from A0. Cycles
        after the barrier keep A0 time; a re-anchored session would shift every local timestamp."""
        with patch.dict(epoch_fixture.ASSUMPTIONS, wall_monotonic_tolerance_ns=10 * MS):
            owner = self.boot(*STANDARD)
            for at in (100, 300):
                self.cycle(owner, at)
            value = campaign(335, 350)
            value["anchor"]["wall_ns"] += 5 * MS
            shifted = replace(candidate(value, 10_000), anchor=ReceiveClock(**value["anchor"]))
            self.assertEqual(shifted.local_ms(observation(500)) - q0().local_ms(observation(500)), 5)
            owner.renew_clock_epoch(market_state=timed_market(360), risk_control=ControlInputs(False), candidate=shifted,
                                    campaign=value, closure=closure(352, 354))
            for at in (500, 700, 900):
                self.cycle(owner, at)
        starts = [payload for _, payload in self.payloads(owner, "RECOVERY_CYCLE_STARTED")]
        self.assertEqual([s["epoch_index"] for s in starts], [0, 0, 1, 1, 1])
        self.assertEqual([s["decision_processed_at_ms"] for s in starts],
                         [q0().local_ms(observation(s["decision_clock"]["monotonic_before_ns"] // MS)) for s in starts])

    def test_an_epoch_too_close_to_expiry_skips_instead_of_running_a_cycle(self):
        samples = (observation(90), *cycle_samples(100), *cycle_samples(300), *cycle_samples(500), *cycle_samples(690))
        owner = self.boot(*samples, q0_expires_ms=700)
        for at in (100, 300, 500):
            self.cycle(owner, at)
        before = [row.event_type for row, _ in self.payloads(owner)]
        result = self.cycle(owner, 690)  # D + feedback budget + margin is beyond Q0's expiry
        self.assertEqual(getattr(result, "reason", None), "QUALIFICATION_EXPIRING")
        self.assertEqual([row.event_type for row, _ in self.payloads(owner)], before)

    def test_an_unknown_container_version_is_refused_by_every_reader(self):
        owner = self.standard(name="container")
        session = private_session(owner)
        session._close()
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("PRAGMA user_version = 5")  # same DDL as 4: only the version is unknown
            connection.commit()
        with self.assertRaises((RecoveryStateError, JournalCompatibilityError)):
            replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        with self.assertRaises(JournalCompatibilityError):
            DurableJournal(session.path, indexed=True, epoch_container=True).close()


if __name__ == "__main__":
    import unittest
    unittest.main()
