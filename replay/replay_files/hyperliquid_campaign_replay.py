"""Replay the SAME native selection/portfolio/simulation, without network or credentials."""
from pathlib import Path
from copy import deepcopy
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
                    campaign_factory=HyperliquidCampaign):
    header,manifest=recording_info(capture_path,allow_incomplete=allow_incomplete)
    changed=queue_multiplier is not None or strategy is not None
    header=deepcopy(header)
    if queue_multiplier is not None:header['config']['queue_multiplier']=queue_multiplier
    if strategy is not None:header['config']['policy']=strategy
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
