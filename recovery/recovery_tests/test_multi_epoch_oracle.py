"""Protocol 2.3: an independent Clock oracle (no candidate code) agrees with the candidate replay on every prefix,
and finds every contract violation the candidate refuses (power). Small-trace enumeration (protocol 2): every
crash prefix of a multi-barrier journal has exactly one persistent authority and never a clean succession."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from recovery.recovery_files import fresh_session
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.epoch_journal import TRANSITION
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.state_bridge import RecoveryIncompleteError, RecoveryStateError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests import test_multi_epoch_carry as carry
from recovery.recovery_tests.test_supervised_session import private_session, records
from research.ER05_MULTI_EPOCH_CLOCK.clock_oracle import OracleFinding, interpret


def cut_copy(source, directory, cut):
    path = directory / f"cut-{cut}.sqlite3"
    path.write_bytes(source)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("DELETE FROM journal_records WHERE sequence > ?", (cut,))
        connection.execute("DELETE FROM journal_index WHERE sequence > ?", (cut,))
        connection.commit()
    return path


class OracleTests(carry._Carry):
    def three_barriers(self, name="oracle"):
        arm = carry.G3AcrossBarrierTests.run_arm
        session, _, _ = arm(self, name)
        session._close()
        return session

    def test_oracle_agrees_with_the_candidate_on_every_prefix(self):
        session = self.three_barriers()
        rows = records(session.path)
        _, oracle_states = interpret(session.path, at_records={row.sequence for row in rows})
        source, transitions = Path(session.path).read_bytes(), 0
        for row in rows[1:]:
            path = cut_copy(source, self.domain, row.sequence)
            try:
                replay = replay_journal(path, session.risk.risk_config, verified_genesis=session.genesis,
                                        allow_incomplete=True)
            except RecoveryIncompleteError:
                continue  # before the first checkpoint: no restorable state, nothing to compare
            transitions += row.event_type == TRANSITION
            # The candidate's state is the state after its last checkpoint and any control tail; the oracle's
            # state after the same record is directly comparable when the cut ends on a checkpoint or a barrier.
            if row.event_type in ("RECOVERY_STATE_CHECKPOINT", TRANSITION):
                self.assertEqual(replay.clock, oracle_states[row.sequence], row.sequence)
        self.assertEqual(transitions, 3)

    def tampered(self, kind, nth, mutate):
        self.serial = getattr(self, "serial", 0) + 1
        session = self.three_barriers(f"tamper-{self.serial}")
        row = [row for row in records(session.path) if row.event_type == kind][nth]
        payload = json.loads(row.payload_json)
        mutate(payload)
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?",
                               (_canonical_payload(payload), row.sequence))
            connection.commit()
        return session

    def test_power_the_oracle_finds_what_the_candidate_refuses(self):
        cases = dict(
            successor_expiry=(TRANSITION, 0, lambda p: p["successor"]["qualification"].update(expires_monotonic_ns=1)),
            closure_server=(TRANSITION, 0, lambda p: p["boundary"]["closure"].update(server_time_ms=1)),
            parent_chain=(TRANSITION, 1, lambda p: p.update(previous_chain="00" * 32)),
            skipped_index=(TRANSITION, 1, lambda p: p.update(index=3)),
            missing_proof=("RECOVERY_CYCLE_STARTED", 3, lambda p: p.update(barrier=None)),
            stale_epoch=("RECOVERY_CYCLE_STARTED", 4, lambda p: p.update(epoch_index=0)),
            shifted_local_time=("RECOVERY_CYCLE_STARTED", 5, lambda p: p.update(decision_processed_at_ms=p["decision_processed_at_ms"] + 1)),
            target_beyond_cutoff=("RECOVERY_CYCLE_STARTED", 5, lambda p: p.update(target_exchange_ms=p["target_exchange_ms"] + 1)),
            feedback_epoch=("PAPER_FEEDBACK_OBSERVED", 4, lambda p: p.update(epoch_id="00" * 32)))
        for name, (kind, nth, mutate) in cases.items():
            with self.subTest(name):
                session = self.tampered(kind, nth, mutate)
                with self.assertRaises(OracleFinding):
                    interpret(session.path)
                with self.assertRaises(RecoveryStateError):  # and the candidate refuses it too
                    replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis,
                                   allow_incomplete=True)

    def test_enumerated_crash_prefixes_have_one_authority_and_never_a_clean_successor(self):
        """Every prefix x {barrier proof kept, dropped}: one persistent authority (or an explicit refusal), and a
        domain with that crashed session never admits a successor."""
        session = self.three_barriers("enumerate")
        rows = records(session.path)
        source = Path(session.path).read_bytes()
        first_starts = {}
        for index, row in enumerate(rows):
            if row.event_type == TRANSITION:
                first_starts[rows[index + 1].sequence] = row.sequence
        outcomes = dict(authority=0, refused=0, before_checkpoint=0)
        for row in rows[1:]:
            for drop_proof in (False, True):
                if drop_proof and row.sequence not in first_starts:
                    continue
                path = cut_copy(source, self.domain, row.sequence)
                if drop_proof:  # completion observed but its proof lost: the prefix must not install silently
                    payload = json.loads(row.payload_json)
                    payload["barrier"] = None
                    with closing(sqlite3.connect(path)) as connection:
                        connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?",
                                           (_canonical_payload(payload), row.sequence))
                        connection.commit()
                with self.subTest(cut=row.sequence, drop_proof=drop_proof):
                    try:
                        replay = replay_journal(path, session.risk.risk_config, verified_genesis=session.genesis,
                                                allow_incomplete=True)
                    except RecoveryIncompleteError:
                        outcomes["before_checkpoint"] += 1
                        continue
                    except RecoveryStateError:
                        self.assertTrue(drop_proof)
                        with self.assertRaises(OracleFinding):
                            interpret(path)
                        outcomes["refused"] += 1
                        continue
                    self.assertFalse(drop_proof)
                    state, _ = interpret(path)
                    self.assertEqual(replay.clock["active_index"], state["active_index"])
                    self.assertEqual(replay.clock["active_epoch_id"], state["active_epoch_id"])
                    outcomes["authority"] += 1
        self.assertEqual(outcomes["refused"], 3)
        self.assertGreater(outcomes["authority"], 30)
        with self.assertRaisesRegex(FreshSessionError, "quarantined or unresolved"):
            fresh_session._verify_previous(Path(session.path).parent.parent, session.risk.risk_config,
                                           session.accounting, session.fixed["fee_schedule"])


if __name__ == "__main__":
    import unittest
    unittest.main()
