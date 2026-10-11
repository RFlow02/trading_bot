"""WAL candidate qualification: real kill, native transactions and storage faults."""
from contextlib import closing
from pathlib import Path
from queue import Queue
import json,sqlite3,subprocess,sys,tempfile,time,unittest
from threading import Thread
from unittest.mock import patch
from recovery.recovery_files import durable_journal as module
from recovery.recovery_files.durable_journal import DurableJournal,JournalStorageError,JournalCompatibilityError,JournalConflictError,JournalIntegrityError,JournalValidationError
from recovery.recovery_files.session_ownership import SessionLease,SessionOwnershipError

ROOT=Path(__file__).resolve().parents[2]
def append(journal,identifier='confirmed',payload=None):
    return journal.append(session_id='session',record_id=identifier,event_type='START',correlation_id=identifier,payload=payload or {'value':1})

class WalDurabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='stark-wal-');self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'journal.sqlite3'
    def journal(self,**kw):
        j=DurableJournal(self.path,**kw);self.addCleanup(j.close);return j
    def child(self,code,*args):
        p=subprocess.Popen([sys.executable,'-B','-c',code,str(self.path),*args],cwd=ROOT,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.PIPE,text=True)
        def cleanup():
            if p.poll() is None:p.kill();p.wait(timeout=10)
            for stream in (p.stdin,p.stdout,p.stderr):stream.close()
        self.addCleanup(cleanup)
        messages=Queue();Thread(target=lambda: messages.put(p.stdout.readline()),daemon=True).start()
        line=messages.get(timeout=20)
        self.assertEqual(line.strip(),'READY',p.stderr.read() if p.poll() is not None else line)
        return p
    def test_explicit_modes_and_legacy_reopen_never_convert(self):
        for mode,sync in (('DELETE',3),('WAL',2)):
            self.path=Path(self.temp.name)/(mode+'.db')
            j=self.journal(storage_mode=mode);first=append(j);j.close()
            j=self.journal();self.assertEqual(j.storage_mode,mode)
            self.assertEqual(j._connection.execute('PRAGMA synchronous').fetchone(),(sync,))
            self.assertEqual(j.read_records(),(first,));j.close()
            with self.assertRaisesRegex(JournalCompatibilityError,'migration'):
                self.journal(storage_mode='WAL' if mode=='DELETE' else 'DELETE')
            self.assertEqual(self.journal().storage_mode,mode)
    def test_unfixed_sqlite_wal_is_rejected_and_legacy_is_supported(self):
        with patch.object(module.sqlite3,'sqlite_version_info',(3,50,4)):
            with self.assertRaisesRegex(JournalCompatibilityError,'WAL-reset'):
                self.journal(storage_mode='WAL')
            self.path=Path(self.temp.name)/'legacy.db'
            self.assertEqual(self.journal(storage_mode='DELETE').storage_mode,'DELETE')
    def test_unsupported_mode_cannot_fallback(self):
        with self.assertRaises(JournalValidationError):self.journal(storage_mode='NORMAL')
    def test_order_duplicates_and_atomic_commit_with_concurrent_ro_reader(self):
        j=self.journal(storage_mode='WAL')
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,isolation_level=None)) as reader:
            seen=[]
            j._connection.set_trace_callback(lambda sql: seen.append(reader.execute('SELECT count(*) FROM journal_records').fetchone()[0]) if sql=='COMMIT' else None)
            for kind in ('START','PREPARED','FEEDBACK','CHECKPOINT'):
                j.append(session_id='s',record_id=kind,event_type=kind,correlation_id='cycle',payload={'kind':kind})
            self.assertEqual(seen,[0,1,2,3]);self.assertEqual(len(j.read_records()),4)
            with self.assertRaises(JournalConflictError):append(j,'START')
            self.assertEqual(reader.execute('SELECT event_type FROM journal_records ORDER BY sequence').fetchall(),[(k,) for k in ('START','PREPARED','FEEDBACK','CHECKPOINT')])
    def test_process_kills_before_during_after_commit_atomic_prefix(self):
        for mode in ('DELETE','WAL'):
            for phase,delay in (('before',0),('during',0),('during',.001),('after',0)):
                with self.subTest(mode=mode,phase=phase,delay=delay):
                    self.path=Path(self.temp.name)/(mode+phase+str(delay)+'.db')
                    j=self.journal(storage_mode=mode);append(j);j.close()
                    code='''
import sys
from recovery.recovery_files.durable_journal import DurableJournal
j=DurableJournal(sys.argv[1]);j._connection.execute('PRAGMA wal_autocheckpoint=0')
phase=sys.argv[2]
def trace(sql):
    if sql=='COMMIT' and phase!='after':
        print('READY',flush=True);sys.stdin.readline()
j._connection.set_trace_callback(trace)
j.append(session_id='s',record_id='ambiguous',event_type='PREPARED',correlation_id='c',payload={'large':'x'*2000000})
if phase=='after':print('READY',flush=True);sys.stdin.readline()
'''
                    p=self.child(code,phase)
                    if phase=='during':p.stdin.write('go\n');p.stdin.flush();time.sleep(delay)
                    p.kill();p.wait(timeout=10)
                    self.assertNotEqual(p.returncode,0)
                    j=self.journal();ids=[r.record_id for r in j.read_records()]
                    self.assertEqual(ids[0],'confirmed');self.assertIn(ids,[['confirmed'],['confirmed','ambiguous']])
                    if phase=='before':self.assertEqual(ids,['confirmed'])
                    if phase=='after':self.assertEqual(ids,['confirmed','ambiguous'])
                    self.assertEqual(j._connection.execute('PRAGMA integrity_check').fetchone(),('ok',));j.close()
    def test_uncheckpointed_wal_shm_crash_and_ro_recovery(self):
        p=self.child('''
import sys
from recovery.recovery_files.durable_journal import DurableJournal
j=DurableJournal(sys.argv[1],storage_mode='WAL');j._connection.execute('PRAGMA wal_autocheckpoint=0')
for i in range(8):j.append(session_id='s',record_id=str(i),event_type='CHECKPOINT',correlation_id='c',payload={'i':i})
print('READY',flush=True);sys.stdin.readline()
''')
        self.assertTrue(Path(str(self.path)+'-wal').exists());self.assertTrue(Path(str(self.path)+'-shm').exists())
        p.kill();p.wait(timeout=10)
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)) as reader:
            self.assertEqual(reader.execute('SELECT count(*) FROM journal_records').fetchone(),(8,))
        j=self.journal();self.assertEqual(len(j.read_records()),8);j.close()
        self.assertEqual(len(self.journal().read_records()),8)
    def test_commit_succeeded_but_response_lost_is_never_assumed_absent(self):
        j=self.journal(storage_mode='WAL');real=j._connection
        class Ambiguous:
            def __getattr__(self,k):return getattr(real,k)
            def execute(self,sql,*args):
                result=real.execute(sql,*args)
                if sql=='COMMIT':raise sqlite3.OperationalError('lost completion after COMMIT')
                return result
        j._connection=Ambiguous()
        with self.assertRaises(JournalStorageError):append(j,'ambiguous')
        self.assertIsNone(j._connection)
        j=self.journal();self.assertEqual([r.record_id for r in j.read_records()],['ambiguous'])
        with self.assertRaises(JournalConflictError):append(j,'ambiguous')
    def test_real_sqlite_full_and_readonly_fail_closed(self):
        for fault in ('full','readonly'):
            self.path=Path(self.temp.name)/(fault+'.db');j=self.journal(storage_mode='WAL');first=append(j)
            j.checkpoint('TRUNCATE')
            if fault=='full':
                pages=j._connection.execute('PRAGMA page_count').fetchone()[0]
                j._connection.execute(f'PRAGMA max_page_count={pages}')
            else:j._connection.execute('PRAGMA query_only=ON')
            with self.assertRaises(JournalStorageError):append(j,'denied',{'large':'x'*2000000})
            self.assertIsNone(j._connection);self.assertEqual(self.journal().read_records(),(first,))
    def test_checkpoint_reader_pins_wal_then_truncate_preserves_records(self):
        j=self.journal(storage_mode='WAL');append(j)
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,isolation_level=None)) as r:
            r.execute('BEGIN');r.execute('SELECT * FROM journal_records').fetchall()
            for i in range(30):append(j,str(i),{'data':'x'*5000})
            busy,logged,copied=j.checkpoint('PASSIVE');self.assertGreater(logged,copied)
            self.assertEqual(j.checkpoint('TRUNCATE')[0],1)
            self.assertEqual(r.execute('SELECT count(*) FROM journal_records').fetchone(),(1,))
            r.execute('ROLLBACK')
        self.assertEqual(j.checkpoint('TRUNCATE'),(0,0,0));self.assertEqual(Path(str(self.path)+'-wal').stat().st_size,0)
        self.assertEqual(len(j.read_records()),31)
    def test_auto_checkpoint_and_bounded_wal_failure(self):
        j=self.journal(storage_mode='WAL');j._connection.execute('PRAGMA wal_autocheckpoint=1')
        for i in range(10):append(j,str(i))
        self.assertEqual(j.checkpoint('PASSIVE')[0],0)
        with patch.object(module,'WAL_MAX_BYTES',1):
            with self.assertRaisesRegex(JournalStorageError,'capacity'):append(j,'over')
        self.assertIsNone(j._connection);self.assertEqual(len(self.journal().read_records()),10)
    def test_tampering_and_writer_lock_fail_closed(self):
        j=self.journal(storage_mode='WAL');append(j);j.close()
        with closing(sqlite3.connect(self.path,isolation_level=None)) as c:
            c.execute("UPDATE journal_records SET payload_json='{} '")
        with self.assertRaises(JournalIntegrityError):self.journal()
        self.path=Path(self.temp.name)/'locked.db';j=self.journal(storage_mode='WAL')
        with closing(sqlite3.connect(self.path,isolation_level=None)) as c:
            c.execute('BEGIN IMMEDIATE')
            with self.assertRaises(JournalStorageError):append(j)
            c.execute('ROLLBACK')
        self.assertEqual(self.journal().read_records(),())
    def test_process_death_releases_session_lease(self):
        p=self.child('''
import sys
from pathlib import Path
from recovery.recovery_files.session_ownership import SessionLease
lease=SessionLease(Path(sys.argv[1]).parent)
print('READY',flush=True);sys.stdin.readline()
''')
        with self.assertRaises(SessionOwnershipError):SessionLease(self.path.parent)
        p.kill();p.wait(timeout=10)
        lease=SessionLease(self.path.parent);lease.require_owned();lease.close()
    def test_native_history_uncheckpointed_wal_crash_hash_chain_and_inspection(self):
        p=self.child('''
import sys
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_tests.test_history_inspection import history
j=DurableJournal(sys.argv[1],storage_mode='WAL');j._connection.execute('PRAGMA wal_autocheckpoint=0')
history(j)
print('READY',flush=True);sys.stdin.readline()
''')
        p.kill();p.wait(timeout=10)
        from recovery.recovery_files.history_inspection import inspect_recovery_history
        from integration.integration_tests.test_risk_paper_closed_loop import session_config
        from recovery.recovery_files.sqlite_recovery import preflight_sqlite_recovery
        preflight_sqlite_recovery(self.path)
        j=self.journal();genesis=j.read_records()[0]
        checked=inspect_recovery_history(self.path,session_config(),verified_genesis=genesis)
        self.assertIsNotNone(checked.candidate);self.assertFalse(checked.tail_records)
        first=next(r for r in j.read_records() if r.event_type=='RECOVERY_CYCLE_STARTED')
        payload=json.loads(first.payload_json);payload['decision_processed_at_ms']+=1
        j._connection.execute('UPDATE journal_records SET payload_json=? WHERE record_id=?',
            (module._canonical_payload(payload),first.record_id))
        with self.assertRaises(ValueError):inspect_recovery_history(self.path,session_config(),verified_genesis=genesis)
    def test_preflight_refuses_unfixed_wal_runtime_without_changing_file(self):
        from recovery.recovery_files.sqlite_recovery import preflight_sqlite_recovery
        j=self.journal(storage_mode='WAL');append(j);j.close();original=self.path.read_bytes()
        with patch.object(module.sqlite3,'sqlite_version_info',(3,50,4)):
            with self.assertRaises(JournalCompatibilityError):preflight_sqlite_recovery(self.path)
        self.assertEqual(self.path.read_bytes(),original)
    def test_sealed_reader_preserves_bytes_and_live_reader_uses_original_wal(self):
        from recovery.recovery_files.durable_journal import read_only_journal_uri
        j=self.journal(storage_mode='WAL');append(j)
        self.assertTrue(read_only_journal_uri(self.path).endswith('?mode=ro'))
        with closing(sqlite3.connect(read_only_journal_uri(self.path),uri=True)) as reader:
            self.assertEqual(reader.execute('SELECT count(*) FROM journal_records').fetchone(),(1,))
        j.close();before={p.name:p.read_bytes() for p in self.path.parent.iterdir()}
        with closing(sqlite3.connect(read_only_journal_uri(self.path),uri=True)) as reader:
            self.assertEqual(reader.execute('SELECT count(*) FROM journal_records').fetchone(),(1,))
        self.assertEqual({p.name:p.read_bytes() for p in self.path.parent.iterdir()},before)
    def test_checkpoint_io_fault_closes_instance_without_losing_confirmed_prefix(self):
        j=self.journal(storage_mode='WAL');first=append(j);real=j._connection
        class Fault:
            def __getattr__(self,name):return getattr(real,name)
            def execute(self,sql,*args):
                if sql.startswith('PRAGMA wal_checkpoint'):
                    error=sqlite3.OperationalError('fixture disk I/O error');error.sqlite_errorcode=sqlite3.SQLITE_IOERR
                    raise error
                return real.execute(sql,*args)
        j._connection=Fault()
        with self.assertRaisesRegex(JournalStorageError,'checkpoint failed'):j.checkpoint('FULL')
        self.assertIsNone(j._connection);self.assertEqual(self.journal().read_records(),(first,))

if __name__=='__main__':unittest.main()
