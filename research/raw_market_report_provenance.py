"""Bind existing derived reports to exact raw bytes without changing replay semantics."""

import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path

from replay.replay_files.raw_market_models import RawRecordType, raw_market_record_from_dict

CHUNK_SIZE = 1024*1024
MAX_SESSION_HEADER_BYTES = 64*1024


def _stream_fingerprint(stream, chunk_size):
    if type(chunk_size) is not int or chunk_size < 1:
        raise ValueError('chunk_size must be a positive integer')
    digest, size = hashlib.sha256(), 0
    while chunk := stream.read(chunk_size):
        digest.update(chunk)
        size += len(chunk)
    return dict(source_raw_sha256=digest.hexdigest(), source_raw_size_bytes=size)


def _check_unchanged(path, stream, before, size):
    signature = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
    if signature(before) != signature(os.fstat(stream.fileno())) or signature(before) != signature(path.stat()) or size != before.st_size:
        raise ValueError('raw source changed while computing provenance')


def stream_file_fingerprint(path, *, chunk_size=CHUNK_SIZE):
    path = Path(path)
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        result = _stream_fingerprint(stream, chunk_size)
        _check_unchanged(path, stream, before, result['source_raw_size_bytes'])
    return result


def raw_source_provenance(path, *, chunk_size=CHUNK_SIZE):
    path = Path(path)
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        header = stream.readline(MAX_SESSION_HEADER_BYTES+1)
        if len(header) > MAX_SESSION_HEADER_BYTES:
            raise ValueError('raw session header exceeds bounded limit')
        first = raw_market_record_from_dict(json.loads(header))
        if first.record_type is not RawRecordType.SESSION_START:
            raise ValueError('raw source must start with SESSION_START')
        stream.seek(0)
        result = _stream_fingerprint(stream, chunk_size)
        _check_unchanged(path, stream, before, result['source_raw_size_bytes'])
    return dict(**result, source_session_id=first.session_id)


def bind_reports_to_raw(reports, raw_path, *, chunk_size=CHUNK_SIZE):
    """Hash once for a report group; preserve analytical fields and caller objects.

    Binding fingerprints bytes/session identity; it does not validate every raw
    record, certify completeness or recompute the report's analytical results.
    """
    provenance = raw_source_provenance(raw_path, chunk_size=chunk_size)
    results = []
    for report in reports:
        if type(report) is not dict or report.get('session_id') != provenance['source_session_id']:
            raise ValueError('derived report session_id does not match raw source')
        if any(key in report and report[key] != value for key, value in provenance.items()):
            raise ValueError('existing report provenance conflicts with raw source')
        result = deepcopy(report)
        result.update(provenance)
        results.append(result)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', required=True)
    parser.add_argument('--report', required=True)
    parser.add_argument('--output', required=True, help='New enriched report; existing files are never replaced')
    args = parser.parse_args(argv)
    report = json.loads(Path(args.report).read_text(encoding='utf-8'))
    result, = bind_reports_to_raw([report], args.raw)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8', newline='\n') as output:
        json.dump(result, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write('\n')
    print(json.dumps({key: result[key] for key in ('source_raw_sha256', 'source_raw_size_bytes', 'source_session_id')}))


if __name__ == '__main__':
    main()
