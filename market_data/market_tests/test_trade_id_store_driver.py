"""A4 step 2: the driver with the on-disk trade-ID store behaves exactly like the in-RAM driver (Q1-b, Q1-c,
Q1-e), keeps no in-RAM ledger (Q2-a) and fails closed on every store fault (Q3). Offline, deterministic."""
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest

from market_data.market_files.mexc_feed_evidence import FeedEvidenceError
from market_data.market_files.trade_id_store import TradeIdStore
from market_data.market_tests.test_mexc_causal_driver import driver, drain
from market_data.market_tests.test_mexc_d1_decoder import deal, field, wrapper

BINDING = dict(source_id="offline", provenance="CCXT_SHARED_CLIENT", transport_generation=1)
PRICES = ("2483.3", "2483.30", "2483.300", "2483.31")  # the first three are the same identity


class _StoreDrivers(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-a4-driver-")
        self.addCleanup(temporary.cleanup)
        self.directory, self.instances, self.count = Path(temporary.name), [], 0

    async def asyncTearDown(self):
        for instance in self.instances:
            await instance.close()

    def store(self, **changes):
        self.count += 1
        values = dict(binding=BINDING, max_rows=10**6, max_bytes=64 << 20, cache_kib=1024) | changes
        store = TradeIdStore.create(self.directory / f"ids{self.count}.sqlite", **values)
        self.addCleanup(self._close_quietly, store)  # Windows cannot delete an open SQLite file
        return store

    @staticmethod
    def _close_quietly(store):
        try:
            store.closed or store.close()
        except Exception:
            pass

    def make(self, *, store=False, **kwargs):
        e, c = driver(trade_id_store=self.store() if store is True else store or None, **kwargs)
        self.instances.append(e)
        return e, c


class StoreModeScenarioTests(_StoreDrivers):
    """Q1-b: the existing trade dedup scenarios, in store mode (assertions on _trade_ids become store lookups)."""

    async def test_identical_duplicate_emits_once(self):
        e, c = self.make(store=True)
        raw = wrapper(deal(extra=field(6, 7)))
        e.handle_message(c, raw)
        e.handle_message(c, raw)
        self.assertEqual([x.accepted_trade_indices for x in drain(e)], [(0,), ()])
        self.assertEqual(e.metrics["duplicate_trades"], 1)

    async def test_same_batch_duplicates_and_equal_decimal_forms(self):
        e, c = self.make(store=True)
        e.handle_message(c, wrapper(deal(price="2483.3") + deal(price="2483.30")))
        self.assertEqual(drain(e)[0].accepted_trade_indices, (0,))
        e.handle_message(c, wrapper(deal(price="2483.300", time=1900)))  # same identity, decimal form differs
        self.assertEqual(drain(e)[0].accepted_trade_indices, ())

    async def test_conflicts_are_rejected_before_parent_cache_mutation(self):
        for extra, change in ((b"", dict(quantity="3")), (field(6, 1), dict(extra=field(6, 2))),
                              (b"", dict(side=2)), (b"", dict(time=1901))):
            with self.subTest(change=change):
                e, c = self.make(store=True)
                e.handle_message(c, wrapper(deal(extra=extra)))
                drain(e)
                size = len(e.trades["ETH/USDT"])
                with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CONFLICT"):
                    e.handle_message(c, wrapper(deal(**(dict(extra=extra) | change))))
                self.assertEqual(len(e.trades["ETH/USDT"]), size)
                self.assertEqual(drain(e), [])

    async def test_conflict_within_batch_admits_nothing(self):
        store = self.store()
        e, c = self.make(store=store)
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CONFLICT"):
            e.handle_message(c, wrapper(deal() + deal(quantity="3")))
        self.assertEqual(store.rows, 0)
        self.assertEqual(drain(e), [])

    async def test_capacities_are_terminal_and_atomic(self):
        store = self.store()
        e, c = self.make(store=store, max_trade_ids=1)
        e.handle_message(c, wrapper(deal()))
        drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CAPACITY"):
            e.handle_message(c, wrapper(deal(trade_id="second")))
        self.assertEqual(sorted(store.lookup(["synthetic-trade-1", "second"])), ["synthetic-trade-1"])
        store = self.store()
        e, c = self.make(store=store, max_trade_id_bytes=512)
        with self.assertRaisesRegex(FeedEvidenceError, "ID_BYTE_CAPACITY"):
            e.handle_message(c, wrapper(deal()))
        self.assertEqual(store.rows, 0)


def random_stream(seed, frames):
    """Frames of 0-4 deals over a small ID pool: new IDs, duplicates in-frame/next/much later, equal decimal forms,
    rare conflicts (price, quantity, side, time, opaque tag 6)."""
    rng, pool, stream = random.Random(seed), {}, []
    for number in range(frames):
        body = b""
        for _ in range(rng.choice((1, 1, 2, 4))):  # a deals frame always carries at least one deal
            trade_id = f"t{rng.randrange(max(4, number // 2 + 4))}"
            base = pool.setdefault(trade_id, dict(price=rng.choice(PRICES[:3]), quantity=rng.choice(("0.1", "0.10", "0.2")),
                                                  side=rng.choice((1, 2)), time=1900 + rng.randrange(50), extra=6))
            values = dict(base, price=rng.choice(PRICES[:3]) if base["price"] in PRICES[:3] else base["price"])
            if rng.random() < 0.0002:  # rare conflict: most streams run long, a few end on it
                key = rng.choice(("price", "quantity", "side", "time", "extra"))
                values[key] = dict(price="2483.31", quantity="0.3", side=3 - base["side"], time=base["time"] + 1, extra=7)[key]
            body += deal(price=values["price"], quantity=values["quantity"], side=values["side"], time=values["time"],
                         trade_id=trade_id, extra=field(6, values["extra"]))
        stream.append(wrapper(body))
    return stream


class DifferentialTests(_StoreDrivers):
    """Q1-c: frame by frame, the RAM driver and the store driver publish and fail identically."""

    def run_stream(self, e, c, stream):
        trace = []
        for number, raw in enumerate(stream):
            try:
                e.handle_message(c, raw)
            except FeedEvidenceError as error:
                trace.append(("FAIL", number, str(error)))
                break
            events = drain(e)
            trace.append((number, [x.accepted_trade_indices for x in events], [x.prefix_sha256 for x in events],
                          e.metrics["duplicate_trades"], e.metrics["trade_identity_bytes"]))
        return trace

    async def test_random_streams_are_identical_frame_by_frame(self):
        failures = conflicts = 0
        for seed in range(20):
            with self.subTest(seed=seed):
                limits = dict(max_trade_ids=40) if seed % 5 == 4 else {}
                stream = random_stream(seed, 1500)
                memory, store = self.make(**limits), self.make(store=True, **limits)
                expected, actual = self.run_stream(*memory, stream), self.run_stream(*store, stream)
                self.assertEqual(actual, expected)
                failures += expected[-1][0] == "FAIL"
                conflicts += expected[-1][0] == "FAIL" and "CONFLICT" in expected[-1][2]
        self.assertGreater(failures, 3)
        self.assertGreater(conflicts, 0)

    async def test_power_a_store_that_loses_one_row_is_detected(self):
        stream = random_stream(3, 1500)
        memory = self.make()
        store = self.store()
        native = store.insert
        dropped = []

        def lossy(rows):
            if not dropped and len(rows) > 0 and store.rows > 30:
                key = next(iter(rows))
                dropped.append(key)
                rows = {k: v for k, v in rows.items() if k != key}
                store.rows -= 0
            return native(rows) if rows else None
        store.insert = lossy
        lossy_driver = self.make(store=store)
        self.assertNotEqual(self.run_stream(*lossy_driver, stream), self.run_stream(*memory, stream))
        self.assertTrue(dropped)


class StoreFaultTests(_StoreDrivers):
    """Q3 at driver level, plus Q2-a."""

    async def test_binding_freshness_and_thread_are_checked_at_construction(self):
        for store in (self.store(binding=dict(BINDING, source_id="other")),
                      self.store(binding=dict(BINDING, transport_generation=2))):
            with self.subTest(binding=store.binding), self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_STORE_BINDING_DIFFERS"):
                if store.binding["source_id"] != "other":  # generation: checked on the first receipt with trades
                    e, c = driver(trade_id_store=store)
                    self.instances.append(e)
                    e.handle_message(c, wrapper(deal()))
                else:
                    driver(trade_id_store=store)
            store.closed or store.close()
        used = self.store()
        used.insert({"x": ("i", 1)})
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_STORE_BINDING_DIFFERS"):
            driver(trade_id_store=used)
        foreign = self.store()
        foreign.thread += 1
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_STORE_BINDING_DIFFERS"):
            driver(trade_id_store=foreign)

    async def test_lookup_failure_is_atomic_before_any_mutation(self):
        store = self.store()
        e, c = self.make(store=store)
        e.handle_message(c, wrapper(deal()))
        drain(e)
        size, prefix = len(e.trades["ETH/USDT"]), e.prefix_sha256
        original = store._connection

        class Failing:
            def __getattr__(self, name):
                return getattr(original, name)

            def execute(self, sql, *args):
                if sql.startswith("SELECT trade_id"):
                    raise sqlite3.OperationalError("injected lookup")
                return original.execute(sql, *args)
        store._connection = Failing()
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_STORE_FAILED"):
            e.handle_message(c, wrapper(deal(trade_id="second")))
        store._connection = original
        self.assertEqual((len(e.trades["ETH/USDT"]), e.prefix_sha256, drain(e)), (size, prefix, []))
        with self.assertRaises(FeedEvidenceError):  # latched
            e.handle_message(c, wrapper(deal(trade_id="third")))

    async def test_insert_failure_is_terminal_and_the_frame_is_never_published(self):
        store = self.store(max_rows=1)
        e, c = self.make(store=store, max_trade_ids=100)
        e.handle_message(c, wrapper(deal()))
        published = drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_STORE_FAILED"):
            e.handle_message(c, wrapper(deal(trade_id="second")))
        self.assertEqual(drain(e), [])
        self.assertEqual(len(published), 1)
        self.assertIsNotNone(e.failure)

    async def test_close_records_a_count_mismatch_as_a_driver_failure(self):
        store = self.store()
        e, c = self.make(store=store)
        e.handle_message(c, wrapper(deal()))
        drain(e)
        e.metrics["trade_ids_stored"] += 1  # accounting no longer matches the file
        await e.close()
        self.assertEqual(e.failure, "TRADE_ID_STORE_COUNT_MISMATCH")
        self.assertTrue(store.closed)

    async def test_no_in_ram_ledger_grows_in_store_mode(self):
        store = self.store()
        e, c = self.make(store=store, max_trade_ids=10**6, max_trade_id_bytes=1 << 30)
        for batch in range(100):
            e.handle_message(c, wrapper(b"".join(deal(trade_id=f"b{batch}-{n}") for n in range(50))))
            drain(e)
        self.assertEqual(e._trade_ids, {})
        self.assertEqual(store.rows, 5000)
        await e.close()
        self.assertEqual((e.metrics["trade_ids_stored"], e.metrics["trade_id_store_rows"]), (5000, 5000))
        self.assertIsNone(e.failure)


if __name__ == "__main__":
    unittest.main()
