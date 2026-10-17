"""Real child-process termination at the Q0/Q1 and Q1/Q2 WAL barriers.

os._exit skips Python cleanup; the parent reopens each original DB/WAL. This is
process-crash evidence, not a power-loss claim. No copied/truncated DB is used.
"""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from recovery.recovery_files.durable_journal import JournalRecord
from recovery.recovery_files.epoch_journal import TRANSITION
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests.epoch_fixture import observation, cycle_samples, barrier_samples
from recovery.recovery_tests.test_multi_epoch_session import _MultiEpoch
from recovery.recovery_tests.test_supervised_session import private_session
from research.run_mexc_supervised_paper import risk_config

CUTS=('before_begin','after_insert','before_commit','after_commit','before_completion',
      'after_completion','after_install','after_start','after_prepared','after_feedback','after_checkpoint')


def child(directory,cut,target):
    case=_MultiEpoch();case.setUp();case.base=directory
    samples=(observation(90),*cycle_samples(100),*cycle_samples(300),*barrier_samples(360),
             *cycle_samples(500),*barrier_samples(560),*cycle_samples(700))
    owner=case.boot(*samples,q0_expires_ms=5000)
    session=private_session(owner)
    for at in (100,300):case.cycle(owner,at)
    if target==2:
        case.renew(owner,360,expires_ms=6000)
        case.cycle(owner,500)
    metadata=dict(journal=str(session.path),genesis=asdict(session.genesis),
                  risk_config=json.loads(session.genesis.payload_json)['configuration']['risk_config'])
    with (directory/'reference.json').open('wb') as stream:
        stream.write(json.dumps(metadata).encode());stream.flush();os.fsync(stream.fileno())
    original_connection=session.journal._connection
    armed=False
    def crash():os._exit(86)
    class Connection:
        def __getattr__(self,name):return getattr(original_connection,name)
        def execute(self,sql,*arguments):
            if armed and sql=='BEGIN IMMEDIATE' and cut=='before_begin':crash()
            if armed and sql=='COMMIT' and cut=='before_commit':crash()
            value=original_connection.execute(sql,*arguments)
            if armed and sql.startswith('INSERT INTO journal_records') and cut=='after_insert':crash()
            if armed and sql=='COMMIT' and cut=='after_commit':crash()
            return value
    session.journal._connection=Connection()
    append=session.journal.append
    stages={'after_start':'RECOVERY_CYCLE_STARTED','after_prepared':'OMS_PREPARED_BATCH',
            'after_feedback':'PAPER_FEEDBACK_OBSERVED','after_checkpoint':'RECOVERY_STATE_CHECKPOINT'}
    def append_hook(**arguments):
        nonlocal armed
        if arguments['event_type']==TRANSITION:armed=True
        value=append(**arguments)
        if armed and stages.get(cut)==arguments['event_type']:crash()
        return value
    session.journal.append=append_hook
    sampler=session.timed_profile.clock_sampler
    count=0
    def sample():
        nonlocal count
        if count==4 and cut=='before_completion':crash()
        value=sampler();count+=1
        if count==5 and cut=='after_completion':crash()
        return value
    from dataclasses import replace
    session.timed_profile=replace(session.timed_profile,clock_sampler=sample)
    case.renew(owner,360 if target==1 else 560,expires_ms=7000)
    if cut=='after_install':crash()
    case.cycle(owner,500 if target==1 else 700)
    raise AssertionError('crash injection was not reached')


def run(output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    results=[]
    for target in (1,2):
        for cut in CUTS:
            directory=output/f'q{target}_{cut}';directory.mkdir()
            command=[sys.executable,'-B','-s','-m',__package__+'.crash_probe','--child',str(directory),'--cut',cut,'--target',str(target)]
            process=subprocess.run(command,capture_output=True,text=True,timeout=60)
            (directory/'child.log').write_text(process.stdout+process.stderr,encoding='utf-8')
            if process.returncode!=86:raise AssertionError((cut,target,process.returncode,process.stderr))
            ref=json.loads((directory/'reference.json').read_text())
            genesis=JournalRecord(**ref['genesis']);config=risk_config(ref['risk_config'])
            replay=replay_journal(ref['journal'],config,verified_genesis=genesis,allow_incomplete=True)
            expected=target-1 if cut in ('before_begin','after_insert','before_commit') else target
            assert replay.clock['active_index']==expected,(cut,replay.clock)
            assert not Path(ref['journal']).with_name('clean_halt.json').exists()
            # A new owner must inspect the original lineage and refuse this crashed predecessor.
            case=_MultiEpoch();case.setUp();case.base=directory
            try:
                try:case.boot(observation(90),q0_expires_ms=5000)
                except FreshSessionError as error:
                    assert 'quarantined or unresolved' in str(error),str(error)
                else:raise AssertionError('crashed predecessor authorized a successor')
            finally:case.doCleanups()
            item=dict(target=target,cut=cut,exit=86,active_epoch=expected,records=replay.records,
                      clock=replay.clock,control_tail=len(replay.control_tail),tail=len(replay.tail_records),
                      witness=replay.witness_sha256,successor='REFUSED')
            results.append(item)
            (output/'results.json').write_text(json.dumps(results,indent=1),encoding='utf-8')
            print(json.dumps(item),flush=True)
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output');parser.add_argument('--child');parser.add_argument('--cut');parser.add_argument('--target',type=int)
    args=parser.parse_args()
    if args.child:child(Path(args.child),args.cut,args.target)
    else:run(args.output)


if __name__=='__main__':main()
