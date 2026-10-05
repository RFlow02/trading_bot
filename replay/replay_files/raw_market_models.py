"""Immutable CCXT-normalized public evidence, separate from aggregated ReplayFrame."""

from dataclasses import asdict, dataclass, field, fields
from enum import Enum
import math

SCHEMA_VERSION = 1
FORMAT_ID = "RAW_MARKET_RECORDER_V1"
BOOK_CONTRACT = "CCXT_NORMALIZED_ORDER_BOOK_STATE"


class RawRecordType(str, Enum):
    SESSION_START = "SESSION_START"
    MARKET_TICKER = "MARKET_TICKER"
    MARKET_BOOK = "MARKET_BOOK"
    MARKET_TRADE = "MARKET_TRADE"
    STREAM_EVENT = "STREAM_EVENT"
    CLOCK_SAMPLE = "CLOCK_SAMPLE"
    SESSION_END = "SESSION_END"


class StreamEventType(str, Enum):
    STREAM_START = "STREAM_START"
    STREAM_FAILURE = "STREAM_FAILURE"
    STREAM_STOP = "STREAM_STOP"
    DATA_INVALID_GAP = "DATA_INVALID_GAP"
    DATA_VALID = "DATA_VALID"
    BOOK_STATE = "BOOK_STATE"


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _text(value, name, optional=False):
    if value is None and optional:
        return
    if type(value) is not str or not value or value != value.strip():
        raise ValueError(f"{name} must be a non-empty string without surrounding whitespace")


def _number(value, name, optional=False):
    if value is None and optional:
        return
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite JSON number")


def _identifier(value, name):
    if value is not None and type(value) not in (int, str):
        raise ValueError(f"{name} must be an integer, string or None")


@dataclass(frozen=True)
class ReceiveTiming:
    exchange_timestamp_ms: int | None
    local_received_wall_clock_ms: int
    local_received_monotonic_ns: int
    recorder_enqueued_monotonic_ns: int
    writer_dequeued_monotonic_ns: int | None = None

    def __post_init__(self):
        if self.exchange_timestamp_ms is not None:
            _integer(self.exchange_timestamp_ms, "exchange_timestamp_ms")
        for name in ("local_received_wall_clock_ms", "local_received_monotonic_ns",
                     "recorder_enqueued_monotonic_ns"):
            _integer(getattr(self, name), name)
        if self.recorder_enqueued_monotonic_ns < self.local_received_monotonic_ns:
            raise ValueError("enqueue cannot precede monotonic receive")
        if self.writer_dequeued_monotonic_ns is not None:
            _integer(self.writer_dequeued_monotonic_ns, "writer_dequeued_monotonic_ns")
            if self.writer_dequeued_monotonic_ns < self.recorder_enqueued_monotonic_ns:
                raise ValueError("writer dequeue cannot precede enqueue")


@dataclass(frozen=True)
class SessionStart:
    symbols: tuple[str, ...]
    started_wall_clock_ms: int
    queue_capacity: int
    python_version: str
    ccxt_version: str | None = None
    book_subscription_limit: int | None = None
    ccxt_new_updates: bool | None = None
    venue: str = field(default="MEXC", init=False)
    source_layer: str = field(default="CCXT_PRO", init=False)
    format_id: str = field(default=FORMAT_ID, init=False)
    book_contract: str = field(default=BOOK_CONTRACT, init=False)
    book_continuity_verifiable: bool = field(default=False, init=False)
    public_market_data_only: bool = field(default=True, init=False)

    def __post_init__(self):
        if type(self.symbols) is not tuple or not self.symbols or len(set(self.symbols)) != len(self.symbols):
            raise ValueError("symbols must be a non-empty tuple of distinct symbols")
        for symbol in self.symbols:
            _text(symbol, "symbol")
        _integer(self.started_wall_clock_ms, "started_wall_clock_ms")
        _integer(self.queue_capacity, "queue_capacity", 1)
        _text(self.python_version, "python_version")
        _text(self.ccxt_version, "ccxt_version", optional=True)
        if self.book_subscription_limit is not None:
            _integer(self.book_subscription_limit, "book_subscription_limit", 1)
        if self.ccxt_new_updates is not None and type(self.ccxt_new_updates) is not bool:
            raise ValueError("ccxt_new_updates must be bool or None")


@dataclass(frozen=True)
class TickerData:
    best_bid: float | None
    best_ask: float | None
    bid_quantity: float | None
    ask_quantity: float | None
    public_event_id: int | str | None = None

    def __post_init__(self):
        for name in ("best_bid", "best_ask", "bid_quantity", "ask_quantity"):
            _number(getattr(self, name), name, optional=True)
        _identifier(self.public_event_id, "public_event_id")


@dataclass(frozen=True)
class TradeData:
    side: str | None
    price: float
    quantity: float
    public_trade_id: int | str | None = None

    def __post_init__(self):
        _text(self.side, "side", optional=True)
        _number(self.price, "price")
        _number(self.quantity, "quantity")
        _identifier(self.public_trade_id, "public_trade_id")


@dataclass(frozen=True)
class BookData:
    bids: tuple[tuple[float, ...], ...]
    asks: tuple[tuple[float, ...], ...]
    nonce: int | str | None = None
    sequence: int | str | None = None
    checksum: int | str | None = None
    book_contract: str = field(default=BOOK_CONTRACT, init=False)
    continuity_status: str = field(default="UNKNOWN", init=False)

    def __post_init__(self):
        for name in ("bids", "asks"):
            ladder = getattr(self, name)
            if type(ladder) is not tuple:
                raise ValueError("book ladders must be immutable tuples")
            for level in ladder:
                if type(level) is not tuple or len(level) < 2:
                    raise ValueError("book levels must contain at least price and quantity")
                for number in level:
                    _number(number, "book level")
        for name in ("nonce", "sequence", "checksum"):
            _identifier(getattr(self, name), name)


@dataclass(frozen=True)
class StreamEvent:
    event: StreamEventType
    observed_wall_clock_ms: int
    observed_monotonic_ns: int
    reason: str | None = None
    continuity_status: str = field(default="UNKNOWN", init=False)

    def __post_init__(self):
        if not isinstance(self.event, StreamEventType):
            raise ValueError("event must be StreamEventType")
        _integer(self.observed_wall_clock_ms, "observed_wall_clock_ms")
        _integer(self.observed_monotonic_ns, "observed_monotonic_ns")
        _text(self.reason, "reason", optional=True)
        if self.event is StreamEventType.STREAM_FAILURE and self.reason is None:
            raise ValueError("STREAM_FAILURE requires an observed reason")


@dataclass(frozen=True)
class ClockSample:
    request_started_wall_clock_ms: int
    request_started_monotonic_ns: int
    server_timestamp_ms: int
    response_received_wall_clock_ms: int
    response_received_monotonic_ns: int

    def __post_init__(self):
        for item in fields(self):
            _integer(getattr(self, item.name), item.name)
        if self.response_received_monotonic_ns < self.request_started_monotonic_ns:
            raise ValueError("clock response cannot precede monotonic request")

    @property
    def observed_rtt_ms(self):
        return (self.response_received_monotonic_ns - self.request_started_monotonic_ns) / 1_000_000

    @property
    def approximate_server_minus_local_offset_ms(self):
        return self.server_timestamp_ms - (self.request_started_wall_clock_ms + self.response_received_wall_clock_ms) / 2

    @property
    def approximate_uncertainty_ms(self):
        return self.observed_rtt_ms / 2


@dataclass(frozen=True)
class SessionEnd:
    ended_wall_clock_ms: int
    total_ticker_records: int
    total_book_records: int
    total_trade_records: int
    stream_lifecycle_record_count: int
    clock_sample_count: int
    dropped_event_count: int
    rejected_event_count: int
    upstream_failure_count: int
    clock_probe_failure_count: int
    writer_failure: str | None
    complete: bool
    close_reason: str
    incomplete_reasons: tuple[str, ...]

    def __post_init__(self):
        for name in ("ended_wall_clock_ms", "total_ticker_records", "total_book_records",
                     "total_trade_records", "stream_lifecycle_record_count", "clock_sample_count",
                     "dropped_event_count", "rejected_event_count", "upstream_failure_count",
                     "clock_probe_failure_count"):
            _integer(getattr(self, name), name)
        _text(self.writer_failure, "writer_failure", optional=True)
        _text(self.close_reason, "close_reason")
        if type(self.complete) is not bool or type(self.incomplete_reasons) is not tuple:
            raise ValueError("invalid completion evidence")
        for reason in self.incomplete_reasons:
            _text(reason, "incomplete reason")
        if self.complete and (self.dropped_event_count or self.rejected_event_count or self.writer_failure or
                              self.upstream_failure_count or self.incomplete_reasons):
            raise ValueError("complete session cannot contain known loss or failure")


_PAYLOAD_TYPES = {
    RawRecordType.SESSION_START: SessionStart, RawRecordType.MARKET_TICKER: TickerData,
    RawRecordType.MARKET_BOOK: BookData, RawRecordType.MARKET_TRADE: TradeData,
    RawRecordType.STREAM_EVENT: StreamEvent, RawRecordType.CLOCK_SAMPLE: ClockSample,
    RawRecordType.SESSION_END: SessionEnd,
}
MARKET_RECORD_TYPES = (RawRecordType.MARKET_TICKER, RawRecordType.MARKET_BOOK, RawRecordType.MARKET_TRADE)


@dataclass(frozen=True)
class RawMarketRecord:
    record_type: RawRecordType
    session_id: str
    payload: SessionStart | TickerData | BookData | TradeData | StreamEvent | ClockSample | SessionEnd
    symbol: str | None = None
    stream_generation: int | None = None
    timing: ReceiveTiming | None = None
    schema_version: int = field(default=SCHEMA_VERSION, init=False)

    def __post_init__(self):
        if not isinstance(self.record_type, RawRecordType) or not isinstance(self.payload, _PAYLOAD_TYPES[self.record_type]):
            raise ValueError("record type and payload must agree")
        _text(self.session_id, "session_id")
        segmented = self.record_type in (*MARKET_RECORD_TYPES, RawRecordType.STREAM_EVENT)
        if segmented:
            _text(self.symbol, "symbol")
            _integer(self.stream_generation, "stream_generation", 1)
        elif self.symbol is not None or self.stream_generation is not None:
            raise ValueError("session/clock records do not belong to a symbol segment")
        timed = self.record_type in (*MARKET_RECORD_TYPES, RawRecordType.CLOCK_SAMPLE)
        if (timed and not isinstance(self.timing, ReceiveTiming)) or (not timed and self.timing is not None):
            raise ValueError("market/clock records require timing; lifecycle records have payload times")


def raw_market_record_to_dict(record: RawMarketRecord) -> dict:
    if not isinstance(record, RawMarketRecord):
        raise ValueError("record must be RawMarketRecord")
    result = asdict(record)
    result["record_type"] = record.record_type.value
    if isinstance(record.payload, StreamEvent):
        result["payload"]["event"] = record.payload.event.value
    if isinstance(record.payload, ClockSample):
        result["payload"].update(
            observed_rtt_ms=record.payload.observed_rtt_ms,
            approximate_server_minus_local_offset_ms=record.payload.approximate_server_minus_local_offset_ms,
            approximate_uncertainty_ms=record.payload.approximate_uncertainty_ms,
        )
    # JSON-shaped lists, including the complete ladder and every extra level field.
    for name in ("symbols", "incomplete_reasons", "channels"):
        if name in result["payload"]:
            result["payload"][name] = list(result["payload"][name])
    for name in ("bids", "asks"):
        if name in result["payload"]:
            result["payload"][name] = [list(level) for level in result["payload"][name]]
    return result


def raw_market_record_from_dict(data: dict) -> RawMarketRecord:
    try:
        if type(data) is dict and data.get("schema_version") == 2:
            from replay.replay_files.validated_market_models import validated_record_from_dict
            return validated_record_from_dict(data)
        if type(data) is not dict or set(data) != {"schema_version", "record_type", "session_id", "symbol", "stream_generation", "timing", "payload"}:
            raise ValueError("invalid record envelope")
        if type(data["schema_version"]) is not int or data["schema_version"] != SCHEMA_VERSION:
            raise ValueError("unsupported raw market schema_version")
        record_type = RawRecordType(data["record_type"])
        payload_type = _PAYLOAD_TYPES[record_type]
        payload = dict(data["payload"])
        for name in ("symbols", "incomplete_reasons"):
            if name in payload:
                if type(payload[name]) is not list:
                    raise ValueError(f"{name} must be a JSON array")
                payload[name] = tuple(payload[name])
        if payload_type is BookData:
            for name in ("bids", "asks"):
                if type(payload[name]) is not list or any(type(level) is not list for level in payload[name]):
                    raise ValueError("book ladders must be JSON arrays")
                payload[name] = tuple(tuple(level) for level in payload[name])
        if payload_type is StreamEvent:
            payload["event"] = StreamEventType(payload["event"])
        derived = {}
        if payload_type is ClockSample:
            for name in ("observed_rtt_ms", "approximate_server_minus_local_offset_ms", "approximate_uncertainty_ms"):
                derived[name] = payload.pop(name)
        for item in fields(payload_type):
            if not item.init:
                constant = payload.pop(item.name)
                if type(constant) is not type(item.default) or constant != item.default:
                    raise ValueError(f"unsupported {item.name}")
        instance = payload_type(**payload)
        if any(type(value) not in (int, float) or value != getattr(instance, name) for name, value in derived.items()):
            raise ValueError("clock derived values disagree with request evidence")
        timing = None if data["timing"] is None else ReceiveTiming(**data["timing"])
        return RawMarketRecord(record_type, data["session_id"], instance, data["symbol"], data["stream_generation"], timing)
    except (KeyError, TypeError) as exception:
        raise ValueError("invalid raw market record structure") from exception
