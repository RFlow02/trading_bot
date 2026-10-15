"""Derived crash fixtures from a completed engineering journal; offline only.

These copies are deliberately truncated test fixtures, never historical evidence
or authorization to restore a live session. The source must be quiescent.
"""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from recovery.recovery_files.durable_journal import DurableJournal,read_only_journal_uri
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.state_bridge import restore_owners,RecoveryIncompleteError,_state
from recovery.recovery_files import state_codec as codec
from research.run_mexc_recovery_shadow import risk_config
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import sha256_file
from .offline import offline_only
from .evidence import save


def check(journal,output):
    journal,output=Path(journal).resolve(),Path(output).resolve()
    if output.is_relative_to(journal.parent):
        raise ValueError('derived fault fixtures must be separate from the producer journal')
    output.mkdir(parents=True,exist_ok=False)
    before=sha256_file(journal)
    wal=Path(str(journal)+'-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('quiescent checkpointed source required; nonempty WAL remains')
    with closing(sqlite3.connect(read_only_journal_uri(journal),uri=True)) as source:
        rows=DurableJournal._read_checked(source)
        anchor=rows[0]
        config=risk_config(json.loads(anchor.payload_json)['configuration']['risk_config'])
        completed=(len(rows)-1)//4
        if completed<2000 or rows[-1].event_type!='RECOVERY_STATE_CHECKPOINT':
            raise ValueError('a completed >=2000-cycle engineering trajectory is required')
        save(output/'FIXTURE_SOURCE.json',dict(kind='DERIVED_SYNTHETIC_FAULT_FIXTURES',source_sha256=before,
            genesis=asdict(anchor),source_cycles=completed,not_live_recovery_authority=True))
        cases=[]
        for cycles,tail in [(n,0) for n in (1,101,999,1500,2000)]+[(1500,n) for n in (1,2,3)]:
            path=output/f'cycles_{cycles}_tail_{tail}.sqlite3'
            with closing(sqlite3.connect(path)) as copy:
                source.backup(copy)
            # Make the declared cut in a derived copy and crash immediately
            # after a FULL WAL COMMIT. No close/checkpoint runs in the child.
            script="""import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1],isolation_level=None)
c.execute('PRAGMA journal_mode=WAL')
c.execute('PRAGMA synchronous=FULL')
c.execute('PRAGMA wal_autocheckpoint=0')
c.execute('BEGIN IMMEDIATE')
c.execute('DELETE FROM journal_records WHERE sequence>?',(int(sys.argv[2]),))
c.execute('UPDATE journal_records SET payload_json=payload_json WHERE sequence=1')
c.execute('COMMIT')
os._exit(73)
"""
            crashed=subprocess.run([sys.executable,'-B','-I','-c',script,str(path),str(1+4*cycles+tail)],check=False)
            if crashed.returncode!=73 or not Path(str(path)+'-wal').exists():
                raise AssertionError('declared WAL crash boundary was not produced')
            inspection=inspect_recovery_history(path,config,verified_genesis=anchor)
            expected=('T00','T01','T02','T03')[tail]
            if inspection.tail_status.value!=expected:
                raise AssertionError((inspection.tail_status,expected))
            if tail:
                try:restore_owners(path,config,verified_genesis=anchor)
                except RecoveryIncompleteError:pass
                else:raise AssertionError('unresolved tail restored as a complete state')
                digest=inspection.candidate.snapshot_sha256
            else:
                restored=restore_owners(path,config,verified_genesis=anchor)
                state=_state(restored.order_store,restored.audit_trail,restored.accounting_state,
                    restored.processed_fill_ids,restored.risk_session,restored.id_generator,restored.local_time_guard)
                if state!=inspection.candidate.read_snapshot()['owners']:
                    raise AssertionError('independent inspection and restoration disagree')
                digest=codec.digest(state)
            cases.append(dict(cycles=cycles,tail=tail,status='PASS',tail_status=expected,state_sha256=digest,
                              crash_after_full_wal_commit=True,child_exit=73))
    if sha256_file(journal)!=before:
        raise AssertionError('source changed during derived fixture validation')
    save(output/'RESULTS.json',dict(source_unchanged=True,cases=cases))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--journal',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    with offline_only():check(args.journal,args.output)


if __name__=='__main__':main()
