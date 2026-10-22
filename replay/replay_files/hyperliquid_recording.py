"""Public capture using the existing DurableJournal, with bounded storage and seals.
An incomplete/crashed capture may be inspected, never promoted to loss-free input.
"""
from pathlib import Path
import hashlib,json,sqlite3
from contextlib import closing
from recovery.recovery_files.durable_journal import DurableJournal,iter_checked,read_only_journal_uri

PREPARATION_SCHEMA='STARK_HL_CAPTURE_PREPARATION_V1'


def encoded(value):
    return (json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False)+'\n').encode()


def file_sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


class HyperliquidRecording:
    @classmethod
    def prepare(cls,path,*,max_bytes=256*1024*1024):
        """Allocate storage on its owner thread; no header or market fact yet."""
        if type(max_bytes) is not int or max_bytes<65536:raise ValueError('recording byte budget too small')
        self=cls.__new__(cls)
        self.root=Path(path);self.root.mkdir(parents=True,exist_ok=False)
        self.max_bytes=max_bytes;self.bytes=0;self.sequence=0;self.closed=False
        self.header=None;self.journal=None
        self._manifest('PREPARING')
        try:self.journal=DurableJournal(self.root/'capture.sqlite3')
        except BaseException as error:
            self.closed=True;self._manifest('UNAVAILABLE',(type(error).__name__+':'+str(error))[:1000]);raise
        return self

    def activate(self,header):
        """Write the immutable final header once, after the real start barrier."""
        if self.closed or self.header is not None:raise RuntimeError('capture header already finalized or closed')
        raw=encoded(header)
        if len(raw)>4*1024*1024:raise ValueError('capture header budget exhausted')
        with (self.root/'header.json').open('xb') as out:out.write(raw)
        self.header=json.loads(raw)
        self._manifest('OPEN')

    def __init__(self,path,*,header,max_bytes=256*1024*1024):
        if type(max_bytes) is not int or max_bytes<65536:raise ValueError('recording byte budget too small')
        header_bytes=encoded(header)
        if len(header_bytes)>4*1024*1024:raise ValueError('capture header budget exhausted')
        self.root=Path(path);self.root.mkdir(parents=True,exist_ok=False)
        self.max_bytes=max_bytes;self.bytes=0;self.sequence=0;self.closed=False
        self.header=header
        (self.root/'header.json').write_bytes(header_bytes)
        self.journal=DurableJournal(self.root/'capture.sqlite3')
        self._manifest('OPEN')

    def _manifest(self,status,reason=None,diagnostics=None):
        prepared=self.header is None
        value=dict(schema=PREPARATION_SCHEMA if prepared else 'STARK_HL_PUBLIC_CAPTURE_V1',status=status,reason=reason,
            header_sha256=None if prepared else file_sha256(self.root/'header.json'),
            count=self.sequence,payload_bytes=self.bytes,max_bytes=self.max_bytes,
            credentials=False,signing=False,venue_orders=0)
        if status not in ('OPEN','PREPARING') and (self.root/'capture.sqlite3').exists():
            value['database_sha256']=file_sha256(self.root/'capture.sqlite3')
        if diagnostics is not None:
            if type(diagnostics) is not dict or len(encoded(diagnostics))>8192:raise ValueError('capture failure diagnostics exceed budget')
            value['failure_diagnostics']=diagnostics
        temp=self.root/'manifest.tmp';temp.write_bytes(encoded(value));temp.replace(self.root/'manifest.json')

    def append(self,kind,payload):
        if self.closed:raise RuntimeError('capture closed')
        if self.header is None:raise RuntimeError('capture header not finalized')
        body=encoded(payload)
        if len(body)>2*1024*1024 or self.bytes+len(body)>self.max_bytes:
            raise ValueError('CAPTURE_BYTE_BUDGET_EXHAUSTED')
        self.journal.append(session_id='hl-public',record_id=f'event-{self.sequence+1}',event_type=kind,
                            correlation_id='capture',payload=payload)
        self.sequence+=1;self.bytes+=len(body)
        disk=sum(p.stat().st_size for p in self.root.iterdir() if p.is_file())
        if disk>4*self.max_bytes+4*1024*1024:raise ValueError('CAPTURE_PHYSICAL_STORAGE_BUDGET_EXHAUSTED')

    def close(self,complete=True,reason=None,*,diagnostics=None):
        if self.closed:return
        if complete and self.header is None:raise RuntimeError('capture header not finalized')
        try:
            if self.journal is not None:self.journal.checkpoint('TRUNCATE')
        finally:
            if self.journal is not None:self.journal.close()
            self.closed=True
        self._manifest('COMPLETE' if complete else 'UNAVAILABLE',reason,diagnostics)


def recording_info(path,*,allow_incomplete=False):
    root=Path(path);manifest=json.loads((root/'manifest.json').read_bytes())
    if manifest.get('schema')==PREPARATION_SCHEMA:raise ValueError('capture header not finalized; preparation is not evidence')
    if manifest['schema']!='STARK_HL_PUBLIC_CAPTURE_V1':raise ValueError('capture schema differs')
    if manifest['status']!='COMPLETE' and not allow_incomplete:raise ValueError('capture incomplete/unavailable')
    if (root/'header.json').stat().st_size>4*1024*1024:raise ValueError('capture header budget exhausted')
    if manifest['status'] not in ('OPEN','COMPLETE','UNAVAILABLE'):raise ValueError('capture state invalid')
    for key in ('count','payload_bytes','max_bytes'):
        if type(manifest.get(key)) is not int or manifest[key]<0:raise ValueError('capture limits invalid')
    if file_sha256(root/'header.json')!=manifest['header_sha256']:
        raise ValueError('capture header checksum differs')
    if manifest['status']=='COMPLETE' and 'database_sha256' not in manifest:raise ValueError('capture seal missing')
    if 'database_sha256' in manifest and file_sha256(root/'capture.sqlite3')!=manifest['database_sha256']:
        raise ValueError('capture database checksum differs')
    return json.loads((root/'header.json').read_bytes()),manifest


def iter_recording(path,manifest):
    """Serial read-only streaming. Caller must exclusively own a stopped capture."""
    count=0;payload_bytes=0
    with closing(sqlite3.connect(read_only_journal_uri(Path(path)/'capture.sqlite3'),uri=True)) as connection:
        for row in iter_checked(connection):
            count+=1
            if row.record_id!=f'event-{count}' or row.session_id!='hl-public':raise ValueError('capture sequence differs')
            payload=json.loads(row.payload_json);size=len(encoded(payload));payload_bytes+=size
            if size>2*1024*1024 or payload_bytes>manifest['max_bytes']:raise ValueError('capture payload budget exceeded')
            yield row.event_type,payload
    if manifest['status']=='COMPLETE' and (count!=manifest['count'] or payload_bytes!=manifest['payload_bytes']):
        raise ValueError('capture count/bytes differs')


def read_recording(path,*,allow_incomplete=False):
    """Compatibility list API, bounded to 64 MiB; replay/inspect stream larger inputs."""
    header,manifest=recording_info(path,allow_incomplete=allow_incomplete)
    rows=[];size=0
    for kind,payload in iter_recording(path,manifest):
        size+=len(encoded(payload))
        if size>64*1024*1024:raise ValueError('use streaming capture API above 64 MiB')
        rows.append((kind,payload))
    return header,rows,manifest
