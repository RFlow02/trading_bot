"""PROTOTYPE: measured SQLite storage of a journal (container 4 or 7), not payload estimates.

Reports page_count x page_size, freelist_count, the file and WAL sizes on disk, per-table and
per-index bytes (dbstat when available, else a VACUUM INTO copy), the stored payload bytes and
the decoded payload bytes, all per completed cycle.

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_journal_storage JOURNAL [JOURNAL ...]
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from recovery.recovery_files.durable_journal import decoded_records, read_only_journal_uri


def measure(path):
    path = Path(path)
    with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        pages = connection.execute("PRAGMA page_count").fetchone()[0]
        free = connection.execute("PRAGMA freelist_count").fetchone()[0]
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        cycles = connection.execute("SELECT COUNT(*) FROM journal_records WHERE event_type='RECOVERY_CYCLE_STARTED'").fetchone()[0]
        stored = connection.execute("SELECT SUM(length(payload_json)) FROM journal_records").fetchone()[0]
        decoded = 0
        rows = connection.execute("SELECT sequence, session_id, record_id, event_type, correlation_id, payload_json, "
                                  "schema_version FROM journal_records ORDER BY sequence")
        while batch := rows.fetchmany(1024):
            decoded += sum(len(r.payload_json) for r in decoded_records(connection, batch))
        try:
            objects = {name: size for name, size in connection.execute(
                "SELECT name, SUM(pgsize) FROM dbstat GROUP BY name")}
        except sqlite3.Error:
            objects = None
    wal = Path(str(path) + "-wal")
    result = dict(journal=str(path), container=version, cycles=cycles, page_size=page_size, page_count=pages,
                  freelist_count=free, db_bytes=page_size * pages, file_bytes=path.stat().st_size,
                  wal_bytes=wal.stat().st_size if wal.exists() else 0, stored_payload_bytes=stored,
                  decoded_payload_bytes=decoded, objects=objects)
    result["per_cycle"] = {key: round(result[key] / max(1, cycles)) for key in
                           ("db_bytes", "file_bytes", "stored_payload_bytes", "decoded_payload_bytes")}
    return result


if __name__ == "__main__":
    for argument in sys.argv[1:]:
        print(json.dumps(measure(argument)))
