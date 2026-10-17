"""Single-instrument (ETH/USDT by default) public receipt consumer on the pinned, single CCXT book.

This delivers immutable observations and native application evidence, never
quotes, historical book snapshots or an operational Paper clock frontier.
"""
from common.instrument import ETH_USDT, Instrument
from collections import Counter, deque
from dataclasses import dataclass
import hashlib
import inspect
import json
from threading import get_ident

from ccxt.async_support.base.exchange import BaseExchange as CCXTAsyncBaseExchange
from ccxt.base.exchange import BaseExchange as CCXTSyncBaseExchange

from market_data.market_files.book_integrity import BookValidity, FaultKind, RecoveryPolicy
from market_data.market_files.mexc_d1_decoder import DecodedMexcEnvelope, MexcD1Decoder, exact_float
from market_data.market_files.mexc_feed_evidence import (
    FeedEvidenceError, MexcFrameReceipt, ReceiveClock, clock_anomalies,
)
from market_data.market_files.mexc_frame_tap import FrameTapMexc
from market_data.market_files.trade_id_store import TradeIdStore, TradeIdStoreError, identity_text
from market_data.market_files.validated_mexc import native_version


# Additional method pins only; ValidatedMexc retains its existing version/class pins.
_UPSTREAM_METHOD_PINS = {
    "decode_proto_msg": (CCXTAsyncBaseExchange, CCXTAsyncBaseExchange.__dict__["decode_proto_msg"],
        "ccxt.async_support.base.exchange.BaseExchange",
        "bcbb56c917d965d9d50a63e7e4df85ed9476d36a2e8280602bd9cf22e9618486"),
    "handle_deltas": (CCXTSyncBaseExchange, CCXTSyncBaseExchange.__dict__["handle_deltas"],
        "ccxt.base.exchange.BaseExchange",
        "5350eeaa370f28f3a8bf9a65051a3bb5619b7308bfa2e65af8cb8f9e975bbb1b"),
}


@dataclass(frozen=True)
class CausalFrame:
    receipt: MexcFrameReceipt
    envelope: DecodedMexcEnvelope
    decoded_at: ReceiveClock
    applied_at: ReceiveClock | None
    available_at: ReceiveClock
    disposition: str
    accepted_trade_indices: tuple[int, ...]
    book_nonce: int | None
    book_state: str
    prefix_sha256: str
    # Authoritative top (bid, ask, bid_qty, ask_qty) at exactly this frame's nonce,
    # copied before available_at was sampled; None when the book moved on or is not ACTIVE.
    top: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class BookHealthEvidence:
    """One immutable top-of-book observation, published by the feed owner.

    Retention is one frame plus four scalars, independent of consumer draining.
    It is not a historical deep-book snapshot or a second book reducer.
    """
    frame: CausalFrame
    top: tuple[float, float, float, float]
    client: object
    connection: object
    transport_open: bool


class MexcCausalDriver(FrameTapMexc):
    """Drain every binary receipt before parent dispatch; fail closed on loss.

    One bounded pending/output budget includes frames waiting for the REST
    seed and a slow external consumer. ID exhaustion is terminal, not eviction.
    The existing CCXT book is the only state reducer. pop_event() transfers
    ownership to a consumer, which must enforce its own retention bound.
    """
    paper_qualified = False
    paper_blockers = ("HEALTH_INTEGRATION_NOT_WIRED", "CLOCK_BOUND_NOT_QUALIFIED",
                      "PAPER_FRONTIER_AND_DURABLE_OWNER_NOT_IMPLEMENTED")

    def __init__(self, config=None, *, max_trade_ids=10000, max_trade_id_bytes=8 * 1024 * 1024,
                 max_book_levels=8192, trade_id_store=None, instrument=ETH_USDT, **kwargs):
        if type(instrument) is not Instrument:
            raise FeedEvidenceError("explicit Instrument required")
        self.instrument = instrument  # one market per driver and source generation
        self._verify_upstream_methods()
        self._health_thread = get_ident()
        self._health_book = None
        # CCXT inspects subclass properties during its constructor.
        self._pending, self._output = deque(), deque()
        self._held_bytes = 0
        self._digest = "0" * 64
        for value in (max_trade_ids, max_trade_id_bytes, max_book_levels):
            if type(value) is not int or value < 1:
                raise FeedEvidenceError("positive native driver capacity required")
        super().__init__(config, **kwargs)
        supervisor = self.book_supervisor
        if (supervisor.book_policy is not RecoveryPolicy.FAIL_STOP
                or supervisor.transport_policy is not RecoveryPolicy.FAIL_STOP):
            raise FeedEvidenceError("D1.2 requires fail-stop supervision")
        if len(self.frame_buffer) or self.frame_buffer.total_frames or self.frame_buffer.failure:
            raise FeedEvidenceError("driver requires an empty, exclusively owned tap FIFO")
        self.decoder = MexcD1Decoder(instrument=self.instrument)
        self.max_trade_ids, self.max_book_levels = max_trade_ids, max_book_levels
        self.max_trade_id_bytes, self._trade_id_bytes = max_trade_id_bytes, 0
        self._pending, self._output = deque(), deque()
        self._depth_entries, self._trade_ids = {}, {}
        # A4 (opt-in): the same ledger on disk; with None the in-RAM dict is used exactly as before.
        if trade_id_store is not None:
            fresh = (type(trade_id_store) is TradeIdStore and not trade_id_store.closed
                     and trade_id_store.failure is None and trade_id_store.rows == 0)
            # The transport generation is attached after construction: it is checked on every receipt instead.
            if (not fresh or trade_id_store.thread != self._health_thread
                    or trade_id_store.binding["source_id"] != self.frame_buffer.source_id
                    or trade_id_store.binding["provenance"] != self.frame_buffer.provenance):
                raise FeedEvidenceError("TRADE_ID_STORE_BINDING_DIFFERS")
        self._trade_id_store = trade_id_store
        self._held_bytes = self._sequence = 0
        self._digest = "0" * 64
        self._last_clock = None
        self._last_publication_ms = self._max_event_ms = None
        self.failure = None
        self.metrics = Counter()
        supervisor.register(self.instrument.symbol)
        supervisor.listeners.append(self._transition)

    def _verify_upstream_methods(self):
        """Validate the actual super() targets before constructing the parent client."""
        mro = type(self).__mro__
        upstream = mro[mro.index(MexcCausalDriver) + 1:]
        for name, (expected_owner, expected_method, owner_name, digest) in _UPSTREAM_METHOD_PINS.items():
            owner = next((cls for cls in upstream if name in cls.__dict__), None)
            if owner is not expected_owner or f"{owner.__module__}.{owner.__qualname__}" != owner_name:
                raise FeedEvidenceError("UPSTREAM_MRO_OWNER_CHANGED: " + name)
            # Compare identity before binding a potentially substituted descriptor.
            if owner.__dict__[name] is not expected_method:
                raise FeedEvidenceError("UPSTREAM_METHOD_REPLACED: " + name)
            resolved = getattr(super(MexcCausalDriver, self), name)
            if getattr(resolved, "__func__", None) is not expected_method or resolved.__self__ is not self:
                raise FeedEvidenceError("UPSTREAM_METHOD_RESOLUTION_CHANGED: " + name)
            try:
                actual_digest = hashlib.sha256(inspect.getsource(expected_method).encode()).hexdigest()
            except Exception as error:
                raise FeedEvidenceError("UPSTREAM_SOURCE_UNAVAILABLE: " + name) from error
            if actual_digest != digest:
                raise FeedEvidenceError("UPSTREAM_SOURCE_MISMATCH: " + name)

    def _transition(self, event):
        if event["state"] in ("INVALID", "FAIL_STOP", "RESEEDING"):
            self.failure = self.failure or event.get("reason") or "INCOMPATIBLE_RESEED"
            self.frame_buffer.failure = self.frame_buffer.failure or self.failure
            self._context_transport_healthy = False

    def _fail(self, reason):
        self.failure = self.failure or str(reason)
        self.frame_buffer.failure = self.frame_buffer.failure or self.failure
        self._context_transport_healthy = False
        self.book_supervisor.invalidate(None, FaultKind.TRANSPORT, "CAUSAL_DRIVER: " + self.failure)
        raise FeedEvidenceError(self.failure)

    def _check(self):
        if self.failure or self.frame_buffer.failure:
            self._fail(self.failure or self.frame_buffer.failure)
        if self._capture_client is not None:
            if self._capture_client is not self.book_supervisor.current_client:
                self._fail("CAPTURE_CLIENT_CHANGED")
            if self._capture_connection is not getattr(self._capture_client, "connection", None):
                self._fail("CAPTURE_PHYSICAL_CONNECTION_CHANGED_OR_ABSENT")
            if self.frame_buffer.generation != self.book_supervisor.transport_generation:
                self._fail("TRANSPORT_GENERATION_CHANGED")

    def _sample(self):
        current = self.clock_sampler()
        if not isinstance(current, ReceiveClock):
            self._fail("INVALID_DRIVER_CLOCK")
        if self._last_clock is not None:
            issues = clock_anomalies(self._last_clock, current,
                tolerance_ns=self.frame_buffer.wall_monotonic_tolerance_ns)
            if issues:
                self._fail(";".join(issues))
        self._last_clock = current
        return current

    @property
    def backlog(self):
        return len(self._pending) + len(self._output)

    @property
    def held_bytes(self):
        return self._held_bytes

    @property
    def prefix_sha256(self):
        return self._digest

    def health_book(self):
        """Read one immutable published observation; never transfer a mutable book.

        A worker only reads the slot and monotone terminal fault flags. Native
        mutable-state inspection remains on the publisher's thread. The proof
        describes the last published prefix, not instantaneous network truth.
        No request, queue, source mutation or Clock sampling occurs in a worker.
        """
        evidence = self._health_book
        if (self.failure or self.frame_buffer.failure or self._intentional_close
                or not self._context_transport_healthy):
            raise FeedEvidenceError("HEALTH_SOURCE_TERMINAL_OR_CLOSED")
        if get_ident() == self._health_thread:
            self._check()
            if not self.book_supervisor.transport_healthy or getattr(self._capture_connection, "closed", None) is not False:
                raise FeedEvidenceError("HEALTH_CONNECTION_NOT_CONFIRMED_OPEN")
            status = self.book_supervisor.books.get(self.instrument.symbol)
            if status is None or status.state is not BookValidity.ACTIVE:
                raise FeedEvidenceError("HEALTH_BOOK_NOT_ACTIVE")
            if evidence is not None and (status.nonce != evidence.frame.book_nonce
                    or self.orderbooks.get(self.instrument.symbol, {}).get("nonce") != evidence.frame.book_nonce):
                raise FeedEvidenceError("HEALTH_OBSERVATION_SUPERSEDED")
        if evidence is not None and not evidence.transport_open:
            raise FeedEvidenceError("HEALTH_TRANSPORT_NOT_OBSERVED_OPEN")
        return evidence

    def pop_event(self):
        """Finalized observations remain drainable after a terminal fault."""
        event = self._output.popleft()
        self._held_bytes -= len(event.receipt.frame)
        self.metrics["consumed"] += 1
        return event

    def _identity(self, envelope, index):
        trade = envelope.trades[index]
        opaque = tuple((x.field_number, x.wire_type, x.data) for x in envelope.opaque_fields
                       if x.location == f"wrapper.publicAggreDeals.deals[{index}]")
        return (trade.price.value, trade.quantity.value, trade.trade_type,
                trade.exchange_timestamp_ms, opaque)

    def decode_proto_msg(self, raw):
        self._check()
        if len(self.frame_buffer) != 1:
            self._fail("RAW_RECEIPT_MISSING_OR_UNDRAINED")
        receipt = self.frame_buffer.pop()
        if (receipt.frame != raw or receipt.sequence != self._sequence + 1
                or receipt.transport_generation != self.book_supervisor.transport_generation):
            self._fail("RAW_RECEIPT_BINDING_OR_SEQUENCE_MISMATCH")
        if self.backlog >= self.frame_buffer.max_frames or self._held_bytes + len(raw) > self.frame_buffer.max_bytes:
            self._fail("CAUSAL_BACKLOG_CAPACITY_EXCEEDED")
        if self._last_clock is not None:
            issues = clock_anomalies(self._last_clock, receipt.clock,
                tolerance_ns=self.frame_buffer.wall_monotonic_tolerance_ns)
            if issues:
                self._fail(";".join(issues))
        self._last_clock = receipt.clock
        envelope = self.decoder.decode(raw, receive_wall_ms=receipt.clock.wall_ms,
                                       receive_monotonic_ns=receipt.clock.monotonic_after_ns)
        # Validate every conversion before CCXT can mutate its book or trade cache.
        for trade in envelope.trades:
            exact_float(trade.price); exact_float(trade.quantity)
        for side in ((envelope.depth.asks, envelope.depth.bids) if envelope.depth else ()):
            for level in side:
                exact_float(level.price); exact_float(level.quantity)
        if envelope.book_ticker:
            for level in (envelope.book_ticker.bid, envelope.book_ticker.ask):
                exact_float(level.price); exact_float(level.quantity)
        accepted, new, identity_bytes = [], {}, 0
        store = self._trade_id_store
        if store is not None and envelope.trades:
            if receipt.transport_generation != store.binding["transport_generation"]:
                self._fail("TRADE_ID_STORE_BINDING_DIFFERS")
            try:  # one read-only lookup per frame, before any ledger or CCXT mutation
                stored = store.lookup([trade.trade_id for trade in envelope.trades])
            except (TradeIdStoreError, ValueError) as error:
                self._fail(getattr(error, "code", "TRADE_ID_STORE_FAILED"))
        for index, trade in enumerate(envelope.trades):
            key, value = trade.trade_id, self._identity(envelope, index)
            if store is None:
                previous = new.get(key, self._trade_ids.get(key))
                conflict = previous is not None and previous != value
            else:
                previous = new.get(key)
                conflict = previous is not None and previous != value
                if previous is None and key in stored:
                    previous, conflict = stored[key], stored[key] != identity_text(value)
            if previous is not None:
                if conflict:
                    self._fail("TRADE_ID_CONFLICT")
            else:
                new[key] = value
                accepted.append(index)
                # Content accounting plus a fixed per-entry allowance; Python
                # allocator/RSS is measured separately, not claimed exact here.
                identity_bytes += 512 + len(key.encode("utf-8")) + len(trade.price.text) + len(trade.quantity.text)
                identity_bytes += sum(32 + (len(data) if type(data) is bytes else 8)
                                      for _, _, data in value[-1])
        if (len(self._trade_ids) if store is None else store.rows) + len(new) > self.max_trade_ids:
            self._fail("TRADE_ID_CAPACITY_EXCEEDED")
        if self._trade_id_bytes + identity_bytes > self.max_trade_id_bytes:
            self._fail("TRADE_ID_BYTE_CAPACITY_EXCEEDED")
        normalized = super().decode_proto_msg(raw)
        depth = normalized.get("publicAggreDepths") if envelope.depth else None
        if envelope.depth:
            self._verify_normalized_depth(envelope.depth, depth)
        if store is None:
            self._trade_ids.update(new)
        elif new:
            try:  # after super(), as the dict update: a failure is terminal and this frame is never published
                store.insert({key: (identity_text(value), receipt.sequence) for key, value in new.items()})
            except TradeIdStoreError as error:
                self._fail(error.code)
            self.metrics["trade_ids_stored"] += len(new)
        self._trade_id_bytes += identity_bytes
        self.metrics["trade_identity_bytes"] = self._trade_id_bytes
        self.metrics["duplicate_trades"] += len(envelope.trades) - len(accepted)
        if self._last_publication_ms is not None and envelope.send_time_ms < self._last_publication_ms:
            self.metrics["publication_regressions"] += 1
        self._last_publication_ms = envelope.send_time_ms
        for trade in envelope.trades:
            if self._max_event_ms is not None and trade.exchange_timestamp_ms < self._max_event_ms:
                self.metrics["out_of_order_trade_times"] += 1
            self._max_event_ms = max(self._max_event_ms or 0, trade.exchange_timestamp_ms)
        if envelope.send_time_ms > receipt.clock.wall_ms:
            self.metrics["publication_ahead_of_local_wall"] += 1
        entry = dict(receipt=receipt, envelope=envelope, decoded_at=self._sample(),
                     accepted=tuple(accepted), ready=False, applied_at=None, nonce=None,
                     state=self.book_supervisor.register(self.instrument.symbol).state.value)
        self._pending.append(entry)
        if depth is not None:
            self._depth_entries[id(depth)] = entry
        self._sequence = receipt.sequence
        self._held_bytes += len(raw)
        self.metrics["decoded"] += 1
        self.metrics["peak_backlog"] = max(self.metrics["peak_backlog"], self.backlog)
        self.metrics["peak_held_bytes"] = max(self.metrics["peak_held_bytes"], self._held_bytes)
        return normalized

    def _verify_normalized_depth(self, wire, normalized):
        if not isinstance(normalized, dict):
            self._fail("NATIVE_DEPTH_MISSING")
        if (wire.from_version != native_version(normalized, ["fromVersion"])
                or wire.to_version != native_version(normalized, ["toVersion"])):
            self._fail("NATIVE_DEPTH_VERSION_DIFFERS_FROM_RAW")
        for name in ("asks", "bids"):
            actual = normalized.get(name, [])
            expected = getattr(wire, name)
            if len(actual) != len(expected) or any(
                item.get("price") != level.price.text or item.get("quantity") != level.quantity.text
                for item, level in zip(actual, expected)):
                self._fail("NATIVE_DEPTH_LEVELS_DIFFER_FROM_RAW")

    def handle_message(self, client, raw):
        if self._intentional_close:
            return
        try:
            self._check()
            if isinstance(raw, dict) and (
                any(name in raw for name in ("publicAggreDepths", "publicAggreDeals", "publicAggreBookTicker"))
                or any(raw.get(name) not in (None, "pong") for name in ("c", "channel"))
            ):
                self._fail("UNVERIFIED_NONBINARY_MARKET_MESSAGE")
            super().handle_message(client, raw)
            self._check()
            if type(raw) is bytes:
                entry = self._pending[-1] if self._pending else None
                if entry is not None and entry["envelope"].depth is None:
                    entry.update(ready=True, disposition="OBSERVED")
                self._publish()
        except Exception as error:
            self.metrics["failed_callbacks"] += 1
            self._fail(str(error))

    def handle_deltas(self, book, deltas):
        # Called by the pinned loader AFTER reset(snapshot), before cached deltas.
        self._check()
        seed_clock = self._sample()
        self.metrics["seeds"] += 1
        if self.metrics["seeds"] != 1:
            self._fail("INCOMPATIBLE_RESEED")
        self._bound_book(book)
        native_ids = {id(delta) for delta in deltas}
        if len(native_ids) != len(deltas) or any(key not in self._depth_entries for key in native_ids):
            self._fail("NATIVE_BOOTSTRAP_CACHE_BINDING_DIFFERS")
        if any(entry["envelope"].depth.to_version > book["nonce"] and key not in native_ids
               for key, entry in self._depth_entries.items()):
            self._fail("RAW_DEPTH_MISSING_FROM_BOOTSTRAP_CACHE")
        for key, entry in list(self._depth_entries.items()):
            if entry["envelope"].depth.to_version <= book["nonce"]:
                entry.update(ready=True, disposition="SUPERSEDED_BY_SNAPSHOT", applied_at=seed_clock,
                             nonce=book["nonce"], state="VALIDATING")
                del self._depth_entries[key]
                self._delta_received_ns.pop(key, None)
        self._publish()
        return super().handle_deltas(book, deltas)

    def _bound_book(self, book):
        if any(len(book[side]) > self.max_book_levels for side in ("bids", "asks")):
            self._fail("AUTHORITATIVE_BOOK_CAPACITY_EXCEEDED")

    def handle_delta(self, book, delta):
        self._check()
        entry = self._depth_entries.get(id(delta))
        if entry is None:
            self._fail("NATIVE_DELTA_HAS_NO_RAW_RECEIPT")
        before = book.get("nonce")
        super().handle_delta(book, delta)
        self._check()
        if book.get("nonce") == before:
            self._fail("UNACCOUNTED_NATIVE_DELTA")
        self._bound_book(book)
        wire = entry["envelope"].depth
        if book["nonce"] != wire.to_version:
            self._fail("BOOK_NONCE_DIFFERS_FROM_RAW")
        # Temporary read-only audit of the actual owned side, never a reducer.
        for name in ("asks", "bids"):
            actual = {level[0]: level[1] for level in book[name]}
            for level in getattr(wire, name):
                price, quantity = exact_float(level.price), exact_float(level.quantity)
                if (quantity == 0 and price in actual) or (quantity > 0 and actual.get(price) != quantity):
                    self._fail("AUTHORITATIVE_BOOK_DIFFERS_FROM_RAW")
        entry.update(ready=True, disposition="APPLIED", applied_at=self._sample(), nonce=book["nonce"],
                     state=self.book_supervisor.register(self.instrument.symbol).state.value)
        del self._depth_entries[id(delta)]
        self.metrics["applied_depth"] += 1
        self._publish()

    def _publish(self):
        self._check()
        if get_ident() != self._health_thread:
            self._fail("HEALTH_PUBLISHER_THREAD_DIFFERS")
        while self._pending and self._pending[0]["ready"]:
            entry = self._pending[0]
            receipt = entry["receipt"]
            # Semantic replay digest excludes CPU scheduling clocks. The receipt
            # and full timing observations remain immutable in each output.
            semantic = [receipt.source_id, receipt.provenance, receipt.transport_generation,
                        receipt.sequence, entry["envelope"].raw_sha256, entry["disposition"],
                        entry["accepted"], entry["nonce"], entry["state"]]
            digest = hashlib.sha256(bytes.fromhex(self._digest) + json.dumps(
                semantic, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
            # Copy the top before taking availability: the original observation
            # must cover this copy as well as native application, never backdate it.
            health_top = None
            if entry["disposition"] == "APPLIED" and entry["state"] == "ACTIVE":
                book = self.orderbooks.get(self.instrument.symbol)
                if book is not None and book.get("nonce") == entry["nonce"] and book["bids"] and book["asks"]:
                    health_top = (book["bids"][0][0], book["asks"][0][0], book["bids"][0][1], book["asks"][0][1])
            transport_open = getattr(self._capture_connection, "closed", None) is False
            event = CausalFrame(receipt, entry["envelope"], entry["decoded_at"], entry["applied_at"],
                                self._sample(), entry["disposition"], entry["accepted"], entry["nonce"],
                                entry["state"], digest, health_top)
            self._pending.popleft()
            self._output.append(event)
            if health_top is not None:
                self._health_book = BookHealthEvidence(event, health_top, self._capture_client, self._capture_connection, transport_open)
            self._digest = digest
            self.metrics["finalized"] += 1

    async def reset_symbol_book(self, symbol):
        self._fail("D1.2_RESEED_REQUIRES_NEW_SESSION")

    async def watch_order_book(self, symbol, *args, **kwargs):
        if symbol != self.instrument.symbol:
            self._fail("D1.2_SINGLE_PAIR_REQUIRED")
        self._check()
        return await super().watch_order_book(symbol, *args, **kwargs)

    async def watch_trades(self, symbol, *args, **kwargs):
        if symbol != self.instrument.symbol:
            self._fail("D1.2_SINGLE_PAIR_REQUIRED")
        self._check()
        return await super().watch_trades(symbol, *args, **kwargs)

    async def close(self):
        if self._pending or len(self.frame_buffer):
            self.failure = self.failure or "UNRESOLVED_RECEIPTS_ON_CLOSE"
            self.frame_buffer.failure = self.frame_buffer.failure or self.failure
            self._context_transport_healthy = False
            self.book_supervisor.invalidate(None, FaultKind.TRANSPORT, self.failure)
        await super().close()
        # Account for discarded, unfinalized observations explicitly. The valid
        # output prefix stays drainable; no unresolved suffix is declared usable.
        self.metrics["unfinalized_on_close"] += len(self._pending) + len(self.frame_buffer)
        self._held_bytes -= sum(len(x["receipt"].frame) for x in self._pending)
        self._pending.clear()
        self._depth_entries.clear()
        self._delta_received_ns.clear()
        for book in self.orderbooks.values():
            book.cache.clear()
        while len(self.frame_buffer):
            self.frame_buffer.pop()
        store = self._trade_id_store
        if store is not None and not store.closed:
            try:  # rows must equal the IDs this driver accepted; a difference is recorded as a driver failure
                report = store.close(expected_rows=self.metrics["trade_ids_stored"])
                self.metrics.update(trade_id_store_rows=report["rows"], trade_id_store_file_bytes=report["file_bytes"])
            except TradeIdStoreError as error:
                self.failure = self.failure or error.code
                self.frame_buffer.failure = self.frame_buffer.failure or self.failure
