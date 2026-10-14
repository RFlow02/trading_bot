"""Explicit SYNTHETIC fixtures. Cohort names are test data, never decoder defaults."""
import json
from pathlib import Path

from .markets import MarketUniverse
from .native_decoder import NativeDecoder

COHORT_SYMBOLS = tuple(json.loads(Path(__file__).with_name('INPUT_FREEZE.json').read_text(encoding='utf-8'))['input_provenance']['symbols'])


def market(symbol, *, base_id=None, quote_id=None):
    base, quote = symbol.split('/')
    base_id, quote_id = base_id or base, quote_id or quote
    native_id = base_id + quote_id
    return dict(symbol=symbol, id=native_id, base=base, quote=quote, baseId=base_id, quoteId=quote_id,
        spot=True, type='spot', contract=False, swap=False, future=False, option=False,
        active=False, precision=dict(price=0.01, amount=0.01),
        info=dict(symbol=native_id, baseAsset=base_id, quoteAsset=quote_id, isSpotTradingAllowed=False))


def metadata(symbols, *, rows=None):
    return dict(venue='MEXC', market_type='spot', precision_mode=4,
                markets=rows or {s: market(s) for s in symbols}, fixture='SYNTHETIC_NOT_LIVE')


def fixture_universe(symbols=COHORT_SYMBOLS, *, limits=None):
    kwargs = {} if limits is None else dict(limits=limits)
    return MarketUniverse(dict(symbols=list(symbols)), metadata(symbols), **kwargs)


def fixture_decoder(**kwargs):
    return NativeDecoder(fixture_universe(), **kwargs)
