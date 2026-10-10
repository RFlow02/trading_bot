"""Adversarial original-wire inputs through actual pinned CCXT book code; no I/O."""
import asyncio
from dataclasses import FrozenInstanceError
import hashlib
import inspect
from types import FunctionType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from ccxt.async_support.base.exchange import BaseExchange as CCXTAsyncBaseExchange
from ccxt.base.exchange import BaseExchange as CCXTSyncBaseExchange
from market_data.market_files.book_integrity import BookValidity, BookSupervisor, RecoveryPolicy
from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from market_data.market_files.mexc_feed_evidence import FeedEvidenceError, MexcFrameBuffer, ReceiveClock
from market_data.market_files.mexc_frame_tap import FrameTapMexc
from market_data.market_files.validated_mexc import ValidatedMexc
from market_data.market_tests.test_mexc_d1_decoder import deal, depth, field, wrapper


class Clock:
    def __init__(self, start=10000): self.tick = start
    def __call__(self):
        self.tick += 100
        return ReceiveClock(2_100_000_000 + self.tick, self.tick, self.tick + 1)


class MexcUpstreamPinTests(unittest.TestCase):
    targets = (("decode_proto_msg", CCXTAsyncBaseExchange), ("handle_deltas", CCXTSyncBaseExchange))

    def assert_rejected_before_parent(self, reason, driver_class=MexcCausalDriver):
        buffer = MexcFrameBuffer("pin-test", provenance="CCXT_SHARED_CLIENT")
        clock = Mock(side_effect=AssertionError("receive clock must not be sampled"))
        with patch.object(FrameTapMexc, "__init__") as parent:
            with self.assertRaisesRegex(FeedEvidenceError, reason):
                driver_class(frame_buffer=buffer, clock_sampler=clock)
            parent.assert_not_called()
        clock.assert_not_called()
        self.assertEqual((buffer.total_frames, len(buffer), buffer.failure), (0, 0, None))

    def test_reviewed_method_pins_reach_parent_without_acquiring_events(self):
        buffer = MexcFrameBuffer("pin-test", provenance="CCXT_SHARED_CLIENT")
        clock = Mock()
        with patch.object(FrameTapMexc, "__init__", side_effect=RuntimeError("PARENT_REACHED")) as parent:
            with self.assertRaisesRegex(RuntimeError, "PARENT_REACHED"):
                MexcCausalDriver(frame_buffer=buffer, clock_sampler=clock)
            parent.assert_called_once()
        clock.assert_not_called()
        self.assertEqual((buffer.total_frames, len(buffer)), (0, 0))

    def test_upstream_source_drift_rejected_before_parent_init(self):
        original_source = inspect.getsource
        for name, owner in self.targets:
            target = owner.__dict__[name]
            def changed(method):
                return original_source(method) + ("\n# source drift\n" if method is target else "")
            with self.subTest(method=name), patch(
                    "market_data.market_files.mexc_causal_driver.inspect.getsource", side_effect=changed):
                self.assert_rejected_before_parent("UPSTREAM_SOURCE_MISMATCH: " + name)

    def test_upstream_method_substitution_rejected_before_parent_init(self):
        for name, owner in self.targets:
            def replacement(*args, **kwargs): raise AssertionError("replacement must never execute")
            with self.subTest(method=name), patch.object(owner, name, replacement):
                self.assert_rejected_before_parent("UPSTREAM_METHOD_REPLACED: " + name)

    def test_identical_source_method_clone_rejected_before_parent_init(self):
        for name, owner in self.targets:
            original = owner.__dict__[name]
            clone = FunctionType(original.__code__, original.__globals__, original.__name__,
                                 original.__defaults__, original.__closure__)
            clone.__module__, clone.__qualname__ = original.__module__, original.__qualname__
            self.assertEqual(hashlib.sha256(inspect.getsource(clone).encode()).hexdigest(),
                             hashlib.sha256(inspect.getsource(original).encode()).hexdigest())
            with self.subTest(method=name), patch.object(owner, name, clone):
                self.assert_rejected_before_parent("UPSTREAM_METHOD_REPLACED: " + name)

    def test_upstream_mro_owner_change_rejected_even_with_same_name_and_method(self):
        for name, owner in self.targets:
            impostor = type(owner.__name__, (owner,), {
                "__module__": owner.__module__, "__qualname__": owner.__qualname__, name: owner.__dict__[name]})
            changed = type("ChangedDriver", (MexcCausalDriver, impostor), {})
            self.assertEqual((impostor.__module__, impostor.__qualname__),
                             (owner.__module__, owner.__qualname__))
            self.assertIs(getattr(super(MexcCausalDriver, changed), name), owner.__dict__[name])
            with self.subTest(method=name):
                self.assert_rejected_before_parent("UPSTREAM_MRO_OWNER_CHANGED: " + name, changed)

    def test_upstream_owner_metadata_drift_rejected_before_parent_init(self):
        for name, owner in self.targets:
            original_name = owner.__qualname__
            with self.subTest(method=name):
                try:
                    owner.__qualname__ = "UnreviewedOwner"
                    self.assert_rejected_before_parent("UPSTREAM_MRO_OWNER_CHANGED: " + name)
                finally:
                    owner.__qualname__ = original_name

    def test_unavailable_upstream_source_fails_closed_before_parent_init(self):
        original_source = inspect.getsource
        for name, owner in self.targets:
            target = owner.__dict__[name]
            for error_type in (OSError, TypeError, RuntimeError):
                def unavailable(method):
                    if method is target: raise error_type("source unavailable")
                    return original_source(method)
                with self.subTest(method=name, error=error_type), patch(
                        "market_data.market_files.mexc_causal_driver.inspect.getsource", side_effect=unavailable):
                    self.assert_rejected_before_parent("UPSTREAM_SOURCE_UNAVAILABLE: " + name)

    def test_invalid_source_inspection_result_fails_closed_before_parent_init(self):
        original_source = inspect.getsource
        for name, owner in self.targets:
            target = owner.__dict__[name]
            def invalid(method): return None if method is target else original_source(method)
            with self.subTest(method=name), patch(
                    "market_data.market_files.mexc_causal_driver.inspect.getsource", side_effect=invalid):
                self.assert_rejected_before_parent("UPSTREAM_SOURCE_UNAVAILABLE: " + name)


def seed(nonce=100):
    return dict(symbol="ETH/USDT", bids=[[2483., 2.], [2482., 3.]],
                asks=[[2484., 4.], [2485., 5.]], nonce=nonce, timestamp=None)


def driver(**kwargs):
    capacity = kwargs.pop("max_frames", 512)
    byte_capacity = kwargs.pop("max_bytes", 8 * 1024 * 1024)
    clock = kwargs.pop("clock_sampler", Clock())
    e = MexcCausalDriver(frame_buffer=MexcFrameBuffer("offline", provenance="CCXT_SHARED_CLIENT",
        max_frames=capacity, max_bytes=byte_capacity), clock_sampler=clock, **kwargs)
    market = dict(id="ETHUSDT", symbol="ETH/USDT", base="ETH", quote="USDT", spot=True,
                  type="spot", contract=False, precision=dict(amount=0.001, price=0.01))
    e.set_markets([market])
    c = SimpleNamespace(connection=object(), gunzip=False, inflate=False, decompressBinary=False,
        subscriptions={"orderbook:ETH/USDT": {}}, futures={}, rejections={}, resolved=[], rejected=[])
    c.resolve = lambda value, key: c.resolved.append(key)
    c.reject = lambda error, key: c.rejected.append(str(error))
    e.book_supervisor.attach_transport(c)
    e.fetch_order_book = AsyncMock(return_value=seed())
    return e, c


def send_depth(e, c, head=99, tail=102, **kwargs):
    kwargs.setdefault("asks", ())
    raw = wrapper(depth(head=str(head), tail=str(tail), **kwargs), "depth")
    e.handle_message(c, raw)
    return raw


def drain(e):
    result = []
    while e._output: result.append(e.pop_event())
    return result


async def active(e, c):
    send_depth(e, c)
    send_depth(e, c, 103, 105, asks=(), bids=(("2483", "3"),))
    await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
    assert e.book_supervisor.consumable("ETH/USDT"), e.failure
    return e.orderbooks["ETH/USDT"]


class MexcCausalDriverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self): self.instances = []
    def make(self, **kwargs):
        e, c = driver(**kwargs); self.instances.append(e); return e, c
    async def asyncTearDown(self):
        for e in self.instances: await e.close()

    async def test_actual_bootstrap_active_and_receipt_fifo_drained(self):
        e, c = self.make(); book = await active(e, c)
        events = drain(e)
        self.assertEqual([x.receipt.sequence for x in events], [1, 2])
        self.assertEqual([x.disposition for x in events], ["APPLIED", "APPLIED"])
        self.assertEqual([x.book_state for x in events], ["VALIDATING", "ACTIVE"])
        self.assertEqual((book["nonce"], e.snapshot_request_count, len(e.frame_buffer)), (105, 1, 0))
        e.fetch_order_book.assert_awaited_once_with("ETH/USDT", 2000, {})
        self.assertIs(book, e.orderbooks["ETH/USDT"])

    async def test_valid_noncanonical_native_version_text_preserves_integer_identity(self):
        e, c = self.make(); send_depth(e, c, "00099", "00102"); send_depth(e, c, 103, 105)
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        self.assertIsNone(e.failure)
        self.assertEqual(drain(e)[0].book_nonce, 102)

    async def test_snapshot_failure_is_terminal_and_keeps_no_usable_suffix(self):
        e, c = self.make(); send_depth(e, c)
        e.fetch_order_book.side_effect = TimeoutError("offline snapshot timeout")
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        self.assertIn("offline snapshot timeout", e.failure)
        self.assertEqual(drain(e), [])
        with self.assertRaises(FeedEvidenceError): e.handle_message(c, wrapper(deal()))

    async def test_snapshot_behind_cache_is_rejected(self):
        e, c = self.make(); send_depth(e, c, 102, 104)
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        self.assertIn("SNAPSHOT_BEHIND_CACHE", e.failure)
        self.assertEqual(drain(e), [])

    async def test_native_cache_cannot_lose_an_interior_raw_depth(self):
        e, c = self.make(); send_depth(e, c); send_depth(e, c, 103, 105); send_depth(e, c, 106, 108)
        e.orderbooks["ETH/USDT"].cache.pop(1)
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        self.assertIn("MISSING_FROM_BOOTSTRAP_CACHE", e.failure)
        self.assertEqual(drain(e), [])

    async def test_snapshot_superseded_depth_is_explicit_not_reapplied(self):
        e, c = self.make(); send_depth(e, c, 90, 95, bids=(("2483", "999"),), asks=())
        e.handle_message(c, wrapper(deal()))
        send_depth(e, c); send_depth(e, c, 103, 105, asks=(), bids=())
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        events = drain(e)
        self.assertEqual([x.disposition for x in events], ["SUPERSEDED_BY_SNAPSHOT", "OBSERVED", "APPLIED", "APPLIED"])
        self.assertEqual(e.orderbooks["ETH/USDT"]["bids"][0][1], 2.)
        self.assertEqual(e._delta_received_ns, {})

    async def test_bootstrap_stalls_later_trade_availability_until_seed(self):
        e, c = self.make(); send_depth(e, c)
        e.handle_message(c, wrapper(deal()))
        self.assertEqual(drain(e), [])
        send_depth(e, c, 103, 105, asks=(), bids=())
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        events = drain(e)
        self.assertEqual([x.receipt.sequence for x in events], [1, 2, 3])
        self.assertGreater(events[1].available_at.monotonic_before_ns, events[1].decoded_at.monotonic_after_ns)

    async def test_gap_is_rejected_before_native_book_changes(self):
        e, c = self.make(); book = await active(e, c); prefix = drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "GAP"): send_depth(e, c, 108, 109)
        self.assertEqual(book["nonce"], 105)
        self.assertEqual(drain(e), [])
        self.assertEqual(e.prefix_sha256, prefix[-1].prefix_sha256)

    async def test_duplicate_native_delta_fails_overlap(self):
        e, c = self.make(); await active(e, c); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "OVERLAP"): send_depth(e, c, 103, 105)

    async def test_out_of_order_native_delta_fails_backwards(self):
        e, c = self.make(); await active(e, c); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "BACKWARDS"): send_depth(e, c, 99, 102)

    async def test_reconnect_during_bootstrap_cannot_publish_old_cache(self):
        e, c = self.make(); send_depth(e, c)
        c.connection = object()
        with self.assertRaisesRegex(FeedEvidenceError, "PHYSICAL_CONNECTION_CHANGED"): send_depth(e, c, 103, 105)
        self.assertEqual(drain(e), [])

    async def test_reconnect_during_active_is_terminal(self):
        e, c = self.make(); book = await active(e, c); drain(e)
        c.connection = object()
        with self.assertRaises(FeedEvidenceError): send_depth(e, c, 106, 107)
        self.assertEqual(book["nonce"], 105)
        self.assertFalse(e.book_supervisor.consumable("ETH/USDT"))

    async def test_reconnect_while_snapshot_awaits_rejects_cached_application(self):
        e, c = self.make(); send_depth(e, c); send_depth(e, c, 103, 105)
        async def fetch(*args):
            c.connection = object()
            await asyncio.sleep(0)
            return seed()
        e.fetch_order_book = fetch
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        self.assertIn("PHYSICAL_CONNECTION_CHANGED", e.failure)
        self.assertEqual(drain(e), [])

    async def test_snapshot_covers_whole_cache_then_two_new_pushes_activate(self):
        e, c = self.make(); send_depth(e, c, 90, 95)
        await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
        self.assertEqual(drain(e)[0].disposition, "SUPERSEDED_BY_SNAPSHOT")
        self.assertFalse(e.book_supervisor.consumable("ETH/USDT"))
        send_depth(e, c, 101, 102); send_depth(e, c, 103, 105)
        self.assertTrue(e.book_supervisor.consumable("ETH/USDT"))

    async def test_failure_cannot_be_rearmed_by_reseed(self):
        e, c = self.make()
        with self.assertRaisesRegex(FeedEvidenceError, "RESEED_REQUIRES_NEW"): await e.reset_symbol_book("ETH/USDT")
        with self.assertRaises(FeedEvidenceError): e.handle_message(c, wrapper(deal()))

    async def test_retired_client_rejected(self):
        e, c = self.make(); other = SimpleNamespace(connection=object())
        with self.assertRaisesRegex(FeedEvidenceError, "UNOWNED"): e.handle_message(other, wrapper(deal()))

    async def test_generation_change_fails_closed(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal()))
        e.book_supervisor.transport_generation += 1
        with self.assertRaisesRegex(FeedEvidenceError, "GENERATION_CHANGED"): e.handle_message(c, wrapper(deal()))

    async def test_identical_trade_duplicate_retains_raw_but_emits_once(self):
        e, c = self.make(); raw = wrapper(deal(extra=field(6, 7)))
        e.handle_message(c, raw); e.handle_message(c, raw)
        events = drain(e)
        self.assertEqual([x.accepted_trade_indices for x in events], [(0,), ()])
        self.assertEqual(e.metrics["duplicate_trades"], 1)
        self.assertEqual(events[0].receipt.frame, events[1].receipt.frame)

    async def test_same_batch_duplicates_are_atomic(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal() + deal()))
        self.assertEqual(drain(e)[0].accepted_trade_indices, (0,))

    async def test_conflicting_trade_id_rejected_before_parent_cache_mutation(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal())); drain(e)
        size = len(e.trades["ETH/USDT"])
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CONFLICT"):
            e.handle_message(c, wrapper(deal(quantity="3")))
        self.assertEqual(len(e.trades["ETH/USDT"]), size)
        self.assertEqual(drain(e), [])

    async def test_conflicting_opaque_trade_field_is_not_deduped(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal(extra=field(6, 1)))); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CONFLICT"):
            e.handle_message(c, wrapper(deal(extra=field(6, 2))))

    async def test_conflict_within_batch_does_not_admit_any_trade(self):
        e, c = self.make()
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CONFLICT"):
            e.handle_message(c, wrapper(deal() + deal(quantity="3")))
        self.assertEqual(e._trade_ids, {})
        self.assertEqual(drain(e), [])

    async def test_id_capacity_is_terminal_without_eviction(self):
        e, c = self.make(max_trade_ids=1); e.handle_message(c, wrapper(deal())); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "TRADE_ID_CAPACITY"):
            e.handle_message(c, wrapper(deal(trade_id="second")))
        self.assertEqual(list(e._trade_ids), ["synthetic-trade-1"])

    async def test_missing_id_is_terminal(self):
        e, c = self.make()
        with self.assertRaises(FeedEvidenceError): e.handle_message(c, wrapper(deal(trade_id=None)))
        self.assertEqual(drain(e), [])

    async def test_trade_identity_byte_capacity_is_atomic(self):
        e, c = self.make(max_trade_id_bytes=512)
        with self.assertRaisesRegex(FeedEvidenceError, "ID_BYTE_CAPACITY"):
            e.handle_message(c, wrapper(deal()))
        self.assertEqual(e._trade_ids, {})

    async def test_slow_consumer_total_backlog_includes_pending_and_output(self):
        e, c = self.make(max_frames=2)
        e.handle_message(c, wrapper(deal()))
        send_depth(e, c)
        self.assertEqual((len(e.frame_buffer), e.backlog), (0, 2))
        with self.assertRaisesRegex(FeedEvidenceError, "BACKLOG_CAPACITY"): e.handle_message(c, wrapper(deal()))
        self.assertEqual(e.backlog, 2)
        self.assertEqual(len(drain(e)), 1)

    async def test_byte_budget_released_only_on_external_drain(self):
        raw = wrapper(deal()); e, c = self.make(max_bytes=len(raw))
        e.handle_message(c, raw); self.assertEqual(e.held_bytes, len(raw))
        drain(e); e.handle_message(c, raw); self.assertEqual(e.held_bytes, len(raw))
        with self.assertRaisesRegex(FeedEvidenceError, "BACKLOG_CAPACITY"): e.handle_message(c, raw)

    async def test_undrained_fifo_or_raw_loss_is_terminal(self):
        e, c = self.make(); raw = wrapper(deal())
        e.frame_buffer.capture(raw, transport_generation=1, clock=e.clock_sampler())
        with self.assertRaisesRegex(FeedEvidenceError, "MISSING_OR_UNDRAINED"): e.handle_message(c, raw)
        self.assertEqual(drain(e), [])

    async def test_legacy_json_market_data_cannot_bypass_raw_fifo(self):
        for channel in ("public.deals.v3.api", "public.increase.depth.v3.api"):
            e, c = self.make()
            with self.assertRaisesRegex(FeedEvidenceError, "NONBINARY_MARKET"):
                e.handle_message(c, dict(c=f"spot@{channel}@ETHUSDT", s="ETHUSDT", d={}))
            self.assertEqual(e.orderbooks, {})
            self.assertEqual(drain(e), [])

    async def test_monotonic_clock_regression_is_terminal(self):
        clock = Clock(); e, c = self.make(clock_sampler=clock)
        e.handle_message(c, wrapper(deal())); drain(e); clock.tick = 1
        with self.assertRaisesRegex(FeedEvidenceError, "REGRESSION"): e.handle_message(c, wrapper(deal()))

    async def test_work_clock_wall_regression_is_rejected_before_parent_trade_cache(self):
        clock = Clock()
        def regressive():
            result = clock()
            if clock.tick == 10200:
                return ReceiveClock(1_000_000_000, result.monotonic_before_ns, result.monotonic_after_ns)
            return result
        e, c = self.make(clock_sampler=regressive)
        with self.assertRaisesRegex(FeedEvidenceError, "WALL_RECEIPT_REGRESSION"):
            e.handle_message(c, wrapper(deal()))
        self.assertEqual(e.trades, {})

    async def test_sequence_binding_failure_does_not_publish_suffix(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal())); prefix = drain(e)
        e._sequence = 0
        with self.assertRaisesRegex(FeedEvidenceError, "SEQUENCE_MISMATCH"):
            e.handle_message(c, wrapper(deal(trade_id="second")))
        self.assertEqual(e.prefix_sha256, prefix[-1].prefix_sha256)

    async def test_previously_drained_capture_cannot_be_adopted_as_fresh(self):
        buffer = MexcFrameBuffer("prior", provenance="CCXT_SHARED_CLIENT")
        buffer.capture(wrapper(deal()), transport_generation=1, clock=Clock()()); buffer.pop()
        with self.assertRaisesRegex(FeedEvidenceError, "exclusively owned"):
            MexcCausalDriver(frame_buffer=buffer)

    async def test_clean_close_ignores_late_callbacks_without_mutating_prefix(self):
        e, c = self.make(); book = await active(e, c); prefix = drain(e)
        await e.close()
        e.handle_message(c, wrapper(deal(trade_id="late-close")))
        self.assertEqual((book["nonce"], e.prefix_sha256, e.backlog), (105, prefix[-1].prefix_sha256, 0))
        self.assertIsNone(e.failure)

    async def test_exchange_timestamp_regressions_remain_in_receive_order(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal(time=1900)))
        e.handle_message(c, wrapper(deal(time=1000, trade_id="late"), send=1500))
        events = drain(e)
        self.assertEqual([x.envelope.trades[0].exchange_timestamp_ms for x in events], [1900, 1000])
        self.assertEqual(e.metrics["out_of_order_trade_times"], 1)
        self.assertEqual(e.metrics["publication_regressions"], 1)
        self.assertFalse(e.paper_qualified)

    async def test_malformed_decode_after_prefix_does_not_change_finalized_output(self):
        e, c = self.make(); e.handle_message(c, wrapper(deal())); prefix = drain(e)[0]
        saved = repr(prefix)
        with self.assertRaises(FeedEvidenceError): e.handle_message(c, b"\xff")
        self.assertEqual((repr(prefix), e.prefix_sha256), (saved, prefix.prefix_sha256))

    async def test_inexact_float_rejected_before_book_mutation(self):
        e, c = self.make(); book = await active(e, c); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "preserve its value"):
            send_depth(e, c, 106, 107, asks=(), bids=(("2483", "0.123456789123456789"),))
        self.assertEqual(book["nonce"], 105)

    async def test_raw_changed_level_matches_actual_owned_book(self):
        e, c = self.make(); book = await active(e, c); drain(e)
        send_depth(e, c, 106, 107, asks=(("2485", "0"),), bids=(("2481", "7"),))
        self.assertIn([2481., 7.], list(book["bids"]))
        self.assertNotIn(2485., [x[0] for x in book["asks"]])
        self.assertIn([2482., 3.], list(book["bids"])) # absence never deletes
        self.assertEqual(drain(e)[0].book_nonce, 107)

    async def test_native_raw_mismatch_rejected_before_mutation(self):
        e, c = self.make(); book = await active(e, c); drain(e)
        original = ValidatedMexc.decode_proto_msg
        def corrupt(owner, raw):
            value = original(owner, raw)
            value["publicAggreDepths"]["bids"][0]["quantity"] = "999"
            return value
        with patch.object(ValidatedMexc, "decode_proto_msg", corrupt):
            with self.assertRaisesRegex(FeedEvidenceError, "LEVELS_DIFFER"): send_depth(e, c, 106, 107)
        self.assertEqual(book["nonce"], 105)

    async def test_actual_book_fidelity_fault_never_finalizes_bad_delta(self):
        e, c = self.make(); book = await active(e, c); drain(e)
        original = ValidatedMexc.handle_delta
        def corrupt(owner, book, delta):
            original(owner, book, delta)
            book["bids"].store(2483., 999.)
        with patch.object(ValidatedMexc, "handle_delta", corrupt):
            with self.assertRaisesRegex(FeedEvidenceError, "BOOK_DIFFERS"): send_depth(e, c, 106, 107)
        self.assertEqual(drain(e), [])
        self.assertFalse(e.book_supervisor.consumable("ETH/USDT"))

    async def test_book_capacity_is_terminal_without_cropping(self):
        e, c = self.make(max_book_levels=2); book = await active(e, c); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "BOOK_CAPACITY"):
            send_depth(e, c, 106, 107, asks=(), bids=(("2481", "7"),))
        self.assertEqual(len(book["bids"]), 3)
        self.assertEqual(drain(e), [])

    async def test_native_delta_without_wire_evidence_rejected(self):
        e, c = self.make(); book = await active(e, c); drain(e)
        with self.assertRaisesRegex(FeedEvidenceError, "NO_RAW_RECEIPT"):
            e.handle_delta(book, dict(fromVersion="106", toVersion="107"))

    async def test_prefix_invariance_and_semantic_replay_digest(self):
        digests = []
        for clock_start in (10000, 100000):
            e, c = self.make(clock_sampler=Clock(clock_start)); await active(e, c)
            first = drain(e); saved = repr(first)
            e.handle_message(c, wrapper(deal(time=1000, trade_id="late")))
            last = drain(e)[0]; digests.append(last.prefix_sha256)
            self.assertEqual(repr(first), saved)
            with self.assertRaises(FrozenInstanceError): last.book_nonce = 1
            self.assertGreater(last.available_at.monotonic_before_ns, last.decoded_at.monotonic_after_ns)
        self.assertEqual(digests[0], digests[1])

    async def test_close_accounts_unresolved_suffix_and_cancels_bootstrap(self):
        e, c = self.make(); send_depth(e, c)
        task = asyncio.create_task(asyncio.sleep(60)); e.bootstrap_tasks["ETH/USDT"] = task
        await e.close()
        self.assertTrue(task.cancelled())
        self.assertEqual(e.failure, "UNRESOLVED_RECEIPTS_ON_CLOSE")
        self.assertEqual(e.metrics["unfinalized_on_close"], 1)
        self.assertEqual((e.backlog, e.held_bytes, len(e.frame_buffer)), (0, 0, 0))

    async def test_recovery_and_other_pair_are_not_admitted(self):
        with self.assertRaisesRegex(FeedEvidenceError, "fail-stop"):
            self.make(supervisor=BookSupervisor(book_policy=RecoveryPolicy.SYMBOL_INVALIDATE_RESEED))
        e, c = self.make()
        with self.assertRaisesRegex(FeedEvidenceError, "SINGLE_PAIR"): await e.watch_order_book("BTC/USDT")

    async def test_no_paper_clock_fallback(self):
        e, c = self.make(); await active(e, c)
        self.assertFalse(e.paper_qualified)
        self.assertIn("CLOCK_BOUND_NOT_QUALIFIED", e.paper_blockers)

    async def test_bounded_burst_rejects_first_excess_without_silent_eviction(self):
        e, c = self.make(max_frames=16)
        for i in range(16): e.handle_message(c, wrapper(deal(trade_id=str(i))))
        with self.assertRaisesRegex(FeedEvidenceError, "BACKLOG_CAPACITY"):
            e.handle_message(c, wrapper(deal(trade_id="overflow")))
        events = drain(e)
        self.assertEqual([x.receipt.sequence for x in events], list(range(1, 17)))
        self.assertEqual(e.metrics["peak_backlog"], 16)
        self.assertEqual(len(e._trade_ids), 16)
