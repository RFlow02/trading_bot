"""D-LR-10 phase 1: segment seals in the journal, segment writers and segment verification.

S1 the concatenation of the segments is one valid evidence file and one capture;
S3/S4 a seal is a control record right after a checkpoint, verified by every replay,
certifiable at halt, never next to a Clock barrier, refused when undeclared or altered;
the streaming verifier binds every sealed file and manifest to its record.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import fresh_session
from recovery.recovery_files.durable_journal import DurableJournal, _canonical_payload, read_only_journal_uri
from recovery.recovery_files.epoch_trial import SegmentedEpochTrialEvidence, verify_epoch_trial_evidence
from recovery.recovery_files.evidence_segments import (
    SEGMENT_SEALED, EvidenceSegmentError, SegmentCursor, SegmentedFrames, manifest_bytes, segment_names, write_manifest)
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.state_bridge import RecoveryStateError
from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_files.trial_contract import OpeningWindow
from recovery.recovery_tests.epoch_fixture import barrier_samples, campaign, cycle_samples, observation
from recovery.recovery_tests.test_multi_epoch_session import _MultiEpoch
from recovery.recovery_tests.test_supervised_session import private_session
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.run_mexc_supervised_paper import risk_config

POLICY = dict(version=1, max_frames=100, max_bytes=1 << 20, max_seconds=1800)


def described(cursor, frames_rows=2, evidence_rows=3):
    """Synthetic closed-file descriptions continuing the cursor (the journal checks continuity, not bytes)."""
    names = segment_names(cursor.index)

    def file(name, first, rows, tail):
        return dict(name=name, sha256=hashlib.sha256(name.encode()).hexdigest(), bytes=100 * rows, rows=rows, first=first,
                    last=first + rows - 1, tail_sha256=hashlib.sha256((name + "tail").encode()).hexdigest() if rows else tail)
    return (file(names[0], cursor.frames_next, frames_rows, cursor.frames_tail),
            file(names[1], cursor.evidence_next, evidence_rows, cursor.evidence_tail))


class _Record:
    def __init__(self, sequence, record_id, event_type, payload, session_id="s"):
        self.sequence, self.record_id, self.event_type, self.session_id = sequence, record_id, event_type, session_id
        self.correlation_id, self.payload_json = record_id, _canonical_payload(payload)


class SegmentCursorTests(unittest.TestCase):
    """Every continuity rule of EVIDENCE_SEGMENT_SEALED, independently."""

    def setUp(self):
        self.cursor = SegmentCursor("s", POLICY)
        self.checkpoint = _Record(10, "s:cycle:3:checkpoint", "RECOVERY_STATE_CHECKPOINT", dict(state=1))

    def seal(self, payload=None, *, previous=None, sequence=11):
        if payload is None:
            frames, evidence = described(self.cursor)
            payload = self.cursor.payload(checkpoint_record=self.checkpoint, frames=frames, evidence=evidence)
        record = _Record(sequence, payload.get("seal_id", "x"), SEGMENT_SEALED, payload)
        self.cursor.on_seal(record, payload, previous_record=previous or self.checkpoint)
        return payload, record

    def altered(self, change):
        frames, evidence = described(self.cursor)
        payload = self.cursor.payload(checkpoint_record=self.checkpoint, frames=frames, evidence=evidence)
        change(payload)
        payload["manifest_sha256"] = hashlib.sha256(manifest_bytes(payload)).hexdigest()
        return payload

    def test_consecutive_seals_continue_numbers_tails_and_chain(self):
        first, record = self.seal()
        self.assertEqual(self.cursor.state()["index"], 1)
        self.checkpoint = _Record(20, "s:cycle:9:checkpoint", "RECOVERY_STATE_CHECKPOINT", dict(state=2))
        frames, evidence = described(self.cursor, frames_rows=0)
        self.assertEqual((frames["first"], frames["tail_sha256"]), (first["frames"]["last"] + 1, first["frames"]["tail_sha256"]))
        second = self.cursor.payload(checkpoint_record=self.checkpoint, frames=frames, evidence=evidence)
        self.assertEqual(second["previous_seal_sha256"], hashlib.sha256(record.payload_json.encode()).hexdigest())
        self.seal(second, sequence=21)
        self.assertEqual(self.cursor.state()["index"], 2)

    def test_each_rule_refuses(self):
        cases = {
            "index": lambda p: p.update(index=1),
            "identity": lambda p: p.update(seal_id="s:segment:7"),
            "frames_first": lambda p: p["frames"].update(first=5, last=6),
            "frames_last": lambda p: p["frames"].update(last=p["frames"]["last"] + 1),
            "evidence_first": lambda p: p["evidence"].update(first=1, last=3),
            "name": lambda p: p["frames"].update(name="frames-000009.ndjson"),
            "empty_with_bytes": lambda p: p["frames"].update(rows=0, last=0),
            "capacity": lambda p: p["frames"].update(bytes=3 << 20),
            "chain": lambda p: p.update(previous_seal_sha256="1" * 64),
            "checkpoint": lambda p: p["checkpoint"].update(sha256="1" * 64),
            "schema": lambda p: p.update(extra=1),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.cursor = SegmentCursor("s", POLICY)
                with self.assertRaises(EvidenceSegmentError):
                    self.seal(self.altered(change))
                self.assertEqual(self.cursor.state()["index"], 0)

    def test_manifest_digest_and_adjacency_are_required(self):
        frames, evidence = described(self.cursor)
        payload = self.cursor.payload(checkpoint_record=self.checkpoint, frames=frames, evidence=evidence)
        with self.assertRaisesRegex(EvidenceSegmentError, "manifest digest"):
            self.seal(dict(payload, manifest_sha256="0" * 64))
        with self.assertRaisesRegex(EvidenceSegmentError, "immediately follow"):
            self.seal(payload, sequence=12)
        transition = _Record(10, "s:epoch:1", "CLOCK_EPOCH_TRANSITION", dict(index=1))
        with self.assertRaisesRegex(EvidenceSegmentError, "immediately follow"):
            self.seal(payload, previous=transition)


class SegmentWriterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-segments-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    @staticmethod
    def frame(sequence):
        return (json.dumps(dict(receipt=dict(sequence=sequence), prefix_sha256=f"{sequence:064x}")) + "\n").encode()

    def test_frames_rotate_only_when_sealed_and_describe_what_they_wrote(self):
        policy = dict(POLICY, max_frames=3)
        with SegmentedFrames(self.directory, policy) as frames:
            for n in range(1, 5):
                frames.write(self.frame(n))
            self.assertTrue(frames.due())
            sealed = frames.close_segment()
            data = (self.directory / "frames-000000.ndjson").read_bytes()
            self.assertEqual(sealed, dict(name="frames-000000.ndjson", sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                                          rows=4, first=1, last=4, tail_sha256=f"{4:064x}"))
            frames.write(self.frame(5))
            empty_next = frames.close_segment()
            self.assertEqual((empty_next["first"], empty_next["rows"]), (5, 1))
            with self.assertRaisesRegex(EvidenceSegmentError, "out of sequence"):
                frames.write(self.frame(9))
            for n in range(6, 12):
                frames.write(self.frame(n))
            with self.assertRaisesRegex(OSError, "CAPACITY"):
                frames.write(self.frame(12))
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()),
                         ["frames-000000.ndjson", "frames-000001.ndjson", "frames-000002.ndjson"])

    def test_evidence_chain_continues_across_segments(self):
        class Owner:
            clock_status = dict(journal_sequence=1)
        evidence = SegmentedEpochTrialEvidence(self.directory, owner=Owner(), policy=POLICY)
        for n in range(3):
            evidence.append("ROW", dict(n=n))
        first = evidence.close_segment()
        evidence.append("ROW", dict(n=3))
        evidence.close()
        self.assertEqual((first["first"], first["last"], first["rows"]), (0, 2, 3))
        joined = self.directory / "joined.ndjson"
        joined.write_bytes(b"".join((self.directory / segment_names(k)[1]).read_bytes() for k in (0, 1)))
        from recovery.recovery_files.epoch_trial import read_epoch_evidence
        self.assertEqual([r["sequence"] for r in read_epoch_evidence(joined)], [0, 1, 2, 3])

    def test_manifest_is_written_atomically(self):
        cursor = SegmentCursor("s", POLICY)
        frames, evidence = described(cursor)
        payload = cursor.payload(checkpoint_record=_Record(4, "c", "RECOVERY_STATE_CHECKPOINT", {}), frames=frames, evidence=evidence)
        path = write_manifest(self.directory, payload)
        self.assertEqual(path.read_bytes(), manifest_bytes(payload))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), payload["manifest_sha256"])
        self.assertEqual([p.name for p in self.directory.iterdir()], [path.name])


class JournalSealTests(_MultiEpoch):
    """The control record through a real owned multi-epoch session, its halt and its successor."""

    def flattened(self, name, *, segments=POLICY, renew_at_300=True):
        cycles, samples = (100, 300, 500, 700), [observation(90)]
        for at in cycles:
            samples += cycle_samples(at)
            if at == 300 and renew_at_300:
                samples += barrier_samples(360)
        owner = self.boot(*samples, name=name, opening_window=OpeningWindow(2),
                          **({} if segments is None else dict(evidence_segments=segments)))
        for at in cycles:
            self.cycle(owner, at)
            if at == 300 and renew_at_300:
                self.renew(owner)
        return owner

    @staticmethod
    def seal(owner):
        frames, evidence = described(private_session(owner)._cursor().segments)
        return owner.commit_evidence_seal(owner.prepare_evidence_seal(frames=frames, evidence=evidence))

    def test_a_seal_tail_is_certified_and_the_successor_verifies_it(self):
        owner = self.flattened("tail")
        session = private_session(owner)
        self.assertTrue(owner.evidence_seal_ready())
        record = self.seal(owner)
        self.assertEqual(record.event_type, SEGMENT_SEALED)
        self.assertFalse(owner.evidence_seal_ready())  # a second seal needs a new checkpoint
        owner.halt()
        directory = Path(session.path).parent
        certificate = json.loads((directory / "clean_halt.json").read_text(encoding="utf-8"))
        self.assertEqual((certificate["last_record"]["event_type"], certificate["barrier_complete"]), (SEGMENT_SEALED, None))
        replay = fresh_session.verify_halted_session_offline(directory, session.risk.risk_config)
        self.assertEqual([r.event_type for r in replay.control_tail], [SEGMENT_SEALED])
        fresh_session._verify_previous(directory.parent, session.risk.risk_config, session.accounting,
                                       session.fixed["fee_schedule"])

    def test_cycles_and_a_renewal_continue_after_a_seal(self):
        cycles, samples = (100, 300, 500, 700), [observation(90)]
        for at in cycles:
            samples += cycle_samples(at)
            if at == 300:
                samples += barrier_samples(360)
        owner = self.boot(*samples, name="after", opening_window=OpeningWindow(2), evidence_segments=POLICY)
        for at in cycles:
            self.cycle(owner, at)
            if at in (100, 500):
                self.seal(owner)
            if at == 300:
                self.renew(owner)
        replay = replay_journal(private_session(owner).path, private_session(owner).risk.risk_config,
                                verified_genesis=private_session(owner).genesis)
        self.assertEqual((replay.cycles, replay.clock["transitions"]), (4, 1))
        self.assertEqual(private_session(owner)._cursor().segments.state()["index"], 2)

    def test_a_seal_never_shares_a_boundary_with_a_barrier(self):
        samples = [observation(90), *cycle_samples(100), *cycle_samples(300), *barrier_samples(360)]
        owner = self.boot(*samples, name="barrier", opening_window=OpeningWindow(2), evidence_segments=POLICY)
        for at in (100, 300):
            self.cycle(owner, at)
        self.renew(owner)
        self.assertFalse(owner.evidence_seal_ready())
        with self.assertRaisesRegex(FreshSessionError, "right after a checkpoint"):
            private_session(owner).prepare_evidence_seal(frames={}, evidence={})
        other = self.boot(*samples, name="sealfirst", opening_window=OpeningWindow(2), evidence_segments=POLICY)
        for at in (100, 300):
            self.cycle(other, at)
        self.seal(other)
        with self.assertRaisesRegex(FreshSessionError, "immediately follow an execution checkpoint"):
            self.renew(other)  # terminal: the caller must not seal where it renews
        self.assertEqual(other.session_snapshot.quarantine_reason, "EPOCH_TRANSITION_FAILED")

    def test_an_undeclared_session_refuses_seals(self):
        owner = self.flattened("undeclared", segments=None, renew_at_300=False)
        session = private_session(owner)
        self.assertFalse(owner.evidence_seal_ready())
        last = session.journal._verified_prefix.last
        payload = SegmentCursor(session.session_id, POLICY).payload(checkpoint_record=last,
            frames=described(SegmentCursor(session.session_id, POLICY))[0],
            evidence=described(SegmentCursor(session.session_id, POLICY))[1])
        session.journal.append(session_id=session.session_id, record_id=payload["seal_id"], event_type=SEGMENT_SEALED,
                               correlation_id=payload["seal_id"], payload=payload)
        with self.assertRaisesRegex(RecoveryStateError, "without evidence segments"):
            replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)

    def test_an_altered_seal_record_is_refused_by_the_replay(self):
        owner = self.flattened("altered")
        session = private_session(owner)
        self.seal(owner)
        owner.halt()
        copy = self.base / "copy"
        shutil.copytree(Path(session.path).parent, copy)
        journal = copy / "journal.sqlite3"
        with closing(sqlite3.connect(journal)) as connection:
            sequence, text = connection.execute("SELECT sequence, payload_json FROM journal_records WHERE event_type=?",
                                                (SEGMENT_SEALED,)).fetchone()
            payload = json.loads(text)
            payload["frames"]["bytes"] += 1
            connection.execute("UPDATE journal_records SET payload_json=? WHERE sequence=?", (_canonical_payload(payload), sequence))
            connection.commit()
        with self.assertRaisesRegex(RecoveryStateError, "manifest digest"):
            replay_journal(journal, session.risk.risk_config, verified_genesis=session.genesis)


class SegmentedEvidenceTests(unittest.TestCase):
    """A real segmented fixture session; its files bound to seals and manifests by the streaming verifier."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="stark-segmented-evidence-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.out = cls.directory / "trial"
        with offline_only():
            cls.result = run(cls.out, json.loads(_venue_market()), duration=1800, scenario="flat", limit=360,
                             segments=dict(POLICY, max_frames=150))
        cls.journal = next((cls.out / "recovery").glob("session-*/journal.sqlite3"))
        with closing(sqlite3.connect(read_only_journal_uri(cls.journal), uri=True)) as connection:
            cls.genesis = DurableJournal._read_checked(connection)[0]
        cls.config = risk_config(json.loads(cls.genesis.payload_json)["configuration"]["risk_config"])
        cls.tail = json.loads((cls.out / "summary.json").read_text())["evidence_final_sha256"]

    def copy(self, name):
        target = self.directory / name
        target.mkdir()
        for path in self.out.iterdir():
            if path.is_file() and path.name.startswith(("frames-", "evidence-", "segment-")):
                shutil.copy2(path, target / path.name)
        return target

    def streaming(self, directory, frames=None, evidence=None):
        return verify_epoch_trial_evidence_streaming(
            evidence or sorted(directory.glob("evidence-*.ndjson")), self.journal,
            frames_paths=frames or sorted(directory.glob("frames-*.ndjson")), verified_config=self.config,
            verified_genesis=self.genesis, expected_final_sha256=self.tail)

    def test_the_session_sealed_segments_and_its_concatenation_is_one_evidence_file(self):
        self.assertGreaterEqual(self.result["segments"]["sealed"], 3)
        self.assertEqual(len(self.result["renewals"]), 1)
        self.assertEqual(self.result["evidence"]["status"], "QUALIFIED_EVIDENCE")
        joined = self.directory / "joined"
        joined.mkdir()
        for kind in ("frames", "evidence"):
            (joined / f"{kind}.ndjson").write_bytes(b"".join(p.read_bytes() for p in sorted(self.out.glob(f"{kind}-*.ndjson"))))
        one_shot = verify_epoch_trial_evidence(joined / "evidence.ndjson", self.journal, frames_path=joined / "frames.ndjson",
            verified_config=self.config, verified_genesis=self.genesis, expected_final_sha256=self.tail)
        self.assertEqual(one_shot, self.streaming(self.out))

    def test_files_are_bound_to_their_seals_and_manifests(self):
        def remove_manifest(d):
            (d / segment_names(1)[2]).unlink()

        def alter_manifest(d):
            path = d / segment_names(0)[2]
            path.write_bytes(path.read_bytes().replace(b'"index":0', b'"index":0 '))

        def extra_segment(d):
            count = len(list(d.glob("frames-*.ndjson")))
            for name in segment_names(count)[:2]:
                (d / name).write_bytes(b"")

        def drop_last(d):
            count = len(list(d.glob("frames-*.ndjson")))
            for name in segment_names(count - 1)[:2]:
                (d / name).unlink()

        def move_boundary(d):  # same concatenation, different split: no longer the sealed files
            first, second = (d / segment_names(0)[0]), (d / segment_names(1)[0])
            lines = first.read_bytes().splitlines(keepends=True)
            first.write_bytes(b"".join(lines[:-1]))
            second.write_bytes(lines[-1] + second.read_bytes())
        for name, alter in dict(remove_manifest=remove_manifest, alter_manifest=alter_manifest,
                                extra_segment=extra_segment, drop_last=drop_last, move_boundary=move_boundary).items():
            with self.subTest(name):
                directory = self.copy(name)
                self.assertEqual(self.streaming(directory)["status"], "QUALIFIED_EVIDENCE")  # genuine copy first
                alter(directory)
                result = self.streaming(directory)
                self.assertEqual(result["status"], "UNQUALIFIED")
                self.assertTrue(any("SEGMENT" in p for p in result["problems"]), result["problems"])

    def test_a_budget_too_small_for_the_declared_duration_closes_openings_and_drains(self):
        out = self.directory / "budget"
        with offline_only():
            result = run(out, json.loads(_venue_market()), duration=1800, scenario="flat",
                         segments=dict(POLICY, max_frames=150), segment_budget=4 << 20)
        segments = result["segments"]
        self.assertIsNotNone(segments["drain_requested_at"])
        self.assertLess(segments["drain_requested_at"], 300)
        self.assertEqual((result["summary"]["stop_reason"], result["summary"]["halt"]), ("DRAINED", "CLEAN"))
        self.assertLess(result["summary"]["completed_cycles"], 1800)
        self.assertEqual(result["evidence"]["status"], "QUALIFIED_EVIDENCE")
        files = sorted(p.name for p in out.glob("*-0*.ndjson"))  # nothing was deleted to make room
        self.assertEqual(files, sorted(segment_names(k)[i] for k in range(segments["sealed"] + 1) for i in (0, 1)))

    def test_altered_or_reordered_segment_content_is_refused(self):
        directory = self.copy("content")
        path = directory / segment_names(1)[1]
        path.write_bytes(path.read_bytes().replace(b'"kind":"CYCLE"', b'"kind":"CYCLF"', 1))
        self.assertEqual(self.streaming(directory)["status"], "UNQUALIFIED")
        directory = self.copy("order")
        evidence = sorted(directory.glob("evidence-*.ndjson"))
        evidence[0], evidence[1] = evidence[1], evidence[0]
        self.assertEqual(self.streaming(directory, evidence=evidence)["status"], "UNQUALIFIED")


if __name__ == "__main__":
    unittest.main()
