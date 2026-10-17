"""Causal adapter: original public MEXC frames -> TimedMarketEvent for one owned timed session.

Runs on the feed thread, between drain_frames (which persists and transfers the
original frames) and RecoveryCoordinator.run_timed_cycle, with no yield between.
The driver stays the only book reducer and trade deduplicator; CycleClock stays
the only admission authority (ADMIT/DEFER/LATE); PaperExchange semantics are
unchanged. This module converts, bounds and accounts for events. It never
retimes, reorders, invents or replays them.
"""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from threading import get_ident

from integration.integration_files.causal_clock import MarketEventProvenance, TimedMarketEvent
from integration.integration_files.last_trade import LastTradeTracker
from integration.integration_files.shadow_consumer import drain_frames
from market_data.market_files.mexc_causal_driver import CausalFrame, MexcCausalDriver
from market_data.market_files.mexc_d1_decoder import exact_float
from market_data.market_files.mexc_feed_evidence import ReceiveClock, clock_anomalies
from common.instrument import ETH_USDT
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate

SYMBOLS = {"ETHUSDT": "ETH/USDT"}  # legacy name; the mapping is the source driver's own Instrument


class MarketEventAdapterError(ValueError):
    """Terminal: the adapter cannot certify a complete causal event sequence any more."""


@dataclass(frozen=True)
class FrameConversion:
    """Events of one frame plus explicit accounting of everything not converted."""

    events: tuple[TimedMarketEvent, ...]
    pre_session: int
    not_converted: str | None


def _on_grid(value, step, what):
    """Same exact-grid rule and 15-digit limit as PaperExchange._check_on_grid, applied before Paper."""
    step = Decimal(str(step))
    with localcontext() as context:
        context.prec = max(28, value.adjusted() - step.as_tuple().exponent + 2)
        off_grid = value % step != 0
    if off_grid or len(value.normalize().as_tuple().digits) > 15:
        raise MarketEventAdapterError(f"{what} {value} is not representable on the Paper grid {step}")


class MarketEventAdapter:
    """Bounded conversion of one session's public prefix; single serial feed-thread owner.

    start_frontier_ms is the session's initial Paper frontier and session_start
    an original observation taken before the session was initialized. An event
    at or before the start frontier that was available before session_start is
    pre-session history: counted, never offered. Any other event at or before
    it would have been omitted from the session's prefix: terminal.
    Offered events stay owned until settle(); deferred events return to the
    front, in their original order. Any failure is latched; nothing is retried.
    """

    def __init__(self, source: MexcCausalDriver, *, execution_constraints: ExecutionConstraints,
                 start_frontier_ms: int, session_start: ReceiveClock, max_pending_events: int,
                 last_trades: LastTradeTracker | None = None):
        if type(source) is not MexcCausalDriver or type(execution_constraints) is not ExecutionConstraints:
            raise MarketEventAdapterError("native causal driver and execution constraints are required")
        if type(start_frontier_ms) is not int or start_frontier_ms < 0 or type(session_start) is not ReceiveClock:
            raise MarketEventAdapterError("explicit start frontier and original session start observation required")
        if type(max_pending_events) is not int or max_pending_events < 1:
            raise MarketEventAdapterError("positive pending event capacity required")
        self.source, self.constraints = source, execution_constraints
        self.start_frontier_ms, self.session_start = start_frontier_ms, session_start
        self.max_pending_events = max_pending_events
        if last_trades is not None and type(last_trades) is not LastTradeTracker:
            raise MarketEventAdapterError("native LastTradeTracker required")
        self.last_trades = last_trades
        self.pending, self.outstanding = [], None
        self.next_sequence = None
        self.failure = None
        self.counts = dict(frames=0, trades=0, book_levels=0, tops=0, pre_session=0, admitted=0,
                           not_converted_frames=0, peak_pending=0, unadmitted_on_close=0)

    def _fail(self, reason):
        self.failure = self.failure or reason
        raise MarketEventAdapterError(self.failure)

    def _require_usable(self):
        if self.failure:
            raise MarketEventAdapterError(self.failure)
        if get_ident() != self.source._health_thread:
            self._fail("ADAPTER_REQUIRES_FEED_THREAD")

    def drain(self, output, **drain_arguments):
        """Persist and transfer original frames (existing drain_frames), then convert them.

        A feed fault refuses before any transfer: finalized frames stay with the
        driver, and nothing from a failed source reaches Paper.
        """
        self._require_usable()
        if self.outstanding is not None:
            self._fail("ADAPTER_DRAIN_WHILE_EVENTS_OUTSTANDING")
        if self.source.failure or self.source.frame_buffer.failure:
            self._fail("FEED_FAULT: " + str(self.source.failure or self.source.frame_buffer.failure))
        try:
            batch, count, written = drain_frames(self.source, output, **drain_arguments)
        except (ValueError, OSError) as error:  # overflow/storage: transferred suffix is persisted evidence
            self._fail("DRAIN_FAILED: " + str(error))
        self.admit_frames(batch)
        return batch, count, written

    def admit_frames(self, frames):
        """Convert transferred frames in receipt order; capacity is checked before any append."""
        self._require_usable()
        conversions = []
        try:
            for frame in frames:
                conversions.append(self.convert(frame))
        except MarketEventAdapterError as error:
            self._fail(str(error))
        except (ValueError, TypeError, AttributeError) as error:
            self._fail("INVALID_FRAME: " + str(error))
        new = sum(len(value.events) for value in conversions)
        if len(self.pending) + new > self.max_pending_events:
            self._fail("ADAPTER_PENDING_CAPACITY_EXCEEDED")
        for value in conversions:
            self.pending.extend(value.events)
            self.counts["pre_session"] += value.pre_session
            self.counts["not_converted_frames"] += value.not_converted is not None
        self.counts["frames"] += len(conversions)
        self.counts["peak_pending"] = max(self.counts["peak_pending"], len(self.pending))

    def convert(self, frame):
        """Pure conversion of one original frame; also advances the contiguity check."""
        if type(frame) is not CausalFrame:
            raise MarketEventAdapterError("original CausalFrame required")
        receipt, envelope = frame.receipt, frame.envelope
        if self.next_sequence is not None and receipt.sequence != self.next_sequence:
            raise MarketEventAdapterError("FRAME_SEQUENCE_GAP_OR_REORDER")
        if (receipt.source_id != self.source.frame_buffer.source_id
                or receipt.transport_generation != self.source.frame_buffer.generation):
            raise MarketEventAdapterError("FRAME_SOURCE_OR_GENERATION_DIFFERS")
        if clock_anomalies(receipt.clock, frame.available_at,
                           tolerance_ns=self.source.frame_buffer.wall_monotonic_tolerance_ns):
            raise MarketEventAdapterError("FRAME_AVAILABILITY_PRECEDES_OR_DISAGREES_WITH_RECEIPT")
        instrument = getattr(self.source, "instrument", ETH_USDT)
        symbol = instrument.symbol if envelope.symbol == instrument.market_id else None
        if symbol is None:
            raise MarketEventAdapterError("UNSUPPORTED_SYMBOL")
        self.next_sequence = receipt.sequence + 1

        def provenance(item, semantics, price, quantity):
            return MarketEventProvenance(receipt.source_id, receipt.transport_generation, receipt.sequence,
                envelope.raw_sha256, frame.prefix_sha256, item, semantics, price, quantity)

        candidates = []
        for index in frame.accepted_trade_indices:  # the driver's authoritative deduplication
            trade = envelope.trades[index]
            _on_grid(trade.price.value, self.constraints.quote_constraints.tick_size, "trade price")
            _on_grid(trade.quantity.value, self.constraints.amount_step, "trade quantity")
            candidates.append((AggressiveTradeEvent(symbol, trade.side, exact_float(trade.price),
                exact_float(trade.quantity), trade.exchange_timestamp_ms, trade.trade_id),
                provenance(f"deals[{index}]", "TRADE_TIME", trade.price.text, trade.quantity.text)))
        not_converted = None
        if envelope.depth is not None:
            if frame.disposition != "APPLIED" or frame.book_state != "ACTIVE":
                # Bootstrap/superseded deltas have no timed authoritative book state.
                not_converted = f"DEPTH_{frame.disposition}_{frame.book_state}"
            else:
                published = envelope.send_time_ms
                for side, levels in (("ASK", envelope.depth.asks), ("BID", envelope.depth.bids)):
                    for index, level in enumerate(levels):
                        _on_grid(level.price.value, self.constraints.quote_constraints.tick_size, "book price")
                        _on_grid(level.quantity.value, self.constraints.amount_step, "book quantity")
                        candidates.append((BookLevelUpdate(symbol, side, exact_float(level.price),
                            exact_float(level.quantity), published),
                            provenance(f"depth.{side.lower()}s[{index}]", "DEPTH_PUBLICATION_TIME",
                                       level.price.text, level.quantity.text)))
                if frame.top is not None:
                    bid, ask = frame.top[0], frame.top[1]
                    candidates.append((TopOfBookUpdate(symbol, bid, ask, published),
                        provenance("depth.top", "DEPTH_PUBLICATION_TIME", f"{bid!r}/{ask!r}", None)))
        elif envelope.book_ticker is not None:
            not_converted = "BOOK_TICKER_NOT_A_PAPER_SOURCE"
        if self.last_trades is not None:
            # Same accepted trades, original decimal price and availability; pre-session included.
            for index in frame.accepted_trade_indices:
                trade = envelope.trades[index]
                self.last_trades.observe(trade_id=trade.trade_id, price=trade.price.value,
                    exchange_timestamp_ms=trade.exchange_timestamp_ms, available=frame.available_at)
        events, pre_session = [], 0
        for event, origin in candidates:
            if event.exchange_timestamp_ms <= self.start_frontier_ms:
                if frame.available_at.monotonic_after_ns <= self.session_start.monotonic_before_ns:
                    pre_session += 1
                    continue
                raise MarketEventAdapterError("LATE_FOR_SESSION_START_FRONTIER")
            events.append(TimedMarketEvent(event, receipt.clock, frame.available_at, origin))
        for event, _ in candidates:
            kind = type(event)
            self.counts["trades" if kind is AggressiveTradeEvent else "book_levels" if kind is BookLevelUpdate else "tops"] += 1
        return FrameConversion(tuple(events), pre_session, not_converted)

    def offer(self):
        """Transfer every pending event, in receipt order, to exactly one run_timed_cycle call."""
        self._require_usable()
        if self.outstanding is not None:
            self._fail("ADAPTER_EVENTS_ALREADY_OUTSTANDING")
        self.outstanding, self.pending = tuple(self.pending), []
        return self.outstanding

    def settle(self, result):
        """Take back exactly the events the session deferred; never re-offer admitted ones."""
        self._require_usable()
        offered, self.outstanding = self.outstanding, None
        deferred = getattr(result, "deferred_events", None)
        if offered is None or type(deferred) is not tuple:
            self._fail("ADAPTER_SETTLE_WITHOUT_OFFER_OR_RESULT")
        position = 0
        for item in deferred:  # identity, original order, no additions
            while position < len(offered) and offered[position] is not item:
                position += 1
            if position == len(offered):
                self._fail("DEFERRED_EVENTS_DIFFER_FROM_OFFER")
            position += 1
        self.counts["admitted"] += len(offered) - len(deferred)
        self.pending = list(deferred) + self.pending

    def abandon(self, error):
        """A failed cycle may have scheduled any offered event: never replay them."""
        self.outstanding = None
        self.failure = self.failure or "CYCLE_FAILED_WITH_EVENTS_OUTSTANDING: " + type(error).__name__

    def close(self):
        """Stop/quarantine: unadmitted events are reported, never carried to another session."""
        self.counts["unadmitted_on_close"] += len(self.pending) + len(self.outstanding or ())
        self.pending, self.outstanding = [], None
        self.failure = self.failure or "CLOSED"
        return dict(self.counts)
