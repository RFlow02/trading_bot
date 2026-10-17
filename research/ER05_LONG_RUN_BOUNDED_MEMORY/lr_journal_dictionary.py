"""PROTOTYPE: build the fixed zlib dictionary of journal container 7 (STARK_JOURNAL_ZLIB_DICT_V1).

Reproducible: two short offline sessions (churn and fills, session identity fixed) run on
container 4; one record of each cycle type from a few mid-session cycles of each session forms
the dictionary (at most 32 KiB, the most frequent record types last, where zlib finds them
cheapest). The file is written once, named by its SHA-256, and never changed: a new
dictionary is a new file and a new digest, declared by new journals only.

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_journal_dictionary --work DIR [--write]
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import UUID

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import fresh_session, journal_codec
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run

ORDER = ("RECOVERY_CYCLE_STARTED", "PAPER_FEEDBACK_OBSERVED", "RECOVERY_STATE_CHECKPOINT", "OMS_PREPARED_BATCH")
CYCLES = (60, 61, 62, 63)
LIMIT = 32768


def records(work, scenario):
    out = Path(work) / scenario
    with offline_only(), patch.object(fresh_session, "uuid4", return_value=UUID(int=0x5717)):
        run(out, json.loads(_venue_market()), duration=1800, scenario=scenario, limit=120)
    journal = next((out / "recovery").glob("session-*/journal.sqlite3"))
    with closing(sqlite3.connect(read_only_journal_uri(journal), uri=True)) as connection:
        return DurableJournal._read_checked(connection)


def build(work):
    chosen = {kind: [] for kind in ORDER}
    for scenario in ("churn", "fills"):
        for record in records(work, scenario):
            payload = json.loads(record.payload_json)
            cycle = payload.get("cycle_id") or payload.get("decision_id") or payload.get("observing_cycle_id") \
                or record.record_id.rsplit(":checkpoint", 1)[0]
            if record.event_type in chosen and any(str(cycle).endswith(f":cycle:{n}") for n in CYCLES):
                chosen[record.event_type].append(record.payload_json.encode("utf-8"))
    data = b"".join(b"".join(chosen[kind]) for kind in ORDER)
    return data[-LIMIT:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = build(args.work)
    digest = hashlib.sha256(data).hexdigest()
    print(json.dumps(dict(bytes=len(data), sha256=digest)))
    if args.write:
        journal_codec.DICTIONARIES.mkdir(exist_ok=True)
        target = journal_codec.DICTIONARIES / f"{digest}.zdict"
        if target.exists():
            if target.read_bytes() != data:
                raise SystemExit("a dictionary file with this digest exists and differs")
        else:
            target.write_bytes(data)
        print(target)


if __name__ == "__main__":
    main()
