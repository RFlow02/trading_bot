from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue, EVENT_PRIORITY
from paper_execution.paper_files.paper_models import (
    MakerArrivalAssessment,
    MakerArrivalStatus,
    PaperOrder,
    PaperOrderStatus,
    PlaceArrivalPolicy,
    PaperEventType,
    ScheduledEvent,
    AggressiveTradeEvent,
    BookLevelUpdate,
    TopOfBookUpdate,
    same_price,
)
from common.quantities import add_quantities, fill_completes, quantity_to_float

from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)

from paper_execution.paper_files.book_state import PaperBookState
from oms.oms_files.observed_containers import ObservedDict, ObservedList

from dataclasses import replace, dataclass
from enum import Enum
from common.numbers import is_finite_number
from decimal import Decimal, localcontext


ACTIVE_STATUSES = (PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING)
POST_ONLY_REJECT_REASON = "post_only_would_cross"


class LevelKnowledge(Enum):
    LEVEL = "LEVEL"        # size known from a fresh level update
    EMPTY = "EMPTY"        # strictly inside a fresh, uncontradicted spread
    UNKNOWN = "UNKNOWN"    # no reliable information, or ambiguous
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

    Quantities: amount_steps must contain each symbol's OMS
    ExecutionConstraints.amount_step. Inputs and derived quantities must stay
    on that grid. If the public float representation cannot preserve an exact
    Decimal result, processing fails explicitly instead of rounding a fill.

    Failure: any error inside advance_to leaves a partially processed batch
    whose responses were not delivered, so the run is invalid: the exchange
    refuses every further advance_to (fail-stop, no partial recovery).

    Arrival: every PLACE arrival is assessed against the book known at that
    exchange time (maker_arrival_assessments). place_arrival_policy decides
    whether a crossing arrival rests (HISTORICAL_REST, default, frozen
    evidence) or is rejected and reported at its ACK time
    (MAKER_ONLY_REJECT_CROSSED).
    """

    # G2 observation state is derived bookkeeping, kept out of vars(exchange).
    __slots__ = ("_g2_changed_order_ids", "_g2_ledgers_intact", "_g2_observed", "_lr_evidence_previous",
                 "_lr_next_rank", "_lr_response_base", "_lr_maker_base", "_lr_unmodeled_base",
                 "_lr_durable_trade_seen", "__dict__", "__weakref__")

    def __init__(self, clock: SimulatedClock, event_queue: EventQueue, max_book_age_ms: int = 1000, amount_steps: dict[str, float] | None = None, execution_session_id: str | None = None, *, place_arrival_policy: PlaceArrivalPolicy = PlaceArrivalPolicy.HISTORICAL_REST) -> None:
        if not isinstance(clock, SimulatedClock):
            raise ValueError("clock must be a SimulatedClock")
        if not isinstance(event_queue, EventQueue):
            raise ValueError("event_queue must be an EventQueue")
        if type(max_book_age_ms) is not int or max_book_age_ms < 0:
            raise ValueError("max_book_age_ms must be a non-negative integer")
        if execution_session_id is not None:
            if type(execution_session_id) is not str or not execution_session_id or execution_session_id != execution_session_id.strip():
                raise ValueError("execution_session_id must be None or a non-empty string without surrounding whitespace")
        if not isinstance(place_arrival_policy, PlaceArrivalPolicy):
            raise ValueError("place_arrival_policy must be a PlaceArrivalPolicy")
        self._place_arrival_policy = place_arrival_policy
        # G2 observation only: which retained orders changed, and whether the
        # response/assessment ledgers stayed append-only. Never consulted by matching.
        self._g2_changed_order_ids: set[str] = set()
        # Long-run diagnostics V3 (opt-in, observation only): each order's value
        # before its first write since the last drain. None while disabled.
        self._lr_evidence_previous: dict[str, PaperOrder | None] | None = None
        # Long-run v4 bounded retention: insertion rank counter (equal to the retained
        # count while nothing is evicted) and absolute bases of the discarded ledger prefixes.
        self._lr_next_rank = 0
        self._lr_response_base = self._lr_maker_base = self._lr_unmodeled_base = 0
        # Long-run v4 (D-LR-6): durable lookup of trade IDs already journaled. While set,
        # _seen_trade_ids keeps only the IDs not yet confirmed durable. None keeps every ID.
        self._lr_durable_trade_seen = None
        self._g2_ledgers_intact = True
        self._maker_arrivals: list[MakerArrivalAssessment] = ObservedList(self._g2_ledger_mutated, allow_append=True)
        
        self._max_book_age_ms = max_book_age_ms

        # The caller must copy amount_step from each symbol's OMS
        # ExecutionConstraints. There is no unconstrained/legacy venue mode.
        if type(amount_steps) is not dict or not amount_steps:
            raise ValueError("amount_steps is required for every traded symbol")
        self._amount_steps: dict[str, Decimal] = {}
        for symbol, step in amount_steps.items():
            if type(symbol) is not str or not symbol or symbol != symbol.strip() or not is_finite_number(step) or step <= 0:
                raise ValueError("amount_steps must map symbols to finite positive steps")
            self._amount_steps[symbol] = _d(step)
        self._clock = clock
        self._event_queue = event_queue
        self._book_state = PaperBookState()
        self._orders_by_client_id: dict[str, PaperOrder] = ObservedDict(self._g2_changed_order_ids.add)
        self._active_order_ids: set[str] = set()
        self._order_rank: dict[str, int] = {}

        self._next_exchange_order_id = 1
        self._next_fill_id = 1
        self._execution_session_id = execution_session_id
        self._unmodeled: list[UnmodeledFillOpportunity] = []
        self._seen_trade_ids: set[tuple[str, str]] = set()  # trade ids are unique per symbol
        self._last_processed_key: tuple[int, int] | None = None
        self._failed = False
        self._execution_responses: list[ExecutionResponse] = ObservedList(self._g2_ledger_mutated, allow_append=True)
        self._g2_observed = (self._orders_by_client_id, self._execution_responses, self._maker_arrivals)
        self._response_recording_incomplete = False
        # client_order_id -> exchange ms of the top of book that emptied its queue
        self._empty_from_top_ms: dict[str, int] = {}

    def _g2_ledger_mutated(self) -> None:
        self._g2_ledgers_intact = False

    def reconciliation_changes(self) -> tuple[frozenset[str], bool]:
        """G2 incremental reconciliation (single consumer, observation only).

        Returns the client IDs whose retained order changed since the previous
        call, and whether every retained container is the original observed
        object and the response/assessment ledgers were only appended to.
        """
        changed = frozenset(self._g2_changed_order_ids)
        self._g2_changed_order_ids.clear()
        intact = self._g2_ledgers_intact and all(a is b for a, b in zip(self._g2_observed, (
            self._orders_by_client_id, self._execution_responses, self._maker_arrivals)))
        return changed, intact

    def enable_evidence_tracking(self) -> None:
        """Opt in to diagnostics V3 change tracking, once, before any order exists."""
        if self._lr_evidence_previous is not None or self._orders_by_client_id:
            raise ValueError("evidence tracking must be enabled once, before any order")
        self._lr_evidence_previous = {}

    def drain_evidence_changes(self) -> dict[str, tuple[PaperOrder | None, PaperOrder]]:
        """{client ID: (value before its first write since the last drain, current value)}.

        Single consumer (diagnostics V3), observation only; never consulted by matching.
        Every order write goes through _retain_order, so unchanged orders are absent.
        """
        if self._lr_evidence_previous is None:
            raise ValueError("evidence tracking is not enabled")
        previous, self._lr_evidence_previous = self._lr_evidence_previous, {}
        changes = {}
        for key, value in previous.items():
            current = self._orders_by_client_id.get(key)
            if current is None:
                raise ValueError("evidence change refers to an order no longer retained")
            changes[key] = (value, current)
        return changes

    def unmodeled_count(self) -> int:
        return self._lr_unmodeled_base + len(self._unmodeled)

    def unmodeled_from(self, start: int) -> tuple[UnmodeledFillOpportunity, ...]:
        """Opportunities at positions >= start, in recording order."""
        return tuple(self._unmodeled[self._from(start, self._lr_unmodeled_base):])

    @staticmethod
    def _from(start, base):
        if type(start) is not int or start < base:
            raise ValueError(f"ledger positions before {base} are not retained (bounded v4 Paper)")
        return start - base

    def _require_complete(self) -> None:
        if self._lr_response_base or self._lr_maker_base or self._lr_unmodeled_base:
            raise ValueError("Paper ledgers are bounded (v4); the journal holds their history")

    def retained_execution_responses(self) -> tuple[ExecutionResponse, ...]:
        """Responses still retained (all of them unless a v4 session bounded the ledger)."""
        return tuple(self._execution_responses)

    def retained_unmodeled(self) -> tuple[UnmodeledFillOpportunity, ...]:
        return tuple(self._unmodeled)

    def discard_unmodeled_before(self, position: int) -> None:
        """Long-run v4: forget opportunities already recorded by the diagnostics."""
        count = self._from(position, self._lr_unmodeled_base)
        if position > self.unmodeled_count():
            raise ValueError("discard position beyond the recorded opportunities")
        del self._unmodeled[:count]
        self._lr_unmodeled_base = position

    def bound_trade_ids(self, durable_seen) -> None:
        """Long-run v4 (D-LR-6): delegate the history of seen trade IDs to a durable lookup.

        durable_seen(symbol, trade_id) answers whether the ID is already journaled.
        Deduplication stays exact: every seen ID is either still retained here or
        durable, so the same deliveries are rejected with the same error. Set once,
        before any trade.
        """
        if not callable(durable_seen) or self._lr_durable_trade_seen is not None or self._seen_trade_ids:
            raise ValueError("the durable trade ID lookup must be set once, before any trade")
        self._lr_durable_trade_seen = durable_seen

    def settle_trade_ids(self, events) -> None:
        """Long-run v4 (D-LR-6): forget the trade IDs of processed events, once durable."""
        if self._lr_durable_trade_seen is None:
            raise ValueError("trade IDs are not bounded")
        for event in events:
            trade = event.trade
            if trade is not None and trade.trade_id is not None:
                if not self._lr_durable_trade_seen(trade.symbol, trade.trade_id):
                    raise ValueError("a trade ID can be forgotten only once it is durable")
                self._seen_trade_ids.discard((trade.symbol, trade.trade_id))

    def evict_settled(self, client_ids, *, responses_before: int, makers_before: int) -> None:
        """Long-run v4: physically forget settled terminal orders and consumed ledger prefixes.

        Only terminal orders without pending events may leave; matching never reads
        them (it iterates the active index). The response/assessment ledgers are cut
        at positions their single consumer (reconciliation) has already ingested. A
        sanctioned cut is not a ledger mutation; the journal holds every response.
        """
        pending = {event.client_order_id for event in self._event_queue.pending_events()}
        for key in client_ids:
            order = self._orders_by_client_id.get(key)
            if order is None or order.status not in (PaperOrderStatus.FILLED, PaperOrderStatus.REMOVED,
                                                     PaperOrderStatus.REJECTED) or key in pending or (
                    self._lr_evidence_previous is not None and key in self._lr_evidence_previous):
                raise ValueError("only a settled terminal Paper order without pending events can be evicted")
        for key in client_ids:
            dict.__delitem__(self._orders_by_client_id, key)  # not an order change: the value is durable
            self._g2_changed_order_ids.discard(key)
            del self._order_rank[key]
            self._empty_from_top_ms.pop(key, None)
        for ledger, base_name, position in ((self._execution_responses, "_lr_response_base", responses_before),
                                            (self._maker_arrivals, "_lr_maker_base", makers_before)):
            base = getattr(self, base_name)
            count = self._from(position, base)
            if count > len(ledger):
                raise ValueError("discard position beyond the ledger")
            list.__delitem__(ledger, slice(0, count))
            setattr(self, base_name, position)

    def retained_order_count(self) -> int:
        return len(self._orders_by_client_id)

    def execution_response_count(self) -> int:
        return self._lr_response_base + len(self._execution_responses)

    def execution_responses_from(self, start: int) -> tuple[ExecutionResponse, ...]:
        """Generated responses at positions >= start, in generation order."""
        return tuple(self._execution_responses[self._from(start, self._lr_response_base):])

    def maker_arrival_count(self) -> int:
        return self._lr_maker_base + len(self._maker_arrivals)

    def maker_arrival_assessments_from(self, start: int) -> tuple[MakerArrivalAssessment, ...]:
        return tuple(self._maker_arrivals[self._from(start, self._lr_maker_base):])

    @property
    def place_arrival_policy(self) -> PlaceArrivalPolicy:
        return self._place_arrival_policy

    def _retain_order(self, order):
        """Keep all evidence; index only orders that market events can affect."""
        key = order.client_order_id
        if self._lr_evidence_previous is not None and key not in self._lr_evidence_previous:
            self._lr_evidence_previous[key] = self._orders_by_client_id.get(key)
        if key not in self._orders_by_client_id:
            self._order_rank[key] = self._lr_next_rank
            self._lr_next_rank += 1
        self._orders_by_client_id[key] = order
        if order.status in ACTIVE_STATUSES:
            self._active_order_ids.add(key)
        else:
            self._active_order_ids.discard(key)

    def _market_orders(self):
        # Retain the old dictionary insertion order, including arrivals whose
        # latency reverses their activation order. The DTOs remain authoritative
        # in the retained map, and terminal orders are never removed from it.
        return [self._orders_by_client_id[key] for key in sorted(self._active_order_ids, key=self._order_rank.__getitem__)]

    def maker_arrival_assessments(self) -> tuple[MakerArrivalAssessment, ...]:
        """Every PLACE arrival assessment, in processing order (observation only)."""
        self._require_complete()
        return tuple(self._maker_arrivals)

    @property
    def execution_session_id(self) -> str | None:
        """Return the original execution identity; None remains unknown."""
        return self._execution_session_id

    def orders_snapshot(self) -> tuple[PaperOrder, ...]:
        """All retained frozen orders, in deterministic client-ID order."""
        return tuple(self._orders_by_client_id[key] for key in sorted(self._orders_by_client_id))

    def execution_responses_snapshot(self) -> tuple[ExecutionResponse, ...]:
        """Original responses in generation order, including undelivered ones.

        Memory only; consult execution_evidence_complete separately. A partial
        response mutation/recording cannot attest missing responses' absence.
        Read under caller-owned serial access, including after fail-stop.
        """
        self._require_complete()
        return tuple(self._execution_responses)

    @property
    def execution_evidence_complete(self) -> bool:
        """Whether no response-producing mutation is left without confirmation.

        This describes the in-memory response ledger, not full Paper state,
        successful advancement, persistence, delivery or restart permission.
        """
        return not self._response_recording_incomplete

    def _begin_execution_response(self) -> None:
        if self._response_recording_incomplete:
            raise RuntimeError("Paper execution response recording is incomplete")
        self._response_recording_incomplete = True

    def _record_execution_response(self, response: ExecutionResponse) -> ExecutionResponse:
        self._execution_responses.append(response)
        self._response_recording_incomplete = False
        return response

    @property
    def failed(self) -> bool:
        return self._failed

    @property
    def event_queue(self) -> EventQueue:
        """Return the event queue owned by this exchange."""
        return self._event_queue

    @property
    def current_time_ms(self) -> int:
        """Return the current Paper exchange time in milliseconds."""
        return self._clock.now_ms()

    def validate_amount_step(self, symbol: str, amount_step: float) -> None:
        """Read-only exact provenance check using the construction-time grid representation."""
        if type(symbol) is not str or not symbol or symbol != symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")
        step = self._amount_steps.get(symbol)
        if step is None:
            raise ValueError(f"amount_step is not configured for {symbol}")
        if not is_finite_number(amount_step) or amount_step <= 0:
            raise ValueError("amount_step must be finite and positive")
        if _d(amount_step) != step:
            raise ValueError(f"amount_step for {symbol} must match Paper configured amount_step {step}")

    def invalidate_run(self) -> None:
        """Fail-stop this run after partial routing; preserve all existing state."""
        self._failed = True

    def _check_on_grid(self, symbol: str, quantity: float, what: str) -> None:
        step = self._amount_steps.get(symbol)

        if step is None:
            raise ValueError(f"amount_step is not configured for {symbol}")
        if not is_finite_number(quantity) or quantity < 0:
            raise ValueError(f"{what} must be finite and non-negative")

        exact = _d(quantity)

        with localcontext() as context:
            context.prec = max(28, exact.adjusted() - step.as_tuple().exponent + 2)
            off_grid = exact % step != 0
        if off_grid:
            raise ValueError(f"{what} {quantity} is not a multiple of amount_step {step} for {symbol}")
        if len(exact.normalize().as_tuple().digits) > 15:
            raise ValueError(f"{what} {quantity} exceeds the Paper quantity limit of 15 significant digits")

    def _quantity_float(self, symbol: str, quantity: Decimal, what: str) -> float:
        value = quantity_to_float(quantity)
        self._check_on_grid(symbol, value, what)
        return value

    def _ensure_running(self) -> None:
        if self._failed:
            raise RuntimeError("PaperExchange stopped after an error: this run is invalid")

    def unmodeled_fill_opportunities(self) -> tuple[UnmodeledFillOpportunity, ...]:
        self._require_complete()
        return tuple(self._unmodeled)

    def submit_place(self, client_order_id: str,  symbol: str,  side: str,  price: float,  quantity: float,  arrival_latency_ms: int,  ack_latency_ms: int,) -> PaperOrder:
        self._ensure_running()

        if client_order_id in self._orders_by_client_id:
            raise ValueError("client_order_id already exists")

        self._check_on_grid(symbol, quantity, "order quantity")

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
        self._retain_order(order)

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
        if self._execution_session_id is None:
            fill_id = f"paper-fill-{self._next_fill_id:08d}"
        else:
            fill_id = (f"paper:{self._execution_session_id}:" f"fill-{self._next_fill_id:08d}")
        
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

        now_ms = self._clock.now_ms()
        assessment = self._assess_maker_arrival(order, now_ms)
        self._maker_arrivals.append(assessment)
        if assessment.rejected:
            # Post-only: refused at arrival, so it never rests, queues or fills.
            # The report reaches the OMS at the ACK time (_process_order_ack).
            rejected_order = replace(order, status=PaperOrderStatus.REJECTED, arrival_at_ms=now_ms)
            self._retain_order(rejected_order)
            return rejected_order

        knowledge, displayed = self._level_knowledge(order, now_ms)

        queue_ahead_quantity = 0.0
        queue_initialized = knowledge is not LevelKnowledge.UNKNOWN

        if knowledge is LevelKnowledge.LEVEL:
            # Trades at (or through) this level after the snapshot already
            # consumed part of what the snapshot displays.
            traded = self._book_state.get_traded_since_update(order.symbol, order.side, order.price)
            queue_ahead_quantity = self._quantity_float(order.symbol, max(Decimal(0), add_quantities(displayed, traded.copy_negate())), "queue quantity")

        updated_order = replace(order, status=PaperOrderStatus.RESTING, exchange_order_id=self._next_exchange_id(), arrival_at_ms=now_ms, queue_ahead_quantity=queue_ahead_quantity, queue_initialized=queue_initialized)
        self._retain_order(updated_order)

        if knowledge is LevelKnowledge.EMPTY:
            self._empty_from_top_ms[order.client_order_id] = self._book_state.get_top_of_book(order.symbol).exchange_timestamp_ms

        return updated_order

    # --- maker passivity at arrival -------------------------------------------------
    #
    # Evidence is only what Paper knows at the arrival's exchange time: market
    # events of the same millisecond are processed first (EVENT_PRIORITY).
    # The most recent information wins; same-ms contradictions are ambiguous.

    def _assess_maker_arrival(self, order: PaperOrder, now_ms: int) -> MakerArrivalAssessment:
        top = self._fresh_top_of_book(order.symbol, now_ms)
        if top is None:
            status = MakerArrivalStatus.UNVERIFIABLE
            reason = "TOP_UNAVAILABLE" if self._book_state.get_top_of_book(order.symbol) is None else "TOP_STALE"
        else:
            status, reason = self._maker_arrival_evidence(order, top)
        return MakerArrivalAssessment(
            client_order_id=order.client_order_id, symbol=order.symbol, side=order.side, price=order.price,
            arrival_at_ms=now_ms, policy=self._place_arrival_policy, status=status, reason=reason,
            top_best_bid=None if top is None else top.best_bid, top_best_ask=None if top is None else top.best_ask,
            top_exchange_ms=None if top is None else top.exchange_timestamp_ms,
            rejected=(status is MakerArrivalStatus.CROSSED
                      and self._place_arrival_policy is PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED),
        )

    def _maker_arrival_evidence(self, order: PaperOrder, top: TopOfBookUpdate) -> tuple[MakerArrivalStatus, str]:
        opposite = "ASK" if order.side == "BID" else "BID"
        touch = top.best_ask if order.side == "BID" else top.best_bid

        def takeable(level: BookLevelUpdate) -> bool:
            # Opposite-side liquidity at or through our price would match us.
            if level.side != opposite:
                return False
            if same_price(level.price, order.price):
                return True
            return level.price < order.price if order.side == "BID" else level.price > order.price

        levels = [level for level in self._book_state.levels(order.symbol) if takeable(level)]
        newer = [level for level in levels if level.exchange_timestamp_ms > top.exchange_timestamp_ms]
        crosses = self._crosses(order, top)

        if any(level.displayed_quantity > 0 for level in newer):
            if not crosses:
                return MakerArrivalStatus.CROSSED, "NEWER_OPPOSITE_LEVEL"
        elif crosses and any(same_price(level.price, touch) for level in newer):
            # The crossing touch was emptied after the top; deeper liquidity is unknown.
            return MakerArrivalStatus.UNVERIFIABLE, "CROSSING_TOP_LEVEL_REMOVED_AFTER_TOP"
        if crosses:
            return MakerArrivalStatus.CROSSED, "FRESH_TOP_LOCKED" if same_price(order.price, touch) else "FRESH_TOP_CROSSED"
        if any(level.displayed_quantity > 0 and level.exchange_timestamp_ms == top.exchange_timestamp_ms for level in levels):
            return MakerArrivalStatus.UNVERIFIABLE, "SAME_MS_OPPOSITE_LEVEL_CONFLICT"
        return MakerArrivalStatus.PASSIVE, "FRESH_TOP_PASSIVE"

    # --- what we know about the level at our price --------------------------------
    #
    # One rule for new arrivals and resting orders: the most recent information
    # wins; a top of book that places our price strictly inside the spread proves
    # the level empty, unless a level at least as recent (same exchange ms
    # included: ambiguous) contradicts it; a top our order crosses makes the
    # level unknown. Ambiguity is always UNKNOWN, never an empty queue.

    def _fresh_level(self, order: PaperOrder, now_ms: int) -> BookLevelUpdate | None:
        level = self._book_state.get_level(order.symbol, order.side, order.price)
        received_at_ms = self._book_state.get_received_at_ms(order.symbol, order.side, order.price)

        if level is None or received_at_ms is None or not 0 <= now_ms - received_at_ms <= self._max_book_age_ms:
            return None

        return level

    def _level_knowledge(self, order: PaperOrder, now_ms: int) -> tuple["LevelKnowledge", Decimal | None]:
        level = self._fresh_level(order, now_ms)
        top = self._fresh_top_of_book(order.symbol, now_ms)

        if top is not None and (level is None or top.exchange_timestamp_ms >= level.exchange_timestamp_ms):
            if self._crosses(order, top):
                return LevelKnowledge.UNKNOWN, None
            if self._strictly_inside_spread(order.price, top.best_bid, top.best_ask):
                if self._level_contradicts_empty(order, top):
                    return LevelKnowledge.UNKNOWN, None
                return LevelKnowledge.EMPTY, None
            # at or behind the best price: the top says nothing about the level size

        if level is None:
            return LevelKnowledge.UNKNOWN, None

        return LevelKnowledge.LEVEL, _d(level.displayed_quantity)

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

    @staticmethod
    def _level_contradicts_order_price(order: PaperOrder, level: BookLevelUpdate) -> bool:
        """Liquidity at or better than our price on our side, or at/through our
        price on the other side, means our level is not strictly inside the spread."""
        if level.displayed_quantity <= 0:
            return False

        at_price = same_price(level.price, order.price)
        level_is_higher = at_price or level.price > order.price
        level_is_lower = at_price or level.price < order.price

        if order.side == "BID":
            return (level.side == "BID" and level_is_higher) or (level.side == "ASK" and level_is_lower)
        return (level.side == "ASK" and level_is_lower) or (level.side == "BID" and level_is_higher)

    def _level_contradicts_empty(self, order: PaperOrder, top: TopOfBookUpdate) -> bool:
        """A level at least as recent as the top (same ms included) that
        contradicts it makes the empty-level inference ambiguous."""
        return any(
            level.exchange_timestamp_ms >= top.exchange_timestamp_ms and self._level_contradicts_order_price(order, level)
            for level in self._book_state.levels(order.symbol)
        )

    def _set_queue_unknown(self, client_order_id: str, order: PaperOrder) -> None:
        self._retain_order(replace(order, queue_ahead_quantity=0.0, queue_initialized=False))
        self._empty_from_top_ms.pop(client_order_id, None)

    def _sync_queues_with_top(self, top: TopOfBookUpdate) -> None:
        """Apply the arrival knowledge rule without erasing established FIFO queues."""
        for order in self._market_orders():
            client_order_id = order.client_order_id
            if order.status not in ACTIVE_STATUSES or order.symbol != top.symbol:
                continue

            knowledge, displayed = self._level_knowledge(order, self._clock.now_ms())
            if knowledge is LevelKnowledge.UNKNOWN:
                if self._crosses(order, top) or self._strictly_inside_spread(order.price, top.best_bid, top.best_ask):
                    self._set_queue_unknown(client_order_id, order)
            elif knowledge is LevelKnowledge.EMPTY:
                self._retain_order(replace(order, queue_ahead_quantity=0.0, queue_initialized=True))
                self._empty_from_top_ms[client_order_id] = top.exchange_timestamp_ms
            elif not order.queue_initialized and displayed == 0:
                # Zero external size proves nobody can be ahead. A positive
                # snapshot alone cannot reconstruct an unknown FIFO position.
                self._retain_order(replace(order, queue_ahead_quantity=0.0, queue_initialized=True))

    def _sync_queues_with_book(self, update: BookLevelUpdate) -> None:
        """Reduce known queues; recover unknown queues only from proven emptiness.

        Same-time contradictory TOP/LEVEL data is ambiguous in either insertion
        order. Later activity at another price preserves an established queue.
        """
        for order in self._market_orders():
            client_order_id = order.client_order_id
            if order.status not in ACTIVE_STATUSES or order.symbol != update.symbol:
                continue

            if self._empty_from_top_ms.get(client_order_id) == update.exchange_timestamp_ms and self._level_contradicts_order_price(order, update):
                self._set_queue_unknown(client_order_id, order)
                continue

            if order.side != update.side or not same_price(order.price, update.price):
                continue
            knowledge, displayed = self._level_knowledge(order, self._clock.now_ms())
            if knowledge is LevelKnowledge.UNKNOWN:
                self._set_queue_unknown(client_order_id, order)
                continue
            if not order.queue_initialized:
                if knowledge is LevelKnowledge.EMPTY or displayed == 0:
                    self._retain_order(replace(order, queue_ahead_quantity=0.0, queue_initialized=True))
                continue
            if knowledge is LevelKnowledge.LEVEL and displayed < _d(order.queue_ahead_quantity):
                self._retain_order(replace(order, queue_ahead_quantity=self._quantity_float(order.symbol, displayed, "queue quantity")))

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
        if order.status is PaperOrderStatus.REJECTED:
            # The arrival-time refusal reaches us when the ACK would have.
            rejected_order = replace(order, acknowledged_at_ms=self._clock.now_ms())
            self._begin_execution_response()
            self._retain_order(rejected_order)
            response = ExecutionResponse(response_type=ExecutionResponseType.ORDER_REJECTED, client_order_id=event.client_order_id, exchange_order_id=None, processed_at_ms=self._clock.now_ms(), reason=POST_ONLY_REJECT_REASON)
            return self._record_execution_response(response)

        

        updated_order = replace(order, acknowledged_at_ms=self._clock.now_ms())
        self._begin_execution_response()
        self._retain_order(updated_order)
        response = ExecutionResponse(response_type=ExecutionResponseType.ORDER_ACCEPTED, client_order_id=event.client_order_id, exchange_order_id=updated_order.exchange_order_id, processed_at_ms=self._clock.now_ms(),)

        return self._record_execution_response(response)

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

    def advance_to(self, target_ms: int, *, on_event=None) -> AdvanceResult:
        """Advance the existing matcher; optionally observe each processed event.

        on_event(event, responses) runs synchronously after owner mutation, once
        per event, including empty response tuples. It is an observation hook,
        not permission to mutate/re-enter Paper. Exceptions invalidate the run
        through the ordinary fail-stop boundary. None preserves the old path.
        """
        self._ensure_running()
        if on_event is not None and not callable(on_event):
            raise ValueError("on_event must be callable or None")
        if type(target_ms) is not int or target_ms < self._clock.now_ms():
            raise ValueError("target_ms must be an integer greater than or equal to current_time_ms")

        try:
            return self._advance_to(target_ms, on_event=on_event)
        except BaseException:
            self._failed = True
            raise

    def _check_causality(self, event: ScheduledEvent) -> None:
        if event.scheduled_at_ms < self._clock.now_ms():
            raise ValueError("causality violation: event scheduled before the current exchange time")

        key = (event.scheduled_at_ms, EVENT_PRIORITY[event.event_type])

        if event.event_type in MARKET_EVENTS and self._last_processed_key is not None and key < self._last_processed_key:
            raise ValueError("causality violation: market event queued after later events at the same exchange time were processed")

    def _advance_to(self, target_ms: int, *, on_event=None) -> AdvanceResult:
        processed_events: list[ScheduledEvent] = []
        execution_responses: list[ExecutionResponse] = []

        while True:
            next_event = self._event_queue.peek_next()

            if next_event is None or next_event.scheduled_at_ms > target_ms:
                self._clock.advance_to(target_ms)
                return AdvanceResult(final_time_ms=self._clock.now_ms(), processed_events=tuple(processed_events), execution_responses=tuple(execution_responses))

            self._check_causality(next_event)

            if next_event.event_type is PaperEventType.MARKET_TRADE:
                self._check_on_grid(next_event.trade.symbol, next_event.trade.quantity, "trade quantity")
                self._select_trade_target(next_event.trade)
                self._check_new_trade_id(next_event.trade)
            if next_event.event_type is PaperEventType.BOOK_UPDATE:
                self._check_on_grid(next_event.book_update.symbol, next_event.book_update.displayed_quantity, "displayed quantity")
            if next_event.event_type is PaperEventType.TOP_OF_BOOK_UPDATE:
                self._check_on_grid(next_event.top_of_book.symbol, 0.0, "top of book symbol")

            self._clock.advance_to(next_event.scheduled_at_ms)
            event = self._event_queue.pop_next()

            if event is None:
                raise RuntimeError("event queue became empty unexpectedly")

            responses = self._process_event(event)
            key = (event.scheduled_at_ms, EVENT_PRIORITY[event.event_type])
            self._last_processed_key = key if self._last_processed_key is None else max(self._last_processed_key, key)
            processed_events.append(event)
            execution_responses.extend(responses)
            if on_event is not None:
                # Observe exact event/response attribution after owner mutation.
                # Exceptions use the same advance_to fail-stop boundary.
                on_event(event, responses)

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
        self._retain_order(updated_order)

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
        self._retain_order(updated_order)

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
            self._begin_execution_response()
            response = ExecutionResponse(response_type=ExecutionResponseType.CANCEL_REJECTED, client_order_id=event.client_order_id, exchange_order_id=order.exchange_order_id, processed_at_ms=self._clock.now_ms(), reason="order_already_filled")
            return self._record_execution_response(response)
        if order.status is not PaperOrderStatus.CANCEL_PENDING:
            raise ValueError("order status must be CANCEL_PENDING")
        
        updated_order = replace(order, status=PaperOrderStatus.REMOVED, cancel_effective_at_ms=self._clock.now_ms())
        self._begin_execution_response()
        self._retain_order(updated_order)

        response = ExecutionResponse(response_type=ExecutionResponseType.CANCEL_CONFIRMED, client_order_id=event.client_order_id, exchange_order_id=updated_order.exchange_order_id, processed_at_ms=self._clock.now_ms())
        return self._record_execution_response(response)

    def _apply_fill(self, client_order_id: str, fill_quantity: float, exchange_timestamp_ms: int) -> ExecutionResponse:
        order = self._orders_by_client_id.get(client_order_id)

        if order is None:
            raise ValueError("client_order_id does not exist in PaperExchange")

        fill_price = order.price

        if order.status not in (PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING):
            raise ValueError("only RESTING or CANCEL_PENDING orders can receive fills")
        if not is_finite_number(fill_quantity) or fill_quantity <= 0:
            raise ValueError("fill_quantity must be finite and positive")

        remaining_quantity = add_quantities(_d(order.quantity), _d(order.filled_quantity).copy_negate())

        if _d(fill_quantity) > remaining_quantity:
            raise ValueError("fill_quantity cannot exceed remaining quantity")
        if type(exchange_timestamp_ms) is not int or exchange_timestamp_ms < 0:
            raise ValueError("exchange_timestamp_ms must be a non-negative integer")

        self._check_on_grid(order.symbol, fill_quantity, "fill quantity")
        new_filled = add_quantities(_d(order.filled_quantity), _d(fill_quantity))

        new_filled_quantity = self._quantity_float(order.symbol, new_filled, "filled quantity")
        new_status = PaperOrderStatus.FILLED if fill_completes(new_filled, order.quantity) else order.status

        updated_order = replace(order, filled_quantity=new_filled_quantity, status=new_status)
        self._begin_execution_response()
        self._retain_order(updated_order)
        fill_id = self._next_fill_id_value()

        response = ExecutionResponse(response_type=ExecutionResponseType.FILL_RECEIVED, client_order_id=client_order_id, exchange_order_id=updated_order.exchange_order_id, processed_at_ms=self._clock.now_ms(), exchange_timestamp_ms=exchange_timestamp_ms, fill_id=fill_id, fill_quantity=fill_quantity, fill_price=fill_price)
        return self._record_execution_response(response)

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

        self._check_on_grid(order.symbol, queue_ahead_quantity, "queue quantity")
        updated_order = replace(order, queue_ahead_quantity=queue_ahead_quantity, queue_initialized=True)
        self._retain_order(updated_order)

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
        new_queue_ahead = add_quantities(queue_ahead, queue_consumed.copy_negate())
        remaining_trade_quantity = add_quantities(trade_quantity, queue_consumed.copy_negate())

        updated_order = replace(order, queue_ahead_quantity=self._quantity_float(order.symbol, new_queue_ahead, "queue quantity"))
        self._retain_order(updated_order)

        if remaining_trade_quantity <= 0:
            return None

        remaining_order_quantity = add_quantities(_d(updated_order.quantity), _d(updated_order.filled_quantity).copy_negate())
        fill_quantity = min(remaining_trade_quantity, remaining_order_quantity)

        if fill_quantity <= 0:
            return None

        return self._apply_fill(client_order_id=client_order_id, fill_quantity=self._quantity_float(order.symbol, fill_quantity, "fill quantity"), exchange_timestamp_ms=trade.exchange_timestamp_ms)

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
        except BaseException:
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

        self._check_on_grid(trade.symbol, trade.quantity, "trade quantity")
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
            available = add_quantities(available, used.copy_negate())

            if response is not None:
                responses.append(response)

        book_volume = available

        if at_price_order is not None and available > 0 and not at_price_order.queue_initialized:
            self._unmodeled.append(UnmodeledFillOpportunity(client_order_id=at_price_order.client_order_id, trade=trade, available_quantity=self._quantity_float(trade.symbol, available, "available trade quantity"), reason="unknown_queue"))
        elif at_price_order is not None and available > 0:
            remaining_trade = trade if available == _d(trade.quantity) else replace(trade, quantity=self._quantity_float(trade.symbol, available, "available trade quantity"))
            response = self._apply_aggressive_trade_to_order(client_order_id=at_price_order.client_order_id, trade=remaining_trade)

            if response is not None:
                responses.append(response)
                book_volume = add_quantities(book_volume, _d(response.fill_quantity).copy_negate())

        self._book_state.record_trade(trade, at_price_quantity=book_volume)
        self._last_processed_key = key if self._last_processed_key is None else max(self._last_processed_key, key)

        return tuple(responses)

    def _check_new_trade_id(self, trade: AggressiveTradeEvent) -> None:
        if trade.trade_id is not None and ((trade.symbol, trade.trade_id) in self._seen_trade_ids or (
                self._lr_durable_trade_seen is not None and self._lr_durable_trade_seen(trade.symbol, trade.trade_id))):
            raise ValueError("duplicate trade_id: each trade must be delivered exactly once")

    def _select_crossed_orders(self, trade: AggressiveTradeEvent) -> list[PaperOrder]:
        impacted_side = "BID" if trade.taker_side == "SELL" else "ASK"

        def is_crossed(order: PaperOrder) -> bool:
            if same_price(order.price, trade.price):
                return False
            return order.price > trade.price if impacted_side == "BID" else order.price < trade.price

        crossed = [
            order for order in self._market_orders()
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
        self._retain_order(updated_order)

        fill_quantity = min(available, add_quantities(_d(updated_order.quantity), _d(updated_order.filled_quantity).copy_negate()))

        if fill_quantity <= 0:
            return None, Decimal(0)

        response = self._apply_fill(client_order_id=client_order_id, fill_quantity=self._quantity_float(order.symbol, fill_quantity, "fill quantity"), exchange_timestamp_ms=trade.exchange_timestamp_ms)

        return response, fill_quantity

    def _select_trade_target(self, trade: AggressiveTradeEvent) -> PaperOrder | None:
        if not isinstance(trade, AggressiveTradeEvent):
            raise ValueError("trade must be an AggressiveTradeEvent")

        impacted_side = "BID" if trade.taker_side == "SELL" else "ASK"
        matching_orders = [
        order for order in self._market_orders()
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















