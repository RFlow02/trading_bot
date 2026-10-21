"""Bounded streaming evidence I/O and completed-prefix authentication."""
from pathlib import Path
import hashlib,json,tempfile
from dataclasses import dataclass,asdict
from common.temporal_config import TemporalConfig,integer
from common.temporal_stream import process_observations
from common.research_encoding import encoded,digest
from research.research_files.temporal_disk_index import TemporalDiskIndex


def implementation_manifest():
    from orchestration.contracts import source_manifest
    root=Path(__file__).resolve().parents[2]
    paths=('common/temporal_config.py','common/temporal_cadence.py','common/temporal_engine.py',
        'common/temporal_stream.py','common/research_encoding.py','common/canonical_digest.py','orchestration/contracts.py',
        'research/run_temporal.py','research/research_files/temporal_disk_index.py','research/research_files/temporal_stream_io.py')
    return source_manifest(root,paths)


@dataclass(frozen=True,slots=True)
class StreamResources:
    schema:str='STARK_TEMPORAL_STREAM_RESOURCES_V1'
    sqlite_cache_kib:int=2048
    query_batch:int=128
    def __post_init__(self):
        if self.schema!='STARK_TEMPORAL_STREAM_RESOURCES_V1':raise ValueError('unknown streaming resource schema')
        if type(self.sqlite_cache_kib) is not int or not 64<=self.sqlite_cache_kib<=16384:raise ValueError('bounded SQLite cache required')
        if type(self.query_batch) is not int or not 1<=self.query_batch<=512:raise ValueError('bounded query batch required')


class JsonlEvidenceWriter:
    def __init__(self,stream,byte_limit):
        self.stream=stream;self.byte_limit=byte_limit;self.bytes=0;self.records=0;self.hash=hashlib.sha256()
    def emit(self,record):
        raw=encoded(record)
        if self.bytes+len(raw)>self.byte_limit:raise ValueError('TEMPORAL_STREAM_OUTPUT_BYTE_BUDGET')
        self.stream.write(raw);self.bytes+=len(raw);self.records+=1;self.hash.update(raw)
    def finish(self,summary):
        footer=dict(type='FOOTER',schema='STARK_TEMPORAL_STREAM_COMPLETION_V1',complete=True,
            prefix_sha256=self.hash.hexdigest(),prefix_records=self.records,prefix_bytes=self.bytes,summary=summary)
        raw=encoded(footer)
        if self.bytes+len(raw)>self.byte_limit:raise ValueError('TEMPORAL_STREAM_OUTPUT_BYTE_BUDGET')
        self.stream.write(raw);self.stream.flush()
        return footer


def stream_evidence(events,output,*,config,start_ns,end_ns,resources=StreamResources(),temporary_parent=None):
    if not isinstance(config,TemporalConfig) or not isinstance(resources,StreamResources):raise ValueError('typed stream config required')
    with Path(output).open('xb') as target,tempfile.TemporaryDirectory(prefix='stark_temporal_index_',dir=temporary_parent) as directory:
        index=TemporalDiskIndex(Path(directory)/'ephemeral_index.sqlite3',cache_kib=resources.sqlite_cache_kib,batch_size=resources.query_batch)
        try:
            sink=JsonlEvidenceWriter(target,config.max_output_bytes)
            sink.emit(dict(type='HEADER',schema='STARK_TEMPORAL_JSONL_V1',configuration=config.payload(),
                configuration_sha256=config.sha256,resources=asdict(resources),resources_sha256=digest(asdict(resources)),
                implementation_manifest=implementation_manifest(),
                start_ns=start_ns,end_ns=end_ns,operational_use=False,
                storage='EPHEMERAL_INDEX_NOT_OPERATIONAL_JOURNAL; OUTPUT_INCREMENTAL'))
            summary=process_observations(events,config=config,index=index,emit=sink.emit,start_ns=start_ns,end_ns=end_ns)
            return sink.finish(summary)
        finally:index.close()


def verify_stream(path,*,require_current_source=False):
    """Validate completion/digest incrementally without retaining observations."""
    sha=hashlib.sha256();count=0;size=0;observations=0;header=None;footer=None
    with Path(path).open('rb') as source:
        while True:
            line=source.readline(1024*1024+1)
            if not line:break
            if len(line)>1024*1024 or not line.endswith(b'\n'):raise ValueError('TEMPORAL_STREAM_RECORD_BOUNDARY')
            record=json.loads(line)
            if footer is not None:raise ValueError('TEMPORAL_RECORD_AFTER_COMPLETION')
            kind=record.get('type')
            if count==0:
                if kind!='HEADER' or record.get('schema')!='STARK_TEMPORAL_JSONL_V1':raise ValueError('TEMPORAL_HEADER_REQUIRED')
                if TemporalConfig.from_payload(record['configuration']).sha256!=record['configuration_sha256']:raise ValueError('TEMPORAL_STREAM_CONFIG_DIFFERS')
                if digest(record['resources'])!=record['resources_sha256']:raise ValueError('TEMPORAL_STREAM_RESOURCES_DIFFERS')
                try:StreamResources(**record['resources'])
                except TypeError as error:raise ValueError('TEMPORAL_UNKNOWN_RESOURCE_FIELD') from error
                from common.canonical_digest import canonical_sha256
                manifest=record.get('implementation_manifest',{})
                if type(manifest.get('files')) is not dict or canonical_sha256(manifest['files'])!=manifest.get('sha256'):
                    raise ValueError('TEMPORAL_IMPLEMENTATION_MANIFEST_DIFFERS')
                header=record
            elif kind=='HEADER':raise ValueError('TEMPORAL_DUPLICATE_HEADER')
            if kind=='FOOTER':footer=record;continue
            if kind not in ('HEADER','POLICY','OBSERVATION'):raise ValueError('TEMPORAL_UNDECLARED_RECORD')
            if kind=='OBSERVATION':observations+=1
            sha.update(line);count+=1;size+=len(line)
    if (footer is None or footer.get('schema')!='STARK_TEMPORAL_STREAM_COMPLETION_V1' or footer.get('complete') is not True or footer.get('prefix_sha256')!=sha.hexdigest()
            or footer.get('prefix_records')!=count or footer.get('prefix_bytes')!=size
            or footer.get('summary',{}).get('results')!=observations):raise ValueError('TEMPORAL_INCOMPLETE_OR_CHANGED_EVIDENCE')
    for name in ('prefix_records','prefix_bytes'):integer(footer[name],name)
    current=header['implementation_manifest']==implementation_manifest()
    if require_current_source and not current:raise ValueError('TEMPORAL_CURRENT_SOURCE_DIFFERS')
    return dict(header=header,footer=footer,observations=observations,source_matches_current=current)
