"""Research-only recovery of the authoritative MEXC public trade ID that CCXT 4.5.78 discards.

MEXC sends `tradeId` as field 5 of `PublicAggreDealsV3ApiItem` (official schema mexcdevelop/websocket-proto at the
commit pinned for the D1 decoder). CCXT's bundled schema stops at field 4 and `MessageToDict` drops unknown fields,
so every CCXT public spot trade has `id=None`. This module re-reads the *same received bytes* with the pinned official
schema and copies `tradeId` onto CCXT's deal dicts, all-or-nothing per frame, only when every deal's price, quantity,
side and time are identical in both decodings. Nothing is ever derived from price/quantity/time: when the ID cannot be
recovered the deal keeps `id=None` and the loss is counted, so evidence that needs IDs stays unqualifiable.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.message import DecodeError

from market_data.market_files.mexc_d1_decoder import DESCRIPTOR_SHA256, SCHEMA_COMMIT

SCHEMA_DIRECTORY = Path(__file__).resolve().parents[2]/'market_data'/'market_files'/'mexc_schema'
MAX_TRADE_ID_BYTES = 256


def official_wrapper_class(directory=SCHEMA_DIRECTORY):
    """The official PushDataV3ApiWrapper from the pinned descriptor (private pool, no CCXT patching)."""
    data = (Path(directory)/'descriptor.pb').read_bytes()
    manifest = json.loads((Path(directory)/'manifest.json').read_text(encoding='utf-8'))
    if (manifest.get('commit') != SCHEMA_COMMIT or manifest.get('descriptor_sha256') != DESCRIPTOR_SHA256
            or hashlib.sha256(data).hexdigest() != DESCRIPTOR_SHA256):
        raise ValueError('official MEXC schema pin or descriptor digest differs')
    pool = descriptor_pool.DescriptorPool()
    for file in descriptor_pb2.FileDescriptorSet.FromString(data).file:
        pool.Add(file)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName('PushDataV3ApiWrapper'))


def _same_deal(normalized, item):
    try:
        return (normalized.get('price') == item.price and normalized.get('quantity') == item.quantity
                and int(normalized.get('tradeType')) == item.tradeType and int(normalized.get('time')) == item.time)
    except (TypeError, ValueError):
        return False


class PublicTradeIdRecovery:
    def __init__(self, directory=SCHEMA_DIRECTORY):
        self._wrapper = official_wrapper_class(directory)
        self.recovered = 0
        self.unrecoverable = Counter()

    def attach(self, raw, normalized):
        """Copy the wire tradeId onto CCXT's public aggregated deal dicts in place; return how many were attached."""
        deals = (normalized.get('publicAggreDeals') or {}).get('deals') if isinstance(normalized, dict) else None
        if not deals:
            return 0
        reason = None
        try:
            items = self._wrapper.FromString(raw).publicAggreDeals.deals
        except DecodeError:
            items, reason = (), 'OFFICIAL_SCHEMA_DECODE_FAILED'
        if reason is None and len(items) != len(deals):
            reason = 'DEAL_COUNT_DIFFERS'
        if reason is None and not all(_same_deal(d, i) for d, i in zip(deals, items)):
            reason = 'DEAL_CONTENT_DIFFERS'
        if reason is None and not all(i.tradeId and i.tradeId.strip() == i.tradeId
                                      and len(i.tradeId.encode('utf-8')) <= MAX_TRADE_ID_BYTES for i in items):
            reason = 'TRADE_ID_ABSENT_OR_INVALID_ON_WIRE'
        if reason is not None:
            self.unrecoverable[reason] += len(deals)
            return 0
        for deal, item in zip(deals, items):
            deal['tradeId'] = item.tradeId  # read by CCXT parse_ws_trade as the trade 'id'
        self.recovered += len(deals)
        return len(deals)

    def report(self):
        return dict(source='MEXC_WIRE_FIELD_5_TRADEID_VIA_PINNED_OFFICIAL_SCHEMA', schema_commit=SCHEMA_COMMIT,
                    descriptor_sha256=DESCRIPTOR_SHA256, recovered_trades=self.recovered,
                    unrecoverable_trades=sum(self.unrecoverable.values()),
                    unrecoverable_by_reason=dict(sorted(self.unrecoverable.items())),
                    status='COMPLETE' if not self.unrecoverable else 'INCOMPLETE')
