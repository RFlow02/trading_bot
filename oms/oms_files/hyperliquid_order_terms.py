"""Canonical Hyperliquid Spot order terms, fixed before Risk and verified, never corrected, at the wire.

Venue rules (official tick-and-lot-size, error-responses docs):
- price: at most 5 significant figures and at most 8 - szDecimals decimals; integer prices are always valid;
- size: at most szDecimals decimals;
- notional: at least 10 units of the quote token (MinTradeSpotNtl);
- maker-only is limit + tif "Alo"; a post-only order that would match is rejected by the venue (BadAloPx).

Canonicalization is directional and exact (Decimal): a BID price only moves down, an ASK price only up, a size only
down, so the canonical order is never more aggressive, larger or more expensive than the intent it came from. The
wire builder emits exactly these terms with tif Alo; `verify_order_action` refuses any payload that differs from the
approved terms instead of rounding it (CCXT's own create-order path rounds size half-up and lets an explicit
timeInForce override postOnly: neither may run after Risk).
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import hashlib
import re

SPOT_MAX_DECIMALS = 8
MAX_SIGNIFICANT_FIGURES = 5
MIN_SPOT_NOTIONAL = Decimal(10)
_CLOID = re.compile(r'0x[0-9a-f]{32}\Z')
_WIRE_KEYS = ('a', 'b', 'p', 's', 'r', 't', 'c')


class OrderTermsError(ValueError):
    pass


def _exact(value, name):
    if type(value) is Decimal:
        result = value
    elif type(value) in (int, float) and type(value) is not bool:
        result = Decimal(str(value)) if type(value) is float else Decimal(value)
    elif type(value) is str:
        result = Decimal(value)
    else:
        raise OrderTermsError(name + ' must be a number')
    if not result.is_finite() or result <= 0:
        raise OrderTermsError(name + ' must be finite and positive')
    return result


def _sz_decimals(value):
    if type(value) is not int or not 0 <= value <= SPOT_MAX_DECIMALS:
        raise OrderTermsError('szDecimals must be an integer in [0, 8]')
    return value


def price_quantum(price, sz_decimals):
    """Smallest price increment allowed at this magnitude (1 for prices >= 10000: integers are always valid)."""
    price, sz_decimals = _exact(price, 'price'), _sz_decimals(sz_decimals)
    magnitude = price.adjusted()  # floor(log10(price)) for a positive Decimal
    exponent = max(-(SPOT_MAX_DECIMALS - sz_decimals), min(0, magnitude - (MAX_SIGNIFICANT_FIGURES - 1)))
    return Decimal(1).scaleb(exponent)


def is_valid_price(price, sz_decimals):
    price = _exact(price, 'price')
    if price == price.to_integral_value():
        return True
    decimals = -price.normalize().as_tuple().exponent
    digits = len(price.normalize().as_tuple().digits)
    return decimals <= SPOT_MAX_DECIMALS - _sz_decimals(sz_decimals) and digits <= MAX_SIGNIFICANT_FIGURES


def canonical_price(intent, side, sz_decimals):
    """Largest valid price <= intent for a BID, smallest valid price >= intent for an ASK; None if none is positive."""
    intent = _exact(intent, 'price')
    if side not in ('BID', 'ASK'):
        raise OrderTermsError('side must be BID or ASK')
    rounding = ROUND_FLOOR if side == 'BID' else ROUND_CEILING
    price = intent.quantize(price_quantum(intent, sz_decimals), rounding=rounding)
    if price <= 0:
        return None
    # Rounding can cross a power of ten (e.g. 9.99996 -> 10.0000); the coarser grid there still holds the value.
    if not is_valid_price(price, sz_decimals):
        price = price.quantize(price_quantum(price, sz_decimals), rounding=rounding)
    return price.normalize() if price != price.to_integral_value() else price.to_integral_value()


def canonical_size(quantity, sz_decimals):
    quantity = _exact(quantity, 'quantity')
    return quantity.quantize(Decimal(1).scaleb(-_sz_decimals(sz_decimals)), rounding=ROUND_FLOOR)


def wire_decimal(value):
    """Hyperliquid wire text: no exponent, no trailing zeros (signing requires trailing zeros removed)."""
    value = _exact(value, 'value')
    text = format(value.normalize(), 'f')
    return text


def cloid_for(namespace, client_order_id):
    """Stable 128-bit client order id, scoped by namespace (network, account, signer, instrument, session)."""
    if type(namespace) is not str or not namespace or type(client_order_id) is not str or not client_order_id:
        raise OrderTermsError('cloid namespace and client order id must be non-empty text')
    return '0x' + hashlib.sha256((namespace + '\0' + client_order_id).encode()).hexdigest()[:32]


@dataclass(frozen=True)
class CanonicalOrder:
    asset_id: int
    side: str
    price: Decimal
    size: Decimal
    sz_decimals: int
    cloid: str

    def __post_init__(self):
        if type(self.asset_id) is not int or not 10000 <= self.asset_id < 100_000_000:
            raise OrderTermsError('spot asset id must be 10000 + pair index')
        if self.side not in ('BID', 'ASK'):
            raise OrderTermsError('side must be BID or ASK')
        if type(self.price) is not Decimal or type(self.size) is not Decimal:
            raise OrderTermsError('canonical terms are exact Decimals')
        if not is_valid_price(self.price, self.sz_decimals):
            raise OrderTermsError('price is not on the venue grid')
        if self.size <= 0 or canonical_size(self.size, self.sz_decimals) != self.size:
            raise OrderTermsError('size is not a positive multiple of the lot')
        if self.price*self.size < MIN_SPOT_NOTIONAL:
            raise OrderTermsError('notional below the venue minimum')
        if type(self.cloid) is not str or not _CLOID.fullmatch(self.cloid):
            raise OrderTermsError('cloid must be 0x + 32 lower-case hex digits')

    @property
    def notional(self):
        return self.price*self.size

    def wire(self):
        return {'a': self.asset_id, 'b': self.side == 'BID', 'p': wire_decimal(self.price),
                's': wire_decimal(self.size), 'r': False, 't': {'limit': {'tif': 'Alo'}}, 'c': self.cloid}


@dataclass(frozen=True)
class OrderRejection:
    side: str
    reason: str


def canonicalize(*, asset_id, sz_decimals, side, intent_price, intent_quantity, best_bid, best_ask, cloid):
    """Exact venue terms for one passive intent, or a reasoned rejection. Never more aggressive, larger or costlier."""
    price = canonical_price(intent_price, side, sz_decimals)
    if price is None:
        return OrderRejection(side, 'NO_VALID_PRICE')
    bid, ask = _exact(best_bid, 'best_bid'), _exact(best_ask, 'best_ask')
    if not bid < ask:
        return OrderRejection(side, 'DECISION_BBO_INVALID')
    if (side == 'BID' and price >= ask) or (side == 'ASK' and price <= bid):
        return OrderRejection(side, 'WOULD_CROSS_AT_DECISION')
    size = canonical_size(intent_quantity, sz_decimals)
    if size <= 0:
        return OrderRejection(side, 'SIZE_BELOW_LOT')
    if price*size < MIN_SPOT_NOTIONAL:
        return OrderRejection(side, 'BELOW_MIN_NOTIONAL')
    return CanonicalOrder(asset_id, side, price, size, sz_decimals, cloid)


def maker_only_order_action(orders):
    """The unsigned order action for approved canonical orders, tif Alo only, no builder field."""
    if not orders or not all(isinstance(order, CanonicalOrder) for order in orders):
        raise OrderTermsError('at least one CanonicalOrder required')
    if len({order.cloid for order in orders}) != len(orders):
        raise OrderTermsError('duplicate cloid in one action')
    return {'type': 'order', 'orders': [order.wire() for order in orders], 'grouping': 'na'}


def verify_order_action(action, approved):
    """Refuse (never repair) any action that is not exactly the approved maker-only terms."""
    expected = maker_only_order_action(approved)
    if type(action) is not dict or list(action) != ['type', 'orders', 'grouping']:
        raise OrderTermsError('order action shape differs from the approved maker-only action')
    if action['type'] != 'order' or action['grouping'] != 'na':
        raise OrderTermsError('only an ungrouped order action is allowed')
    if type(action['orders']) is not list or len(action['orders']) != len(expected['orders']):
        raise OrderTermsError('order count differs from the approved terms')
    for wire, approved_wire in zip(action['orders'], expected['orders']):
        if type(wire) is not dict or tuple(wire) != _WIRE_KEYS:
            raise OrderTermsError('order wire fields differ from the approved maker-only wire')
        if wire['t'] != {'limit': {'tif': 'Alo'}}:
            raise OrderTermsError('only limit tif Alo is allowed on the maker path')
        if wire['r'] is not False or type(wire['b']) is not bool or type(wire['a']) is not int:
            raise OrderTermsError('order wire types differ from the approved maker-only wire')
        if wire != approved_wire:
            raise OrderTermsError('order wire terms differ from the approved terms')
    return True
