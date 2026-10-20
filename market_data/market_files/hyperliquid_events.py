"""Validated public-only Hyperliquid events. No account or execution API."""
from decimal import Decimal
import math
from market_data.market_files.hyperliquid_spot import HyperliquidDataError


def trade_identity(raw, coin):
    if type(raw) is not dict or raw.get('coin') != coin or raw.get('side') not in ('B', 'A'):
        raise HyperliquidDataError('public trade coin/side differs')
    if type(raw.get('time')) is not int or raw['time'] <= 0 or type(raw.get('tid')) is not int or not 0 <= raw['tid'] < 2**50:
        raise HyperliquidDataError('public trade time/tid invalid')
    for name in ('px', 'sz'):
        if type(raw.get(name)) is not str:
            raise HyperliquidDataError('decimal text required')
        value = Decimal(raw[name])
        if not value.is_finite() or value <= 0 or not math.isfinite(float(value)) or float(value)<=0:
            raise HyperliquidDataError('positive finite trade terms required')
    return f"{raw['time']}:{coin}:{raw['tid']}", (Decimal(raw['px']), Decimal(raw['sz']), raw['side'], raw['time'])


def bbo_fields(raw, coin):
    if type(raw) is not dict or raw.get('coin') != coin or type(raw.get('time')) is not int or raw['time'] <= 0:
        raise HyperliquidDataError('BBO identity/time invalid')
    levels = raw.get('bbo')
    if type(levels) is not list or len(levels) != 2 or any(type(x) is not dict for x in levels):
        raise HyperliquidDataError('two nonempty BBO levels required')
    prices = []
    for level in levels:
        p, s = Decimal(level['px']), Decimal(level['sz'])
        if not (p.is_finite() and s.is_finite() and p > 0 and s > 0 and math.isfinite(float(p)) and math.isfinite(float(s)) and float(p)>0 and float(s)>0):
            raise HyperliquidDataError('invalid BBO price/size')
        prices.append(float(p))
    if prices[0] >= prices[1]:
        raise HyperliquidDataError('crossed BBO')
    return prices
