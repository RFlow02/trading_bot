"""Ephemeral offline join index. Never an operational journal or recovery DB."""
import sqlite3,json
from dataclasses import asdict
from common.temporal_engine import ObservationEvent
from common.research_encoding import encoded


class TemporalDiskIndex:
    def __init__(self,path,*,cache_kib=2048,batch_size=128):
        if type(cache_kib) is not int or not 64<=cache_kib<=16384:raise ValueError('bounded SQLite cache required')
        if type(batch_size) is not int or not 1<=batch_size<=512:raise ValueError('bounded query batch required')
        # Caller creates a fresh temporary directory; never open an existing DB.
        from pathlib import Path
        with Path(path).open('xb'):pass
        self.db=sqlite3.connect(str(path));self.batch_size=batch_size;self.writes=0
        try:self._initialize(cache_kib)
        except BaseException:
            self.db.close();raise

    def _initialize(self,cache_kib):
        self.db.execute('PRAGMA cache_size=-'+str(cache_kib));self.db.execute('PRAGMA mmap_size=0')
        self.db.execute('PRAGMA temp_store=FILE');self.db.execute('PRAGMA synchronous=NORMAL')
        self.db.executescript('''
            CREATE TABLE identities(k TEXT PRIMARY KEY,fingerprint TEXT NOT NULL) WITHOUT ROWID;
            CREATE TABLE policies(k TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE quotes(id INTEGER PRIMARY KEY,k TEXT,epoch INTEGER,source INTEGER,available INTEGER,payload TEXT);
            CREATE INDEX quote_source ON quotes(k,epoch,source DESC,id DESC);
            CREATE INDEX quote_available ON quotes(k,epoch,available DESC,id DESC);
            CREATE INDEX quote_cadence ON quotes(k,epoch,id);
            CREATE TABLE pending(id INTEGER PRIMARY KEY,k TEXT,epoch INTEGER,target INTEGER,horizon INTEGER,payload TEXT);
            CREATE INDEX pending_target ON pending(k,epoch,target,id);
        ''');self.db.commit()

    def close(self):self.db.close()

    def _write(self):
        self.writes+=1
        if self.writes%512==0:self.db.commit()

    @staticmethod
    def key(key):return encoded(key).decode('utf-8').strip()

    def identity(self,key,fingerprint):
        k=self.key(key);old=self.db.execute('SELECT fingerprint FROM identities WHERE k=?',(k,)).fetchone()
        if old:return 'DUPLICATE' if old[0]==fingerprint else 'CONFLICT'
        self.db.execute('INSERT INTO identities VALUES(?,?)',(k,fingerprint));self._write();return 'NEW'

    def policy(self,key):
        result=self.db.execute('INSERT OR IGNORE INTO policies VALUES(?)',(key,));self._write()
        return result.rowcount==1

    def quote(self,key,epoch,event):
        self.db.execute('INSERT INTO quotes(k,epoch,source,available,payload) VALUES(?,?,?,?,?)',
            (self.key(key),epoch,event.source_ns,event.available_ns,encoded(asdict(event)).decode('utf-8')));self._write()

    def cadence(self,key,epoch,after,cutoff):
        cursor=self.db.execute('SELECT id,payload,available FROM quotes INDEXED BY quote_cadence WHERE k=? AND epoch=? AND id>? ORDER BY id',
            (self.key(key),epoch,after))
        try:
            while batch:=cursor.fetchmany(self.batch_size):
                for seq,payload,available in batch:
                    if available>cutoff:return
                    yield seq,ObservationEvent(**json.loads(payload))
        finally:cursor.close()

    def entry(self,key,epoch,event,config):
        k=self.key(key)
        if config.entry_age_clock=='SOURCE':
            operator='<' if config.strict_source_before else '<='
            source=self.db.execute('SELECT id FROM quotes WHERE k=? AND epoch=? AND source '+operator+' ? ORDER BY source DESC,id DESC LIMIT 1',
                (k,epoch,event.source_ns)).fetchone()
        else:source=self.db.execute('SELECT max(id) FROM quotes WHERE k=? AND epoch=?',(k,epoch)).fetchone()
        available=self.db.execute('SELECT id FROM quotes WHERE k=? AND epoch=? AND available<=? ORDER BY available DESC,id DESC LIMIT 1',
            (k,epoch,event.received_ns)).fetchone()
        if not source or source[0] is None or not available:return None
        payload=self.db.execute('SELECT payload FROM quotes WHERE id=?',(min(source[0],available[0]),)).fetchone()
        return ObservationEvent(**json.loads(payload[0]))

    def pending(self,reference,horizon):
        event=reference['event'];payload=dict(reference,event=asdict(event),entry=None if reference['entry'] is None else asdict(reference['entry']))
        self.db.execute('INSERT INTO pending(k,epoch,target,horizon,payload) VALUES(?,?,?,?,?)',
            (self.key(event.key),reference['epoch'],event.received_ns+horizon,horizon,encoded(payload).decode('utf-8')));self._write()

    def jobs(self,key=None,epoch=None,up_to=None):
        clauses=[];args=[]
        if key is not None:clauses+=['k=?','epoch=?'];args+=[self.key(key),epoch]
        if up_to is not None:clauses.append('target<=?');args.append(up_to)
        while True:
            where=' AND '.join(clauses) if clauses else '1'
            ordering='target,id' if key is not None else 'id'
            batch=self.db.execute('SELECT id,horizon,payload FROM pending WHERE '+where+' ORDER BY '+ordering+' LIMIT ?',
                (*args,self.batch_size)).fetchall()
            if not batch:break
            for seq,horizon,payload in batch:
                reference=json.loads(payload);reference['event']=ObservationEvent(**reference['event'])
                if reference['entry'] is not None:reference['entry']=ObservationEvent(**reference['entry'])
                yield seq,reference,horizon

    def done(self,seq):self.db.execute('DELETE FROM pending WHERE id=?',(seq,));self._write()
