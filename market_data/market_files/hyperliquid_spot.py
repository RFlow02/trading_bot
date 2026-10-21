"""Hyperliquid Spot instrument identity and L2 snapshot book (pure, offline, no network).

Identity comes from `spotMeta` only: a pair is bound to its network, pair index (spot asset id 10000 + index), wire
coin name and the base/quote *token ids*; nothing is derived from a ticker spelling, and a token name is never enough
to select a market (several tokens may share a name). The pair index is not the position in the universe list.

Hyperliquid publishes L2 as full snapshots (at most 20 levels per side), not deltas: every snapshot replaces the
book. BBO, sizes and quote-notional depth for MarketState come from one snapshot, with the exchange time and the local
receive time kept separate. Depth outside the published levels is unknown, never zero: `*_depth_band_covered` says
whether the published levels reach the full band.
"""
from dataclasses import dataclass
from decimal import Decimal
import re

from market_data.market_files.book_integrity import BookValidity

NETWORKS = ('mainnet', 'testnet')
SPOT_ASSET_OFFSET = 10000
MAX_L2_LEVELS = 20
_TOKEN_ID = re.compile(r'0x[0-9a-f]{32}\Z')
_TOKEN_NAME = re.compile(r'[A-Za-z0-9]{1,20}\Z')


class HyperliquidDataError(ValueError):
    pass


@dataclass(frozen=True)
class HyperliquidSpotInstrument:
    network: str
    coin: str
    pair_index: int
    base: str
    quote: str
    base_token_id: str
    quote_token_id: str
    sz_decimals: int

    def __post_init__(self):
        if self.network not in NETWORKS:
            raise HyperliquidDataError('network must be mainnet or testnet')
        if type(self.pair_index) is not int or self.pair_index < 0:
            raise HyperliquidDataError('pair index must be a nonnegative integer')
        for name in (self.base, self.quote):
            if type(name) is not str or not _TOKEN_NAME.fullmatch(name):
                raise HyperliquidDataError('token names must be short alphanumeric text')
        for token_id in (self.base_token_id, self.quote_token_id):
            if type(token_id) is not str or not _TOKEN_ID.fullmatch(token_id):
                raise HyperliquidDataError('token ids must be 0x + 32 lower-case hex digits')
        if self.base_token_id == self.quote_token_id:
            raise HyperliquidDataError('base and quote tokens must differ')
        if type(self.sz_decimals) is not int or not 0 <= self.sz_decimals <= 8:
            raise HyperliquidDataError('szDecimals must be an integer in [0, 8]')
        if self.coin != f'@{self.pair_index}' and self.coin != f'{self.base}/{self.quote}':
            raise HyperliquidDataError('coin must be @<pair index> or the canonical BASE/QUOTE name')

    @property
    def asset_id(self):
        return SPOT_ASSET_OFFSET + self.pair_index

    @property
    def symbol(self):
        """Registry key is the metadata wire identity, never a derived BASE/QUOTE."""
        return self.coin

    def payload(self):
        return dict(network=self.network, coin=self.coin, pair_index=self.pair_index, base=self.base,
                    quote=self.quote, base_token_id=self.base_token_id, quote_token_id=self.quote_token_id,
                    sz_decimals=self.sz_decimals)

    @classmethod
    def from_payload(cls, value):
        fields = ('network', 'coin', 'pair_index', 'base', 'quote', 'base_token_id', 'quote_token_id', 'sz_decimals')
        if type(value) is not dict or set(value) != set(fields):
            raise HyperliquidDataError('instrument payload fields differ')
        return cls(**{k: value[k] for k in fields})


def instruments_from_spot_meta(meta, network):
    """Every spot pair of one `spotMeta` response, keyed by wire coin; malformed or ambiguous metadata is refused."""
    if type(meta) is not dict or type(meta.get('tokens')) is not list or type(meta.get('universe')) is not list:
        raise HyperliquidDataError('spotMeta must have tokens and universe lists')
    tokens = {}
    for token in meta['tokens']:
        index = token.get('index') if type(token) is dict else None
        if type(index) is not int or index in tokens:
            raise HyperliquidDataError('token index missing or duplicated')
        tokens[index] = token
    if len({t.get('tokenId') for t in tokens.values()}) != len(tokens):
        raise HyperliquidDataError('token id duplicated')
    instruments, indices = {}, set()
    for pair in meta['universe']:
        if type(pair) is not dict or type(pair.get('tokens')) is not list or len(pair['tokens']) != 2:
            raise HyperliquidDataError('pair must name exactly two token indices')
        if pair.get('index') in indices or pair.get('name') in instruments:
            raise HyperliquidDataError('pair index or name duplicated')
        base, quote = (tokens.get(i) for i in pair['tokens'])
        if base is None or quote is None:
            raise HyperliquidDataError('pair references an unknown token')
        instrument = HyperliquidSpotInstrument(network, pair.get('name'), pair.get('index'), base.get('name'),
                                               quote.get('name'), base.get('tokenId'), quote.get('tokenId'),
                                               base.get('szDecimals'))
        indices.add(instrument.pair_index)
        instruments[instrument.coin] = instrument
    return instruments


def resolve_by_token_ids(instruments, base_token_id, quote_token_id):
    matches = [i for i in instruments.values()
               if (i.base_token_id, i.quote_token_id) == (base_token_id, quote_token_id)]
    if len(matches) != 1:
        raise HyperliquidDataError('token ids must identify exactly one spot pair')
    return matches[0]


@dataclass(frozen=True)
class L2Level:
    price: Decimal
    size: Decimal
    orders: int


@dataclass(frozen=True)
class L2Snapshot:
    coin: str
    exchange_time_ms: int
    bids: tuple
    asks: tuple


def _levels(raw, side):
    if type(raw) is not list or not 1 <= len(raw) <= MAX_L2_LEVELS:
        raise HyperliquidDataError(side + ' levels must be a list of 1..20 levels')
    levels = []
    for level in raw:
        if type(level) is not dict or set(level) != {'px', 'sz', 'n'}:
            raise HyperliquidDataError('level must have exactly px, sz, n')
        if type(level['px']) is not str or type(level['sz']) is not str:
            raise HyperliquidDataError('level price and size must be decimal text')
        price, size = Decimal(level['px']), Decimal(level['sz'])
        if not (price.is_finite() and size.is_finite() and price > 0 and size > 0):
            raise HyperliquidDataError('level price and size must be finite and positive')
        if type(level['n']) is not int or level['n'] < 1:
            raise HyperliquidDataError('level order count must be a positive integer')
        levels.append(L2Level(price, size, level['n']))
    prices = [l.price for l in levels]
    ordered = sorted(prices, reverse=(side == 'bid'))
    if prices != ordered or len(set(prices)) != len(prices):
        raise HyperliquidDataError(side + ' levels must be strictly ordered away from the touch')
    return tuple(levels)


def parse_l2_snapshot(payload, instrument):
    if type(payload) is not dict or set(payload) - {'coin', 'time', 'levels'}:
        raise HyperliquidDataError('l2 snapshot must have coin, time, levels')
    if payload.get('coin') != instrument.coin:
        raise HyperliquidDataError('l2 snapshot coin differs from the instrument')
    if type(payload.get('time')) is not int or payload['time'] <= 0:
        raise HyperliquidDataError('l2 snapshot exchange time missing')
    levels = payload.get('levels')
    if type(levels) is not list or len(levels) != 2:
        raise HyperliquidDataError('l2 snapshot must have bid and ask level lists')
    snapshot = L2Snapshot(payload['coin'], payload['time'], _levels(levels[0], 'bid'), _levels(levels[1], 'ask'))
    if not snapshot.bids[0].price < snapshot.asks[0].price:
        raise HyperliquidDataError('crossed or locked snapshot')
    return snapshot


@dataclass(frozen=True)
class SnapshotStatus:
    """Book status object read by book_integrity.raw_book_consumable (it reads `.state`)."""
    state: BookValidity


class L2SnapshotBook:
    """Latest-snapshot book: each valid snapshot replaces everything; exchange time never goes backwards."""

    def __init__(self, instrument, depth_distance_percentage=0.5):
        self.instrument, self.distance = instrument, Decimal(str(depth_distance_percentage))
        self.snapshot, self.received_ms, self.duplicates = None, None, 0

    def apply(self, payload, received_ms):
        snapshot = parse_l2_snapshot(payload, self.instrument)
        if type(received_ms) is not int or received_ms <= 0:
            raise HyperliquidDataError('local receive time required')
        current = self.snapshot
        if current is not None:
            if snapshot.exchange_time_ms < current.exchange_time_ms:
                raise HyperliquidDataError('snapshot exchange time went backwards')
            if snapshot.exchange_time_ms == current.exchange_time_ms:
                if snapshot != current:
                    raise HyperliquidDataError('conflicting snapshots at the same exchange time')
                self.duplicates += 1
                return False
        self.snapshot, self.received_ms = snapshot, received_ms
        return True

    def invalidate(self):
        """Disconnect/gap: nothing from the previous snapshot may be used until a new one arrives."""
        self.snapshot, self.received_ms = None, None

    def raw_state_fields(self):
        """Fields for MarketState in the existing units (float prices, base sizes, quote-notional depth)."""
        s = self.snapshot
        if s is None:
            # Explicitly INVALID: a missing status would read as consumable to raw_book_consumable.
            return dict(_book_status=SnapshotStatus(BookValidity.INVALID), best_bid=None, best_ask=None, bid_quantity=None, ask_quantity=None,
                        bid_depth=None, ask_depth=None, ticker_timestamp_ms=None, ticker_received_ms=None,
                        depth_timestamp_ms=None, depth_received_ms=None)
        band = self.distance/100
        low, high = s.bids[0].price*(1 - band), s.asks[0].price*(1 + band)
        bid_depth = sum((l.price*l.size for l in s.bids if l.price >= low), Decimal(0))
        ask_depth = sum((l.price*l.size for l in s.asks if l.price <= high), Decimal(0))
        return dict(
            _book_status=SnapshotStatus(BookValidity.ACTIVE),
            best_bid=float(s.bids[0].price), best_ask=float(s.asks[0].price),
            bid_quantity=float(s.bids[0].size), ask_quantity=float(s.asks[0].size),
            bid_depth=float(bid_depth), ask_depth=float(ask_depth),
            bid_depth_band_covered=s.bids[-1].price < low, ask_depth_band_covered=s.asks[-1].price > high,
            ticker_timestamp_ms=s.exchange_time_ms, ticker_received_ms=self.received_ms,
            depth_timestamp_ms=s.exchange_time_ms, depth_received_ms=self.received_ms)
