"""Independent, append-only SQLite journal for one serial owner.

Records are durable facts of storage, not execution acknowledgements or
Recovery authorization. No execution owner or Restart Gate is imported.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3


SCHEMA_VERSION = 1

_SCHEMA = """CREATE TABLE journal_records (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT CHECK (sequence > 0),
    session_id TEXT NOT NULL CHECK (typeof(session_id) = 'text' AND length(trim(session_id)) > 0),
    record_id TEXT NOT NULL UNIQUE CHECK (typeof(record_id) = 'text' AND length(trim(record_id)) > 0),
    event_type TEXT NOT NULL CHECK (typeof(event_type) = 'text' AND length(trim(event_type)) > 0),
    correlation_id TEXT NOT NULL CHECK (typeof(correlation_id) = 'text' AND length(trim(correlation_id)) > 0),
    payload_json TEXT NOT NULL CHECK (typeof(payload_json) = 'text'),
    schema_version INTEGER NOT NULL CHECK (typeof(schema_version) = 'integer' AND schema_version = 1)
)"""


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
            _validate_json(item)
    elif type(value) is list:
        for item in value:
            _validate_json(item)
    elif type(value) is str:
        value.encode("utf-8")
    elif value is not None and type(value) not in (bool, int, float):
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


class DurableJournal:
    """Open an explicit file or initialize an absent file, with schema v1.

    The caller supplies stable IDs and exclusive serial ownership. SQLite
    transactions do not establish ownership across independent processes.
    Storage/integrity failures close this instance; no automatic retry occurs.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        if hasattr(self, "_connection"):
            raise JournalStorageError("journal is already initialized")
        self._connection: sqlite3.Connection | None = None
        if not isinstance(path, (str, os.PathLike)):
            raise JournalValidationError("an explicit persistent file path is required")
        file_path = os.fspath(path)
        if type(file_path) is not str or file_path in ("", ":memory:") or "\x00" in file_path:
            raise JournalValidationError("an explicit persistent file path is required")
        try:
            file_path.encode("utf-8")
        except UnicodeError as error:
            raise JournalValidationError("file path must be valid Unicode") from error
        try:
            database_path = Path(path).resolve()
            exists = database_path.exists()
            # mode=rw avoids recreating an existing file that disappears.
            mode = "rw" if exists else "rwc"
            connection = sqlite3.connect(database_path.as_uri() + f"?mode={mode}",
                                         uri=True, isolation_level=None, timeout=1.0)
            self._connection = connection
            if exists:
                self._read_checked(connection)
            if connection.execute("PRAGMA journal_mode = DELETE").fetchone() != ("delete",):
                raise JournalStorageError("SQLite DELETE journaling is unavailable")
            connection.execute("PRAGMA synchronous = EXTRA")
            if connection.execute("PRAGMA synchronous").fetchone() != (3,):
                raise JournalStorageError("SQLite EXTRA synchronization is unavailable")
            if not exists:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(_SCHEMA)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.execute("COMMIT")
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
        if connection.execute("PRAGMA user_version").fetchone() != (SCHEMA_VERSION,):
            raise JournalCompatibilityError("unsupported journal schema version")
        objects = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master "
            "WHERE name NOT GLOB 'sqlite_*' ORDER BY name"
        ).fetchall()
        if objects != [("table", "journal_records", "journal_records", _SCHEMA)]:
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
        records = []
        previous = 0
        for row in rows:
            record = JournalRecord(*row)
            try:
                if type(record.sequence) is not int or record.sequence <= previous:
                    raise JournalValidationError("invalid persistent sequence")
                if type(record.schema_version) is not int or record.schema_version != SCHEMA_VERSION:
                    raise JournalValidationError("invalid record schema version")
                for name in ("session_id", "record_id", "event_type", "correlation_id"):
                    _validate_text(getattr(record, name), name)
                if type(record.payload_json) is not str:
                    raise JournalValidationError("stored payload must be text")
                if _canonical_payload(json.loads(record.payload_json)) != record.payload_json:
                    raise JournalValidationError("stored payload is not canonical")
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
        except UnicodeError as error:
            raise JournalValidationError("identifiers must be valid Unicode") from error
        try:
            connection.execute("BEGIN IMMEDIATE")
            self._check_schema(connection)
            cursor = connection.execute(
                "INSERT INTO journal_records "
                "(session_id, record_id, event_type, correlation_id, payload_json, schema_version) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, record_id, event_type, correlation_id, payload_json, SCHEMA_VERSION),
            )
            record = JournalRecord(cursor.lastrowid, session_id, record_id, event_type,
                                   correlation_id, payload_json, SCHEMA_VERSION)
            connection.execute("COMMIT")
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
