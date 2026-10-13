from dataclasses import dataclass
from enum import Enum
from common.numbers import is_finite_number
import math


def same_price(a: float, b: float) -> bool:
    """Prices are equal within a relative 1e-12. No absolute tolerance: on
    micro-priced coins (e.g. 0.0000000012) adjacent ticks differ by less than
    1e-12 and would be merged into one level."""
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)


class PaperOrderStatus(str, Enum):
    PENDING_ARRIVAL = "PENDING_ARRIVAL"
    RESTING = "RESTING"
    CANCEL_PENDING = "CANCEL_PENDING"
    REMOVED = "REMOVED"
    FILLED = "FILLED"
    # ER05-D3 maker-only arrival: refused by the venue, never in the book.
    REJECTED = "REJECTED"

class PlaceArrivalPolicy(str, Enum):
    """How a PLACE that arrives crossing the observed book is treated (explicit).

    HISTORICAL_REST: frozen pre-ER05-D3 semantics, kept to reproduce archived
    evidence: the order rests with an UNKNOWN queue and may later fill at its
    own price when the market trades through it.
    MAKER_ONLY_REJECT_CROSSED: post-only (LIMIT_MAKER-like) simulation. Positive
    evidence of crossing at arrival rejects the order; when passivity cannot be
    verified the order rests and the uncertainty is recorded, never invented.
    """
    HISTORICAL_REST = "HISTORICAL_REST"
    MAKER_ONLY_REJECT_CROSSED = "MAKER_ONLY_REJECT_CROSSED"


class MakerArrivalStatus(str, Enum):
    PASSIVE = "PASSIVE"              # fresh, uncontradicted top: would not take liquidity
    CROSSED = "CROSSED"              # positive evidence the order would take liquidity
    UNVERIFIABLE = "UNVERIFIABLE"    # missing, stale or ambiguous evidence


@dataclass(frozen=True)
class MakerArrivalAssessment:
    """Observation of one PLACE arrival against the book Paper knew at that time."""
    client_order_id: str
    symbol: str
    side: str
    price: float
    arrival_at_ms: int
    policy: PlaceArrivalPolicy
    status: MakerArrivalStatus
    reason: str
    top_best_bid: float | None
    top_best_ask: float | None
    top_exchange_ms: int | None
    rejected: bool


class PaperEventType(str, Enum):
    PLACE_ARRIVAL = "PLACE_ARRIVAL"
    ORDER_ACK = "ORDER_ACK"
    CANCEL_ARRIVAL = "CANCEL_ARRIVAL"
    CANCEL_EFFECTIVE = "CANCEL_EFFECTIVE"
    MARKET_TRADE = "MARKET_TRADE"
    BOOK_UPDATE = "BOOK_UPDATE"
    TOP_OF_BOOK_UPDATE = "TOP_OF_BOOK_UPDATE"


@dataclass(frozen=True)
class PaperOrder:
    client_order_id: str
    exchange_order_id: str | None
    symbol: str
    side: str
    price: float
    quantity: float
    status: PaperOrderStatus
    submitted_at_ms: int
    arrival_at_ms: int | None
    acknowledged_at_ms: int | None
    cancel_submitted_at_ms: int | None
    cancel_arrival_at_ms: int | None
    cancel_effective_at_ms: int | None
    filled_quantity: float = 0.0
    queue_ahead_quantity: float = 0.0
    queue_initialized: bool = False

    def __post_init__(self) -> None:
        if type(self.client_order_id) is not str or not self.client_order_id or self.client_order_id != self.client_order_id.strip():
            raise ValueError("client_order_id must be a non-empty string without surrounding whitespace")

        if self.exchange_order_id is not None:
            if type(self.exchange_order_id) is not str or not self.exchange_order_id or self.exchange_order_id != self.exchange_order_id.strip():
                raise ValueError("exchange_order_id must be None or a non-empty string without surrounding whitespace")

        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")

        if self.side not in ("BID", "ASK"):
            raise ValueError("side must be BID or ASK")

        if not is_finite_number(self.price) or self.price <= 0:
            raise ValueError("price must be finite and positive")

        if not is_finite_number(self.quantity) or self.quantity <= 0:
            raise ValueError("quantity must be finite and positive")

        if not isinstance(self.status, PaperOrderStatus):
            raise ValueError("status must be a PaperOrderStatus")

        if type(self.submitted_at_ms) is not int or self.submitted_at_ms < 0:
            raise ValueError("submitted_at_ms must be a non-negative integer")

        optional_timestamps = (
            self.arrival_at_ms,
            self.acknowledged_at_ms,
            self.cancel_submitted_at_ms,
            self.cancel_arrival_at_ms,
            self.cancel_effective_at_ms,
        )

        for timestamp in optional_timestamps:
            if timestamp is not None and (type(timestamp) is not int or timestamp < 0):
                raise ValueError("optional timestamps must be None or non-negative integers")

        if not is_finite_number(self.filled_quantity) or self.filled_quantity < 0 or self.filled_quantity > self.quantity:
            raise ValueError("filled_quantity must be finite and between zero and quantity")

        if not is_finite_number(self.queue_ahead_quantity) or self.queue_ahead_quantity < 0:
            raise ValueError("queue_ahead_quantity must be finite and non-negative")

        if self.arrival_at_ms is not None and self.arrival_at_ms < self.submitted_at_ms:
            raise ValueError("arrival_at_ms cannot be before submitted_at_ms")

        if self.acknowledged_at_ms is not None:
            if self.arrival_at_ms is None:
                raise ValueError("acknowledged_at_ms requires arrival_at_ms")
            if self.acknowledged_at_ms < self.arrival_at_ms:
                raise ValueError("acknowledged_at_ms cannot be before arrival_at_ms")

        if self.cancel_submitted_at_ms is not None:
            # The exchange knows the order from its arrival; the ACK is only the
            # report back to us, so a cancel may be submitted before it.
            if self.arrival_at_ms is None:
                raise ValueError("cancel_submitted_at_ms requires arrival_at_ms")
            if self.cancel_submitted_at_ms < self.arrival_at_ms:
                raise ValueError("cancel_submitted_at_ms cannot be before arrival_at_ms")

        if self.cancel_arrival_at_ms is not None:
            if self.cancel_submitted_at_ms is None:
                raise ValueError("cancel_arrival_at_ms requires cancel_submitted_at_ms")
            if self.cancel_arrival_at_ms < self.cancel_submitted_at_ms:
                raise ValueError("cancel_arrival_at_ms cannot be before cancel_submitted_at_ms")

        if self.cancel_effective_at_ms is not None:
            if self.cancel_arrival_at_ms is None:
                raise ValueError("cancel_effective_at_ms requires cancel_arrival_at_ms")
            if self.cancel_effective_at_ms < self.cancel_arrival_at_ms:
                raise ValueError("cancel_effective_at_ms cannot be before cancel_arrival_at_ms")

        if self.status is PaperOrderStatus.PENDING_ARRIVAL:
            if self.exchange_order_id is not None or self.arrival_at_ms is not None or self.acknowledged_at_ms is not None or self.cancel_submitted_at_ms is not None or self.cancel_arrival_at_ms is not None or self.cancel_effective_at_ms is not None:
                raise ValueError("PENDING_ARRIVAL cannot contain exchange or cancel lifecycle fields")
            if self.filled_quantity != 0:
                raise ValueError("PENDING_ARRIVAL order must have filled_quantity equal to zero")
            if self.queue_ahead_quantity != 0:
                raise ValueError("PENDING_ARRIVAL order must have queue_ahead_quantity equal to zero")

        if type(self.queue_initialized) is not bool:
            raise ValueError("queue_initialized must be a bool")

        if not self.queue_initialized and self.queue_ahead_quantity != 0:
            raise ValueError("uninitialized queue must have zero quantity")

        if self.status is PaperOrderStatus.PENDING_ARRIVAL and self.queue_initialized:
            raise ValueError("PENDING_ARRIVAL cannot have an initialized queue")

        if self.status is PaperOrderStatus.RESTING:
            if self.exchange_order_id is None or self.arrival_at_ms is None or self.cancel_submitted_at_ms is not None or self.cancel_arrival_at_ms is not None or self.cancel_effective_at_ms is not None:
                raise ValueError("RESTING requires exchange_order_id and arrival_at_ms and cannot contain cancel lifecycle items")
            if self.filled_quantity >= self.quantity:
                raise ValueError("RESTING order must have remaining quantity")

        if self.status is PaperOrderStatus.CANCEL_PENDING:
            if self.exchange_order_id is None or self.arrival_at_ms is None or self.cancel_submitted_at_ms is None or self.cancel_effective_at_ms is not None:
                raise ValueError("CANCEL_PENDING requires an arrived active order and cannot already have cancel_effective_at_ms")
            if self.filled_quantity >= self.quantity:
                raise ValueError("CANCEL_PENDING order must have remaining quantity")

        if self.status is PaperOrderStatus.REMOVED:
            if self.exchange_order_id is None or self.arrival_at_ms is None or self.cancel_submitted_at_ms is None or self.cancel_arrival_at_ms is None or self.cancel_effective_at_ms is None:
                raise ValueError("REMOVED requires the complete place and cancel lifecycle")
            if self.filled_quantity >= self.quantity:
                raise ValueError("REMOVED order must have remaining quantity")

        if self.status is PaperOrderStatus.FILLED:
            if self.filled_quantity != self.quantity:
                raise ValueError("FILLED order must have filled_quantity equal to quantity")

        if self.status is PaperOrderStatus.REJECTED:
            if self.exchange_order_id is not None or self.arrival_at_ms is None or self.cancel_submitted_at_ms is not None or self.cancel_arrival_at_ms is not None or self.cancel_effective_at_ms is not None:
                raise ValueError("REJECTED requires an arrival without exchange identity or cancel lifecycle")
            if self.filled_quantity != 0 or self.queue_initialized:
                raise ValueError("REJECTED order cannot have fills or a queue")
        

        

@dataclass(frozen=True)
class ScheduledEvent:
    scheduled_at_ms: int
    sequence_id: int
    event_type: PaperEventType
    client_order_id: str | None
    trade: "AggressiveTradeEvent | None" = None
    book_update: "BookLevelUpdate | None" = None
    top_of_book: "TopOfBookUpdate | None" = None

    def __post_init__(self) -> None:
        if type(self.scheduled_at_ms) is not int or self.scheduled_at_ms < 0:
            raise ValueError("scheduled_at_ms must be a non-negative integer")

        if type(self.sequence_id) is not int or self.sequence_id <= 0:
            raise ValueError("sequence_id must be a positive integer")

        if not isinstance(self.event_type, PaperEventType):
            raise ValueError("event_type must be a PaperEventType")

        if self.event_type is not PaperEventType.TOP_OF_BOOK_UPDATE and self.top_of_book is not None:
            raise ValueError("only TOP_OF_BOOK_UPDATE can contain top_of_book")

        # Single time axis: the PaperExchange runs on EXCHANGE time. A market
        # event is processed when it happened on the exchange, never when a
        # client would have received it (feed latency belongs to the strategy).
        payload = self.trade if self.event_type is PaperEventType.MARKET_TRADE else self.book_update if self.event_type is PaperEventType.BOOK_UPDATE else self.top_of_book if self.event_type is PaperEventType.TOP_OF_BOOK_UPDATE else None
        if payload is not None and self.scheduled_at_ms != payload.exchange_timestamp_ms:
            raise ValueError("market events must be scheduled at their exchange_timestamp_ms")

        if self.event_type is PaperEventType.MARKET_TRADE:
            if self.client_order_id is not None or self.book_update is not None:
                raise ValueError("MARKET_TRADE must not contain client_order_id or book_update")
            if not isinstance(self.trade, AggressiveTradeEvent):
                raise ValueError("MARKET_TRADE requires AggressiveTradeEvent")

        elif self.event_type is PaperEventType.BOOK_UPDATE:
            if self.client_order_id is not None or self.trade is not None:
                raise ValueError("BOOK_UPDATE must not contain client_order_id or trade")
            if not isinstance(self.book_update, BookLevelUpdate):
                raise ValueError("BOOK_UPDATE requires BookLevelUpdate")

        elif self.event_type is PaperEventType.TOP_OF_BOOK_UPDATE:
            if self.client_order_id is not None or self.trade is not None or self.book_update is not None:
                raise ValueError("TOP_OF_BOOK_UPDATE must not contain client_order_id, trade or book_update")
            if not isinstance(self.top_of_book, TopOfBookUpdate):
                raise ValueError("TOP_OF_BOOK_UPDATE requires TopOfBookUpdate")

        else:
            if type(self.client_order_id) is not str or not self.client_order_id or self.client_order_id != self.client_order_id.strip():
                raise ValueError("client_order_id must be a non-empty string without surrounding whitespace")
            if self.trade is not None or self.book_update is not None:
                raise ValueError("order lifecycle events must not contain market data")


@dataclass(frozen=True)
class AggressiveTradeEvent:
    symbol: str
    taker_side: str
    price: float
    quantity: float
    exchange_timestamp_ms: int
    # Exchange trade id; when present, the PaperExchange rejects a second
    # delivery of the same trade (each trade must be processed exactly once).
    trade_id: str | None = None

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")

        if self.trade_id is not None and (type(self.trade_id) is not str or not self.trade_id or self.trade_id != self.trade_id.strip()):
            raise ValueError("trade_id must be None or a non-empty string without surrounding whitespace")

        if self.taker_side not in ("BUY", "SELL"):
            raise ValueError("taker_side must be BUY or SELL")

        if not is_finite_number(self.price) or self.price <= 0:
            raise ValueError("price must be finite and positive")

        if not is_finite_number(self.quantity) or self.quantity <= 0:
            raise ValueError("quantity must be finite and positive")

        if type(self.exchange_timestamp_ms) is not int or self.exchange_timestamp_ms < 0:
            raise ValueError("exchange_timestamp_ms must be a non-negative integer")


@dataclass(frozen=True)
class BookLevelUpdate:
    symbol: str
    side: str
    price: float
    displayed_quantity: float
    exchange_timestamp_ms: int

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")

        if self.side not in ("BID", "ASK"):
            raise ValueError("side must be BID or ASK")

        if not is_finite_number(self.price) or self.price <= 0:
            raise ValueError("price must be finite and positive")

        if not is_finite_number(self.displayed_quantity) or self.displayed_quantity < 0:
            raise ValueError("displayed_quantity must be finite and non-negative")

        if type(self.exchange_timestamp_ms) is not int or self.exchange_timestamp_ms < 0:
            raise ValueError("exchange_timestamp_ms must be a non-negative integer")
         


@dataclass(frozen=True)
class TopOfBookUpdate:
    """Best bid and best ask of one symbol at one exchange time.

    Needed to tell an empty level inside the spread (price strictly between
    best bid and best ask) from a level that was simply never observed.
    """
    symbol: str
    best_bid: float
    best_ask: float
    exchange_timestamp_ms: int

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")

        if not is_finite_number(self.best_bid) or self.best_bid <= 0:
            raise ValueError("best_bid must be finite and positive")

        if not is_finite_number(self.best_ask) or self.best_ask <= 0:
            raise ValueError("best_ask must be finite and positive")

        if self.best_bid >= self.best_ask:
            raise ValueError("best_bid must be below best_ask")

        if type(self.exchange_timestamp_ms) is not int or self.exchange_timestamp_ms < 0:
            raise ValueError("exchange_timestamp_ms must be a non-negative integer")
