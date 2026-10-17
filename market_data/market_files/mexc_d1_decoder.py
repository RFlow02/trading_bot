"""Pinned, isolated MEXC public-wire decoding; no book, network or execution owner.

Decoding validates wire fields, not stream completeness or depth continuity.
Only the future owned D1 driver may deduplicate and deliver these inputs to Paper.
"""

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.message import DecodeError
from google.protobuf.unknown_fields import UnknownFieldSet


from common.instrument import ETH_USDT, Instrument

SCHEMA_COMMIT = "0c9c4f35dd0fadc3a46a350e909a93379d81e811"
DESCRIPTOR_SHA256 = "dd6ccca25be0f5eaa9f7ac2347a6c9f0756bce0ff70a4e3041decc158ef31a0c"
_DECIMAL_TEXT = re.compile(r"[0-9]+(?:\.[0-9]+)?\Z", re.ASCII)
_VERSION_TEXT = re.compile(r"[0-9]{1,64}\Z", re.ASCII)
_CHANNELS = {
    "publicAggreDeals": "spot@public.aggre.deals.v3.api.pb@100ms@ETHUSDT",
    "publicAggreDepths": "spot@public.aggre.depth.v3.api.pb@100ms@ETHUSDT",
    "publicAggreBookTicker": "spot@public.aggre.bookTicker.v3.api.pb@100ms@ETHUSDT",
}
if _CHANNELS != ETH_USDT.channels():
    raise RuntimeError("legacy ETH channel allowlist differs from the instrument contract")


class MexcDecodeError(ValueError):
    """A public frame cannot become an unambiguous D1 input."""


@dataclass(frozen=True)
class DecodeLimits:
    max_frame_bytes: int = 1_048_576
    max_items: int = 4096
    max_numeric_characters: int = 128
    # One observed opaque field per deal fits even at the default item cap.
    # This remains a GLOBAL cap; explicit smaller caps retain their semantics.
    max_unknown_fields: int = 4096 + 64
    max_unknown_fields_per_message: int = 64

    def __post_init__(self):
        for value in (self.max_frame_bytes, self.max_items, self.max_numeric_characters,
                      self.max_unknown_fields, self.max_unknown_fields_per_message):
            if type(value) is not int or value <= 0:
                raise MexcDecodeError("decoder limits must be positive native integers")


@dataclass(frozen=True)
class WireNumber:
    text: str
    value: Decimal

    def __post_init__(self):
        if (type(self.text) is not str or not _DECIMAL_TEXT.fullmatch(self.text)
                or type(self.value) is not Decimal or not self.value.is_finite()
                or Decimal(self.text) != self.value):
            raise MexcDecodeError("wire decimal text and value differ")


@dataclass(frozen=True)
class WireTrade:
    trade_id: str
    price: WireNumber
    quantity: WireNumber
    trade_type: int
    exchange_timestamp_ms: int

    @property
    def side(self):
        return "BUY" if self.trade_type == 1 else "SELL"


@dataclass(frozen=True)
class WireLevel:
    price: WireNumber
    quantity: WireNumber  # Explicit zero is a deletion, absence is not.


@dataclass(frozen=True)
class WireDepth:
    from_version: int
    to_version: int
    asks: tuple[WireLevel, ...]
    bids: tuple[WireLevel, ...]
    event_type: str
    last_order_create_time_ms: int  # Schema tag 6; never wrapper sendTime.


@dataclass(frozen=True)
class WireBookTicker:
    bid: WireLevel
    ask: WireLevel
    version: int
    last_order_create_time_ms: int


@dataclass(frozen=True)
class OpaqueWireField:
    location: str
    field_number: int
    wire_type: int
    data: int | bytes  # Evidence only, never an invented version or watermark.


@dataclass(frozen=True)
class DecodedMexcEnvelope:
    channel: str
    symbol: str
    send_time_ms: int
    create_time_ms: int | None
    receive_wall_ms: int
    receive_monotonic_ns: int
    raw_sha256: str
    trades: tuple[WireTrade, ...] = ()
    depth: WireDepth | None = None
    book_ticker: WireBookTicker | None = None
    opaque_fields: tuple[OpaqueWireField, ...] = ()


def exact_float(number: WireNumber) -> float:
    """Convert for the existing float-only book/Paper DTOs without rounding.

    Decimal(str(float)) is the numerical convention of existing Paper quantities.
    Original decimal text and Decimal remain in the decoded evidence.
    """
    if not isinstance(number, WireNumber) or not number.value.is_finite():
        raise MexcDecodeError("an original finite wire number is required")
    converted = float(number.value)
    if not math.isfinite(converted) or Decimal(str(converted)) != number.value:
        raise MexcDecodeError("wire number cannot preserve its value through float")
    return converted


def _integer(value, name, *, positive=False):
    if type(value) is not int or value < (1 if positive else 0):
        raise MexcDecodeError(f"invalid {name}")
    return value


def _version(text):
    if not _VERSION_TEXT.fullmatch(text):
        raise MexcDecodeError("invalid native depth/book version")
    return int(text)


class MexcD1Decoder:
    """One instrument's 100ms aggregate public channels (ETHUSDT by default) using an independent pool.

    The pinned descriptor includes the official wrapper's complete import
    closure. Private message definitions in that closure do not grant access:
    private bodies and all channels outside the three public channels fail.
    No registration in protobuf's default pool and no CCXT monkeypatching.
    """

    def __init__(self, *, limits=DecodeLimits(), schema_directory=None, instrument=ETH_USDT):
        if not isinstance(limits, DecodeLimits):
            raise MexcDecodeError("explicit decoder limits must be DecodeLimits")
        if type(instrument) is not Instrument:
            raise MexcDecodeError("explicit Instrument required")
        # Exactly this market's three public channels: no generic channel from an unqualified string.
        self.instrument, self.channels = instrument, instrument.channels()
        limits.__post_init__()
        self.limits = limits
        directory = (Path(schema_directory) if schema_directory is not None
                     else Path(__file__).with_name("mexc_schema"))
        data = (directory / "descriptor.pb").read_bytes()
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if (manifest.get("commit") != SCHEMA_COMMIT
                or manifest.get("descriptor_sha256") != DESCRIPTOR_SHA256
                or hashlib.sha256(data).hexdigest() != DESCRIPTOR_SHA256):
            raise MexcDecodeError("official schema pin or descriptor digest differs")
        files = descriptor_pb2.FileDescriptorSet.FromString(data)
        pool = descriptor_pool.DescriptorPool()
        # protoc --include_imports emits dependencies before their importers.
        for file in files.file:
            pool.Add(file)
        self._message_class = message_factory.GetMessageClass(
            pool.FindMessageTypeByName("PushDataV3ApiWrapper"))

    def _number(self, text, *, zero_allowed=False):
        if (not text or len(text) > self.limits.max_numeric_characters
                or not _DECIMAL_TEXT.fullmatch(text)):
            raise MexcDecodeError("invalid or oversized original decimal text")
        value = Decimal(text)
        if value < 0 or (value == 0 and not zero_allowed):
            raise MexcDecodeError("nonpositive public price/quantity")
        return WireNumber(text, value)

    def _levels(self, items):
        result, seen = [], set()
        for item in items:
            price = self._number(item.price)
            if price.value in seen:
                raise MexcDecodeError("duplicate price in a depth side")
            seen.add(price.value)
            result.append(WireLevel(price, self._number(item.quantity, zero_allowed=True)))
        return tuple(result)

    def _opaque_fields(self, message):
        result = []

        def visit(value, location):
            for index, unknown in enumerate(UnknownFieldSet(value)):
                if index >= self.limits.max_unknown_fields_per_message:
                    raise MexcDecodeError("per-message opaque wire field limit exceeded")
                if unknown.field_number in value.DESCRIPTOR.fields_by_number:
                    raise MexcDecodeError("wrong wire type for a pinned field")
                if unknown.wire_type not in (0, 1, 2, 5) or type(unknown.data) not in (int, bytes):
                    raise MexcDecodeError("unsupported opaque wire field")
                if len(result) >= self.limits.max_unknown_fields:
                    raise MexcDecodeError("opaque wire field limit exceeded")
                result.append(OpaqueWireField(location, unknown.field_number,
                                               unknown.wire_type, unknown.data))
            for descriptor, child in value.ListFields():
                if descriptor.type == descriptor.TYPE_MESSAGE:
                    if descriptor.is_repeated:
                        for index, item in enumerate(child):
                            visit(item, f"{location}.{descriptor.name}[{index}]")
                    else:
                        visit(child, f"{location}.{descriptor.name}")

        visit(message, "wrapper")
        return tuple(result)

    def decode(self, frame: bytes, *, receive_wall_ms: int,
               receive_monotonic_ns: int) -> DecodedMexcEnvelope:
        _integer(receive_wall_ms, "receive wall clock")
        _integer(receive_monotonic_ns, "receive monotonic clock")
        if type(frame) is not bytes or not 0 < len(frame) <= self.limits.max_frame_bytes:
            raise MexcDecodeError("original binary frame is empty, oversized or not bytes")
        message = self._message_class()
        try:
            message.ParseFromString(frame)
        except DecodeError as error:
            raise MexcDecodeError("malformed protobuf frame") from error
        body = message.WhichOneof("body")
        if (body not in self.channels or message.channel != self.channels[body]
                or message.symbol != self.instrument.market_id):
            raise MexcDecodeError("D1 public channel, symbol and body differ")
        if not message.HasField("sendTime"):
            raise MexcDecodeError("wrapper publication time is absent")
        # Reject oversized batches before walking every nested opaque field.
        if body == "publicAggreDeals" and not 0 < len(message.publicAggreDeals.deals) <= self.limits.max_items:
            raise MexcDecodeError("empty or oversized deal batch")
        if body == "publicAggreDepths" and len(message.publicAggreDepths.asks) + len(message.publicAggreDepths.bids) > self.limits.max_items:
            raise MexcDecodeError("oversized depth batch")
        # The real phase-0 frame has an official-schema-unknown deal tag 6.
        # Preserve its bytes/type/location without assigning trading semantics.
        opaque = self._opaque_fields(message)
        send = _integer(message.sendTime, "wrapper sendTime", positive=True)
        created = (_integer(message.createTime, "wrapper createTime")
                   if message.HasField("createTime") else None)
        trades, depth, ticker = (), None, None
        if body == "publicAggreDeals":
            items = message.publicAggreDeals.deals
            if not 0 < len(items) <= self.limits.max_items:
                raise MexcDecodeError("empty or oversized deal batch")
            decoded = []
            for item in items:
                if not item.tradeId or not item.tradeId.strip() or len(item.tradeId.encode("utf-8")) > 256:
                    raise MexcDecodeError("authoritative tradeId is missing or oversized")
                if item.tradeType not in (1, 2):
                    raise MexcDecodeError("unknown tradeType")
                timestamp = _integer(item.time, "original trade time", positive=True)
                if timestamp > send:
                    raise MexcDecodeError("trade time is after its publication")
                decoded.append(WireTrade(item.tradeId, self._number(item.price),
                    self._number(item.quantity), item.tradeType, timestamp))
            trades = tuple(decoded)
        elif body == "publicAggreDepths":
            item = message.publicAggreDepths
            if len(item.asks) + len(item.bids) > self.limits.max_items:
                raise MexcDecodeError("oversized depth batch")
            head, tail = _version(item.fromVersion), _version(item.toVersion)
            if tail < head:
                raise MexcDecodeError("reversed depth version range")
            depth = WireDepth(head, tail, self._levels(item.asks), self._levels(item.bids),
                item.eventType, _integer(item.lastOrderCreateTime, "lastOrderCreateTime"))
        else:
            item = message.publicAggreBookTicker
            bid = WireLevel(self._number(item.bidPrice), self._number(item.bidQuantity))
            ask = WireLevel(self._number(item.askPrice), self._number(item.askQuantity))
            if bid.price.value >= ask.price.value:
                raise MexcDecodeError("crossed public book ticker")
            ticker = WireBookTicker(bid, ask, _version(item.version),
                _integer(item.lastOrderCreateTime, "lastOrderCreateTime"))
        return DecodedMexcEnvelope(message.channel, message.symbol, send, created,
            receive_wall_ms, receive_monotonic_ns, hashlib.sha256(frame).hexdigest(),
            trades, depth, ticker, opaque)
