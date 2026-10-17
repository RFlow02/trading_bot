"""D-LR-10 §3.3: provisional verification of sealed segments during the session.

The provisional verifier carries its own state across segments; at every seal its replayed-cycle
chain equals the final verifier's chain at the same cycle count; it runs on the live journal while
the session continues; altered segments are refused and the refusal latches; a restart from the
beginning gives identical markers; archived segments are verified from their archives.
"""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.evidence_archive import archive_sealed_segment
from recovery.recovery_files.evidence_segments import segment_names
from recovery.recovery_files.segment_verifier import PROVISIONAL, REFUSED, ProvisionalSegmentVerifier, marker_name
from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run
from research.run_mexc_supervised_paper import risk_config

POLICY = dict(version=1, max_frames=150, max_bytes=1 << 20, max_seconds=1800)


class ProvisionalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="stark-provisional-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.out = cls.directory / "trial"
        with offline_only():  # provisional verification runs between cycles, on the live journal
            cls.result = run(cls.out, json.loads(_venue_market()), duration=1800, scenario="churn", limit=480,
                             segments=POLICY, provisional=True)
        cls.journal = next((cls.out / "recovery").glob("session-*/journal.sqlite3"))
        with closing(sqlite3.connect(read_only_journal_uri(cls.journal), uri=True)) as connection:
            cls.genesis = DurableJournal._read_checked(connection)[0]
        cls.config = risk_config(json.loads(cls.genesis.payload_json)["configuration"]["risk_config"])
        cls.tail = json.loads((cls.out / "summary.json").read_text())["evidence_final_sha256"]
        cls.seals = cls.result["segments"]["sealed"]

    def verifier(self, directory, **options):
        verifier = ProvisionalSegmentVerifier(directory, self.journal, verified_config=self.config,
                                              verified_genesis=self.genesis, **options)
        self.addCleanup(verifier.close)
        return verifier

    def copy(self, name):
        target = self.directory / name
        target.mkdir()
        for path in self.out.iterdir():
            if (path.is_file() and path.name.startswith(("frames-", "evidence-", "segment-"))
                    and not path.name.endswith(".verified.json")):  # the session's own markers stay behind
                shutil.copy2(path, target / path.name)
        return target

    def markers(self, directory):
        return [json.loads((directory / marker_name(k)).read_text()) for k in range(self.seals)]

    def test_every_seal_was_verified_while_the_session_ran(self):
        self.assertGreaterEqual(self.seals, 3)
        self.assertEqual([(m["index"], m["status"], m["problems"]) for m in self.result["segments"]["provisional"]],
                         [(k, PROVISIONAL, []) for k in range(self.seals)])
        self.assertEqual(self.result["evidence"]["status"], "QUALIFIED_EVIDENCE")

    def test_each_provisional_state_equals_the_final_verifier_at_that_boundary(self):
        markers = self.markers(self.out)
        counts = [m["state"]["replayed_cycles"] for m in markers]
        self.assertEqual(counts, sorted(set(counts)))
        final = verify_epoch_trial_evidence_streaming(sorted(self.out.glob("evidence-*.ndjson")), self.journal,
            frames_paths=sorted(self.out.glob("frames-*.ndjson")), verified_config=self.config,
            verified_genesis=self.genesis, expected_final_sha256=self.tail, digests=True, chain_points=counts)
        self.assertEqual(final["status"], "QUALIFIED_EVIDENCE")
        self.assertEqual([m["state"]["replayed_chain"] for m in markers],
                         [final["digests"]["replayed_chain_at"][n] for n in counts])

    def test_a_restart_from_the_beginning_gives_identical_markers(self):
        directory = self.copy("restart")
        self.assertEqual([m["status"] for m in self.verifier(directory).advance()], [PROVISIONAL] * self.seals)
        first = self.markers(directory)
        self.assertEqual([m["status"] for m in self.verifier(directory).advance()], [PROVISIONAL] * self.seals)
        self.assertEqual(self.markers(directory), first)
        self.assertEqual([m["state"] for m in first], [m["state"] for m in self.markers(self.out)])

    def test_an_altered_segment_is_refused_and_the_refusal_latches(self):
        directory = self.copy("altered")
        path = directory / segment_names(1)[0]
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0x01
        path.write_bytes(bytes(data))
        verifier = self.verifier(directory)
        statuses = [m["status"] for m in verifier.advance()]
        self.assertEqual(statuses, [PROVISIONAL, REFUSED])
        self.assertFalse((directory / marker_name(2)).exists())
        self.assertEqual(verifier.advance(), [])  # latched

    def test_a_missing_manifest_is_refused(self):
        directory = self.copy("manifest")
        (directory / segment_names(0)[2]).unlink()
        marker = self.verifier(directory).advance()[0]
        self.assertEqual(marker["status"], REFUSED)
        self.assertIn("manifest", marker["problems"][0])

    def test_archived_segments_are_verified_from_their_archives(self):
        directory, archive = self.copy("archived"), self.directory / "archive"
        for index in range(2):
            archive_sealed_segment(directory, self.journal, archive, index)
        session_archive = next(archive.glob("session-*"))
        for index in range(2):  # the archive keeps .xz files and manifests; point the verifier at both
            for name in segment_names(index)[:2]:
                shutil.copy2(session_archive / (name + ".xz"), directory / (name + ".xz"))
        markers = self.verifier(directory, archive_directory=session_archive).advance()
        self.assertEqual([m["status"] for m in markers], [PROVISIONAL] * self.seals)
        self.assertEqual([m["state"] for m in markers], [m["state"] for m in self.markers(self.out)])


if __name__ == "__main__":
    unittest.main()
