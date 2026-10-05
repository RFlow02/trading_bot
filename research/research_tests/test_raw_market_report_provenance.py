from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest

from replay.replay_files.raw_market_models import RawMarketRecord, RawRecordType, SessionStart, raw_market_record_to_dict
from research.raw_market_report_provenance import (
    _stream_fingerprint, bind_reports_to_raw, main, raw_source_provenance, stream_file_fingerprint,
)


def raw_bytes(session_id='test-session'):
    first = RawMarketRecord(RawRecordType.SESSION_START, session_id, SessionStart(('BTC/USDT',), 1000, 10, 'test'))
    return json.dumps(raw_market_record_to_dict(first)).encode()+b'\n'+b'opaque tail bytes\n'


def test_streaming_known_abc_digest_and_exact_size():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)/'known.bin'
        source.write_bytes(b'abc')
        assert stream_file_fingerprint(source, chunk_size=1) == dict(
            source_raw_sha256='ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad', source_raw_size_bytes=3)


def test_streaming_reads_bounded_chunks_including_partial_last_chunk():
    data = bytes(range(256))*3+b'end'
    class BoundedReader(io.BytesIO):
        def read(self, size=-1):
            assert size == 7
            return super().read(size)
    result = _stream_fingerprint(BoundedReader(data), 7)
    assert result == dict(source_raw_sha256=hashlib.sha256(data).hexdigest(), source_raw_size_bytes=len(data))


def test_provenance_session_comes_from_strict_raw_header_and_hash_covers_tail():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)/'raw.jsonl'
        payload = raw_bytes()
        source.write_bytes(payload)
        result = raw_source_provenance(source, chunk_size=3)
        assert result == dict(source_raw_sha256=hashlib.sha256(payload).hexdigest(), source_raw_size_bytes=len(payload),
                              source_session_id='test-session')
        assert source.read_bytes() == payload


def test_binding_group_preserves_analytics_and_caller_objects_hashing_once():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)/'raw.jsonl'
        source.write_bytes(raw_bytes())
        reports = [dict(session_id='test-session', metric=dict(values=[1, 2])), dict(session_id='test-session', total_encoded_bytes=source.stat().st_size)]
        original = deepcopy(reports)
        with patch('research.raw_market_report_provenance.raw_source_provenance', wraps=raw_source_provenance) as observe:
            enriched = bind_reports_to_raw(reports, source)
        assert observe.call_count == 1 and reports == original
        assert all(row['source_session_id'] == 'test-session' for row in enriched)
        for index, row in enumerate(enriched):
            assert {key: value for key, value in row.items() if not key.startswith('source_')} == original[index]
        assert enriched[0]['source_raw_sha256'] == enriched[1]['source_raw_sha256']


def test_binding_rejects_other_session_and_conflicting_existing_provenance():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)/'raw.jsonl'
        source.write_bytes(raw_bytes())
        with pytest.raises(ValueError, match='session_id'):
            bind_reports_to_raw([dict(session_id='another')], source)
        with pytest.raises(ValueError, match='conflicts'):
            bind_reports_to_raw([dict(session_id='test-session', source_raw_sha256='0'*64)], source)


def test_invalid_or_oversized_header_and_invalid_chunk_size_are_rejected():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)/'raw.jsonl'
        source.write_bytes(b'{}\n')
        with pytest.raises(ValueError):
            raw_source_provenance(source)
        source.write_bytes(b'x'*65537+b'\n')
        with pytest.raises(ValueError, match='bounded limit'):
            raw_source_provenance(source)
        for size in (0, -1, True, 1.5):
            with pytest.raises(ValueError, match='positive integer'):
                stream_file_fingerprint(source, chunk_size=size)


def test_source_changed_during_hash_is_not_bound():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)/'raw.jsonl'
        source.write_bytes(raw_bytes())
        def changing(stream, chunk_size):
            result = _stream_fingerprint(stream, chunk_size)
            with source.open('ab') as writer:
                writer.write(b'changed')
            return result
        with patch('research.raw_market_report_provenance._stream_fingerprint', side_effect=changing):
            with pytest.raises(ValueError, match='changed while'):
                bind_reports_to_raw([dict(session_id='test-session')], source)


def test_cli_creates_new_enriched_copy_and_never_overwrites_source_report():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        raw, report, output = root/'raw.jsonl', root/'report.json', root/'enriched.json'
        raw.write_bytes(raw_bytes())
        report.write_text(json.dumps(dict(session_id='test-session', metric=42)))
        original = report.read_bytes()
        args = ['--raw', str(raw), '--report', str(report), '--output', str(output)]
        main(args)
        result = json.loads(output.read_text())
        assert result['metric'] == 42 and result['source_session_id'] == 'test-session'
        assert report.read_bytes() == original
        with pytest.raises(FileExistsError):
            main(args)
