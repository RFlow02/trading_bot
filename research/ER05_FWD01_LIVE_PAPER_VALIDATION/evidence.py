"""Research-only immutable manifests and faithful CausalFrame -> E2A conversion."""
import argparse
import base64
from collections import Counter, deque
from contextlib import closing
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
from pathlib import Path
import shutil
import sqlite3
import platform
from urllib.parse import urlencode

from recovery.recovery_files.execution_evidence import captured_events
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import seal, verify_bundle, sha256_file, SOURCE_FILES
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource, ndjson, verify_inputs
from .offline import offline_only

REPO = Path(__file__).resolve().parents[2]


def save(path, value):
    with Path(path).open('x',encoding='utf-8',newline='\n') as output:
        output.write(json.dumps(value,sort_keys=True,indent=1,allow_nan=False)+'\n')


def manifest(root):
    root = Path(root).resolve()
    files = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('evidence symlinks are forbidden')
        if path.is_file():
            files[path.relative_to(root).as_posix()] = dict(bytes=path.stat().st_size,sha256=sha256_file(path))
    anchors = {}
    for path in sorted(root.rglob('journal.sqlite3')):
        with closing(sqlite3.connect(read_only_journal_uri(path),uri=True)) as connection:
            records = DurableJournal._read_checked(connection)
        if not records or records[0].event_type != 'SESSION_GENESIS':
            raise ValueError('journal has no genesis anchor')
        anchors[path.relative_to(root).as_posix()] = asdict(records[0])
    return dict(schema='STARK_FWD_MANIFEST_V1',files=files,genesis_records=anchors)


def verify_manifest(root, expected):
    if manifest(root) != expected:
        raise ValueError('evidence manifest or exact file set differs')


def convert(run, output, reference, *, expected_manifest):
    run, output, reference = (Path(v).resolve() for v in (run,output,reference))
    if output.is_relative_to(run) or run.is_relative_to(output):
        raise ValueError('derived output must be separate from the archive')
    verify_manifest(run, expected_manifest)
    # Qualify original decoded envelopes, native trade IDs, receipt/availability,
    # application timing and the original CausalFrame hash chain BEFORE conversion.
    captured = captured_events(path=run/'frames.ndjson')
    verify_inputs(reference)
    metadata = json.loads((run/'market_metadata.json').read_bytes())
    if metadata.get('symbol') != 'ETH/USDT':
        raise ValueError('live adapter supports only the archived ETH market')
    config = json.loads((reference/'config.json').read_bytes())
    config.update(symbols=['ETH/USDT'],benchmark='ETH/USDT')
    config.pop('subscriptions',None)
    intent = json.loads((reference/'intent.json').read_bytes())
    # These are pins of the CONVERSION implementation, not fabricated capture pins.
    intent.update(git_head='DERIVED_CAUSAL_ARCHIVE_NOT_AN_E2A_ACQUISITION',
        source_sha256={name:sha256_file(REPO/name) for name in SOURCE_FILES},
        evidence_origin='FWD_CAUSAL_CONVERSION_V1', source_manifest=expected_manifest,
        capture_started_utc='NOT_INFERRED', conversion_reference_manifest_sha256=sha256_file(reference/'manifest.json'),
        parser_config_origin='reference E2A parser template; duration/settings are not claims about the original live capture',
        python_version=platform.python_version(),
        installed_versions={name:importlib.metadata.version(name) for name in ('ccxt','aiohttp','protobuf')},
        converter_sha256=sha256_file(Path(__file__)))
    intent.pop('started_utc',None)
    output.mkdir(parents=True,exist_ok=False)
    save(output/'config.json',config)
    save(output/'intent.json',intent)
    save(output/'market_metadata.json',dict(venue='MEXC',market_type='spot',precision_mode=4,markets={'ETH/USDT':metadata}))
    for name in ('reference_schema_manifest.json','reference_descriptor.pb'):
        shutil.copyfile(reference/name,output/name)
    count, recent, frequencies = 0, deque(), Counter()
    with (output/'frames.ndjson').open('x',encoding='utf-8',newline='\n') as stream:
        for _,frame in ndjson(run/'frames.ndjson'):
            receipt = dict(frame['receipt'])
            raw = bytes.fromhex(receipt['frame']['hex'])
            receipt['frame'] = None
            digest = hashlib.sha256(raw).hexdigest()
            row = dict(receipt=receipt,frame_base64=base64.b64encode(raw).decode('ascii'),payload_sha256=digest,
                       duplicate_payload_within_last_1024=frequencies[digest]>0)
            stream.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
            count += 1
            recent.append(digest)
            frequencies[digest] += 1
            if len(recent)>1024:
                old = recent.popleft()
                frequencies[old] -= 1
    seeds = 0
    with (output/'public_rest.ndjson').open('x',encoding='utf-8',newline='\n') as stream:
        for _, row in ndjson(run/'public_rest.ndjson'):
            if row['path'] != 'depth':
                continue
            if row['method'] != 'GET' or row['status'] != 'RECEIVED' or row['params'] != dict(symbol='ETHUSDT',limit=2000):
                raise ValueError('original seed outside E2A public contract')
            converted = dict(url='https://api.mexc.com/api/v3/depth?'+urlencode(row['params']),method='GET',
                outcome='RECEIVED',started=row['before'],finished=row['after'],response=row['response'])
            stream.write(json.dumps(converted,separators=(',',':'))+'\n')
            seeds += 1
    if seeds != 1:
        raise ValueError('exactly one original REST seed required; never reconstruct a missing seed')
    save(output/'SUMMARY.json',dict(status='CONVERTED_VERIFIED_CAUSAL_ARCHIVE',raw_frame_rows_persisted=count,
        original_causal_frames_sha256=sha256_file(run/'frames.ndjson'),original_event_count=len(captured),
        missing_timestamps='NEVER_INFERRED',is_new_capture=False))
    seal(output)
    verify_bundle(output)
    with offline_only():
        source = NativeSource(output)
        admitted = sum(1 for _ in source)
    if admitted != count:
        raise ValueError('conversion lost frames')
    verify_manifest(run,expected_manifest)
    return dict(status='VERIFIED_CONVERSION',frames=count,bundle_manifest_sha256=sha256_file(output/'manifest.json'),
                acquisition_claim=False,economic_replay_equivalence='NOT_CLAIMED')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('manifest','convert'))
    p.add_argument('--run',required=True)
    p.add_argument('--output',required=True)
    p.add_argument('--reference')
    p.add_argument('--manifest')
    a = p.parse_args()
    with offline_only():
        if a.action=='manifest':
            if Path(a.output).resolve().is_relative_to(Path(a.run).resolve()):
                p.error('manifest must be retained outside the immutable original archive')
            save(a.output,manifest(a.run))
        else:
            if not a.reference or not a.manifest:
                p.error('convert requires --reference and --manifest')
            print(json.dumps(convert(a.run,a.output,a.reference,expected_manifest=json.loads(Path(a.manifest).read_bytes()))))


if __name__=='__main__':
    main()
