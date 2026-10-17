"""B6 evidence V2: original captures and continuous V3 across an interleaved renewal."""
from contextlib import closing
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.epoch_trial import read_epoch_evidence, verify_epoch_trial_evidence
from recovery.recovery_files.trial_evidence import read_evidence, TrialEvidenceError, _line
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.run_mexc_supervised_paper import risk_config


class EpochTrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='stark-epoch-evidence-')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.out = cls.directory/'trial'
        with offline_only():
            cls.result = run(cls.out, json.loads(_venue_market()), duration=1800, scenario='flat', limit=360)
        cls.rows = read_epoch_evidence(cls.out/'trial_evidence.ndjson')
        cls.journal = next((cls.out/'recovery').glob('session-*/journal.sqlite3'))
        with closing(sqlite3.connect(read_only_journal_uri(cls.journal), uri=True)) as connection:
            cls.genesis = DurableJournal._read_checked(connection)[0]
        cls.config = risk_config(json.loads(cls.genesis.payload_json)['configuration']['risk_config'])

    def verify(self, rows):
        path = self.directory/(self.id().rsplit('.',1)[-1]+'.ndjson')
        previous = '0'*64
        with path.open('xb') as stream:
            for n, row in enumerate(rows):
                row.update(sequence=n, previous_sha256=previous)
                raw = _line(row).encode()
                stream.write(raw+b'\n')
                previous = hashlib.sha256(raw).hexdigest()
        return verify_epoch_trial_evidence(path,self.journal,verified_config=self.config,verified_genesis=self.genesis,
            expected_final_sha256=previous,frames_path=self.out/'frames.ndjson')

    def changed(self):
        return copy.deepcopy(self.rows)

    def test_original_chain_and_full_interleaved_acquisition_are_verified(self):
        self.assertEqual(self.result['evidence']['status'],'QUALIFIED_EVIDENCE')
        self.assertEqual(self.result['journal_report']['L2']['current_owner_differences'],[])
        self.assertEqual(len(self.result['renewals']),1)
        self.assertEqual(self.verify(self.changed())['status'],'QUALIFIED_EVIDENCE')

    def test_legacy_reader_refuses_new_schema(self):
        with self.assertRaises(TrialEvidenceError):
            read_evidence(self.out/'trial_evidence.ndjson')

    def test_rehashed_epoch_authority_change_is_rejected(self):
        rows=self.changed()
        next(r for r in rows if r['kind']=='CYCLE')['payload']['clock_authority']['active_epoch_id']='1'*64
        self.assertIn('CLOCK_AUTHORITY_DIFFERS',str(self.verify(rows)['problems']))

    def test_rehashed_missing_renewal_row_is_rejected(self):
        rows=[r for r in self.changed() if r['kind']!='RENEWAL']
        self.assertIn('RENEWAL_ROWS_NOT_CONTIGUOUS',str(self.verify(rows)['problems']))

    def test_rehashed_post_commit_completion_change_is_rejected(self):
        rows=self.changed()
        next(r for r in rows if r['kind']=='RENEWAL')['payload']['complete']['monotonic_after_ns']+=1
        self.assertIn('RENEWAL_COMPLETION_DIFFERS',str(self.verify(rows)['problems']))

    def test_original_receipt_epoch_cannot_be_replaced_with_current_epoch(self):
        rows=self.changed()
        first=next(r for r in rows if r['kind']=='CYCLE')['payload']['event_clock_bindings'][0]
        first['receipt_epoch'][0]=1
        self.assertIn('original input',str(self.verify(rows)['problems']))

    def test_rehashed_missing_input_binding_is_rejected(self):
        rows=self.changed()
        next(r for r in rows if r['kind']=='CYCLE')['payload']['event_clock_bindings'].pop()
        self.assertEqual(self.verify(rows)['status'],'UNQUALIFIED')

    def test_rehashed_duplicate_binding_cannot_replace_a_distinct_input(self):
        rows=self.changed()
        bindings=next(r for r in rows if r['kind']=='CYCLE')['payload']['event_clock_bindings']
        bindings[-1]=copy.deepcopy(bindings[0])
        self.assertIn('DUPLICATE_EVENT_CLOCK_BINDING',str(self.verify(rows)['problems']))

    def test_diagnostics_chain_does_not_restart_at_the_epoch(self):
        rows=self.changed()
        renewal=next(r['sequence'] for r in rows if r['kind']=='RENEWAL')
        cycle=next(r for r in rows if r['kind']=='CYCLE' and r['sequence']>renewal)
        cycle['payload']['execution_diagnostics']['paper_orders_chain_sha256']='0'*64
        self.assertIn('Paper order delta chain differs',str(self.verify(rows)['problems']))
