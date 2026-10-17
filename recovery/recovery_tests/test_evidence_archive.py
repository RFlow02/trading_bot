"""D-LR-10 S5/S6 and the archive replay proof.

Lossless early archive of sealed segments: verification from the compressed archive yields the
same verdict, problems, digests and replayed decisions as from the original files. Archive
faults never remove an operational copy. Retention deletes only what every rule admits, the dry
run equals the execution, and every deletion is logged; holds, quarantine and missing summaries keep.
"""
from contextlib import closing
from datetime import timedelta
import json
import lzma
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import evidence_archive as archive_module
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.evidence_archive import (
    HOLD_DATASET, HOLD_INVESTIGATION, LOG, ArchiveError, SessionArchive, admit_session, apply_retention,
    archive_closed_session, archive_sealed_segment, plan_retention, write_permanent_summary)
from recovery.recovery_files.evidence_segments import segment_names
from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.run_mexc_supervised_paper import risk_config

POLICY = dict(version=1, max_frames=500, max_bytes=1 << 20, max_seconds=1800)


class Session:
    def __init__(self, directory, name, **options):
        self.out = directory / name
        with offline_only():
            self.result = run(self.out, json.loads(_venue_market()), duration=1800, scenario="flat", segments=POLICY, **options)
        self.journal = next((self.out / "recovery").glob("session-*/journal.sqlite3"))
        with closing(sqlite3.connect(read_only_journal_uri(self.journal), uri=True)) as connection:
            self.genesis = DurableJournal._read_checked(connection)[0]
        self.config = risk_config(json.loads(self.genesis.payload_json)["configuration"]["risk_config"])
        self.tail = json.loads((self.out / "summary.json").read_text())["evidence_final_sha256"]
        self.seals = self.result["segments"]["sealed"]

    def copy(self, target):
        """A private copy of the whole run (evidence files and journal) for one destructive test."""
        shutil.copytree(self.out, target)
        clone = Session.__new__(Session)
        clone.__dict__.update(self.__dict__, out=target,
                              journal=next((target / "recovery").glob("session-*/journal.sqlite3")))
        return clone

    def verify(self, evidence, frames):
        return verify_epoch_trial_evidence_streaming(evidence, self.journal, frames_paths=frames, digests=True,
            verified_config=self.config, verified_genesis=self.genesis, expected_final_sha256=self.tail)

    def originals(self):
        return self.verify(sorted(self.out.glob("evidence-*.ndjson")), sorted(self.out.glob("frames-*.ndjson")))


def located(session, archive_directory, count):
    """Each segment from the archive when archived, else from the operational directory."""
    def path(name):
        archived = archive_directory / (name + ".xz")
        return archived if archived.exists() else session.out / name
    return ([path(segment_names(k)[1]) for k in range(count)], [path(segment_names(k)[0]) for k in range(count)])


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="stark-archive-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.clean = Session(cls.directory, "clean")                 # DRAINED, clean halt, several seals
        cls.held = Session(cls.directory, "held", limit=600)       # FIXTURE_LIMIT with exposure: quarantined
        cls.reference = cls.clean.originals()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="case-", dir=self.directory))
        self.session = self.clean.copy(self.work / "run")
        self.root = self.work / "archive"

    def test_the_runs_are_what_the_tests_assume(self):
        self.assertEqual((self.clean.result["summary"]["halt"], self.reference["status"]), ("CLEAN", "QUALIFIED_EVIDENCE"))
        self.assertGreaterEqual(self.clean.seals, 3)
        self.assertGreater(self.reference["digests"]["replayed_cycles"], 1000)
        self.assertNotEqual(self.held.result["summary"]["quarantine"], None)

    def test_sealed_segments_archived_early_verify_identically(self):
        for index in range(self.session.seals):
            archive = archive_sealed_segment(self.session.out, self.session.journal, self.root, index)
        for index in range(self.session.seals):
            for name in segment_names(index)[:2]:
                self.assertFalse((self.session.out / name).exists())  # operational copy removed only after re-read
                self.assertTrue((archive.directory / (name + ".xz")).exists())
        evidence, frames = located(self.session, archive.directory, self.session.seals + 1)
        self.assertEqual(self.session.verify(evidence, frames), self.reference)

    def test_a_closed_session_verifies_from_its_archive_alone(self):
        archive = archive_closed_session(self.session.out, self.session.journal, self.root, verification=self.reference)
        self.assertEqual(archive.index["outcome"], "SESSION_VERIFIED_FINAL")
        self.assertFalse((archive.directory / HOLD_INVESTIGATION).exists())
        self.assertEqual(sorted(self.session.out.glob("*-0*.ndjson")), [])
        count = self.session.seals + 1
        evidence = [archive.directory / (segment_names(k)[1] + ".xz") for k in range(count)]
        frames = [archive.directory / (segment_names(k)[0] + ".xz") for k in range(count)]
        self.assertEqual(self.session.verify(evidence, frames), self.reference)
        with lzma.open(frames[0]) as stream:
            self.assertEqual(json.loads(stream.readline())["receipt"]["sequence"], 1)

    def test_archive_faults_never_remove_the_operational_copy(self):
        frames = self.session.out / segment_names(0)[0]
        original = frames.read_bytes()
        frames.write_bytes(original[:-2] + b" \n")
        with self.assertRaisesRegex(ArchiveError, "differs from its seal"):
            archive_sealed_segment(self.session.out, self.session.journal, self.root, 0)
        self.assertEqual(frames.read_bytes()[:-2], original[:-2])
        self.assertEqual(list((self.root / f"session-{self.session.genesis.session_id}").glob("*.xz*")), [])
        frames.write_bytes(original)
        manifest = self.session.out / segment_names(1)[2]
        manifest.unlink()
        with self.assertRaisesRegex(ArchiveError, "manifest"):
            archive_sealed_segment(self.session.out, self.session.journal, self.root, 1)
        with self.assertRaisesRegex(ArchiveError, "not sealed"):
            archive_sealed_segment(self.session.out, self.session.journal, self.root, self.session.seals)
        real = archive_module._sha256

        def corrupt(path, *, compressed=False):
            value = real(path, compressed=compressed)
            return ("0" * 64, value[1]) if compressed else value
        with patch.object(archive_module, "_sha256", corrupt):
            with self.assertRaisesRegex(ArchiveError, "re-read"):
                archive_sealed_segment(self.session.out, self.session.journal, self.root, 0)
        self.assertEqual(frames.read_bytes(), original)
        self.assertEqual(list((self.root / f"session-{self.session.genesis.session_id}").glob("*.xz*")), [])

    def closed(self, session=None, verification=None):
        session = session or self.session
        archive = archive_closed_session(session.out, session.journal, self.root,
                                         verification=self.reference if verification is None else verification)
        write_permanent_summary(archive, summary=dict(cycles=session.result["summary"]["completed_cycles"]))
        return archive

    def test_retention_deletes_only_after_the_window_and_the_dry_run_equals_the_execution(self):
        archive = self.closed()
        within = plan_retention(self.root)
        self.assertTrue(within and all(e["action"] == "KEEP" and "WITHIN_DETAIL_WINDOW" in e["reasons"] for e in within))
        later = archive_module._now() + timedelta(days=15)
        plan = plan_retention(self.root, now=later)
        self.assertTrue(plan and all(e["action"] == "DELETE" for e in plan))
        executed = apply_retention(self.root, plan, now=later)
        self.assertEqual(executed, plan)
        self.assertEqual(list(archive.directory.glob("*.xz")), [])
        log = [json.loads(line) for line in (self.root / LOG).read_text().splitlines()]
        self.assertEqual(sum(e["action"] == "DELETE" for e in log), len(plan))
        self.assertEqual(plan_retention(self.root, now=later), [])
        for name in ("PERMANENT_SUMMARY.json", "VERIFICATION.json", "clean_halt.json", segment_names(0)[2]):
            self.assertTrue((archive.directory / name).exists(), name)  # the permanent level stays

    def test_holds_summary_and_archive_integrity_keep_the_detail(self):
        archive = self.closed()
        later = archive_module._now() + timedelta(days=15)
        archive.hold(HOLD_DATASET, "selected dataset")
        self.assertTrue(all(e["reasons"] == ["HOLD_DATASET"] for e in plan_retention(self.root, now=later)))
        stale = [dict(e, action="DELETE", reasons=[]) for e in plan_retention(self.root, now=later)]
        with self.assertRaisesRegex(ArchiveError, "stale"):
            apply_retention(self.root, stale, now=later)
        archive.release(HOLD_DATASET, "dataset copied")
        (archive.directory / "PERMANENT_SUMMARY.json").write_text("{}")
        self.assertTrue(all("PERMANENT_SUMMARY_MISSING_OR_ALTERED" in e["reasons"] for e in plan_retention(self.root, now=later)))
        write_permanent_summary(archive, summary=dict(rewritten=True))
        victim = next(archive.directory.glob("*.xz"))
        data = bytearray(victim.read_bytes())
        data[len(data) // 2] ^= 1
        victim.write_bytes(bytes(data))
        reasons = {e["archive"]: e["reasons"] for e in plan_retention(self.root, now=later)}
        self.assertEqual(reasons[victim.name], ["ARCHIVE_ALTERED_OR_MISSING"])
        self.assertTrue(all(r == [] for name, r in reasons.items() if name != victim.name))

    def test_a_quarantined_or_unqualified_session_is_held_for_investigation(self):
        held = self.held.copy(self.work / "held")
        archive = self.closed(held, verification=dict(status="UNQUALIFIED", problems=["x"]))
        self.assertEqual(archive.index["outcome"], "NOT_FINAL")
        self.assertTrue((archive.directory / HOLD_INVESTIGATION).exists())
        reasons = plan_retention(self.root, now=archive_module._now() + timedelta(days=400))
        self.assertTrue(reasons and all("HOLD_INVESTIGATION" in e["reasons"] and "NOT_SESSION_VERIFIED_FINAL" in e["reasons"]
                                        for e in reasons))
        archive.release(HOLD_INVESTIGATION, "investigated")  # still not final: never deletable
        self.assertTrue(all(e["action"] == "KEEP" for e in plan_retention(self.root, now=archive_module._now() + timedelta(days=400))))

    def test_admission_reserves_space_and_never_deletes(self):
        archive = self.closed()
        held = sum(d["archive_bytes"] for d in archive.index["detail"].values())
        refused = admit_session(self.root, free_bytes=10 ** 12, detail_budget_bytes=held + 10,
                                journal_reserve_bytes=0, projected_detail_bytes=100)
        self.assertFalse(refused["admitted"])
        self.assertIn("DETAIL_BUDGET", refused["reasons"][0])
        self.assertEqual(len(list(archive.directory.glob("*.xz"))), len(archive.index["detail"]))
        disk = admit_session(self.root, free_bytes=50, detail_budget_bytes=10 ** 12, journal_reserve_bytes=40,
                             projected_detail_bytes=20)
        self.assertEqual((disk["admitted"], disk["reasons"][0][:9]), (False, "FREE_DISK"))
        self.assertTrue(admit_session(self.root, free_bytes=10 ** 12, detail_budget_bytes=10 ** 12,
                                      journal_reserve_bytes=0, projected_detail_bytes=0)["admitted"])


if __name__ == "__main__":
    unittest.main()
