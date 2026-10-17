"""Disk-backed reference evidence rows, preserving exact canonical bytes and tail.

This is an offline verifier tool, not a runtime/recovery authority. It spills raw
validated rows to a separate derived SQLite file and caches at most 128 decoded
payloads. Existing semantic verification still reads every field and replays native
Paper; no evidence is dropped, compacted or regenerated.
"""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import sqlite3

from recovery.recovery_files.trial_evidence import GENESIS_SHA, TrialEvidenceError, _line


class _Payload(dict):
    def __init__(self,owner,index):
        # Keep the mapping nonempty for CPython's JSON encoder; items() yields
        # the actual fields, never this implementation detail.
        super().__init__(_disk_payload=True)
        self.owner,self.index=owner,index

    def _value(self):return self.owner.payload(self.index)
    def __getitem__(self,key):return self._value()[key]
    def get(self,key,default=None):return self._value().get(key,default)
    def items(self):return self._value().items()
    def keys(self):return self._value().keys()
    def values(self):return self._value().values()
    def __contains__(self,key):return key in self._value()
    def __iter__(self):return iter(self._value())
    def __len__(self):return len(self._value())


class DiskEvidenceRows:
    def __init__(self,path):
        self.path=Path(path);self.cache=OrderedDict()
        # Disposable reference cache: uniquely created, never modifies raw evidence.
        import tempfile
        handle=tempfile.NamedTemporaryFile(prefix='stark-evidence-reference-',suffix='.sqlite3',
                                            dir=self.path.parent,delete=False)
        self.database=Path(handle.name);handle.close()
        self.connection=sqlite3.connect(self.database)
        self.connection.execute('CREATE TABLE evidence(sequence INTEGER PRIMARY KEY, raw BLOB NOT NULL)')
        previous=GENESIS_SHA;self.count=0
        try:
            with self.path.open('rb') as stream:
                for n,raw in enumerate(stream):
                    if not raw.endswith(b'\n'):raise TrialEvidenceError('truncated reference evidence')
                    row=json.loads(raw[:-1])
                    if (row.get('schema')!='STARK_TRIAL_EVIDENCE_V2' or row.get('sequence')!=n
                            or row.get('previous_sha256')!=previous or _line(row).encode()!=raw[:-1]):
                        raise TrialEvidenceError('reference evidence schema, chain or canonical bytes differ')
                    previous=hashlib.sha256(raw[:-1]).hexdigest()
                    self.connection.execute('INSERT INTO evidence VALUES (?,?)',(n,raw[:-1]))
                    self.count=n+1
                    if n%1000==999:self.connection.commit()
            self.connection.commit()
        except BaseException:
            self.close();raise

    def __len__(self):return self.count

    def _row(self,index,raw):
        row=json.loads(raw)
        self.cache[index]=row.pop('payload')
        self.cache.move_to_end(index)
        while len(self.cache)>128:self.cache.popitem(last=False)
        row['payload']=_Payload(self,index)
        return row

    def __getitem__(self,index):
        if type(index) is not int:raise TypeError('integer reference row index required')
        if index<0:index+=self.count
        found=self.connection.execute('SELECT raw FROM evidence WHERE sequence=?',(index,)).fetchone()
        if found is None:raise IndexError(index)
        return self._row(index,found[0])

    def __iter__(self):
        cursor=self.connection.execute('SELECT sequence,raw FROM evidence ORDER BY sequence')
        while batch:=cursor.fetchmany(128):
            for index,raw in batch:yield self._row(index,raw)

    def payload(self,index):
        value=self.cache.get(index)
        if value is None:
            raw=self.connection.execute('SELECT raw FROM evidence WHERE sequence=?',(index,)).fetchone()[0]
            value=json.loads(raw)['payload'];self.cache[index]=value
        self.cache.move_to_end(index)
        while len(self.cache)>128:self.cache.popitem(last=False)
        return value

    def close(self):
        if getattr(self,'connection',None) is not None:
            self.connection.close();self.connection=None
        # Keep the derived cache as reviewable evidence; it is never authoritative.

    def __del__(self):self.close()
