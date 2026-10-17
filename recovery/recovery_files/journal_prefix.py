"""Opt-in verified prefix for the cooperative, serial SQLite writer.

Not a durable checkpoint or restart authority. Open and independent verification
still scan the whole journal. Unexpected SQL or filesystem writes invalidate the
view and fail closed; it is never repaired or silently promoted to authority.
"""
from pathlib import Path

from recovery.recovery_files.durable_journal import JournalIntegrityError, JournalRecord, decoded_records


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
        if (connection.total_changes != self.changes + 1 + self.journal.last_index_rows
                or record.sequence != len(self.records) + 1
                or connection.execute('PRAGMA data_version').fetchone() != self.version):
            raise JournalIntegrityError('unexpected incremental append coverage')
        row = connection.execute('SELECT sequence,session_id,record_id,event_type,correlation_id,payload_json,schema_version '
                                 'FROM journal_records WHERE sequence=?', (record.sequence,)).fetchone()
        if row is None or decoded_records(connection, (row,))[0] != record:
            raise JournalIntegrityError('incremental COMMIT observation differs')
        self.records += (record,)
        self.payload_bytes += len(record.payload_json.encode('utf-8'))
        self._seal()


class _RecordWindow:
    """Absolute-index view of a bounded prefix: GENESIS plus the retained suffix.

    Indexing a record that is no longer retained raises IndexError, so a caller
    that would need the whole journal fails instead of reading partial data.
    """

    def __init__(self, prefix):
        self._prefix = prefix

    def __len__(self):
        return self._prefix.count

    def __bool__(self):
        return self._prefix.count > 0

    def __iter__(self):
        raise TypeError('a bounded record window cannot be iterated as a full journal')

    def __getitem__(self, index):
        if type(index) is not int:
            raise TypeError('record window supports integer indexes only')
        count = self._prefix.count
        if index < 0:
            index += count
        if index == 0:
            return self._prefix.genesis
        offset = index - self._prefix.base
        if not 0 <= offset < len(self._prefix.retained) or index >= count:
            raise IndexError('record is not retained by the bounded prefix')
        return self._prefix.retained[offset]


class BoundedJournalPrefix(VerifiedJournalPrefix):
    """v3 online prefix (G2): retains GENESIS, the records not yet scanned, the
    last record and every record ID, never every payload.

    Same seal/check/COMMIT read-back discipline as the full verified prefix.
    The payload budget applies to the retained records. Open, halt and offline
    inspection still read and verify the whole journal independently.
    """

    SCHEMA = 'STARK_BOUNDED_JOURNAL_PREFIX_V1'

    def __init__(self, journal, records):
        if not records:
            raise JournalIntegrityError('bounded prefix requires a verified GENESIS')
        self.genesis = records[0]
        self.count = len(records)
        self.base = 1
        self.retained = list(records[1:])
        self.record_ids = set() if journal.indexed else {record.record_id for record in records}
        self.state = None  # bounded owner verification state, set by its owner
        super().__init__(journal, records)
        self.records = None  # never retained: a full read must use read_records()
        self.payload_bytes = sum(len(record.payload_json.encode('utf-8')) for record in self.retained)
        self.check_capacity(0)

    @property
    def last(self):
        return self.window()[-1]

    def window(self):
        return _RecordWindow(self)

    def committed(self, record):
        connection = self.journal._require_connection()
        if (connection.total_changes != self.changes + 1 + self.journal.last_index_rows
                or record.sequence != self.count + 1
                or connection.execute('PRAGMA data_version').fetchone() != self.version):
            raise JournalIntegrityError('unexpected incremental append coverage')
        row = connection.execute('SELECT sequence,session_id,record_id,event_type,correlation_id,payload_json,schema_version '
                                 'FROM journal_records WHERE sequence=?', (record.sequence,)).fetchone()
        if row is None or decoded_records(connection, (row,))[0] != record:
            raise JournalIntegrityError('incremental COMMIT observation differs')
        self.retained.append(record)
        self.count += 1
        if not self.journal.indexed:  # v4 asks SQLite's UNIQUE index instead of retaining every ID
            self.record_ids.add(record.record_id)
        self.payload_bytes += len(record.payload_json.encode('utf-8'))
        self._seal()

    def trim(self):
        """Forget scanned payloads, keeping only the last record (cursor anchor)."""
        if self.count > 1:
            self.base = self.count - 1
            self.retained = self.retained[-1:]
            self.payload_bytes = len(self.retained[0].payload_json.encode('utf-8'))
