from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue, EVENT_PRIORITY
from paper_execution.paper_files.paper_models import (
    PaperOrder,
    PaperOrderStatus,
    PaperEventType,
    ScheduledEvent,
    AggressiveTradeEvent,
    BookLevelUpdate,
    TopOfBookUpdate,
    same_price,
)
from common.quantities import fill_completes

from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from paper_execution.paper_files.book_state import PaperBookState

from dataclasses import replace, dataclass
from common.numbers import is_finite_number
from decimal import Decimal
import math


ACTIVE_STATUSES = (PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING)
MARKET_EVENTS = (PaperEventType.MARKET_TRADE, PaperEventType.BOOK_UPDATE, PaperEventType.TOP_OF_BOOK_UPDATE)


def _d(value: float) -> Decimal:
    """Exact decimal view of a float quantity, like the OMS (Decimal(str(x)))."""
    return Decimal(str(value))


@dataclass(frozen=True)
class UnmodeledFillOpportunity:
    """A trade hit one of our orders whose queue position is unknown.

    No fill is simulated (fail-safe, not fail-stop); the count and volume of
    these measure how much of the replay the fill model could not cover.
    available_quantity is MARKET volume that reached our price after any
    better-priced orders of ours, not a quantity our order could have filled.
    """
    client_order_id: str
    trade: AggressiveTradeEvent
    available_quantity: float
    reason: str


@dataclass(frozen=True)
class AdvanceResult:
    final_time_ms: int
    processed_events: tuple[ScheduledEvent, ...]
    execution_responses: tuple[ExecutionResponse, ...]




class PaperExchange:
    """Simulated matching venue.

    Time: the clock is EXCHANGE time. Market events are scheduled at their
    exchange timestamp (enforced by ScheduledEvent) and must be queued before
    the clock passes them; our order events are exchange-side times obtained
    by adding latencies. A market event that would be processed out of
    (time, priority) order is a causality violation.

    Failure: any error inside advance_to leaves a partially processed batch
    whose responses were not delivered, so the run is invalid: the exchange
    refuses every further advance_to (fail-stop, no partial recovery).
    """

    def __init__(self, clock: SimulatedClock, event_queue: EventQueue, max_book_age_ms: int = 1000) -> None:
        if not isinstance(clock, SimulatedClock):
            raise ValueError("clock must be a SimulatedClock")
        if not isinstance(event_queue, EventQueue):
            raise ValueError("event_queue must be an EventQueue")
        if type(max_book_age_ms) is not int or max_book_age_ms < 0:
            raise ValueError("max_book_age_ms must be a non-negative integer")
        
        self._max_book_age_ms = max_book_age_ms
        self._clock = clock
        self._event_queue = event_queue
        self._book_state = PaperBookState()
        self._orders_by_client_id: dict[str, PaperOrder] = {}

        self._next_exchange_order_id = 1
        self._next_fill_id = 1
        self._unmodeled: list[UnmodeledFillOpportunity] = []
        self._seen_trade_ids: set[tuple[str, str]] = set()  # trade ids are unique per symbol
        self._last_processed_key: tuple[int, int] | None = None
        self._failed = False

    @property
    def failed(self) -> bool:
        return self._failed

    def _ensure_running(self) -> None:
        if self._failed:
            raise RuntimeError("PaperExchange stopped after an error: this run is invalid")

    def unmodeled_fill_opportunities(self) -> tuple[UnmodeledFillOpportunity, ...]:
        return tuple(self._unmodeled)

    def submit_place(self, client_order_id: str,  symbol: str,  side: str,  price: float,  quantity: float,  arrival_latency_ms: int,  ack_latency_ms: int,) -> PaperOrder:
        self._ensure_running()

        if client_order_id in self._orders_by_client_id:
            raise ValueError("client_order_id already exists")

        now_ms = self._clock.now_ms()

        if type(arrival_latency_ms) is not int or arrival_latency_ms < 0:
            raise ValueError("arrival_latency_ms must be a non-negative integer")
        if type(ack_latency_ms) is not int or ack_latency_ms < 0 or ack_latency_ms < arrival_latency_ms:
            raise ValueError("ack_latency_ms must be a nonnegative integer greater than or equal to arrival_latency_ms")

        order = PaperOrder(
            client_order_id=client_order_id,
            exchange_order_id=None,
            symbol=symbol,
            side=side,
            price=price,
            quantity=quantity,
            status=PaperOrderStatus.PENDING_ARRIVAL,
            submitted_at_ms=now_ms,
            arrival_at_ms=None,
            acknowledged_at_ms=None,
            cancel_submitted_at_ms=None,
            cancel_arrival_at_ms=None,
            cancel_effective_at_ms=None,
        )
        self._orders_by_client_id[client_order_id] = order

        arrival_at_ms = now_ms + arrival_latency_ms
        ack_at_ms = now_ms + ack_latency_ms

        self._event_queue.schedule(scheduled_at_ms=arrival_at_ms, event_type=PaperEventType.PLACE_ARRIVAL, client_order_id=client_order_id, current_time_ms=now_ms)
        self._event_queue.schedule(scheduled_at_ms=ack_at_ms, event_type=PaperEventType.ORDER_ACK, client_order_id=client_order_id, current_time_ms=now_ms )

        return order

    def _next_exchange_id(self) -> str:
        exchange_order_id = f"paper-exchange-{self._next_exchange_order_id:08d}"
        self._next_exchange_order_id += 1
        return exchange_order_id

    def _next_fill_id_value(self) -> str:
        fill_id = f"paper-fill-{self._next_fill_id:08d}"
        self._next_fill_id += 1
        return fill_id

    def _process_place_arrival(self, event: ScheduledEvent) -> PaperOrder:
        order = self._orders_by_client_id.get(event.client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        if order.status is not PaperOrderStatus.PENDING_ARRIVAL:
            raise ValueError("statu must be PENDING_ARRIVAL")
        if event.event_type is not PaperEventType.PLACE_ARRIVAL:
            raise ValueError("event_type must be PLACE_ARRIVAL")
        if self._clock.now_ms() != event.scheduled_at_ms:
            raise ValueError("PLACE_ARRIVAL must be processed at its scheduled time")

        book_level = self._book_state.get_level(order.symbol, order.side, order.price)
        received_at_ms = self._book_state.get_received_at_ms(order.symbol, order.side, order.price)
        now_ms = self._clock.now_ms()

        book_is_fresh = book_level is not None and received_at_ms is not None and 0 <= now_ms - received_at_ms <= self._max_book_age_ms

        queue_ahead_quantity = 0.0
        queue_initialized = False
        top = self._fresh_top_of_book(order.symbol, now_ms)

        # The newer of level and top of book wins. A newer top that places our
        # price strictly inside the spread proves the level empty; a newer top
        # our order crosses makes the level unknown; at or behind the best
        # price the level update stays the best information about its size.
        if top is not None and (not book_is_fresh or top.exchange_timestamp_ms > book_level.exchange_timestamp_ms):
            if self._strictly_inside_spread(order.price, top.best_bid, top.best_ask):
                book_is_fresh = False
            elif self._crosses(order, top):
                book_is_fresh = False
                top = None

        if book_is_fresh:
            # Trades at (or through) this level after the snapshot already
            # consumed part of what the snapshot displays.
            traded = self._book_state.get_traded_since_update(order.symbol, order.side, order.price)
            queue_ahead_quantity = float(max(Decimal(0), _d(book_level.displayed_quantity) - traded))
            queue_initialized = True
        else:
            # Strictly between best bid and best ask no order can rest: the level
            # is known to be empty, unless a newer level update contradicts that
            # top of book. At or behind the best price, or crossing the spread,
            # the level is unknown and the queue stays uninitialized.
            if top is not None and self._strictly_inside_spread(order.price, top.best_bid, top.best_ask) and not self._newer_level_contradicts_empty(order, top):
                queue_initialized = True

        updated_order = replace(order, status=PaperOrderStatus.RESTING, exchange_order_id=self._next_exchange_id(), arrival_at_ms=now_ms, queue_ahead_quantity=queue_ahead_quantity, queue_initialized=queue_initialized)
        self._orders_by_client_id[event.client_order_id] = updated_order
        
        return updated_order 

    def _fresh_top_of_book(self, symbol: str, now_ms: int):
        top = self._book_state.get_top_of_book(symbol)
        received_at_ms = self._book_state.get_top_received_at_ms(symbol)

        if top is None or received_at_ms is None or not 0 <= now_ms - received_at_ms <= self._max_book_age_ms:
            return None

        return top

    @staticmethod
    def _strictly_inside_spread(price: float, best_bid: float, best_ask: float) -> bool:
        return (
            best_bid < price < best_ask
            and not same_price(price, best_bid)
            and not same_price(price, best_ask)
        )

    @staticmethod
    def _crosses(order: PaperOrder, top: TopOfBookUpdate) -> bool:
        if order.side == "BID":
            return order.price > top.best_ask or same_price(order.price, top.best_ask)
        return order.price < top.best_bid or same_price(order.price, top.best_bid)

    def _sync_queues_with_top(self, top: TopOfBookUpdate) -> None:
        """A top of book with our price strictly inside the spread means no
        other order rests at our price: nothing is ahead of us."""
        for client_order_id, order in list(self._orders_by_client_id.items()):
            if order.status not in ACTIVE_STATUSES or order.symbol != top.symbol:
                continue
            if not self._strictly_inside_spread(order.price, top.best_bid, top.best_ask):
                continue
            if order.queue_initialized and order.queue_ahead_quantity == 0:
                continue

            self._orders_by_client_id[client_order_id] = replace(order, queue_ahead_quantity=0.0, queue_initialized=True)

    def _newer_level_contradicts_empty(self, order: PaperOrder, top) -> bool:
        """A level newer than the top of book, with liquidity, at or better than
        our price on our side (or at/through our price on the other side)
        proves the top no longer describes the book around our price."""
        for level in self._book_state.levels(order.symbol):
            if level.exchange_timestamp_ms <= top.exchange_timestamp_ms or level.displayed_quantity <= 0:
                continue

            at_price = same_price(level.price, order.price)
            level_is_higher = at_price or level.price > order.price
            level_is_lower = at_price or level.price < order.price

            if order.side == "BID" and ((level.side == "BID" and level_is_higher) or (level.side == "ASK" and level_is_lower)):
                return True
            if order.side == "ASK" and ((level.side == "ASK" and level_is_lower) or (level.side == "BID" and level_is_higher)):
                return True

        return False

    def _sync_queues_with_book(self, update: BookLevelUpdate) -> None:
        """Queue ahead can never exceed what is displayed at our level.

        Events are processed in exchange-time order, so every book update seen
        here is newer than any trade already applied: taking the minimum never
        counts the same volume twice.
        """
        for client_order_id, order in list(self._orders_by_client_id.items()):
            if order.status not in ACTIVE_STATUSES or not order.queue_initialized:
                continue
            if order.symbol != update.symbol or order.side != update.side:
                continue
            if not same_price(order.price, update.price):
                continue

            displayed = _d(update.displayed_quantity)

            if displayed >= _d(order.queue_ahead_quantity):
                continue

            self._orders_by_client_id[client_order_id] = replace(order, queue_ahead_quantity=float(displayed))

    def _process_order_ack(self, event: ScheduledEvent) -> ExecutionResponse:
        order = self._orders_by_client_id.get(event.client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        if event.event_type is not PaperEventType.ORDER_ACK:
            raise ValueError("event_type must be ORDER_ACK")
        # The ACK can reach us after a cancel was submitted or even completed.
        if order.status is PaperOrderStatus.PENDING_ARRIVAL:
            raise ValueError("ORDER_ACK requires an order that reached the exchange")
        if self._clock.now_ms() != event.scheduled_at_ms:
            raise ValueError("ORDER_ACK must be processed at its scheduled time")
        if order.acknowledged_at_ms is not None:
            raise ValueError("ORDER_ACK cannot be applied to an already acknowledged order")

        

        updated_order = replace(order, acknowledged_at_ms=self._clock.now_ms())
        self._orders_by_client_id[event.client_order_id] = updated_order
        response = ExecutionResponse(response_type=ExecutionResponseType.ORDER_ACCEPTED, client_order_id=event.client_order_id, exchange_order_id=updated_order.exchange_order_id, processed_at_ms=self._clock.now_ms(),)

        return response

    def _process_event(self, event: ScheduledEvent) -> tuple[ExecutionResponse, ...]:
        if event.event_type is PaperEventType.PLACE_ARRIVAL:
            self._process_place_arrival(event)
            return ()
        if event.event_type is PaperEventType.ORDER_ACK:
            return (self._process_order_ack(event),)

        if event.event_type is PaperEventType.CANCEL_ARRIVAL:
            self._process_cancel_arrival(event)
            return ()
        if event.event_type is PaperEventType.CANCEL_EFFECTIVE:
            return (self._process_cancel_effective(event),)

        if event.event_type is PaperEventType.MARKET_TRADE:
            return self.process_aggressive_trade(event.trade)
        if event.event_type is PaperEventType.BOOK_UPDATE:
            self._book_state.apply_update(event.book_update, received_at_ms=self._clock.now_ms())
            self._sync_queues_with_book(event.book_update)
            return ()
        if event.event_type is PaperEventType.TOP_OF_BOOK_UPDATE:
            self._book_state.apply_top_of_book(event.top_of_book, received_at_ms=self._clock.now_ms())
            self._sync_queues_with_top(event.top_of_book)
            return ()

        raise ValueError("unsupported paper event type")

    def advance_to(self, target_ms: int) -> AdvanceResult:
        self._ensure_running()
        if type(target_ms) is not int or target_ms < self._clock.now_ms():
            raise ValueError("target_ms must be an integer greater than or equal to current_time_ms")

        try:
            return self._advance_to(target_ms)
        except Exception:
            self._failed = True
            raise

    def _check_causality(self, event: ScheduledEvent) -> None:
        if event.scheduled_at_ms < self._clock.now_ms():
            raise ValueError("causality violation: event scheduled before the current exchange time")

        key = (event.scheduled_at_ms, EVENT_PRIORITY[event.event_type])

        if event.event_type in MARKET_EVENTS and self._last_processed_key is not None and key < self._last_processed_key:
            raise ValueError("causality violation: market event queued after later events at the same exchange time were processed")

    def _advance_to(self, target_ms: int) -> AdvanceResult:
        processed_events: list[ScheduledEvent] = []
        execution_responses: list[ExecutionResponse] = []

        while True:
            next_event = self._event_queue.peek_next()

            if next_event is None or next_event.scheduled_at_ms > target_ms:
                self._clock.advance_to(target_ms)
                return AdvanceResult(final_time_ms=self._clock.now_ms(), processed_events=tuple(processed_events), execution_responses=tuple(execution_responses))

            self._check_causality(next_event)

            if next_event.event_type is PaperEventType.MARKET_TRADE:
                self._select_trade_target(next_event.trade)
                self._check_new_trade_id(next_event.trade)

            self._clock.advance_to(next_event.scheduled_at_ms)
            event = self._event_queue.pop_next()

            if event is None:
                raise RuntimeError("event queue became empty unexpectedly")

            responses = self._process_event(event)
            key = (event.scheduled_at_ms, EVENT_PRIORITY[event.event_type])
            self._last_processed_key = key if self._last_processed_key is None else max(self._last_processed_key, key)
            processed_events.append(event)
            execution_responses.extend(responses)

    def get_order(self, client_order_id: str) -> PaperOrder | None:
        return self._orders_by_client_id.get(client_order_id)

    def submit_cancel(self, client_order_id: str, arrival_latency_ms: int, effective_latency_ms: int) -> PaperOrder:
        self._ensure_running()

        order = self._orders_by_client_id.get(client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        # A cancel can reach a FILLED order (the fill report has not reached the
        # OMS yet): it travels like any cancel and is answered CANCEL_REJECTED
        # at CANCEL_EFFECTIVE, as in the fill-wins-cancel-race path.
        if order.status not in (PaperOrderStatus.RESTING, PaperOrderStatus.FILLED):
            raise ValueError("status must be RESTING")
        if order.status is PaperOrderStatus.FILLED and order.cancel_submitted_at_ms is not None:
            raise ValueError("cancel already submitted for this order")
        if type(arrival_latency_ms) is not int or arrival_latency_ms < 0:
            raise ValueError("arrival_latency_ms must be a non-negative integer")
        if type(effective_latency_ms) is not int or effective_latency_ms < 0 or effective_latency_ms < arrival_latency_ms:
            raise ValueError("effective_latency_ms must be a non-negative integer greater than or equal to arrival_latency_ms")

        now_ms = self._clock.now_ms()
        new_status = PaperOrderStatus.CANCEL_PENDING if order.status is PaperOrderStatus.RESTING else PaperOrderStatus.FILLED
        updated_order = replace(order, status=new_status, cancel_submitted_at_ms=now_ms)
        self._orders_by_client_id[client_order_id] = updated_order

        cancel_arrival_at_ms = now_ms + arrival_latency_ms
        cancel_effective_at_ms = now_ms + effective_latency_ms

        self._event_queue.schedule(scheduled_at_ms=cancel_arrival_at_ms, event_type=PaperEventType.CANCEL_ARRIVAL, client_order_id=client_order_id, current_time_ms=now_ms)
        self._event_queue.schedule(scheduled_at_ms=cancel_effective_at_ms, event_type=PaperEventType.CANCEL_EFFECTIVE, client_order_id=client_order_id, current_time_ms=now_ms)

        return updated_order

    def _process_cancel_arrival(self, event: ScheduledEvent) -> PaperOrder:
        order = self._orders_by_client_id.get(event.client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        if event.event_type is not PaperEventType.CANCEL_ARRIVAL:
            raise ValueError("event_type must be CANCEL_ARRIVAL")
        if order.status not in (PaperOrderStatus.CANCEL_PENDING, PaperOrderStatus.FILLED):
            raise ValueError("order status must be CANCEL_PENDING or FILLED")
        if self._clock.now_ms() != event.scheduled_at_ms:
            raise ValueError("CANCEL_ARRIVAL must be processed at its scheduled time")

        updated_order = replace(order, cancel_arrival_at_ms=self._clock.now_ms())
        self._orders_by_client_id[event.client_order_id] = updated_order

        return updated_order

    def _process_cancel_effective(self, event: ScheduledEvent) -> ExecutionResponse:
        order = self._orders_by_client_id.get(event.client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        if event.event_type is not PaperEventType.CANCEL_EFFECTIVE:
            raise ValueError("event_type must be CANCEL_EFFECTIVE")
        if self._clock.now_ms() != event.scheduled_at_ms:
            raise ValueError("CANCEL_EFFECTIVE must be processed at its scheduled time")
        if order.cancel_arrival_at_ms is None:
            raise ValueError("cancel must have arrived before becoming effective")
        if order.status is PaperOrderStatus.FILLED:
            return ExecutionResponse(response_type=ExecutionResponseType.CANCEL_REJECTED, client_order_id=event.client_order_id, exchange_order_id=order.exchange_order_id, processed_at_ms=self._clock.now_ms(), reason="order_already_filled")
        if order.status is not PaperOrderStatus.CANCEL_PENDING:
            raise ValueError("order status must be CANCEL_PENDING")
        
        updated_order = replace(order, status=PaperOrderStatus.REMOVED, cancel_effective_at_ms=self._clock.now_ms())
        self._orders_by_client_id[event.client_order_id] = updated_order

        return ExecutionResponse(response_type=ExecutionResponseType.CANCEL_CONFIRMED, client_order_id=event.client_order_id, exchange_order_id=updated_order.exchange_order_id, processed_at_ms=self._clock.now_ms())

    def _apply_fill(self, client_order_id: str, fill_quantity: float, exchange_timestamp_ms: int) -> ExecutionResponse:
        order = self._orders_by_client_id.get(client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")

        fill_price = order.price

        if order.status not in (PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING):
            raise ValueError("only RESTING or CANCEL_PENDING orders can receive fills")
        if not is_finite_number(fill_quantity) or fill_quantity <= 0:
            raise ValueError("fill_quantity must be finite and positive")

        remaining_quantity = _d(order.quantity) - _d(order.filled_quantity)

        if _d(fill_quantity) > remaining_quantity and not math.isclose(fill_quantity, float(remaining_quantity), rel_tol=1e-12, abs_tol=0.0):
            raise ValueError("fill_quantity cannot exceed remaining quantity")
        if type(exchange_timestamp_ms) is not int or exchange_timestamp_ms < 0:
            raise ValueError("exchange_timestamp_ms must be a non-negative integer")

        new_filled = _d(order.filled_quantity) + _d(fill_quantity)

        emitted_quantity = fill_quantity

        # Relative tolerance only: an absolute one would complete tiny orders
        # (1e-13) after tiny trades (1e-15). fill_completes is the rule the OMS uses.
        if fill_completes(new_filled, order.quantity) or math.isclose(float(new_filled), order.quantity, rel_tol=1e-12, abs_tol=0.0):
            # Snapped to FILLED: report exactly the quantity that completes the
            # order, so the OMS (Decimal sums) reaches FILLED too.
            new_filled_quantity = order.quantity
            new_status = PaperOrderStatus.FILLED
            emitted_quantity = float(remaining_quantity)
        else:
            new_filled_quantity = float(new_filled)
            new_status = order.status

        updated_order = replace(order, filled_quantity=new_filled_quantity, status=new_status)
        self._orders_by_client_id[client_order_id] = updated_order
        fill_id = self._next_fill_id_value()

        return ExecutionResponse(response_type=ExecutionResponseType.FILL_RECEIVED, client_order_id=client_order_id, exchange_order_id=updated_order.exchange_order_id, processed_at_ms=self._clock.now_ms(), exchange_timestamp_ms=exchange_timestamp_ms, fill_id=fill_id, fill_quantity=emitted_quantity, fill_price=fill_price)

    def _initialize_queue_ahead(self, client_order_id: str, queue_ahead_quantity: float) -> PaperOrder:
        order = self._orders_by_client_id.get(client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        if order.status is not PaperOrderStatus.RESTING:
            raise ValueError("queue ahead can only be initialized for a RESTING order")
        if not is_finite_number(queue_ahead_quantity) or queue_ahead_quantity < 0:
            raise ValueError("queue_ahead_quantity must be finite and non-negative")
        if order.queue_initialized:
            raise ValueError("queue ahead has already been initialized")

        updated_order = replace(order, queue_ahead_quantity=queue_ahead_quantity, queue_initialized=True)
        self._orders_by_client_id[client_order_id] = updated_order

        return updated_order

    def _apply_aggressive_trade_to_order(self, client_order_id: str, trade: AggressiveTradeEvent) -> ExecutionResponse | None:
        order = self._orders_by_client_id.get(client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")
        if not isinstance(trade, AggressiveTradeEvent):
            raise ValueError("trade must be an AggressiveTradeEvent")
        if order.status not in (PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING):
            raise ValueError("only RESTING or CANCEL_PENDING orders can interact with aggressive trades")
        if not order.queue_initialized:
            raise ValueError("cannot simulate fill before queue initialization")
        if trade.symbol != order.symbol:
            return None

        impacted_side = "BID" if trade.taker_side == "SELL" else "ASK"

        if order.side != impacted_side:
            return None
        if not same_price(trade.price, order.price):
            return None

        queue_ahead = _d(order.queue_ahead_quantity)
        trade_quantity = _d(trade.quantity)

        queue_consumed = min(queue_ahead, trade_quantity)
        new_queue_ahead = queue_ahead - queue_consumed
        remaining_trade_quantity = trade_quantity - queue_consumed

        updated_order = replace(order, queue_ahead_quantity=float(new_queue_ahead))
        self._orders_by_client_id[client_order_id] = updated_order

        if remaining_trade_quantity <= 0:
            return None

        remaining_order_quantity = _d(updated_order.quantity) - _d(updated_order.filled_quantity)
        fill_quantity = min(remaining_trade_quantity, remaining_order_quantity)

        if fill_quantity <= 0:
            return None

        return self._apply_fill(client_order_id=client_order_id, fill_quantity=float(fill_quantity), exchange_timestamp_ms=trade.exchange_timestamp_ms)

    def process_aggressive_trade(self, trade: AggressiveTradeEvent) -> tuple[ExecutionResponse, ...]:
        """Route one aggressive trade to our resting orders.

        A print at price P means every better level on the hit side was
        exhausted first: our orders strictly better than P (BID above / ASK
        below) are filled first, best price first, then the order exactly at P
        goes through its queue. The trade quantity is shared, never reused:
        only what our orders did not absorb is taken from the real book.

        Time: the clock must be at the trade's exchange time and no later event
        of that millisecond may have been processed (same rule as advance_to).
        An error here invalidates the run (fail-stop).
        """
        self._ensure_running()

        try:
            return self._process_aggressive_trade(trade)
        except Exception:
            self._failed = True
            raise

    def _process_aggressive_trade(self, trade: AggressiveTradeEvent) -> tuple[ExecutionResponse, ...]:
        if not isinstance(trade, AggressiveTradeEvent):
            raise ValueError("trade must be an AggressiveTradeEvent")
        if trade.exchange_timestamp_ms != self._clock.now_ms():
            raise ValueError("a trade must be processed at its exchange time: clock must equal exchange_timestamp_ms")

        key = (trade.exchange_timestamp_ms, EVENT_PRIORITY[PaperEventType.MARKET_TRADE])

        if self._last_processed_key is not None and key < self._last_processed_key:
            raise ValueError("causality violation: trade applied after later events at the same exchange time were processed")

        at_price_order = self._select_trade_target(trade)
        self._check_new_trade_id(trade)

        if trade.trade_id is not None:
            self._seen_trade_ids.add((trade.symbol, trade.trade_id))

        responses: list[ExecutionResponse] = []
        available = _d(trade.quantity)

        for order in self._select_crossed_orders(trade):
            if available <= 0:
                break

            response, used = self._apply_crossing_trade_to_order(order.client_order_id, trade, available)
            available -= used

            if response is not None:
                responses.append(response)

        book_volume = available

        if at_price_order is not None and available > 0 and not at_price_order.queue_initialized:
            self._unmodeled.append(UnmodeledFillOpportunity(client_order_id=at_price_order.client_order_id, trade=trade, available_quantity=float(available), reason="unknown_queue"))
        elif at_price_order is not None and available > 0:
            remaining_trade = trade if available == _d(trade.quantity) else replace(trade, quantity=float(available))
            response = self._apply_aggressive_trade_to_order(client_order_id=at_price_order.client_order_id, trade=remaining_trade)

            if response is not None:
                responses.append(response)
                book_volume -= _d(response.fill_quantity)

        self._book_state.record_trade(trade, at_price_quantity=book_volume)
        self._last_processed_key = key if self._last_processed_key is None else max(self._last_processed_key, key)

        return tuple(responses)

    def _check_new_trade_id(self, trade: AggressiveTradeEvent) -> None:
        if trade.trade_id is not None and (trade.symbol, trade.trade_id) in self._seen_trade_ids:
            raise ValueError("duplicate trade_id: each trade must be delivered exactly once")

    def _select_crossed_orders(self, trade: AggressiveTradeEvent) -> list[PaperOrder]:
        impacted_side = "BID" if trade.taker_side == "SELL" else "ASK"

        def is_crossed(order: PaperOrder) -> bool:
            if same_price(order.price, trade.price):
                return False
            return order.price > trade.price if impacted_side == "BID" else order.price < trade.price

        crossed = [
            order for order in self._orders_by_client_id.values()
            if order.status in ACTIVE_STATUSES
            and order.symbol == trade.symbol
            and order.side == impacted_side
            and is_crossed(order)
        ]

        price_priority = (lambda order: -order.price) if impacted_side == "BID" else (lambda order: order.price)
        crossed.sort(key=lambda order: (price_priority(order), order.arrival_at_ms, order.client_order_id))

        return crossed

    def _apply_crossing_trade_to_order(self, client_order_id: str, trade: AggressiveTradeEvent, available: Decimal) -> tuple[ExecutionResponse | None, Decimal]:
        order = self._orders_by_client_id[client_order_id]

        # The trade went through our price: nothing can be ahead of us any more,
        # even if the queue was never initialized.
        updated_order = replace(order, queue_ahead_quantity=0.0, queue_initialized=True)
        self._orders_by_client_id[client_order_id] = updated_order

        fill_quantity = min(available, _d(updated_order.quantity) - _d(updated_order.filled_quantity))

        if fill_quantity <= 0:
            return None, Decimal(0)

        response = self._apply_fill(client_order_id=client_order_id, fill_quantity=float(fill_quantity), exchange_timestamp_ms=trade.exchange_timestamp_ms)

        return response, fill_quantity

    def _select_trade_target(self, trade: AggressiveTradeEvent) -> PaperOrder | None:
        if not isinstance(trade, AggressiveTradeEvent):
            raise ValueError("trade must be an AggressiveTradeEvent")

        impacted_side = "BID" if trade.taker_side == "SELL" else "ASK"
        matching_orders = [
        order for order in self._orders_by_client_id.values()
        if order.status in (PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING)
        and order.symbol == trade.symbol
        and order.side == impacted_side
        and same_price(order.price, trade.price)
        ]

        if len(matching_orders) > 1:
            raise ValueError("multiple active orders at the same price require a shared queue model")
        if not matching_orders:
            return None

        order = matching_orders[0]

        # An order with unknown queue is returned too: process_aggressive_trade
        # records the trade as an unmodeled fill opportunity instead of failing.
        return order














        