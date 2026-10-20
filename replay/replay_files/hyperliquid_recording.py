"""Public capture using the existing DurableJournal, with bounded storage and seals.
An incomplete/crashed capture may be inspected, never promoted to loss-free input.
"""
from pathlib import Path
import hashlib,json
from recovery.recovery_files.durable_journal import DurableJournal


def encoded(value):
    return (json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False)+'\n').encode()


class HyperliquidRecording:
    def __init__(self,path,*,header,max_bytes=256*1024*1024):
        self.root=Path(path);self.root.mkdir(parents=True,exist_ok=False)
        if type(max_bytes) is not int or max_bytes<65536:raise ValueError('recording byte budget too small')
        self.max_bytes=max_bytes;self.bytes=0;self.sequence=0;self.closed=False
        self.header=header
        (self.root/'header.json').write_bytes(encoded(header))
        self.journal=DurableJournal(self.root/'capture.sqlite3')
        self._manifest('OPEN')

    def _manifest(self,status,reason=None):
        value=dict(schema='STARK_HL_PUBLIC_CAPTURE_V1',status=status,reason=reason,
            header_sha256=hashlib.sha256((self.root/'header.json').read_bytes()).hexdigest(),
            count=self.sequence,payload_bytes=self.bytes,max_bytes=self.max_bytes,
            credentials=False,signing=False,venue_orders=0)
        if status!='OPEN':
            value['database_sha256']=hashlib.sha256((self.root/'capture.sqlite3').read_bytes()).hexdigest()
        temp=self.root/'manifest.tmp';temp.write_bytes(encoded(value));temp.replace(self.root/'manifest.json')

    def append(self,kind,payload):
        if self.closed:raise RuntimeError('capture closed')
        body=encoded(payload)
        if len(body)>2*1024*1024 or self.bytes+len(body)>self.max_bytes:
            raise ValueError('CAPTURE_BYTE_BUDGET_EXHAUSTED')
        self.journal.append(session_id='hl-public',record_id=f'event-{self.sequence+1}',event_type=kind,
                            correlation_id='capture',payload=payload)
        self.sequence+=1;self.bytes+=len(body)

    def close(self,complete=True,reason=None):
        if self.closed:return
        self.journal.checkpoint('TRUNCATE');self.journal.close();self.closed=True
        self._manifest('COMPLETE' if complete else 'UNAVAILABLE',reason)


def read_recording(path,*,allow_incomplete=False):
    root=Path(path);manifest=json.loads((root/'manifest.json').read_bytes())
    if manifest['schema']!='STARK_HL_PUBLIC_CAPTURE_V1':raise ValueError('capture schema differs')
    if manifest['status']!='COMPLETE' and not allow_incomplete:raise ValueError('capture incomplete/unavailable')
    if hashlib.sha256((root/'header.json').read_bytes()).hexdigest()!=manifest['header_sha256']:
        raise ValueError('capture header checksum differs')
    if 'database_sha256' in manifest and hashlib.sha256((root/'capture.sqlite3').read_bytes()).hexdigest()!=manifest['database_sha256']:
        raise ValueError('capture database checksum differs')
    with DurableJournal(root/'capture.sqlite3') as journal:rows=journal.read_records()
    if manifest['status']=='COMPLETE' and len(rows)!=manifest['count']:raise ValueError('capture count differs')
    return json.loads((root/'header.json').read_bytes()),[(r.event_type,json.loads(r.payload_json)) for r in rows],manifest
