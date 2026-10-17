"""D-LR-10 S3: real child-process termination at every step of an evidence-segment seal.

The child runs a segmented offline session (flat, real owners, SQLite WAL, progressive
verification, A4 store) and is killed with os._exit(86) during its first seal:
  files_closed     both segment files fsynced and closed, nothing prepared;
  manifest_written the manifest is durable, the journal has no seal;
  before_append    inside the commit, right before the journal append;
  after_append     the seal record is committed, not yet re-verified by the owner;
  after_commit     the seal is complete and the next segment is open.
The parent reopens the original files (process crash, not power loss) and requires:
- succession refused (no certificate: the session is unresolved);
- the journal replays to exactly one authority, the seal present iff it was appended,
  and the seal cursor at the matching index;
- the evidence is never qualified (unsealed or unanchored segments);
- the archive refuses an unsealed segment and archives a sealed one losslessly.

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_seal_crash_probe --output DIR
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

CUTS = ("files_closed", "manifest_written", "before_append", "after_append", "after_commit")
POLICY = dict(version=1, max_frames=150, max_bytes=1 << 20, max_seconds=1800)


def child(directory, cut):
    from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
    from recovery.recovery_files import evidence_segments
    from recovery.recovery_files.durable_journal import DurableJournal
    from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
    from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
    from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run

    def crash():
        os._exit(86)
    prepare, manifest, append, seal = (RecoveryCoordinator.prepare_evidence_seal, evidence_segments.write_manifest,
                                       DurableJournal.append, evidence_segments.EvidenceSegments.seal)
    if cut == "files_closed":
        RecoveryCoordinator.prepare_evidence_seal = lambda self, **arguments: crash()
    elif cut == "manifest_written":
        evidence_segments.write_manifest = lambda *arguments: (manifest(*arguments), crash())
    elif cut in ("before_append", "after_append"):
        def appended(self, **arguments):
            if arguments.get("event_type") != evidence_segments.SEGMENT_SEALED:
                return append(self, **arguments)
            if cut == "before_append":
                crash()
            append(self, **arguments)
            crash()
        DurableJournal.append = appended
    else:
        def sealed(self, owner, local_ms):
            record = seal(self, owner, local_ms)
            if record is not None:
                crash()
            return record
        evidence_segments.EvidenceSegments.seal = sealed
    with offline_only():
        run(directory / "trial", json.loads(_venue_market()), duration=1800, scenario="flat", limit=400,
            progressive=True, trade_id_store=True, segments=POLICY)
    raise AssertionError("crash injection was not reached")


def judge(directory, cut):
    from recovery.recovery_files import fresh_session
    from recovery.recovery_files.durable_journal import fetch_record, read_only_journal_uri
    from recovery.recovery_files.evidence_archive import ArchiveError, archive_sealed_segment
    from recovery.recovery_files.evidence_segments import SEGMENT_SEALED, segment_names
    from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
    from recovery.recovery_files.streaming_replay import replay_journal
    from research.run_mexc_supervised_paper import risk_config
    out = directory / "trial"
    journal = next((out / "recovery").glob("session-*/journal.sqlite3"))
    with closing(sqlite3.connect(read_only_journal_uri(journal), uri=True)) as connection:
        genesis = fetch_record(connection, 1)
        seals = connection.execute("SELECT COUNT(*) FROM journal_records WHERE event_type=?", (SEGMENT_SEALED,)).fetchone()[0]
    config = risk_config(json.loads(genesis.payload_json)["configuration"]["risk_config"])
    try:
        fresh_session._verify_previous(out / "recovery", config, None, None)
        successor = "ACCEPTED"
    except Exception as error:
        successor = f"REFUSED: {type(error).__name__}: {error}"
    replay = replay_journal(journal, config, verified_genesis=genesis, allow_incomplete=True)
    sealed_expected = 1 if cut in ("after_append", "after_commit") else 0
    evidence = verify_epoch_trial_evidence_streaming(sorted(out.glob("evidence-*.ndjson")), journal,
        frames_paths=sorted(out.glob("frames-*.ndjson")), verified_config=config, verified_genesis=genesis,
        expected_final_sha256=None)
    archive = directory / "archive"
    try:
        archive_sealed_segment(out, journal, archive, 0)
        archived = "ARCHIVED"
    except ArchiveError as error:
        archived = f"REFUSED: {error}"
    item = dict(cut=cut, seals=seals, replay_tail=[r.event_type for r in replay.tail_records],
                control_tail=[r.event_type for r in replay.control_tail], successor=successor,
                evidence=evidence["status"], evidence_problems=evidence["problems"][:3], archive=archived,
                operational_segment_0=[(out / n).exists() for n in segment_names(0)[:2]])
    item["ok"] = (seals == sealed_expected and successor.startswith("REFUSED") and evidence["status"] == "UNQUALIFIED"
                  and archived.startswith("ARCHIVED" if sealed_expected else "REFUSED")
                  and not replay.tail_records[1:] and (cut != "after_append" or item["control_tail"] == [SEGMENT_SEALED]))
    return item


def run_probe(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for cut in CUTS:
        directory = output / cut
        directory.mkdir()
        process = subprocess.run([sys.executable, "-B", "-s", "-m", __package__ + ".lr_seal_crash_probe", "--child",
                                  str(directory), "--cut", cut], capture_output=True, text=True, timeout=600,
                                 env=dict(os.environ, PYTHONHASHSEED="0"))
        (directory / "child.log").write_text(process.stdout + process.stderr, encoding="utf-8")
        if process.returncode != 86:
            raise AssertionError((cut, process.returncode, process.stderr[-2000:]))
        item = judge(directory, cut)
        results.append(item)
        (output / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
        print(json.dumps(item), flush=True)
        if not item["ok"]:
            raise AssertionError(item)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output")
    parser.add_argument("--child")
    parser.add_argument("--cut", choices=CUTS)
    args = parser.parse_args()
    if args.child:
        child(Path(args.child), args.cut)
    else:
        run_probe(args.output)


if __name__ == "__main__":
    main()
