"""Explicit SQLite transaction recovery before read-only history inspection."""

from contextlib import closing
from pathlib import Path
import sqlite3

from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalIntegrityError, JournalStorageError,
)


def preflight_sqlite_recovery(journal_path) -> None:
    """Recover/check an existing journal using SQLite's native rollback.

    Requires external serial ownership. BEGIN EXCLUSIVE temporarily excludes
    other SQLite writers, but does not establish ownership of the bot. Never
    appends, changes schema/journal mode, removes sidecars or repairs records.
    Success only attests the checked database while this connection holds the
    lock; inspection remains a separate read-only operation after it closes.
    Lock/storage errors retain their original SQLite cause; no retry occurs.
    """
    try:
        path = Path(journal_path).resolve()
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True,
                                     isolation_level=None, timeout=1.0)) as connection:
            connection.execute("BEGIN EXCLUSIVE")
            DurableJournal._read_checked(connection)
            connection.execute("ROLLBACK")
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", 0) & 0xff
        if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            raise JournalIntegrityError("SQLite journal is corrupt") from error
        raise JournalStorageError("SQLite recovery preflight failed") from error
    except OSError as error:
        raise JournalStorageError("cannot access the existing SQLite journal") from error
