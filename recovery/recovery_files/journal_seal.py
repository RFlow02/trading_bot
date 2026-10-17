"""Long-run D-LR-8: the seal of a halted v4 journal, a digest of every stored row.

A clean v4 halt replays its whole journal from GENESIS (streaming_replay) and, in the
same pass, digests exactly the record and index rows it verified. The clean-halt
certificate (version 3) carries that seal and the canonical owner witness of the last
checkpoint. A successor recomputes the seal (schema, SQLite integrity, every row: I/O
and SHA256, no OMS or Accounting transition) and checks the witness against the last
checkpoint, instead of replaying the predecessor again.

Verified online at restart: the journal is byte-identical to the one replayed at halt,
and the final state is the one its last checkpoint commits to. Re-executing the
transitions from GENESIS is the offline verification (fresh_session.
verify_halted_session_offline), required before declaring a session economically valid.
"""
import hashlib
import struct

from recovery.recovery_files.durable_journal import DurableJournal, JournalIntegrityError, decoded_records

SEAL_SCHEMA = "STARK_JOURNAL_SEAL_V1"
SEAL_SCHEMA_V2 = "STARK_JOURNAL_SEAL_V2"  # multi-epoch Clock containers (user_version 4): new domain separator
_DOMAIN = b"STARK/JOURNAL/SEAL/V1\x00"
_DOMAINS = {SEAL_SCHEMA: _DOMAIN, SEAL_SCHEMA_V2: b"STARK/JOURNAL/SEAL/V2\x00"}
_RECORDS = ("SELECT sequence, session_id, record_id, event_type, correlation_id, payload_json, schema_version "
            "FROM journal_records ORDER BY sequence")
_INDEX = "SELECT sequence, kind, key, client_order_id, value FROM journal_index ORDER BY sequence, kind, key"


def _field(value):
    """Typed, length-prefixed column encoding: no two different rows encode alike."""
    if value is None:
        return b"N"
    if type(value) is int:
        tag, data = b"I", str(value).encode("ascii")
    elif type(value) is str:
        tag, data = b"S", value.encode("utf-8")
    else:
        raise JournalIntegrityError("unsupported journal column type")
    return tag + struct.pack(">Q", len(data)) + data


class SealDigest:
    """Running digest of the record rows (by sequence) and index rows (by sequence, kind, key)."""

    def __init__(self, schema=SEAL_SCHEMA):
        self.schema, self._domain = schema, _DOMAINS[schema]
        self._records = hashlib.sha256(self._domain + b"RECORDS")
        self._index = hashlib.sha256(self._domain + b"INDEX")
        self.records = self.index_rows = 0

    def record(self, row):
        """The seven stored columns, in journal_records order."""
        self._records.update(b"".join(map(_field, row)))
        self.records += 1

    def index(self, sequence, rows):
        """One record's index rows (kind, key, client_order_id, value), sorted."""
        prefix = _field(sequence)
        for row in rows:
            self._index.update(prefix + b"".join(map(_field, row)))
            self.index_rows += 1

    def seal(self):
        digest = hashlib.sha256(self._domain + self._records.digest() + self._index.digest()
                                + struct.pack(">QQ", self.records, self.index_rows)).hexdigest()
        return dict(schema=self.schema, records=self.records, index_rows=self.index_rows, journal_sha256=digest)


def seal_schema_for(container_version):
    """V1 for the long-run container 3, V2 for the multi-epoch containers 4 and 7 (7: on the decoded text)."""
    return SEAL_SCHEMA_V2 if container_version in (4, 7) else SEAL_SCHEMA


def record_row(record):
    return (record.sequence, record.session_id, record.record_id, record.event_type, record.correlation_id,
            record.payload_json, record.schema_version)


def journal_seal(connection, *, batch=1024):
    """Recompute the seal of an indexed journal: schema, SQLite integrity and every row."""
    DurableJournal._check_schema(connection)
    if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        raise JournalIntegrityError("SQLite integrity check failed")
    digest = SealDigest(seal_schema_for(connection.execute("PRAGMA user_version").fetchone()[0]))
    cursor = connection.execute(_RECORDS)
    while rows := cursor.fetchmany(batch):
        for record in decoded_records(connection, rows):  # container 7: the canonical text, as every reader sees it
            digest.record(record_row(record))
    cursor = connection.execute(_INDEX)
    while rows := cursor.fetchmany(batch):
        for sequence, *row in rows:
            digest.index(sequence, (row,))
    return digest.seal()
