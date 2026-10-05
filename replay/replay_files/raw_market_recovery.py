"""Explicit streaming crash-tail reader; the normal strict reader is unchanged."""

from dataclasses import dataclass
import json
from pathlib import Path

from replay.replay_files.raw_market_models import RawRecordType, raw_market_record_from_dict


@dataclass(frozen=True)
class RecoveryReadStatus:
    state: str = 'PENDING'
    complete: bool = False
    yielded_record_count: int = 0
    tail_recovered: bool = False
    ignored_tail_line_number: int | None = None
    ignored_tail_bytes: int = 0
    reason: str | None = None


class CrashTailCaptureReader:
    """Single-pass iterator with final status. Use a context manager for early exit.

    Only invalid JSON/UTF-8 or an unterminated final physical line can be recovered.
    Schema/session/count failures always raise, including on the final line.
    PENDING/READING are never complete; completion requires consuming to EOF.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.status = RecoveryReadStatus()
        self._iterator = self._records()

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._iterator)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._iterator.close()
        if self.status.state in ('PENDING', 'READING'):
            self.status = RecoveryReadStatus('INCOMPLETE', yielded_record_count=self.status.yielded_record_count,
                                             reason='reader closed before EOF')

    def _records(self):
        count, line_number = 0, 0
        start = end = session_id = None
        counts = {kind: 0 for kind in RawRecordType}
        self.status = RecoveryReadStatus('READING')
        try:
            with self.path.open('rb') as source:
                for line_number, line in enumerate(source, 1):
                    try:
                        if not line.endswith(b'\n'):
                            raise ValueError('unterminated final physical line')
                        data = json.loads(line.decode('utf-8'))
                    except (ValueError, UnicodeError) as exception:
                        # One-line lookahead ONLY on failure: any following
                        # physical line makes this middle corruption, never recovery.
                        if source.readline():
                            raise ValueError('malformed middle line; recovery forbidden') from exception
                        if start is None:
                            raise ValueError('no valid session prefix to recover') from exception
                        self.status = RecoveryReadStatus('INCOMPLETE', False, count, True,
                                                         line_number, len(line), str(exception))
                        return
                    record = raw_market_record_from_dict(data)  # never recover semantic corruption
                    if end is not None:
                        raise ValueError('record after SESSION_END')
                    if start is None:
                        if record.record_type is not RawRecordType.SESSION_START:
                            raise ValueError('session must begin with SESSION_START')
                        start, session_id = record.payload, record.session_id
                    elif record.record_type is RawRecordType.SESSION_START:
                        raise ValueError('duplicate SESSION_START')
                    if record.session_id != session_id:
                        raise ValueError('mixed session IDs')
                    if record.symbol is not None and record.symbol not in start.symbols:
                        raise ValueError('undeclared symbol')
                    counts[record.record_type] += 1
                    if record.record_type is RawRecordType.SESSION_END:
                        end = record.payload
                        for kind, name in ((RawRecordType.MARKET_TICKER, 'total_ticker_records'),
                                           (RawRecordType.MARKET_BOOK, 'total_book_records'),
                                           (RawRecordType.MARKET_TRADE, 'total_trade_records'),
                                           (RawRecordType.STREAM_EVENT, 'stream_lifecycle_record_count'),
                                           (RawRecordType.CLOCK_SAMPLE, 'clock_sample_count')):
                            if counts[kind] != getattr(end, name):
                                raise ValueError(f'SESSION_END count mismatch: {name}')
                    count += 1
                    self.status = RecoveryReadStatus('READING', yielded_record_count=count)
                    yield record
            if start is None:
                raise ValueError('empty capture')
            complete = end is not None and end.complete
            reason = None if complete else 'SESSION_END missing' if end is None else 'SESSION_END reports incomplete'
            self.status = RecoveryReadStatus('COMPLETE' if complete else 'INCOMPLETE', complete, count, reason=reason)
        except (ValueError, TypeError, OSError) as exception:
            self.status = RecoveryReadStatus('ERROR', yielded_record_count=count, reason=str(exception))
            raise ValueError(f'invalid capture at line {line_number}: {exception}') from exception
