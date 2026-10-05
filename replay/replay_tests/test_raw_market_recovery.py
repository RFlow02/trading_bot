import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest

from replay.replay_files.raw_market_recovery import CrashTailCaptureReader
from replay.replay_files.raw_market_recorder import iter_raw_market_records
from replay.replay_tests.test_raw_market_audit import write_capture, ticker, book


def exercise(transform, verify):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'capture.jsonl'
        write_capture(path, [ticker(), book()])
        lines = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(transform(lines))
        verify(path)


def test_complete_streaming_reader_status_only_complete_after_eof():
    def verify(path):
        with CrashTailCaptureReader(path) as reader:
            assert reader.status.state == 'PENDING' and not reader.status.complete
            next(reader)
            assert reader.status.state == 'READING' and not reader.status.complete
            with patch.object(Path, 'read_bytes', side_effect=AssertionError('whole-file load forbidden')):
                remaining = list(reader)
            assert len(remaining) == 3
            assert reader.status.state == 'COMPLETE' and reader.status.complete
            assert not reader.status.tail_recovered and reader.status.yielded_record_count == 4
    exercise(lambda lines: b''.join(lines), verify)


def test_missing_end_with_valid_lines_explicitly_incomplete():
    def verify(path):
        reader = CrashTailCaptureReader(path)
        assert len(list(reader)) == 3
        assert reader.status.state == 'INCOMPLETE'
        assert not reader.status.tail_recovered and reader.status.reason == 'SESSION_END missing'
    exercise(lambda lines: b''.join(lines[:-1]), verify)


def test_single_truncated_final_line_recovers_valid_prefix_and_reports_tail():
    def verify(path):
        reader = CrashTailCaptureReader(path)
        assert len(list(reader)) == 3
        assert reader.status.state == 'INCOMPLETE' and not reader.status.complete
        assert reader.status.tail_recovered and reader.status.ignored_tail_line_number == 4
        assert reader.status.ignored_tail_bytes == 20
        with pytest.raises(ValueError, match='line 4'):
            list(iter_raw_market_records(path))
    exercise(lambda lines: b''.join(lines[:-1])+lines[-1][:20], verify)


def test_malformed_middle_line_hard_failure_no_resume():
    def verify(path):
        reader = CrashTailCaptureReader(path)
        with pytest.raises(ValueError, match='malformed middle'):
            list(reader)
        assert reader.status.state == 'ERROR' and not reader.status.tail_recovered
        assert reader.status.yielded_record_count == 1
    exercise(lambda lines: lines[0]+b'{broken\n'+b''.join(lines[2:]), verify)


def test_two_corrupt_trailing_lines_hard_failure():
    def verify(path):
        reader = CrashTailCaptureReader(path)
        with pytest.raises(ValueError, match='malformed middle'):
            list(reader)
        assert reader.status.state == 'ERROR' and not reader.status.complete
    exercise(lambda lines: b''.join(lines[:-1])+b'{bad\n{bad', verify)


def test_malformed_terminated_final_line_recovered_but_footer_cannot_mask_it():
    def verify(path):
        reader = CrashTailCaptureReader(path)
        assert len(list(reader)) == 4
        assert reader.status.tail_recovered and reader.status.state == 'INCOMPLETE'
        assert reader.status.ignored_tail_line_number == 5
        assert not reader.status.complete
    exercise(lambda lines: b''.join(lines)+b'{bad\n', verify)


def test_valid_json_without_final_newline_is_still_a_torn_physical_line():
    def verify(path):
        reader = CrashTailCaptureReader(path)
        assert len(list(reader)) == 3 and reader.status.tail_recovered
        assert not reader.status.complete
        with pytest.raises(ValueError, match='unterminated'):
            list(iter_raw_market_records(path))
    exercise(lambda lines: b''.join(lines).rstrip(b'\r\n'), verify)


def test_final_schema_corruption_is_not_hidden_as_crash_tail():
    def transform(lines):
        end = json.loads(lines[-1])
        end['schema_version'] = 999
        return b''.join(lines[:-1])+json.dumps(end).encode()+b'\n'
    def verify(path):
        reader = CrashTailCaptureReader(path)
        with pytest.raises(ValueError, match='schema_version'):
            list(reader)
        assert reader.status.state == 'ERROR' and not reader.status.tail_recovered
    exercise(transform, verify)


def test_footer_count_mismatch_is_error_and_early_close_never_complete():
    def transform(lines):
        end = json.loads(lines[-1])
        end['payload']['total_book_records'] = 999
        return b''.join(lines[:-1])+json.dumps(end).encode()+b'\n'
    def verify(path):
        reader = CrashTailCaptureReader(path)
        with pytest.raises(ValueError, match='count mismatch'):
            list(reader)
        assert reader.status.state == 'ERROR'
        with CrashTailCaptureReader(path) as partial:
            next(partial)
        assert partial.status.state == 'INCOMPLETE' and not partial.status.complete
    exercise(transform, verify)
