"""Integration: multi-epoch Clock (D-MEC) x progressive halt verification (D-LR-9) x pending-CANCEL (G3).

The progressive verifier must replay barriers exactly as the one-shot replay does
(carry check, control tail, seal V2, Clock chain), so a progressive halt certifies
byte-identically to a full-replay halt, through any number of epochs; a verified
barrier changed afterwards must refuse the certificate; a crash leaves nothing
certifiable; and G3 continuity across a barrier is unchanged by verification.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

from recovery.recovery_files import fresh_session
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.epoch_journal import TRANSITION
from recovery.recovery_files.journal_seal import SEAL_SCHEMA_V2
from recovery.recovery_files.streaming_replay import StreamingVerifier, replay_journal
from recovery.recovery_files.trial_contract import OpeningWindow
from recovery.recovery_tests.epoch_fixture import barrier_samples, campaign, cycle_samples, observation
# Import the module, not the TestCase class: a class bound here would be collected twice by discovery.
from recovery.recovery_tests import test_multi_epoch_carry as carry
from recovery.recovery_tests.test_multi_epoch_session import _MultiEpoch
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import timed_market


class ProgressiveAcrossBarriersTests(_MultiEpoch):
    def flattened(self, name, *, final_barrier, verify):
        """Two opening cycles, renewals after cycle 300 (and after the flat end), verifying as asked."""
        samples = [observation(90)]
        for at in (100, 300, 500, 700):
            samples += cycle_samples(at)
            if at == 300:
                samples += barrier_samples(360)
        if final_barrier:
            samples += barrier_samples(760)
        owner = self.boot(*samples, name=name, opening_window=OpeningWindow(2))
        for at in (100, 300, 500, 700):
            self.cycle(owner, at)
            verify(owner)
            if at == 300:
                self.renew(owner)
                verify(owner)
        if final_barrier:
            self.renew(owner, at=760, value=campaign(735, 750), market_state=timed_market(760, ticker=1300))
            verify(owner)
        return owner

    def test_progressive_halt_through_barriers_certifies_what_the_full_replay_certifies(self):
        original = StreamingVerifier.advance
        for final_barrier in (False, True):
            certificates, replayed = {}, {}
            for mode, verify in (("full", lambda owner: None), ("progressive", lambda owner: owner.advance_verification()),
                                 ("partial", lambda owner: owner.advance_verification(max_records=2))):
                with self.subTest(final_barrier=final_barrier, mode=mode):
                    self.setUp()
                    owner = self.flattened(f"{mode}{int(final_barrier)}", final_barrier=final_barrier, verify=verify)
                    session, counted = private_session(owner), []

                    def advance(verifier, max_records=None):
                        processed = original(verifier, max_records)
                        counted.append(processed)
                        return processed
                    with patch.object(StreamingVerifier, "advance", advance):
                        owner.halt()
                    self.assertIsNone(owner.session_snapshot.quarantine_reason)
                    certificate = json.loads((Path(session.path).parent / "clean_halt.json").read_text(encoding="utf-8"))
                    self.assertEqual((certificate["version"], certificate["seal"]["schema"]), (4, SEAL_SCHEMA_V2))
                    self.assertEqual(certificate["last_record"]["event_type"] == TRANSITION, final_barrier)
                    certificates[mode], replayed[mode] = certificate, sum(counted)
                    fresh_session.verify_halted_session_offline(Path(session.path).parent, session.risk.risk_config)
            self.assertEqual(certificates["full"], certificates["progressive"])
            self.assertEqual(certificates["full"], certificates["partial"])
            self.assertEqual(replayed["progressive"], 0)
            self.assertGreater(replayed["full"], replayed["partial"])

    def test_a_verified_barrier_changed_before_the_halt_refuses_the_certificate(self):
        owner = self.flattened("tamper", final_barrier=True, verify=lambda owner: owner.advance_verification())
        session = private_session(owner)
        transition = [row for row in records(session.path) if row.event_type == TRANSITION][0]
        payload = json.loads(transition.payload_json)
        payload["boundary"]["paper_frontier_ms"] += 1  # a barrier the verifier already replayed
        from recovery.recovery_files.journal_prefix import BoundedJournalPrefix
        with closing(sqlite3.connect(session.path)) as connection:
            connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?",
                               (_canonical_payload(payload), transition.sequence))
            connection.commit()
        # Isolate the halt's final byte check from the live prefix's own external-write detection.
        with patch.object(BoundedJournalPrefix, "check", lambda prefix: None):
            with self.assertRaisesRegex(fresh_session.FreshSessionError, "journal bytes changed after progressive verification"):
                owner.halt()
        self.assertEqual(owner.session_snapshot.quarantine_reason, "HALT_NOT_CLEAN")
        self.assertFalse((Path(session.path).parent / "clean_halt.json").exists())

    def test_progressive_verification_reports_the_clock_chain_of_the_live_session(self):
        owner = self.flattened("chain", final_barrier=False, verify=lambda owner: owner.advance_verification())
        session = private_session(owner)
        verifier = session._verifier
        self.assertIsNotNone(verifier)
        self.assertEqual(verifier.cursor["clock"].state(), session._cursor().state())
        reference = replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(reference.clock, session._cursor().state())


class G3WithProgressiveVerificationTests(carry.G3AcrossBarrierTests):
    """The full G3 differential across three barriers, with the verifier advanced after every step."""

    def step(self, index, events=()):
        result = super().step(index, events)
        self.owner.advance_verification()
        return result

    def renew(self, index, expires_ms, **changes):
        result = super().renew(index, expires_ms, **changes)
        self.owner.advance_verification()
        return result

    def test_progressive_verification_does_not_change_the_g3_trajectory(self):
        session, steps, barriers = self.differential("g3p", carry.RENEWALS)
        verifier = session._verifier
        self.assertEqual(verifier.cursor["clock"].state(), session._cursor().state())
        self.assertEqual(verifier.last_checkpoint, session.last_checkpoint)


if __name__ == "__main__":
    import unittest
    unittest.main()
