"""Research opt-in wrapper around schema 2; bounded disk and explicit loss."""
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path

from replay.replay_files.raw_market_models import RawRecordType, raw_market_record_to_dict
from replay.replay_files.validated_market_recorder import ValidatedMarketRecorder


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode('utf-8')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


class GzipOutput:
    """Exclusive file + gzip stream; close() writes the gzip trailer and then closes the file itself."""

    def __init__(self, path):
        self.handle = Path(path).open('xb')
        try:
            self.stream = gzip.GzipFile(filename='', mode='wb', fileobj=self.handle,
                                        compresslevel=COMPRESSION_LEVEL, mtime=0)
        except Exception:
            self.handle.close()
            raise

    def write(self, data):
        return self.stream.write(data)

    def flush(self):
        self.stream.flush()
        self.handle.flush()

    def close(self):
        try:
            self.stream.close()
        finally:
            self.handle.close()


EVENT_FILE = 'events.jsonl.gz'
COMPRESSION_LEVEL = 1  # measured on real schema-2 captures: ~9-10x smaller at negligible writer CPU
DEFAULT_EVENT_BYTES = 64*1024*1024
MAX_EVENT_BYTES = 512*1024*1024  # opt-in ceiling for liquid books; exceeding it is explicit loss, never truncation


class ResearchRecording(ValidatedMarketRecorder):
    def __init__(self, directory, symbols, supervisor, *, queue_capacity=256, max_bytes=DEFAULT_EVENT_BYTES):
        if type(max_bytes) is not int or not 4096 <= max_bytes <= MAX_EVENT_BYTES:
            raise ValueError('event file budget must be in [4096,512MiB]')
        if type(queue_capacity) is not int or not 1 <= queue_capacity <= 256:
            raise ValueError('Research queue capacity must be in [1,256]')
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=False)
        self.byte_budget, self.written_bytes = max_bytes, 0
        self.sha = hashlib.sha256()
        self.hook_errors = []
        (self.directory/'manifest.json').write_bytes(encoded(dict(schema='STARK_RESEARCH_RECORDING_V1', status='OPEN')))
        super().__init__(self.directory/EVENT_FILE, tuple(symbols), supervisor, queue_capacity=queue_capacity)

    def _open_output(self):
        # Deterministic gzip stream (no name, mtime 0) over an exclusive new file. The digest and the byte budget
        # are over the uncompressed schema-2 JSONL, which is byte-identical to the uncompressed recorder output.
        return GzipOutput(self.path)

    def _write_record(self, output, record):
        raw = encoded(raw_market_record_to_dict(record))
        # Reserve space for an explicit end marker; any overrun is writer failure.
        reserve = 2048 if record.record_type is not RawRecordType.SESSION_END else 0
        if self.written_bytes+len(raw)+reserve > self.byte_budget:
            raise OSError('RESEARCH_EVENT_DISK_BUDGET')
        if output.write(raw) != len(raw):
            raise OSError('short Research event write')
        self.sha.update(raw)
        self.written_bytes += len(raw)

    def _contained(self, method, *args):
        try:
            return method(*args)
        except Exception as error:
            if len(self.hook_errors) < 8:
                self.hook_errors.append(type(error).__name__ + ': ' + str(error))
            self.mark_incomplete('Research recorder hook failure')
            return False

    def record_ticker(self, *args):
        return self._contained(super().record_ticker, *args)

    def record_book(self, *args):
        return self._contained(super().record_book, *args)

    def record_trade(self, *args):
        return self._contained(super().record_trade, *args)

    def record_stream_event(self, *args):
        return self._contained(super().record_stream_event, *args)

    def record_validity_transition(self, row):
        return self._contained(super().record_validity_transition, row)

    async def finish(self, checkpoints, bootstrap, native_evidence):
        health = await self.close()
        checkpoint_raw = encoded(checkpoints)
        if len(checkpoint_raw) > 9*1024*1024:
            raise ValueError('checkpoint file budget exceeded')
        (self.directory/'checkpoints.json').write_bytes(checkpoint_raw)
        complete = health.complete and not self.hook_errors and checkpoints.get('status') == 'COMPLETE'
        result = dict(schema='STARK_RESEARCH_RECORDING_V1', status='COMPLETE' if complete else 'UNAVAILABLE',
                      health=asdict(health), hook_errors=list(self.hook_errors),
                      event_bytes=self.written_bytes, event_byte_budget=self.byte_budget,
                      event_sha256=self.sha.hexdigest(), event_file=EVENT_FILE, event_encoding='gzip',
                      event_file_bytes=self.path.stat().st_size if self.path.exists() else None,
                      event_file_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest() if self.path.exists() else None,
                      checkpoint_sha256=hashlib.sha256(checkpoint_raw).hexdigest(),
                      native_evidence_sha256=digest(native_evidence),
                      bootstrap=bootstrap, max_queue_backlog=self.max_queue_backlog,
                      exact_wire_replay=False, retrospective_certification='NOT_IMPLEMENTED')
        (self.directory/'manifest.json').write_bytes(encoded(result))
        return result
