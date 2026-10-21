"""Observed aggregate syntax, quarantined from Market State and native V2.

No official bucket/spread semantics are inferred from syntactic compatibility.
"""
from decimal import Decimal,InvalidOperation
from common.research_encoding import digest
from market_data.market_files.hyperliquid_spot import parse_l2_snapshot,HyperliquidDataError
AGGREGATE_PROFILE='HL_AGGREGATE_OBSERVED_SCHEMA_QUARANTINE_V1'

def inspect_aggregate(payload, instrument, *, n_sig_figs, mantissa=None, profile=AGGREGATE_PROFILE):
    """Explicit observed HTTP schema, NOT an official semantic/version assertion.

    `spread` is retained verbatim as metadata; it is not required to equal the
    rounded top ask minus bid. Unknown keys, versions and request modes fail.
    """
    if profile != AGGREGATE_PROFILE:raise HyperliquidDataError('unsupported quarantine profile')
    if type(n_sig_figs) is not int or n_sig_figs not in (2,3,4,5):
        raise HyperliquidDataError('explicit aggregate request required')
    if mantissa is not None and (n_sig_figs != 5 or type(mantissa) is not int or mantissa not in (1,2,5)):
        raise HyperliquidDataError('unsupported aggregate mantissa')
    if type(payload) is not dict or set(payload) not in ({'coin','time','levels'},{'coin','time','levels','spread'}):
        raise HyperliquidDataError('unsupported observed aggregate schema')
    spread=payload.get('spread')
    if 'spread' in payload:
        try:
            if type(spread) is not str:raise ValueError('spread must be decimal text')
            value=Decimal(spread)
            if not value.is_finite() or value < 0:raise ValueError('invalid spread')
        except (ValueError,InvalidOperation) as error:
            raise HyperliquidDataError('invalid observed spread metadata') from error
    snapshot=parse_l2_snapshot({k:payload[k] for k in ('coin','time','levels')},instrument)
    return dict(profile=profile,operational_use=False,native_v2_eligible=False,
        raw_canonical_sha256=digest(payload),instrument=instrument.payload(),exchange_time_ms=snapshot.exchange_time_ms,
        request=dict(nSigFigs=n_sig_figs,mantissa=mantissa),spread_metadata=spread,
        spread_semantics='UNVERIFIED',bucket_geometry='UNVERIFIED',full_band_depth=None,
        aggregate_notional=None,bid_levels=len(snapshot.bids),ask_levels=len(snapshot.asks))
