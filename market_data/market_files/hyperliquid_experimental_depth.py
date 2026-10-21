"""Quarantined depth observations, explicitly NOT the native V2 feed profile.

The public aggregation request is documented; bucket geometry and `spread`
semantics are not established by the official schemas. No aggregate notional is
returned. Only actual full-precision levels support the visible lower bound.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
from common.research_encoding import digest
from market_data.market_files.hyperliquid_spot import parse_l2_snapshot,HyperliquidDataError

VISIBLE_PROFILE='HL_VISIBLE_FULL_PRECISION_DEPTH_LOWER_BOUND_V1'




def _decimal_text(value):
    # Products of finite decimal inputs have terminating decimal expansions.
    with localcontext() as ctx:
        ctx.prec=len(str(abs(value.numerator)))+len(str(value.denominator))+4
        return str(Decimal(value.numerator)/Decimal(value.denominator))


def visible_depth(payload, instrument, *, request, profile=VISIBLE_PROFILE):
    """Exact visible quote notional in the ORIGINAL touch-relative ten-bps band.

    An unseen nonnegative suffix can only increase depth. Completeness stays
    UNKNOWN unless a strictly external level witnesses each band boundary.
    Fraction arithmetic avoids Decimal context and float upward-rounding claims.
    Caller provenance must establish a full-precision request; the wire alone
    does not echo request parameters. This is never an aggregate adapter.
    """
    if profile != VISIBLE_PROFILE:raise HyperliquidDataError('unsupported visible profile')
    if (type(request) is not dict or set(request)-{'type','coin','nSigFigs','fast'}
            or request.get('type')!='l2Book' or request.get('coin')!=instrument.coin
            or request.get('nSigFigs') is not None
            or ('fast' in request and type(request['fast']) is not bool)):
        raise HyperliquidDataError('full precision request provenance required')
    s=parse_l2_snapshot(payload,instrument)
    sides={}
    for name,levels,direction in (('BID',s.bids,-1),('ASK',s.asks,1)):
        for level in levels:
            if any(abs(v.adjusted())>100 or len(v.as_tuple().digits)>128 for v in (level.price,level.size)):
                raise HyperliquidDataError('experimental exact arithmetic budget')
        touch=Fraction(levels[0].price);cutoff=touch*(1+Fraction(direction,1000))
        inside=lambda price:price>=cutoff if direction<0 else price<=cutoff
        notional=sum((Fraction(l.price)*Fraction(l.size) for l in levels if inside(Fraction(l.price))),Fraction())
        complete=Fraction(levels[-1].price)<cutoff if direction<0 else Fraction(levels[-1].price)>cutoff
        value=_decimal_text(notional)
        sides[name]=dict(visible_lower_bound_quote=value,exact_full_band_quote=value if complete else None,
            full_band_status='EXACT_BY_EXTERNAL_WITNESS' if complete else 'UNKNOWN',
            cutoff_price=_decimal_text(cutoff),levels_observed=len(levels))
    return dict(profile=profile,operational_use=False,native_v2_eligible=False,
        band_bps=10,anchor='PER_SIDE_FULL_PRECISION_TOUCH',raw_canonical_sha256=digest(payload),
        instrument=instrument.payload(),request=dict(request),exchange_time_ms=s.exchange_time_ms,sides=sides)
