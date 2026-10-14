"""Research scope extension of the frozen decoder, retaining its validation helpers.

Only scope validation differs from MexcD1Decoder.decode. Original payloads are
never rewritten or fed through a surrogate ETH message. No default-pool change.
"""
import hashlib

from google.protobuf.message import DecodeError
from market_data.market_files.mexc_d1_decoder import (
    MexcD1Decoder, MexcDecodeError, DecodedMexcEnvelope, WireTrade, WireDepth,
    WireLevel, WireBookTicker, _integer, _version,
)

SYMBOLS = ('APR/USDT', 'PAID/USDT', 'SMART/USDT', 'ETH/USDT')
WIRE_SYMBOLS = {s.replace('/', ''): s for s in SYMBOLS}
CHANNEL_SUFFIX = {'publicAggreDeals': 'deals', 'publicAggreDepths': 'depth',
                  'publicAggreBookTicker': 'bookTicker'}


class NativeDecoder(MexcD1Decoder):
    def decode(self, frame, *, receive_wall_ms, receive_monotonic_ns):
        _integer(receive_wall_ms, 'receive wall clock')
        _integer(receive_monotonic_ns, 'receive monotonic clock')
        if type(frame) is not bytes or not 0 < len(frame) <= self.limits.max_frame_bytes:
            raise MexcDecodeError('original binary frame is empty, oversized or not bytes')
        message = self._message_class()
        try:
            message.ParseFromString(frame)
        except DecodeError as error:
            raise MexcDecodeError('malformed protobuf frame') from error
        body = message.WhichOneof('body')
        if (body not in CHANNEL_SUFFIX or message.symbol not in WIRE_SYMBOLS
                or message.channel != f'spot@public.aggre.{CHANNEL_SUFFIX[body]}.v3.api.pb@100ms@{message.symbol}'):
            raise MexcDecodeError('research public channel, symbol and body differ')
        if not message.HasField('sendTime'):
            raise MexcDecodeError('wrapper publication time is absent')
        if body == 'publicAggreDeals' and not 0 < len(message.publicAggreDeals.deals) <= self.limits.max_items:
            raise MexcDecodeError('empty or oversized deal batch')
        if body == 'publicAggreDepths' and len(message.publicAggreDepths.asks) + len(message.publicAggreDepths.bids) > self.limits.max_items:
            raise MexcDecodeError('oversized depth batch')
        opaque = self._opaque_fields(message)
        send = _integer(message.sendTime, 'wrapper sendTime', positive=True)
        created = (_integer(message.createTime, 'wrapper createTime')
                   if message.HasField('createTime') else None)
        trades, depth, ticker = (), None, None
        if body == 'publicAggreDeals':
            decoded = []
            for item in message.publicAggreDeals.deals:
                if not item.tradeId or not item.tradeId.strip() or len(item.tradeId.encode('utf-8')) > 256:
                    raise MexcDecodeError('authoritative tradeId is missing or oversized')
                if item.tradeType not in (1, 2):
                    raise MexcDecodeError('unknown tradeType')
                timestamp = _integer(item.time, 'original trade time', positive=True)
                if timestamp > send:
                    raise MexcDecodeError('trade time is after its publication')
                decoded.append(WireTrade(item.tradeId, self._number(item.price),
                    self._number(item.quantity), item.tradeType, timestamp))
            trades = tuple(decoded)
        elif body == 'publicAggreDepths':
            item = message.publicAggreDepths
            head, tail = _version(item.fromVersion), _version(item.toVersion)
            if tail < head:
                raise MexcDecodeError('reversed depth version range')
            depth = WireDepth(head, tail, self._levels(item.asks), self._levels(item.bids),
                item.eventType, _integer(item.lastOrderCreateTime, 'lastOrderCreateTime'))
        else:
            item = message.publicAggreBookTicker
            bid = WireLevel(self._number(item.bidPrice), self._number(item.bidQuantity))
            ask = WireLevel(self._number(item.askPrice), self._number(item.askQuantity))
            if bid.price.value >= ask.price.value:
                raise MexcDecodeError('crossed public book ticker')
            ticker = WireBookTicker(bid, ask, _version(item.version),
                _integer(item.lastOrderCreateTime, 'lastOrderCreateTime'))
        return DecodedMexcEnvelope(message.channel, message.symbol, send, created,
            receive_wall_ms, receive_monotonic_ns, hashlib.sha256(frame).hexdigest(),
            trades, depth, ticker, opaque)
