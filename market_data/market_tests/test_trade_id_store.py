"""A4 step 1: canonical identity (Q1-a) and store-level fail-closed behavior (Q3), offline and deterministic."""
from decimal import Decimal
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from market_data.market_files import trade_id_store
from market_data.market_files.trade_id_store import (
    TradeIdStore, TradeIdStoreError, canonical_decimal, identity_text)

BINDING = dict(source_id="src", provenance="CCXT_SHARED_CLIENT", transport_generation=1)


def random_decimal(rng):
    """Decimals with trailing zeros, positive/negative exponents, zeros of any form and long digit strings."""
    kind = rng.randrange(6)
    if kind == 0:
        return Decimal((rng.randrange(2), (0,) * rng.randint(1, 4), rng.randint(-10, 3)))  # 0, -0, 0E-8 ...
    if kind == 1:  # 128-character values, beyond the 28-digit context precision
        digits = tuple(rng.randint(1, 9) for _ in range(rng.randint(29, 126)))
        return Decimal((0, digits, -rng.randint(0, 60)))
    base = rng.choice(("2.5", "2.50", "25E-1", "0.25E1", "100", "1E2", "1.00E2", "0.001", "1E-3", "123.4500"))
    if kind == 2:
        return Decimal(base)
    if kind == 3:
        return -Decimal(base)
    digits = tuple(rng.randint(0, 9) for _ in range(rng.randint(1, 8))) or (1,)
    return Decimal((rng.randrange(2), digits + (0,) * rng.randint(0, 3), rng.randint(-12, 6)))


def random_identity(rng):
    opaque = tuple((rng.choice((6, 7, 15)), rng.choice((0, 2)),
                    rng.choice((rng.randint(0, 3), bytes([rng.randint(0, 3)]), b"", 2**63 + rng.randint(0, 2))))
                   for _ in range(rng.randint(0, 2)))
    return (random_decimal(rng), random_decimal(rng), rng.choice((1, 2)), rng.choice((1000, 1001)), opaque)


class CanonicalIdentityTests(unittest.TestCase):
    def test_equal_text_exactly_when_equal_tuples_on_seeded_pairs(self):
        rng, equal_pairs, naive_wrong = random.Random(20261016), 0, 0
        naive = lambda identity: repr((str(identity[0]), str(identity[1])) + identity[2:])  # wire-like text
        for _ in range(100_000):
            a = random_identity(rng)
            # Half of the pairs are rebuilt from the same values in another decimal form.
            b = random_identity(rng) if rng.random() < 0.5 else (
                Decimal(str(a[0]) + ("0" if "E" not in str(a[0]) and "." in str(a[0]) else "")), a[1], a[2], a[3], a[4])
            equal_pairs += a == b
            naive_wrong += (naive(a) == naive(b)) != (a == b)
            self.assertEqual(identity_text(a) == identity_text(b), a == b, (a, b))
        self.assertGreater(equal_pairs, 40_000)
        self.assertGreater(naive_wrong, 1000)  # the same battery catches a wire-text encoding (power check)

    def test_boundary_forms(self):
        same = (("2.50", "2.5"), ("25E-1", "2.5"), ("0", "-0"), ("0E-8", "0"), ("1.00E2", "100"), ("1E2", "100.0"))
        for left, right in same:
            self.assertEqual(canonical_decimal(Decimal(left)), canonical_decimal(Decimal(right)), (left, right))
        different = (("2.5", "2.51"), ("1E2", "1E3"), ("-1", "1"), ("0.1", "0.01"))
        for left, right in different:
            self.assertNotEqual(canonical_decimal(Decimal(left)), canonical_decimal(Decimal(right)), (left, right))
        long = Decimal("1" * 100 + "." + "2" * 27)
        self.assertNotEqual(canonical_decimal(long), canonical_decimal(long + Decimal("1E-27")))
        base = (Decimal("1"), Decimal("2"), 1, 1000)
        self.assertNotEqual(identity_text(base + (((6, 0, 1),),)), identity_text(base + (((6, 0, b"\x01"),),)))
        self.assertNotEqual(identity_text(base + (((6, 0, 1), (7, 0, 2)),)), identity_text(base + (((7, 0, 2), (6, 0, 1)),)))
        self.assertNotEqual(identity_text(base + ((),)), identity_text(base + (((6, 0, 0),),)))
        for bad in (Decimal("NaN"), Decimal("Infinity"), 2.5):
            with self.assertRaises(ValueError):
                canonical_decimal(bad)

    def test_negative_control_wire_text_encoding_would_break_dedup_semantics(self):
        # "2.50" and "2.5" are the same identity for the driver's dict; a naive wire-text key would conflict.
        naive = lambda value: str(value)
        self.assertNotEqual(naive(Decimal("2.50")), naive(Decimal("2.5")))
        self.assertEqual(Decimal("2.50"), Decimal("2.5"))
        self.assertEqual(canonical_decimal(Decimal("2.50")), canonical_decimal(Decimal("2.5")))


class TradeIdStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a4-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def create(self, name="trade_ids.sqlite", **changes):
        values = dict(binding=BINDING, max_rows=1000, max_bytes=1 << 20, cache_kib=1024) | changes
        store = TradeIdStore.create(self.directory / name, **values)
        self.addCleanup(lambda: store.closed or store.close())
        return store

    def test_lookup_insert_roundtrip_and_configuration(self):
        store = self.create(max_rows=10_000)
        self.assertEqual(store.lookup(["a", "b"]), {})
        store.insert({"a": ("ida", 1), "b": ("idb", 2)})
        self.assertEqual(store.lookup(["b", "a", "c", "a"]), {"a": "ida", "b": "idb"})
        self.assertEqual(store.rows, 2)
        connection = store._connection
        self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "persist")
        self.assertEqual(connection.execute("PRAGMA locking_mode").fetchone()[0], "exclusive")
        self.assertEqual(connection.execute("PRAGMA synchronous").fetchone()[0], 0)
        self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual(connection.execute("SELECT source_id, provenance, transport_generation FROM store_binding"
                                            ).fetchone(), ("src", "CCXT_SHARED_CLIENT", 1))
        many = {f"id{n}": (f"x{n}", 3) for n in range(1200)}  # more than one lookup chunk
        store.insert(many)
        self.assertEqual(len(store.lookup(list(many))), 1200)
        self.assertEqual(store.close(expected_rows=1202)["rows"], 1202)

    def test_an_existing_or_foreign_file_is_never_reused(self):
        self.create("existing.sqlite").close(expected_rows=0)
        with self.assertRaises(TradeIdStoreError) as caught:
            self.create("existing.sqlite")
        self.assertEqual(caught.exception.code, "TRADE_ID_STORE_NOT_FRESH")
        (self.directory / "foreign.sqlite").write_bytes(b"")
        with self.assertRaises(TradeIdStoreError) as caught:
            self.create("foreign.sqlite")
        self.assertEqual(caught.exception.code, "TRADE_ID_STORE_NOT_FRESH")

    def test_invalid_binding_or_limits_are_refused(self):
        for changes, code in ((dict(binding=dict(BINDING, transport_generation="1")), "TRADE_ID_STORE_BINDING_DIFFERS"),
                              (dict(binding={}), "TRADE_ID_STORE_BINDING_DIFFERS"),
                              (dict(max_rows=0), "TRADE_ID_STORE_CONFIG_REFUSED"),
                              (dict(max_bytes=1024), "TRADE_ID_STORE_CONFIG_REFUSED"),
                              (dict(cache_kib=True), "TRADE_ID_STORE_CONFIG_REFUSED")):
            with self.subTest(changes=changes), self.assertRaises(TradeIdStoreError) as caught:
                self.create(f"bad{len(str(changes))}.sqlite", **changes)
            self.assertEqual(caught.exception.code, code)

    def test_a_pragma_that_does_not_apply_refuses_creation(self):
        real = sqlite3.connect

        class Connection:
            def __init__(self, *args, **kwargs):
                self.inner = real(*args, **kwargs)

            def execute(self, sql, *args):
                cursor = self.inner.execute(sql.replace("journal_mode = persist", "journal_mode = memory"), *args)
                return cursor

            def close(self):
                self.inner.close()
        with patch.object(trade_id_store.sqlite3, "connect", Connection), self.assertRaises(TradeIdStoreError) as caught:
            self.create("pragma.sqlite")
        self.assertEqual(caught.exception.code, "TRADE_ID_STORE_CONFIG_REFUSED")

    def test_disk_budget_full_is_a_terminal_latched_failure(self):
        store = self.create("full.sqlite", max_bytes=1 << 16, max_rows=10**6)
        with self.assertRaises(TradeIdStoreError) as caught:
            for batch in range(1000):
                store.insert({f"{batch}-{n}": ("i" * 200, batch) for n in range(50)})
        self.assertEqual(caught.exception.code, "TRADE_ID_STORE_FAILED")
        self.assertIn("full", store.failure.lower())
        rows = store.rows
        for call in (lambda: store.lookup(["0-0"]), lambda: store.insert({"z": ("i", 1)})):
            with self.assertRaises(TradeIdStoreError):
                call()  # latched: never an answer after a failure
        self.assertEqual(store.rows, rows)

    def test_row_capacity_and_errors_in_lookup_or_insert_are_terminal(self):
        store = self.create("rows.sqlite", max_rows=2)
        store.insert({"a": ("i", 1)})
        with self.assertRaises(TradeIdStoreError):
            store.insert({"b": ("i", 2), "c": ("i", 2)})
        self.assertEqual(store.rows, 1)
        for operation in ("lookup", "insert"):
            with self.subTest(operation):
                self.setUp()
                store = self.create(f"{operation}.sqlite")
                original = store._connection

                class Failing:
                    def __getattr__(self, name):
                        return getattr(original, name)

                    def execute(self, sql, *args):
                        if sql.startswith("SELECT trade_id" if operation == "lookup" else "BEGIN"):
                            raise sqlite3.OperationalError("injected")
                        return original.execute(sql, *args)
                store._connection = Failing()
                with self.assertRaises(TradeIdStoreError):
                    store.lookup(["a"]) if operation == "lookup" else store.insert({"a": ("i", 1)})
                self.assertIsNotNone(store.failure)
                store._connection = original
                with self.assertRaises(TradeIdStoreError):
                    store.lookup(["a"])

    def test_close_detects_a_count_mismatch(self):
        store = self.create("count.sqlite")
        store.insert({"a": ("i", 1)})
        store.rows += 1  # the caller's accounting no longer matches the file
        with self.assertRaises(TradeIdStoreError) as caught:
            store.close()
        self.assertEqual(caught.exception.code, "TRADE_ID_STORE_COUNT_MISMATCH")
        store = self.create("expected.sqlite")
        store.insert({"a": ("i", 1)})
        with self.assertRaises(TradeIdStoreError):
            store.close(expected_rows=2)

    def test_identity_text_round_trips_through_the_store(self):
        store, rng = self.create("identity.sqlite"), random.Random(7)
        identities = {f"t{n}": random_identity(rng) for n in range(300)}
        store.insert({key: (identity_text(value), 1) for key, value in identities.items()})
        found = store.lookup(list(identities))
        for key, value in identities.items():
            self.assertEqual(found[key], identity_text(value))


if __name__ == "__main__":
    unittest.main()
