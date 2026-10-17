"""PROTOTYPE container 7: dictionary-compressed journal payloads.

The storage changes and nothing else: a deterministic session stores byte-identical canonical
records in containers 4 and 7, so the replay, the seal and the clean-halt certificate are
identical. Every malformed stored payload or dictionary is refused by every reader.
"""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
import zlib
from unittest.mock import patch
from uuid import UUID

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import fresh_session, journal_codec
from recovery.recovery_files.durable_journal import (DurableJournal, JournalIntegrityError, fetch_record, iter_checked,
                                                     read_only_journal_uri)
from recovery.recovery_files.journal_codec import JournalCodecError, decode, encode
from recovery.recovery_files.journal_seal import journal_seal
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests import test_evidence_segments as segment_tests
from recovery.recovery_tests.test_supervised_session import private_session
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run

DICTIONARY_SHA = "783ced56088fae507fb7f60d7801b75818a5159e23cfee3d3295926cabf85009"
DICTIONARY = journal_codec.dictionary_file(DICTIONARY_SHA)


def rows(path):
    with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
        return DurableJournal._read_checked(connection), journal_seal(connection), \
            connection.execute("PRAGMA user_version").fetchone()[0]


class CodecTests(unittest.TestCase):
    TEXT = json.dumps(dict(cycle_id="s:cycle:1", values=list(range(40))), sort_keys=True, separators=(",", ":"))

    def test_round_trip_and_the_raw_genesis(self):
        for sequence in (1, 2, 99):
            stored = encode(self.TEXT, DICTIONARY, sequence=sequence)
            self.assertEqual(stored[0], 0 if sequence == 1 else 1)
            self.assertEqual(decode(stored, DICTIONARY, sequence=sequence), self.TEXT)

    @staticmethod
    def compressed(data):
        compressor = zlib.compressobj(6, zlib.DEFLATED, 15, 9, zlib.Z_DEFAULT_STRATEGY, DICTIONARY)
        return b"\x01" + compressor.compress(data) + compressor.flush()

    def test_every_malformed_payload_is_refused(self):
        stored = encode(self.TEXT, DICTIONARY, sequence=5)
        flipped = bytearray(stored)
        flipped[len(flipped) // 2] ^= 0x40
        other = DICTIONARY[:-1] + bytes([DICTIONARY[-1] ^ 1])
        cases = dict(corrupted=(bytes(flipped), DICTIONARY, 5), truncated=(stored[:-3], DICTIONARY, 5),
                     trailing=(stored + b"x", DICTIONARY, 5), wrong_dictionary=(stored, other, 5),
                     raw_after_genesis=(encode(self.TEXT, DICTIONARY, sequence=1), DICTIONARY, 5),
                     compressed_genesis=(stored, DICTIONARY, 1), empty=(b"\x01", DICTIONARY, 5),
                     not_bytes=(self.TEXT, DICTIONARY, 5), not_utf8=(self.compressed(b'{"a":"\xff"}'), DICTIONARY, 5))
        for name, (value, dictionary, sequence) in cases.items():
            with self.subTest(name), self.assertRaises(JournalCodecError):
                decode(value, dictionary, sequence=sequence)
        # The stored form is refused by its tag, not only by what zlib makes of a raw body.
        with self.assertRaisesRegex(JournalCodecError, "must be compressed"):
            decode(cases["raw_after_genesis"][0], DICTIONARY, sequence=5)

    def test_expansion_beyond_the_bound_is_refused(self):
        bomb = encode("{" + '"a":"' + "x" * 200_000 + '"}', DICTIONARY, sequence=3)
        with patch.object(journal_codec, "MAX_PAYLOAD_BYTES", 100_000):
            with self.assertRaisesRegex(JournalCodecError, "size bound"):
                decode(bomb, DICTIONARY, sequence=3)

    def test_the_shipped_dictionary_is_verified(self):
        with self.assertRaises(FileNotFoundError):
            journal_codec.dictionary_file("0" * 64)


class JournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-codec-")
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "journal.sqlite3"

    def write(self, count=5):
        journal = DurableJournal(self.path, indexed=True, epoch_container=True, codec_dictionary=DICTIONARY)
        try:
            for n in range(1, count + 1):
                journal.append(session_id="s", record_id=f"r{n}", event_type="SESSION_GENESIS" if n == 1 else "NOTE",
                               correlation_id="s", payload=dict(n=n, text="payload " * n))
        finally:
            journal.close()

    def tamper(self, sql, arguments=()):
        with closing(sqlite3.connect(self.path)) as connection:
            if callable(sql):  # a byte-level change of the stored blob of record 3
                blob = connection.execute("SELECT payload_json FROM journal_records WHERE sequence = 3").fetchone()[0]
                connection.execute("UPDATE journal_records SET payload_json = ? WHERE sequence = 3", (sql(blob),))
            else:
                connection.execute(sql, arguments)
            connection.commit()

    def readers(self):
        with closing(sqlite3.connect(read_only_journal_uri(self.path), uri=True)) as connection:
            yield lambda: DurableJournal._read_checked(connection)
            yield lambda: list(iter_checked(connection))
            yield lambda: fetch_record(connection, 3)
            yield lambda: journal_seal(connection)

    def test_reopen_append_and_read(self):
        self.write(3)
        journal = DurableJournal(self.path)
        self.assertTrue(journal.compressed)
        journal.append(session_id="s", record_id="r4", event_type="NOTE", correlation_id="s", payload=dict(n=4))
        records = journal.read_records()
        journal.close()
        self.assertEqual([json.loads(r.payload_json)["n"] for r in records], [1, 2, 3, 4])
        with closing(sqlite3.connect(self.path)) as connection:
            stored = connection.execute("SELECT payload_json FROM journal_records ORDER BY sequence").fetchall()
        self.assertEqual([s[0][0] for s in stored], [0, 1, 1, 1])

    def test_an_altered_payload_or_dictionary_is_refused_by_every_reader(self):
        cases = {
            "payload_byte": (lambda blob: blob[:6] + bytes([blob[6] ^ 0x10]) + blob[7:], ()),
            "payload_truncated": (lambda blob: blob[:-2], ()),
            "payload_trailing": (lambda blob: blob + b"\x00", ()),
            "dictionary_bytes": ("UPDATE journal_codec SET dictionary = ?", (DICTIONARY[:-1] + b"#",)),
            "dictionary_digest_and_bytes": ("UPDATE journal_codec SET dictionary = ?, dictionary_sha256 = ?",
                                            (b"{" + DICTIONARY[1:], journal_codec.declaration(b"{" + DICTIONARY[1:])["dictionary_sha256"])),
        }
        for name, (sql, arguments) in cases.items():
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                self.write()
                self.tamper(sql, arguments)
                for read in self.readers():
                    # An altered dictionary is refused by its digest, before any decompression is attempted.
                    with self.assertRaisesRegex(JournalIntegrityError, "invalid journal codec" if name == "dictionary_bytes" else ""):
                        read()


class SessionEquivalenceTests(segment_tests._MultiEpoch):
    """The same deterministic owned session in container 4 and container 7."""
    # The session builder only: importing (or inheriting) the seal test class would collect its tests twice.
    flattened = segment_tests.JournalSealTests.flattened

    def session(self, name, dictionary):
        with patch.object(fresh_session, "uuid4", return_value=UUID(int=7)):
            owner = self.flattened(name, segments=None, renew_at_300=True) if dictionary is None else \
                self._flattened_compressed(name)
        session = private_session(owner)
        owner.halt()
        directory = Path(session.path).parent
        fresh_session.verify_halted_session_offline(directory, session.risk.risk_config)
        fresh_session._verify_previous(directory.parent, session.risk.risk_config, session.accounting,
                                       session.fixed["fee_schedule"])
        return directory, session

    def _flattened_compressed(self, name):
        original = self.boot

        def boot(*samples, **changes):
            return original(*samples, journal_dictionary=DICTIONARY_SHA, **changes)
        with patch.object(self, "boot", boot):
            return self.flattened(name, segments=None, renew_at_300=True)

    def test_records_seal_and_certificate_are_identical(self):
        plain, session4 = self.session("plain", None)
        packed, session7 = self.session("packed", DICTIONARY_SHA)
        records4, seal4, container4 = rows(plain / "journal.sqlite3")
        records7, seal7, container7 = rows(packed / "journal.sqlite3")
        self.assertEqual((container4, container7), (4, 7))
        self.assertEqual(records7, records4)
        self.assertEqual(seal7, seal4)
        self.assertEqual((packed / "clean_halt.json").read_bytes(), (plain / "clean_halt.json").read_bytes())
        replay4 = replay_journal(plain / "journal.sqlite3", session4.risk.risk_config, verified_genesis=session4.genesis)
        replay7 = replay_journal(packed / "journal.sqlite3", session7.risk.risk_config, verified_genesis=session7.genesis)
        self.assertEqual((replay7.seal, replay7.witness_sha256, replay7.clock, replay7.cycles),
                         (replay4.seal, replay4.witness_sha256, replay4.clock, replay4.cycles))


class FixtureEquivalenceTests(unittest.TestCase):
    """Offline fixture sessions (flat, churn, fills) with a fixed identity: identical journals, decoded."""

    def test_fixture_journals_are_identical_in_both_containers(self):
        with tempfile.TemporaryDirectory(prefix="stark-codec-fixture-") as name:
            base = Path(name)
            for scenario in ("flat", "churn", "fills"):
                with self.subTest(scenario):
                    results = {}
                    for container, dictionary in ((4, None), (7, DICTIONARY_SHA)):
                        out = base / f"{scenario}-{container}"
                        with offline_only(), patch.object(fresh_session, "uuid4", return_value=UUID(int=0x77)):
                            result = run(out, json.loads(_venue_market()), duration=1800, scenario=scenario, limit=240,
                                         journal_dictionary=dictionary)
                        journal = next((out / "recovery").glob("session-*/journal.sqlite3"))
                        results[container] = rows(journal) + (result["evidence"]["status"],
                                                              result["journal_report"]["L2"]["status"])
                    self.assertEqual(results[7][0], results[4][0])  # every decoded record
                    self.assertEqual(results[7][1], results[4][1])  # the seal
                    self.assertEqual(results[7][3:], results[4][3:])  # evidence and replay verdicts


if __name__ == "__main__":
    unittest.main()


class IntegratedContainerTests(unittest.TestCase):
    """D-LR-10 candidate: segmented, provisionally verified sessions in container 4 and container 7 agree."""

    def test_segments_provisional_and_final_verification_agree_across_containers(self):
        from recovery.recovery_files.segment_verifier import PROVISIONAL, marker_name
        from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
        from research.run_mexc_supervised_paper import risk_config
        policy = dict(version=1, max_frames=150, max_bytes=1 << 20, max_seconds=1800)
        with tempfile.TemporaryDirectory(prefix="stark-codec-integrated-") as name:
            runs = {}
            for container, dictionary in ((4, None), (7, DICTIONARY_SHA)):
                out = Path(name) / f"run{container}"
                with offline_only(), patch.object(fresh_session, "uuid4", return_value=UUID(int=0x7a)):
                    result = run(out, json.loads(_venue_market()), duration=1800, scenario="churn", limit=480,
                                 segments=policy, provisional=True, journal_dictionary=dictionary)
                journal = next((out / "recovery").glob("session-*/journal.sqlite3"))
                records, seal, version = rows(journal)
                genesis = records[0]
                final = verify_epoch_trial_evidence_streaming(sorted(out.glob("evidence-*.ndjson")), journal,
                    frames_paths=sorted(out.glob("frames-*.ndjson")), verified_genesis=genesis, digests=True,
                    verified_config=risk_config(json.loads(genesis.payload_json)["configuration"]["risk_config"]),
                    expected_final_sha256=json.loads((out / "summary.json").read_text())["evidence_final_sha256"])
                markers = [json.loads((out / marker_name(k)).read_text()) for k in range(result["segments"]["sealed"])]
                runs[container] = dict(version=version, records=records, seal=seal, final=final, markers=markers)
            self.assertEqual((runs[4]["version"], runs[7]["version"]), (4, 7))
            self.assertGreaterEqual(len(runs[7]["markers"]), 3)
            for container in (4, 7):
                self.assertTrue(all(m["status"] == PROVISIONAL for m in runs[container]["markers"]))
                self.assertEqual(runs[container]["final"]["status"], "QUALIFIED_EVIDENCE")
            # With segments the journal carries seals of the evidence files, whose rows hold measured durations:
            # those bytes differ between any two runs, in either container. Byte identity of the journal is proven
            # without segments (FixtureEquivalenceTests); here the replayed decisions must agree everywhere.
            self.assertEqual([r.event_type for r in runs[7]["records"]], [r.event_type for r in runs[4]["records"]])
            self.assertEqual([m["state"]["replayed_chain"] for m in runs[7]["markers"]],
                             [m["state"]["replayed_chain"] for m in runs[4]["markers"]])
            self.assertEqual(runs[7]["final"]["digests"]["replayed_chain"], runs[4]["final"]["digests"]["replayed_chain"])
