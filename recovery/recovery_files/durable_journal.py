"""Independent, append-only SQLite journal for one serial owner.

Records are durable facts of storage, not execution acknowledgements or
Recovery authorization. No execution owner or Restart Gate is imported.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
import threading

from recovery.recovery_files import journal_codec
from recovery.recovery_files.journal_index import (
    COMPRESSED_EPOCH_SCHEMA_VERSION, EPOCH_SCHEMA_VERSION, EPOCH_SCHEMA_VERSIONS, INDEX_BY_SEQUENCE, INDEX_TABLE,
    INDEXED_SCHEMA_VERSION, INDEXED_SCHEMA_VERSIONS, rows_for)


SCHEMA_VERSION = 1
NEW_JOURNAL_MODE = "WAL"  # Qualified with FULL on fixed SQLite; legacy files retain their mode.
WAL_MAX_BYTES = 64 * 1024 * 1024

def wal_runtime_supported():
    version = sqlite3.sqlite_version_info
    return version >= (3, 51, 3) or (3, 50, 7) <= version < (3, 51, 0) or (3, 44, 6) <= version < (3, 45, 0)


_SCHEMA = """CREATE TABLE journal_records (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT CHECK (sequence > 0),
    session_id TEXT NOT NULL CHECK (typeof(session_id) = 'text' AND length(trim(session_id)) > 0),
    record_id TEXT NOT NULL UNIQUE CHECK (typeof(record_id) = 'text' AND length(trim(record_id)) > 0),
    event_type TEXT NOT NULL CHECK (typeof(event_type) = 'text' AND length(trim(event_type)) > 0),
    correlation_id TEXT NOT NULL CHECK (typeof(correlation_id) = 'text' AND length(trim(correlation_id)) > 0),
    payload_json TEXT NOT NULL CHECK (typeof(payload_json) = 'text'),
    schema_version INTEGER NOT NULL CHECK (typeof(schema_version) = 'integer' AND schema_version = 1)
)"""
# PROTOTYPE container 7: the same table, the payload stored as a journal_codec blob.
_SCHEMA_COMPRESSED = _SCHEMA.replace("payload_json TEXT NOT NULL CHECK (typeof(payload_json) = 'text')",
                                     "payload_json BLOB NOT NULL CHECK (typeof(payload_json) = 'blob')")


class JournalError(RuntimeError):
    """An explicit journal failure; never permission to execute an intent."""


class JournalValidationError(JournalError):
    """Invalid caller input, rejected before an append transaction."""


class JournalCompatibilityError(JournalError):
    """Unrecognized database version or schema; no migration is attempted."""


class JournalIntegrityError(JournalError):
    """Stored data violates the journal format."""


class JournalStorageError(JournalError):
    """Storage failed or the instance is closed; reopen to inspect the outcome."""


class JournalConflictError(JournalError):
    """The globally unique record ID is already committed, even if identical."""


@dataclass(frozen=True)
class JournalRecord:
    sequence: int
    session_id: str
    record_id: str
    event_type: str
    correlation_id: str
    payload_json: str
    schema_version: int


def _validate_text(value: object, name: str) -> None:
    if type(value) is not str or not value.strip() or "\x00" in value:
        raise JournalValidationError(f"{name} must be nonblank text without NUL")
    value.encode("utf-8")


def _validate_json(value: object) -> None:
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise JournalValidationError("payload keys must be strings")
            key.encode("utf-8")
            _validate_item(item)
    elif type(value) is list:
        for item in value:
            _validate_item(item)
    else:
        _validate_item(value)


def _validate_item(item: object) -> None:
    # Same rules as _validate_json; scalars are checked inline, only containers recurse.
    kind = type(item)
    if kind is str:
        item.encode("utf-8")
    elif kind is dict or kind is list:
        _validate_json(item)
    elif item is not None and kind is not bool and kind is not int and kind is not float:
        raise JournalValidationError("payload must contain only JSON values")


def _canonical_payload(payload: object) -> str:
    try:
        if type(payload) is not dict:
            raise JournalValidationError("payload must be a JSON object")
        _validate_json(payload)
        return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False)
    except (ValueError, TypeError, RecursionError, UnicodeError) as error:
        raise JournalValidationError("payload cannot be serialized deterministically") from error


def _is_canonical_text(text: str) -> bool:
    """Same verdict as _canonical_payload(json.loads(text)) == text, without the Python walk.

    json.loads yields only string keys and JSON value types, so the recursive type
    check cannot fail on its output. What remains is a top-level object, finite
    floats (allow_nan=False) and UTF-8 encodable text: canonical output is ASCII,
    so an unpaired surrogate can only appear behind a "\\ud" escape.
    """
    payload = json.loads(text)  # parse errors propagate exactly as in the original formula
    try:
        if type(payload) is not dict:
            raise JournalValidationError("payload must be a JSON object")
        if "\\ud" in text:
            json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False) == text
    except (ValueError, TypeError, RecursionError, UnicodeError) as error:
        raise JournalValidationError("payload cannot be serialized deterministically") from error


class VerifiedMemo:
    """Bounded memo of deterministic verification results keyed by exact content.

    Never a source of state: callers re-read storage every time. Each memoized
    function depends only on its key, so a hit returns what recomputation would;
    any changed byte or type is a different key. Failures are never stored.
    Eviction is FIFO within a byte budget and only costs a recomputation.
    """

    __slots__ = ("_values", "_weights", "_used", "_budget", "_lock")

    def __init__(self, budget_bytes: int) -> None:
        self._values, self._weights, self._used = {}, {}, 0
        self._budget, self._lock = budget_bytes, threading.Lock()

    def get(self, key, compute, weight: int):
        try:
            return self._values[key]
        except KeyError:
            pass
        value = compute()
        if weight <= self._budget:
            with self._lock:
                if key not in self._values:
                    while self._used + weight > self._budget:
                        oldest = next(iter(self._values))
                        del self._values[oldest]
                        self._used -= self._weights.pop(oldest)
                    self._values[key], self._weights[key] = value, weight
                    self._used += weight
        return value


def exact_key(values: tuple) -> tuple:
    """Content key that also distinguishes types (1, 1.0 and True compare equal)."""
    return tuple(type(value) for value in values) + values


def record_key(record: "JournalRecord") -> tuple:
    return exact_key((record.sequence, record.session_id, record.record_id, record.event_type,
                      record.correlation_id, record.payload_json, record.schema_version))


_ROW_VERDICTS = VerifiedMemo(64 * 1024 * 1024)


def _validate_row(record: "JournalRecord") -> None:
    """Context-free checks of one stored row; sequence order is checked by the caller."""
    if type(record.schema_version) is not int or record.schema_version != SCHEMA_VERSION:
        raise JournalValidationError("invalid record schema version")
    for name in ("session_id", "record_id", "event_type", "correlation_id"):
        _validate_text(getattr(record, name), name)
    if type(record.payload_json) is not str:
        raise JournalValidationError("stored payload must be text")
    if not _is_canonical_text(record.payload_json):
        raise JournalValidationError("stored payload is not canonical")


def iter_checked(connection: sqlite3.Connection, *, batch: int = 256):
    """Stream the records _read_checked returns, with the same checks, retaining none.

    Long-run D-LR-4: halt, restart and inspection of v4 journals read the archive
    progressively. No verdict memo is filled, so nothing stays resident afterwards.
    """
    DurableJournal._check_schema(connection)
    if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        raise JournalIntegrityError("SQLite integrity check failed")
    dictionary = _dictionary(connection)
    cursor = connection.execute(
        "SELECT sequence, session_id, record_id, event_type, correlation_id, "
        "payload_json, schema_version FROM journal_records ORDER BY sequence")
    previous = 0
    while True:
        rows = cursor.fetchmany(batch)
        if not rows:
            return
        for row in rows:
            try:
                record = JournalRecord(*journal_codec.decoded_row(row, dictionary))
                if type(record.sequence) is not int or record.sequence <= previous:
                    raise JournalValidationError("invalid persistent sequence")
                _validate_row(record)
            except (JournalValidationError, ValueError, TypeError, RecursionError, UnicodeError) as error:
                raise JournalIntegrityError("invalid persisted journal record") from error
            previous = record.sequence
            yield record


def iter_checked_from(connection: sqlite3.Connection, after_sequence: int, *, batch: int = 256, limit=None):
    """Records with sequence > after_sequence, validated like iter_checked, at most `limit` of them.

    D-LR-9 progressive verification. The caller checks the schema and SQLite
    integrity (at least once over the final file); contiguity is checked by the
    history state machine, exactly as for iter_checked.
    """
    sql = ("SELECT sequence, session_id, record_id, event_type, correlation_id, payload_json, schema_version "
           "FROM journal_records WHERE sequence > ? ORDER BY sequence")
    arguments = (after_sequence,)
    if limit is not None:
        sql, arguments = sql + " LIMIT ?", (after_sequence, limit)
    dictionary = _dictionary(connection)
    cursor = connection.execute(sql, arguments)
    previous = after_sequence
    try:
        while True:
            rows = cursor.fetchmany(batch)
            if not rows:
                return
            for row in rows:
                try:
                    record = JournalRecord(*journal_codec.decoded_row(row, dictionary))
                    if type(record.sequence) is not int or record.sequence <= previous:
                        raise JournalValidationError("invalid persistent sequence")
                    _validate_row(record)
                except (JournalValidationError, ValueError, TypeError, RecursionError, UnicodeError) as error:
                    raise JournalIntegrityError("invalid persisted journal record") from error
                previous = record.sequence
                yield record
    finally:
        cursor.close()  # never hold a read snapshot open between progressive steps


def _dictionary(connection):
    """The verified codec dictionary of a container-7 journal, else None (decoding is then the identity)."""
    try:
        return journal_codec.load(connection)
    except journal_codec.JournalCodecError as error:
        raise JournalIntegrityError("invalid journal codec") from error


def decoded_records(connection, rows):
    """JournalRecords from raw journal_records rows (payloads decoded; validation is the caller's)."""
    dictionary = _dictionary(connection)
    try:
        return [JournalRecord(*journal_codec.decoded_row(row, dictionary)) for row in rows]
    except journal_codec.JournalCodecError as error:
        raise JournalIntegrityError("invalid persisted journal record") from error


def schema_version(connection: sqlite3.Connection) -> int:
    """1: legacy single table (v1-v3); 2: records plus the derived v4 index."""
    DurableJournal._check_schema(connection)
    return connection.execute("PRAGMA user_version").fetchone()[0]


def index_lookup(connection, kind, key, *, latest=True, before=None):
    """(sequence, client_order_id, value) of the latest/earliest index fact, or None."""
    sql = "SELECT sequence, client_order_id, value FROM journal_index WHERE kind=? AND key=?"
    arguments = [kind, key]
    if before is not None:
        sql += " AND sequence<?"
        arguments.append(before)
    sql += " ORDER BY sequence " + ("DESC" if latest else "ASC") + " LIMIT 1"
    return connection.execute(sql, arguments).fetchone()


def fetch_record(connection, sequence):
    """One validated record by sequence; a missing row is an integrity failure."""
    row = connection.execute(
        "SELECT sequence, session_id, record_id, event_type, correlation_id, payload_json, schema_version "
        "FROM journal_records WHERE sequence=?", (sequence,)).fetchone()
    if row is None:
        raise JournalIntegrityError("indexed journal record is missing")
    try:
        record = JournalRecord(*journal_codec.decoded_row(row, _dictionary(connection)))
        _validate_row(record)
    except (JournalValidationError, ValueError, TypeError, RecursionError, UnicodeError) as error:
        raise JournalIntegrityError("invalid persisted journal record") from error
    return record


def index_rows_at(connection, sequence):
    return sorted(connection.execute("SELECT kind, key, client_order_id, value FROM journal_index WHERE sequence=?",
                                     (sequence,)).fetchall())


def read_only_journal_uri(path):
    """Read a serially owned WAL archive without creating empty sidecars.

    immutable is used ONLY when the original WAL header is present and the
    WAL file is absent. Caller guarantees serial access; a live/pending WAL
    always uses normal mode=ro and is read in full. Missing WAL data is never
    synthesized; native history hashes and halt certificate still validate it.
    Never use this to copy or inspect a concurrently changing database.
    """
    path = Path(path).resolve()
    with path.open("rb") as original:
        wal_header = original.read(20)[18:20] == b"\x02\x02"
    sealed_wal = wal_header and not Path(str(path) + "-wal").exists()
    return path.as_uri() + ("?mode=ro&immutable=1" if sealed_wal else "?mode=ro")


class DurableJournal:
    """Open an explicit file or initialize an absent file, with schema v1.

    The caller supplies stable IDs and exclusive serial ownership. SQLite
    transactions do not establish ownership across independent processes.
    Storage/integrity failures close this instance; no automatic retry occurs.
    """

    def __init__(self, path: str | os.PathLike[str], *, storage_mode: str | None = None, indexed: bool = False,
                 epoch_container: bool = False, codec_dictionary: bytes | None = None) -> None:
        if hasattr(self, "_connection"):
            raise JournalStorageError("journal is already initialized")
        self._connection: sqlite3.Connection | None = None
        self._verified_prefix = None
        # Long-run v4: schema 3 adds the derived index, written in each record's transaction.
        # Multi-epoch Clock: container 4, same DDL, only for new STARK_MULTI_EPOCH_CLOCK_V1 journals.
        self.indexed, self.epoch_container, self.last_index_rows = False, False, 0
        self.compressed, self._dictionary = False, None
        if type(indexed) is not bool or type(epoch_container) is not bool or (epoch_container and not indexed):
            raise JournalValidationError("indexed must be bool; an epoch container is indexed")
        if codec_dictionary is not None and (type(codec_dictionary) is not bytes or not epoch_container):
            raise JournalValidationError("a codec dictionary is bytes and requires the multi-epoch container")
        if not isinstance(path, (str, os.PathLike)):
            raise JournalValidationError("an explicit persistent file path is required")
        file_path = os.fspath(path)
        if type(file_path) is not str or file_path in ("", ":memory:") or "\x00" in file_path:
            raise JournalValidationError("an explicit persistent file path is required")
        try:
            file_path.encode("utf-8")
        except UnicodeError as error:
            raise JournalValidationError("file path must be valid Unicode") from error
        if storage_mode not in (None, "DELETE", "WAL"):
            raise JournalValidationError("explicit supported journal mode required")
        try:
            database_path = Path(path).resolve()
            self._path = database_path
            exists = database_path.exists()
            if not exists and (storage_mode or NEW_JOURNAL_MODE) == "WAL" and not wal_runtime_supported():
                raise JournalCompatibilityError("WAL requires SQLite with the WAL-reset fix")
            if exists and database_path.is_file():
                with database_path.open("rb") as original:
                    wal_header = original.read(20)[18:20] == b"\x02\x02"
                if wal_header and not wal_runtime_supported():
                    raise JournalCompatibilityError("WAL requires SQLite with the WAL-reset fix")
            # mode=rw avoids recreating an existing file that disappears.
            mode = "rw" if exists else "rwc"
            connection = sqlite3.connect(database_path.as_uri() + f"?mode={mode}",
                                         uri=True, isolation_level=None, timeout=1.0)
            self._connection = connection
            if exists:
                if indexed or codec_dictionary is not None:
                    raise JournalCompatibilityError("an existing journal keeps its schema; no implicit index migration")
                if schema_version(connection) in INDEXED_SCHEMA_VERSIONS:
                    for _ in iter_checked(connection):  # v4: validate streaming, retain nothing
                        pass
                else:
                    self._read_checked(connection)
            current = connection.execute("PRAGMA journal_mode").fetchone()[0].upper()
            selected = current if exists else (storage_mode or NEW_JOURNAL_MODE)
            if selected not in ("DELETE", "WAL") or (exists and storage_mode is not None and storage_mode != current):
                raise JournalCompatibilityError("journal mode differs; implicit migration is forbidden")
            if selected == "WAL" and not wal_runtime_supported():
                raise JournalCompatibilityError("WAL requires SQLite with the WAL-reset fix (3.51.3+, 3.50.7 or 3.44.6 branches)")
            if not exists and connection.execute(f"PRAGMA journal_mode = {selected}").fetchone() != (selected.lower(),):
                raise JournalStorageError("requested SQLite journaling is unavailable")
            sync = "FULL" if selected == "WAL" else "EXTRA"
            connection.execute(f"PRAGMA synchronous = {sync}")
            if connection.execute("PRAGMA synchronous").fetchone() != ((2 if selected == "WAL" else 3),):
                raise JournalStorageError("required SQLite synchronization is unavailable")
            self.storage_mode = selected
            if selected == "WAL":
                connection.execute("PRAGMA wal_autocheckpoint = 1000")
                if connection.execute("PRAGMA wal_autocheckpoint").fetchone() != (1000,):
                    raise JournalStorageError("bounded automatic checkpoint setting unavailable")
            if not exists:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(_SCHEMA if codec_dictionary is None else _SCHEMA_COMPRESSED)
                if indexed:
                    connection.execute(INDEX_TABLE)
                    connection.execute(INDEX_BY_SEQUENCE)
                if codec_dictionary is not None:
                    connection.execute(journal_codec.CODEC_TABLE)
                    connection.execute("INSERT INTO journal_codec VALUES (?, ?, ?)", (
                        journal_codec.CODEC, journal_codec.declaration(codec_dictionary)["dictionary_sha256"], codec_dictionary))
                version = (COMPRESSED_EPOCH_SCHEMA_VERSION if codec_dictionary is not None else EPOCH_SCHEMA_VERSION
                           if epoch_container else INDEXED_SCHEMA_VERSION if indexed else SCHEMA_VERSION)
                connection.execute(f"PRAGMA user_version = {version}")
                connection.execute("COMMIT")
            self.indexed = schema_version(connection) in INDEXED_SCHEMA_VERSIONS
            self.epoch_container = schema_version(connection) in EPOCH_SCHEMA_VERSIONS
            self.compressed = schema_version(connection) == COMPRESSED_EPOCH_SCHEMA_VERSION
            self._dictionary = _dictionary(connection)
            if not self.indexed:
                self._read_checked(connection)
        except (sqlite3.Error, OSError) as error:
            self.close()
            raise JournalStorageError("cannot open or initialize the journal") from error
        except BaseException:
            self.close()
            raise

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise JournalStorageError("journal is closed")
        return self._connection

    @staticmethod
    def _check_schema(connection: sqlite3.Connection) -> None:
        version = connection.execute("PRAGMA user_version").fetchone()
        if version not in ((SCHEMA_VERSION,), (INDEXED_SCHEMA_VERSION,), (EPOCH_SCHEMA_VERSION,),
                           (COMPRESSED_EPOCH_SCHEMA_VERSION,)):
            raise JournalCompatibilityError("unsupported journal schema version")
        objects = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master "
            "WHERE name NOT GLOB 'sqlite_*' ORDER BY name"
        ).fetchall()
        expected = [("table", "journal_records", "journal_records", _SCHEMA)]
        if version in ((INDEXED_SCHEMA_VERSION,), (EPOCH_SCHEMA_VERSION,)):
            expected = [("table", "journal_index", "journal_index", INDEX_TABLE),
                        ("index", "journal_index_by_sequence", "journal_index", INDEX_BY_SEQUENCE)] + expected
        if version == (COMPRESSED_EPOCH_SCHEMA_VERSION,):
            expected = [("table", "journal_codec", "journal_codec", journal_codec.CODEC_TABLE),
                        ("table", "journal_index", "journal_index", INDEX_TABLE),
                        ("index", "journal_index_by_sequence", "journal_index", INDEX_BY_SEQUENCE),
                        ("table", "journal_records", "journal_records", _SCHEMA_COMPRESSED)]
        if objects != expected:
            raise JournalCompatibilityError("unrecognized journal schema")

    @staticmethod
    def _read_checked(connection: sqlite3.Connection) -> tuple[JournalRecord, ...]:
        DurableJournal._check_schema(connection)
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise JournalIntegrityError("SQLite integrity check failed")
        rows = connection.execute(
            "SELECT sequence, session_id, record_id, event_type, correlation_id, "
            "payload_json, schema_version FROM journal_records ORDER BY sequence"
        ).fetchall()
        dictionary = _dictionary(connection)
        records = []
        previous = 0
        for row in rows:
            try:
                row = journal_codec.decoded_row(row, dictionary)
                record = JournalRecord(*row)
                if type(record.sequence) is not int or record.sequence <= previous:
                    raise JournalValidationError("invalid persistent sequence")
                # Every row is re-read; only the verdict for byte- and type-identical content is reused.
                _ROW_VERDICTS.get(exact_key(row), lambda: _validate_row(record),
                                  sum(len(value) for value in row if type(value) in (str, bytes)))
            except (JournalValidationError, ValueError, TypeError, RecursionError, UnicodeError) as error:
                raise JournalIntegrityError("invalid persisted journal record") from error
            records.append(record)
            previous = record.sequence
        return tuple(records)

    def append(self, *, session_id: str, record_id: str, event_type: str,
               correlation_id: str, payload: dict) -> JournalRecord:
        """Commit one record before returning; let UNIQUE reject duplicate IDs.

        Check schema and new input here, not all previously stored payloads.
        Full data validation remains at open and read_records.
        A failed COMMIT may have an ambiguous durable outcome. The caller must
        inspect a reopened journal; this method never retries or routes orders.
        """
        connection = self._require_connection()
        try:
            for name, value in (("session_id", session_id), ("record_id", record_id),
                                ("event_type", event_type), ("correlation_id", correlation_id)):
                _validate_text(value, name)
            payload_json = _canonical_payload(payload)
            if self._verified_prefix is not None:
                try:
                    self._verified_prefix.check_capacity(len(payload_json.encode('utf-8')))
                except JournalError:
                    self.close()
                    raise
        except UnicodeError as error:
            raise JournalValidationError("identifiers must be valid Unicode") from error
        try:
            wal = Path(str(self._path) + "-wal")
            if self.storage_mode == "WAL" and wal.exists() and wal.stat().st_size >= WAL_MAX_BYTES:
                raise JournalStorageError("WAL capacity exceeded; retained reader/checkpoint requires inspection")
            connection.execute("BEGIN IMMEDIATE")
            if self._verified_prefix is not None:
                self._verified_prefix.check()
            self._check_schema(connection)
            stored = payload_json
            if self._dictionary is not None:
                # The sequence decides the stored form (GENESIS raw); confirmed after the INSERT, same transaction.
                expected = connection.execute("SELECT IFNULL(MAX(sequence), 0) + 1 FROM journal_records").fetchone()[0]
                stored = journal_codec.encode(payload_json, self._dictionary, sequence=expected)
            cursor = connection.execute(
                "INSERT INTO journal_records "
                "(session_id, record_id, event_type, correlation_id, payload_json, schema_version) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, record_id, event_type, correlation_id, stored, SCHEMA_VERSION),
            )
            if self._dictionary is not None and cursor.lastrowid != expected:
                raise JournalIntegrityError("compressed record sequence differs from its encoding")
            record = JournalRecord(cursor.lastrowid, session_id, record_id, event_type,
                                   correlation_id, payload_json, SCHEMA_VERSION)
            rows = rows_for(event_type, payload) if self.indexed else ()
            if rows:
                connection.executemany(
                    "INSERT INTO journal_index (kind, key, sequence, client_order_id, value) VALUES (?, ?, ?, ?, ?)",
                    [(kind, key, record.sequence, client, value) for kind, key, client, value in rows])
            self.last_index_rows = len(rows)
            connection.execute("COMMIT")
            if self._verified_prefix is not None:
                self._verified_prefix.committed(record)
            return record
        except BaseException as error:
            try:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
            except sqlite3.Error as rollback_error:
                self.close()
                raise JournalStorageError("rollback failed; reopen to inspect the outcome") from rollback_error
            if isinstance(error, sqlite3.IntegrityError) and error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                try:
                    exists = connection.execute(
                        "SELECT 1 FROM journal_records WHERE record_id = ?", (record_id,)
                    ).fetchone()
                except sqlite3.Error as lookup_error:
                    self.close()
                    raise JournalStorageError("cannot verify the conflicting record identity") from lookup_error
                if exists is not None:
                    raise JournalConflictError(f"record ID already exists: {record_id}") from error
            self.close()
            if isinstance(error, sqlite3.IntegrityError):
                raise JournalIntegrityError("append violated journal integrity") from error
            if isinstance(error, sqlite3.Error):
                raise JournalStorageError("append failed; reopen to inspect the outcome") from error
            raise

    def checkpoint(self, mode="PASSIVE"):
        """Owner-invoked SQLite checkpoint; busy is evidence, never forced success.

        Only the serial writer checkpoints. Readers remain mode=ro and short-lived.
        The live database and -wal form one storage asset; never copy only the DB.
        """
        if mode not in ("PASSIVE", "FULL", "RESTART", "TRUNCATE"):
            raise JournalValidationError("unsupported checkpoint mode")
        connection = self._require_connection()
        if self.storage_mode != "WAL":
            raise JournalCompatibilityError("explicit checkpoint requires WAL")
        try:
            if self._verified_prefix is not None:
                self._verified_prefix.check()
            result = connection.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
            if self._verified_prefix is not None:
                self._verified_prefix._seal()
            return result
        except sqlite3.Error as error:
            self.close()
            raise JournalStorageError("checkpoint failed; reopen to inspect the outcome") from error

    def index_lookup(self, kind, key, *, latest=True, before=None):
        """Latest (or earliest) derived index fact for an opaque key, or None (v4 only)."""
        if not self.indexed:
            raise JournalCompatibilityError("journal has no derived index")
        try:
            return index_lookup(self._require_connection(), kind, key, latest=latest, before=before)
        except sqlite3.Error as error:
            self.close()
            raise JournalStorageError("cannot read the journal index") from error

    def record_at(self, sequence):
        """One validated record by sequence (v4 rare path: rehydration of a retired order)."""
        try:
            return fetch_record(self._require_connection(), sequence)
        except sqlite3.Error as error:
            self.close()
            raise JournalStorageError("cannot read the journal") from error

    def record_for_id(self, record_id):
        """Verified row by its existing UNIQUE record ID (no new derived index)."""
        connection = self._require_connection()
        row = connection.execute("SELECT sequence FROM journal_records WHERE record_id=?", (record_id,)).fetchone()
        if row is None:
            raise JournalIntegrityError("historical epoch record is absent")
        return fetch_record(connection, row[0])

    def existing_record_ids(self, record_ids):
        """Which of these record IDs already exist (UNIQUE-indexed lookup, no full scan)."""
        try:
            connection = self._require_connection()
            return {row[0] for row in connection.execute(
                "SELECT record_id FROM journal_records WHERE record_id IN (%s)" % ",".join("?" * len(record_ids)),
                tuple(record_ids)).fetchall()}
        except sqlite3.Error as error:
            self.close()
            raise JournalStorageError("cannot read the journal") from error

    def read_records(self) -> tuple[JournalRecord, ...]:
        """Return immutable records in persistent sequence order after validation."""
        connection = self._require_connection()
        try:
            return self._read_checked(connection)
        except sqlite3.Error as error:
            self.close()
            raise JournalStorageError("cannot read the journal") from error
        except JournalError:
            self.close()
            raise

    def enable_verified_prefix(self):
        """Opt in after full validation, under the existing exclusive session lease.

        All later writes must use append(). Any external or bypass SQL mutation
        fails closed. read_records() remains the independent full-scan API.
        """
        if self._verified_prefix is not None:
            raise JournalValidationError('verified prefix is already enabled')
        from recovery.recovery_files.journal_prefix import VerifiedJournalPrefix
        self._verified_prefix = VerifiedJournalPrefix(self, self.read_records())

    def enable_bounded_prefix(self):
        """v3 opt-in (G2): like enable_verified_prefix, but only a bounded window is
        retained. verified_records() is then refused; read_records() stays the
        independent full-scan API."""
        if self._verified_prefix is not None:
            raise JournalValidationError('verified prefix is already enabled')
        from recovery.recovery_files.journal_prefix import BoundedJournalPrefix
        self._verified_prefix = BoundedJournalPrefix(self, self.read_records())

    def verified_records(self):
        if self._verified_prefix is None:
            return self.read_records()
        if self._verified_prefix.records is None:
            self.close()
            raise JournalIntegrityError('bounded prefix does not retain every record; use read_records()')
        try:
            self._verified_prefix.check()
            return self._verified_prefix.records
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """Release the connection; closing twice is harmless."""
        connection = self._connection
        self._connection = None
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error as error:
                raise JournalStorageError("cannot close the journal") from error

    def __enter__(self) -> "DurableJournal":
        self._require_connection()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
