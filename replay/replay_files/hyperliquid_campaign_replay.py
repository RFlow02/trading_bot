"""Replay the SAME native selection/portfolio/simulation, without network or credentials."""
from pathlib import Path
from copy import deepcopy
from decimal import Decimal
from orchestration.hyperliquid_campaign import HyperliquidCampaign,jsonable
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording


class ReplayAudit:
    def __init__(self,rows,strict=True):self.rows=iter(rows);self.index=0;self.strict=strict
    def append(self,kind,payload):
        if self.strict:
            if (kind,jsonable(payload))!=next(self.rows,None):
                raise ValueError('REPLAY_EVENT_OR_DECISION_DIFFERS_AT_'+str(self.index))
        self.index+=1


def replay_campaign(capture_path,output,*,allow_incomplete=False,queue_multiplier=None,strategy=None,
                    campaign_factory=HyperliquidCampaign,g2_changes=None,per_pair_quote=None,g2_start_fill=None):
    """g2_changes: G2Config fields replacing the recorded ones (a counterfactual policy on the same market frames;
    Paper orders never moved the venue, so every recorded frame stays valid for any policy).
    per_pair_quote: capacity counterfactual, every pair's budget (virtual quote = max_pairs x it); Paper fills stay
    bounded by the recorded trades and queues, but a larger order is assumed not to change what others traded.
    g2_start_fill: 'VISIBLE_BOOK_WALK' prices the G2 start buy across the visible ask levels."""
    header,manifest=recording_info(capture_path,allow_incomplete=allow_incomplete)
    changed=(queue_multiplier is not None or strategy is not None or bool(g2_changes) or per_pair_quote is not None
             or g2_start_fill is not None)
    header=deepcopy(header)
    if queue_multiplier is not None:header['config']['queue_multiplier']=queue_multiplier
    if strategy is not None:header['config']['policy']=strategy
    if g2_changes:
        from dataclasses import fields
        from quote_engine.quote_files.adaptive_grid import G2Config
        g2=(header.get('continuous') or {}).get('g2')
        if g2 is None or not set(g2_changes)<={f.name for f in fields(G2Config)}:
            raise ValueError('G2 counterfactual requires a G2 capture and known G2 fields')
        g2['config'].update(g2_changes)
    if per_pair_quote is not None:
        quote=Decimal(str(per_pair_quote))
        if not quote.is_finite() or quote<=0:raise ValueError('positive finite per-pair quote required')
        header['config']['per_pair_quote']=str(quote)
        header['config']['virtual_quote']=str(quote*header['config']['max_pairs'])
    if g2_start_fill is not None:
        g2=(header.get('continuous') or {}).get('g2')
        if g2 is None:raise ValueError('a G2 start fill requires a G2 capture')
        g2['start_fill']=g2_start_fill
    strict=manifest['status']=='COMPLETE' and not changed
    sink=ReplayAudit(iter_recording(capture_path,manifest),strict)
    campaign=campaign_factory(Path(output),header,sink)
    inputs=iter_recording(capture_path,manifest)
    try:
        for kind,payload in inputs:
            if kind=='frame':campaign.process(payload)
        report=campaign.finish()
        if strict and next(sink.rows,None) is not None:raise ValueError('REPLAY_UNCONSUMED_OUTPUT_RECORDS')
    finally:
        try:campaign.close_resources()
        finally:inputs.close();sink.rows.close()
    return dict(status='EXACT_REPLAY' if strict else 'COUNTERFACTUAL' if changed else 'RECONSTRUCTED_PREFIX_NOT_RESUME_APPROVAL',
                report=report,events_checked=sink.index,network=False,
                source_complete=manifest['status']=='COMPLETE',configuration_changed=changed)
