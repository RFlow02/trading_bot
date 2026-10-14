"""Verified acquisition namespace and bounded offline capacity; no selection policy."""
from copy import deepcopy
from dataclasses import dataclass, fields
import math
from types import MappingProxyType

from market_data.market_files.mexc_d1_decoder import DecodeLimits


class SourceError(ValueError):
    """An archive, namespace or source prefix is explicitly unqualified."""


@dataclass(frozen=True)
class SourceLimits:
    max_markets: int = 10
    max_subscriptions: int = 30  # Logical archived public topics, not live authorization.
    max_metadata_bytes: int = 8 * 1024 * 1024
    max_line_bytes: int = 16 * 1024 * 1024
    max_frame_bytes: int = 1048576
    max_decoder_items: int = 4096
    max_numeric_characters: int = 128
    max_identifier_bytes: int = 128
    max_bootstrap_frames_per_symbol: int = 256
    max_bootstrap_bytes_per_symbol: int = 8 * 1024 * 1024
    max_owned_levels_per_side: int = 10000
    sqlite_cache_kib: int = 2048
    max_examples: int = 20
    max_transitions: int = 64
    max_diagnostic_5min_buckets: int = 256

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value <= 0:
                raise SourceError('explicit positive bounded capacity required: ' + field.name)

    def decoder_limits(self):
        return DecodeLimits(max_frame_bytes=self.max_frame_bytes, max_items=self.max_decoder_items,
            max_numeric_characters=self.max_numeric_characters,
            max_unknown_fields=self.max_decoder_items + 64)


CHANNEL_SUFFIX = {'publicAggreDeals': 'deals', 'publicAggreDepths': 'depth',
                  'publicAggreBookTicker': 'bookTicker'}


def token(value, name, *, max_bytes):
    # Accept metadata spelling/aliases, never upper-case or reconstruct a native ID.
    if (type(value) is not str or not value or not value.isprintable()
            or any(x.isspace() or x in '@/:\\' for x in value)
            or len(value.encode('utf-8')) > max_bytes):
        raise SourceError('invalid bounded market identifier: ' + name)
    return value


@dataclass(frozen=True, init=False)
class MarketUniverse:
    """Exact capture config/metadata binding; separate from Pair Selector filters.

    The acquisition manifest seals the config and metadata; NativeSource verifies
    it before constructing this namespace. Direct construction is for explicit
    fixtures or already verified inputs, not empirical venue qualification.
    """
    symbols: tuple
    wire_symbols: object
    symbol_ids: object
    subscriptions: tuple
    limits: SourceLimits
    _markets: object

    def __init__(self, config, metadata, *, limits=SourceLimits()):
        if type(limits) is not SourceLimits:
            raise SourceError('SourceLimits required')
        if type(config) is not dict or type(metadata) is not dict:
            raise SourceError('acquisition config and venue metadata required')
        symbols = config.get('symbols')
        if (type(symbols) is not list or not 1 <= len(symbols) <= limits.max_markets
                or any(type(s) is not str for s in symbols) or len(set(symbols)) != len(symbols)):
            raise SourceError('distinct acquisition symbols exceed/violate market capacity')
        if len(symbols) * len(CHANNEL_SUFFIX) > limits.max_subscriptions:
            raise SourceError('archived subscription capacity exceeded')
        rows = metadata.get('markets')
        if (metadata.get('venue') not in ('MEXC', 'mexc') or metadata.get('market_type') != 'spot'
                or metadata.get('precision_mode') != 4 or type(rows) is not dict
                or set(rows) != set(symbols)):
            raise SourceError('venue/type/precision or config-metadata universe mismatch')
        wire, ids, selected = {}, {}, {}
        for symbol in symbols:
            row = rows[symbol]
            if type(row) is not dict:
                raise SourceError('market row must be explicit metadata')
            bound = dict(max_bytes=limits.max_identifier_bytes)
            base, quote = token(row.get('base'), 'base', **bound), token(row.get('quote'), 'quote', **bound)
            base_id = token(row.get('baseId'), 'baseId', **bound)
            quote_id = token(row.get('quoteId'), 'quoteId', **bound)
            native_id = token(row.get('id'), 'native id', **bound)
            info, precision = row.get('info'), row.get('precision')
            if (row.get('symbol') != symbol or symbol != f'{base}/{quote}' or base == quote
                    or row.get('spot') is not True or row.get('type') != 'spot'
                    or any(row.get(flag) is not False and row.get(flag) is not None for flag in ('contract','swap','future','option'))
                    or type(info) is not dict or info.get('symbol') != native_id
                    or info.get('baseAsset') != base_id or info.get('quoteAsset') != quote_id
                    or native_id in wire):
                raise SourceError('incoherent/non-spot/ambiguous native market metadata: ' + symbol)
            if (type(precision) is not dict or any(type(precision.get(key)) not in (int,float)
                    or not math.isfinite(precision[key]) or precision[key] <= 0 for key in ('price','amount'))):
                raise SourceError('finite positive MEXC tick-size precision required: ' + symbol)
            wire[native_id], ids[symbol], selected[symbol] = symbol, native_id, deepcopy(row)
        topics = tuple(f'spot@public.aggre.{suffix}.v3.api.pb@100ms@{ids[symbol]}'
            for symbol in symbols for suffix in CHANNEL_SUFFIX.values())
        declared = config.get('subscriptions', list(topics))
        if (type(declared) is not list or any(type(t) is not str for t in declared)
                or len(declared) != len(topics) or len(set(declared)) != len(declared)
                or set(declared) != set(topics)):
            raise SourceError('declared subscription plan differs from verified public protocol')
        object.__setattr__(self, 'symbols', tuple(symbols))
        object.__setattr__(self, 'wire_symbols', MappingProxyType(wire))
        object.__setattr__(self, 'symbol_ids', MappingProxyType(ids))
        object.__setattr__(self, 'subscriptions', topics)
        object.__setattr__(self, 'limits', limits)
        object.__setattr__(self, '_markets', MappingProxyType(selected))

    @property
    def markets(self):
        return deepcopy(dict(self._markets))

    def require(self, symbol):
        if type(symbol) is not str or symbol not in self.symbol_ids:
            raise SourceError('symbol is outside verified acquisition universe')
        return symbol

    def resolve(self, native_id):
        if type(native_id) is not str or native_id not in self.wire_symbols:
            raise SourceError('native id is outside verified acquisition universe')
        return self.wire_symbols[native_id]
