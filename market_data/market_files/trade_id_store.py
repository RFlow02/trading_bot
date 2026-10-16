"""D-LR-9 / A4: the driver's trade-ID dedup ledger kept on disk instead of in a Python dict.

The ledger is the same logical object as `MexcCausalDriver._trade_ids`: trade_id -> identity, looked up and
extended at the same points. Only where the entries live changes: a private, freshly created SQLite file,
bounded in RAM by a fixed page cache and on disk by `max_page_count`. No temporal rule, no new exception in
the dedup: identity_text(a) == identity_text(b) exactly when the identity tuples are equal (Decimal values
compare numerically, so "2.50" and "2.5" are the same identity, as in the dict).

"Durable" means out of the heap, not power-loss safe: the store serves one live driver only (synchronous=OFF,
one commit per frame with trades). Any condition in which the exact answer cannot be guaranteed latches a
terminal failure; the caller turns it into the driver's fail-stop. See docs/D_LR_9_A4_TRADE_ID_STORE_DESIGN.md.
"""
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3
from threading import get_ident

SCHEMA_VERSION = 1
LOOKUP_CHUNK = 500  # well below SQLite's host-parameter limit; a frame holds at most 4096 deals
_SCHEMA = (
    "CREATE TABLE store_binding (singleton INTEGER PRIMARY KEY CHECK (singleton = 1),"
    " source_id TEXT NOT NULL, provenance TEXT NOT NULL, transport_generation INTEGER NOT NULL)",
    "CREATE TABLE trade_ids (trade_id TEXT PRIMARY KEY CHECK (length(trade_id) > 0),"
    " identity TEXT NOT NULL, sequence INTEGER NOT NULL) WITHOUT ROWID",
)


class TradeIdStoreError(RuntimeError):
    """Terminal: the on-disk ledger cannot guarantee an exact answer any more."""

    def __init__(self, code, detail=""):
        super().__init__(code + (": " + detail if detail else ""))
        self.code = code


def canonical_decimal(value):
    """Exact canonical text of a finite Decimal: equal text <=> numerically equal values (no context rounding)."""
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError("finite Decimal required")
    sign, digits, exponent = value.as_tuple()
    digits = list(digits)
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exponent += 1
    if digits == [0]:
        return "0"  # -0 == 0 and 0E-8 == 0
    return ("-" if sign else "") + "".join(map(str, digits)) + "E" + str(exponent)


def identity_text(identity):
    """Canonical text of the driver identity tuple (price, quantity, trade_type, exchange_timestamp_ms, opaque).

    Opaque fields keep their order and a type tag, so 1 and b"\\x01" stay different, as in the tuple.
    """
    price, quantity, trade_type, timestamp, opaque = identity
    if type(trade_type) is not int or type(timestamp) is not int or type(opaque) is not tuple:
        raise ValueError("invalid trade identity")
    fields = []
    for field_number, wire_type, data in opaque:
        if type(field_number) is not int or type(wire_type) is not int or type(data) not in (int, bytes):
            raise ValueError("invalid opaque identity field")
        fields.append([field_number, wire_type, ["i", str(data)] if type(data) is int else ["b", data.hex()]])
    return json.dumps([canonical_decimal(price), canonical_decimal(quantity), trade_type, timestamp, fields],
                      separators=(",", ":"), ensure_ascii=True)


class TradeIdStore:
    """Private on-disk trade-ID ledger of one driver. Create with TradeIdStore.create()."""

    def __init__(self, connection, path, binding, max_rows):
        self._connection, self.path, self.binding, self.max_rows = connection, path, binding, max_rows
        self.rows, self.failure, self.thread = 0, None, get_ident()  # SQLite also refuses other threads

    @classmethod
    def create(cls, path, *, binding, max_rows, max_bytes, cache_kib):
        path = Path(path)
        if (type(binding) is not dict or set(binding) != {"source_id", "provenance", "transport_generation"}
                or type(binding["source_id"]) is not str or type(binding["provenance"]) is not str
                or type(binding["transport_generation"]) is not int):
            raise TradeIdStoreError("TRADE_ID_STORE_BINDING_DIFFERS", "explicit source binding required")
        for name, value, low in (("max_rows", max_rows, 1), ("max_bytes", max_bytes, 1 << 16), ("cache_kib", cache_kib, 64)):
            if type(value) is not int or value < low:
                raise TradeIdStoreError("TRADE_ID_STORE_CONFIG_REFUSED", "invalid " + name)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)  # fresh and exclusive, like frames.ndjson
        except OSError as error:
            raise TradeIdStoreError("TRADE_ID_STORE_NOT_FRESH", str(error)) from error
        os.close(descriptor)
        connection = sqlite3.connect(path, isolation_level=None, check_same_thread=True)
        try:
            page_size = connection.execute("PRAGMA page_size").fetchone()[0]
            expected = dict(journal_mode="persist", locking_mode="exclusive", mmap_size=0,
                            cache_size=-cache_kib, synchronous=0, max_page_count=max_bytes // page_size)
            for name, value in expected.items():
                row = connection.execute(f"PRAGMA {name} = {value}").fetchone()
                actual = connection.execute(f"PRAGMA {name}").fetchone()[0] if row is None else row[0]
                if (actual.lower() if type(actual) is str else actual) != value:
                    raise TradeIdStoreError("TRADE_ID_STORE_CONFIG_REFUSED", f"{name}={actual!r}")
            connection.execute("BEGIN IMMEDIATE")
            for statement in _SCHEMA:
                connection.execute(statement)
            connection.execute("INSERT INTO store_binding VALUES (1, ?, ?, ?)",
                               (binding["source_id"], binding["provenance"], binding["transport_generation"]))
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            connection.execute("COMMIT")
        except TradeIdStoreError:
            connection.close()
            raise
        except sqlite3.Error as error:
            connection.close()
            raise TradeIdStoreError("TRADE_ID_STORE_FAILED", str(error)) from error
        return cls(connection, path, dict(binding), max_rows)

    @property
    def closed(self):
        return self._connection is None

    def _require_usable(self):
        if self.failure is not None or self._connection is None:
            raise TradeIdStoreError("TRADE_ID_STORE_FAILED", self.failure or "store is closed")

    def _fail(self, error):
        self.failure = self.failure or f"{type(error).__name__}: {error}"
        raise TradeIdStoreError("TRADE_ID_STORE_FAILED", self.failure) from error

    def lookup(self, trade_ids):
        """{trade_id: identity_text} for the given IDs already in the ledger (read only, no mutation)."""
        self._require_usable()
        ids = list(dict.fromkeys(trade_ids))
        if any(type(value) is not str or not value for value in ids):
            raise ValueError("trade IDs must be non-empty strings")
        found = {}
        try:
            for start in range(0, len(ids), LOOKUP_CHUNK):
                chunk = ids[start:start + LOOKUP_CHUNK]
                marks = ",".join("?" * len(chunk))
                found.update(self._connection.execute(
                    f"SELECT trade_id, identity FROM trade_ids WHERE trade_id IN ({marks})", chunk).fetchall())
        except sqlite3.Error as error:
            self._fail(error)
        return found

    def insert(self, rows):
        """Add {trade_id: (identity_text, receipt_sequence)} in ONE transaction; any error is terminal."""
        self._require_usable()
        items = list(rows.items())
        if not items:
            return
        if self.rows + len(items) > self.max_rows:
            self._fail(OverflowError("store row capacity exceeded"))
        try:
            self._connection.execute("BEGIN IMMEDIATE")
            self._connection.executemany("INSERT INTO trade_ids (trade_id, identity, sequence) VALUES (?, ?, ?)",
                                         [(key, identity, sequence) for key, (identity, sequence) in items])
            self._connection.execute("COMMIT")
        except sqlite3.Error as error:
            try:
                self._connection.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            self._fail(error)
        self.rows += len(items)

    def close(self, *, expected_rows=None):
        """Close and report; a row count different from the caller's accepted IDs is a terminal mismatch."""
        if self._connection is None:
            return dict(rows=self.rows, file_bytes=self.path.stat().st_size if self.path.exists() else None)
        try:
            stored = self._connection.execute("SELECT COUNT(*) FROM trade_ids").fetchone()[0]
        except sqlite3.Error as error:
            stored = None
            self.failure = self.failure or f"{type(error).__name__}: {error}"
        finally:
            self._connection.close()
            self._connection = None
        report = dict(rows=stored, file_bytes=self.path.stat().st_size)
        if stored is None or stored != self.rows or (expected_rows is not None and stored != expected_rows):
            raise TradeIdStoreError("TRADE_ID_STORE_COUNT_MISMATCH", json.dumps(dict(report, counted=self.rows,
                                                                                     expected=expected_rows)))
        return report
