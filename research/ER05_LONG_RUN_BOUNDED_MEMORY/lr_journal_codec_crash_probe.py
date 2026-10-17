"""PROTOTYPE: real child-process termination inside and right after a container-7 journal COMMIT.

The child runs a segmented, multi-epoch offline session on container 7 and is killed with
os._exit(86) at the k-th append of one record type, either inside the transaction (after the
INSERT and its index rows, before COMMIT) or right after the COMMIT returned. Record types:
START, PREPARED, FEEDBACK, CHECKPOINT, the Clock barrier and the evidence-segment seal.
The parent then (process crash, not power loss):
- reopens the journal read-write (restart) and reads every record: all decode and validate;
- requires the killed record absent (inside) or present and intact (after);
- replays the journal (unresolved tail allowed) and recomputes its seal;
- requires the succession refused (no certificate).

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_journal_codec_crash_probe --output DIR
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

DICTIONARY = "783ced56088fae507fb7f60d7801b75818a5159e23cfee3d3295926cabf85009"
TYPES = {"start": ("RECOVERY_CYCLE_STARTED", 40), "prepared": ("OMS_PREPARED_BATCH", 40),
         "feedback": ("PAPER_FEEDBACK_OBSERVED", 40), "checkpoint": ("RECOVERY_STATE_CHECKPOINT", 40),
         "barrier": ("CLOCK_EPOCH_TRANSITION", 1), "seal": ("EVIDENCE_SEGMENT_SEALED", 1)}
WHEN = ("inside", "after")


def child(directory, kind, when):
    from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
    from recovery.recovery_files import durable_journal
    from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
    from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run
    event_type, target = TYPES[kind]
    seen, append, rows_for = [0], durable_journal.DurableJournal.append, durable_journal.rows_for

    def counted(event):
        if event == event_type:
            seen[0] += 1
        return seen[0] == target and event == event_type
    if when == "inside":
        def index_rows(event, payload):  # called after the INSERT, inside the transaction
            if counted(event):
                os._exit(86)
            return rows_for(event, payload)
        durable_journal.rows_for = index_rows
    else:
        def appended(self, **arguments):
            record = append(self, **arguments)
            if counted(arguments["event_type"]):
                os._exit(86)
            return record
        durable_journal.DurableJournal.append = appended
    with offline_only():
        run(directory / "trial", json.loads(_venue_market()), duration=1800, scenario="churn", limit=400,
            progressive=True, trade_id_store=True, journal_dictionary=DICTIONARY,
            segments=dict(version=1, max_frames=60, max_bytes=1 << 20, max_seconds=1800))
    raise AssertionError("crash injection was not reached")


def judge(directory, kind, when):
    from recovery.recovery_files import fresh_session
    from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
    from recovery.recovery_files.journal_seal import journal_seal
    from recovery.recovery_files.streaming_replay import replay_journal
    from research.run_mexc_supervised_paper import risk_config
    journal_path = next((directory / "trial" / "recovery").glob("session-*/journal.sqlite3"))
    journal = DurableJournal(journal_path)  # restart: WAL recovery, full streaming validation
    try:
        records, compressed = journal.read_records(), journal.compressed
    finally:
        journal.close()
    event_type, target = TYPES[kind]
    count = sum(r.event_type == event_type for r in records)
    genesis = records[0]
    config = risk_config(json.loads(genesis.payload_json)["configuration"]["risk_config"])
    replay = replay_journal(journal_path, config, verified_genesis=genesis, allow_incomplete=True)
    with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
        seal = journal_seal(connection)
        container = connection.execute("PRAGMA user_version").fetchone()[0]
    try:
        fresh_session._verify_previous(journal_path.parent.parent, config, None, None)
        successor = "ACCEPTED"
    except Exception as error:
        successor = f"REFUSED: {type(error).__name__}"
    expected = target - 1 if when == "inside" else target
    item = dict(kind=kind, when=when, container=container, compressed=compressed, records=len(records),
                killed_type_count=count, expected_count=expected, seal_records=seal["records"],
                replay_tail=[r.event_type for r in replay.tail_records], control_tail=[r.event_type for r in replay.control_tail],
                successor=successor)
    item["ok"] = (container == 7 and compressed and count == expected and seal["records"] == len(records)
                  and successor.startswith("REFUSED"))
    return item


def run_probe(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for kind in TYPES:
        for when in WHEN:
            directory = output / f"{kind}_{when}"
            directory.mkdir()
            process = subprocess.run([sys.executable, "-B", "-s", "-m", __package__ + ".lr_journal_codec_crash_probe",
                                      "--child", str(directory), "--kind", kind, "--when", when],
                                     capture_output=True, text=True, timeout=900, env=dict(os.environ, PYTHONHASHSEED="0"))
            (directory / "child.log").write_text(process.stdout + process.stderr, encoding="utf-8")
            if process.returncode != 86:
                raise AssertionError((kind, when, process.returncode, process.stderr[-2000:]))
            item = judge(directory, kind, when)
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
    parser.add_argument("--kind", choices=tuple(TYPES))
    parser.add_argument("--when", choices=WHEN)
    args = parser.parse_args()
    if args.child:
        child(Path(args.child), args.kind, args.when)
    else:
        run_probe(args.output)


if __name__ == "__main__":
    main()
