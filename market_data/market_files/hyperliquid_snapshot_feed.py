"""Explicit full-precision fast snapshot contract; no aggregate compatibility.

Observed fast WS responses echo fast:true and contain at most five levels.
Only this declared mode may unwrap that exact metadata field. Core validation
remains the native strict parser; unknown fields/modes fail closed.
"""
from market_data.market_files.hyperliquid_spot import parse_l2_snapshot,HyperliquidDataError


def snapshot_core(payload,instrument,*,fast=False):
    if type(fast) is not bool:raise HyperliquidDataError('explicit snapshot feed mode required')
    if fast:
        if type(payload) is not dict or set(payload)!={'coin','time','levels','fast'} or payload['fast'] is not True:
            raise HyperliquidDataError('fast snapshot requires exact fast:true envelope')
        core={k:payload[k] for k in ('coin','time','levels')}
    else:core=payload
    snapshot=parse_l2_snapshot(core,instrument)
    if fast and any(len(levels)>5 for levels in (snapshot.bids,snapshot.asks)):
        raise HyperliquidDataError('fast snapshot exceeds five-level prefix')
    return core
