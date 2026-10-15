"""Opt-in verified prefix for the cooperative, serial SQLite writer.

Not a durable checkpoint or restart authority. Open and independent verification
still scan the whole journal. Unexpected SQL or filesystem writes invalidate the
view and fail closed; it is never repaired or silently promoted to authority.
"""
from pathlib import Path

from recovery.recovery_files.durable_journal import JournalIntegrityError, JournalRecord


class VerifiedJournalPrefix:
    SCHEMA = 'STARK_VERIFIED_JOURNAL_PREFIX_V1'
    MAX_PAYLOAD_BYTES = 64 * 1024 * 1024

    def __init__(self, journal, records):
        self.journal = journal
        self.records = records
        self.history = {}
        self.restore = None
        self.projection_cycles = 0
        self.payload_bytes = sum(len(record.payload_json.encode('utf-8')) for record in records)
        self.check_capacity(0)
        self._seal()

    def check_capacity(self, additional):
        if self.payload_bytes + additional > self.MAX_PAYLOAD_BYTES:
            raise JournalIntegrityError('verified prefix payload budget exceeded; full offline inspection required')

    def _files(self):
        paths = (self.journal._path, Path(str(self.journal._path) + '-wal'))
        result = []
        for path in paths:
            try:
                info = path.stat()
                result.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
            except FileNotFoundError:
                result.append(None)
        return tuple(result)

    def _seal(self):
        connection = self.journal._require_connection()
        self.version = connection.execute('PRAGMA data_version').fetchone()
        self.changes = connection.total_changes
        self.files = self._files()

    def check(self):
        connection = self.journal._require_connection()
        if (connection.execute('PRAGMA data_version').fetchone() != self.version
                or connection.total_changes != self.changes or self._files() != self.files):
            raise JournalIntegrityError('verified journal prefix invalidated; close and independently inspect')

    def committed(self, record):
        connection = self.journal._require_connection()
        if (connection.total_changes != self.changes + 1 or record.sequence != len(self.records) + 1
                or connection.execute('PRAGMA data_version').fetchone() != self.version):
            raise JournalIntegrityError('unexpected incremental append coverage')
        row = connection.execute('SELECT sequence,session_id,record_id,event_type,correlation_id,payload_json,schema_version '
                                 'FROM journal_records WHERE sequence=?', (record.sequence,)).fetchone()
        if row is None or JournalRecord(*row) != record:
            raise JournalIntegrityError('incremental COMMIT observation differs')
        self.records += (record,)
        self.payload_bytes += len(record.payload_json.encode('utf-8'))
        self._seal()
