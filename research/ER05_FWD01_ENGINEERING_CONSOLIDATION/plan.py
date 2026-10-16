"""Finite offline FWD-L declaration; archived Q0 shape is never fresh authority."""
import argparse
import json
from pathlib import Path

from recovery.recovery_files import state_codec as codec
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.plan import build_plan as historical_plan
from research.run_mexc_supervised_paper import validate_paper_plan
from .safety import PROFILE, PARENT_SHA256, STORAGE, profile_config, validate_profile, fwd_timing


def build_plan(q0_summary, market_metadata, *, duration_s=1800, profile=PROFILE):
    plan, timing=historical_plan(q0_summary,market_metadata,duration_s=duration_s)
    plan['trial'],timing=fwd_timing(plan['trial'],timing)
    if profile not in STORAGE:
        raise ValueError('unknown explicit FWD safety profile')
    storage=dict(STORAGE[profile])
    # Key order of V1 is preserved byte for byte; V2 appends its diagnostics declaration.
    plan['owner_inputs'].update(safety_profile=profile,checkpoint_version=storage.pop('checkpoint_version'),
                                incremental_recovery=True,fwd_timing_declaration=timing,**storage)
    plan['risk_config']=codec.config_payload(profile_config(pending_new_ms=plan['trial']['pending_new_timeout_ms'],
        cancel_pending_ms=plan['trial']['cancel_pending_timeout_ms']))
    diff=validate_profile(plan)
    validate_paper_plan(plan)
    declaration=dict(profile=profile,parent_protocol_sha256=PARENT_SHA256,risk_diff=diff,timing=timing,
        status='OFFLINE_DECLARATION_NOT_AUTHORIZATION',resource_limits=dict(
            frames=plan['max_frames'],frame_bytes=plan['max_bytes'],evidence_bytes=plan['evidence_max_bytes'],
            trade_ids=plan['trade_retention_limit'],pending_events=plan['max_pending_events'],
            max_trial_cycles=plan['trial']['max_trial_cycles'],
            max_scheduled_active_ms=plan['trial']['max_trial_cycles']*plan['trial']['cadence_ms']),
        ram_qualification='SEE_G2_RESIDUALS_DISPOSITION_NOT_AN_ENFORCED_RSS_LIMIT',
        economic_policy='E3B4_UNCHANGED_EXCEPT_DECLARED_HEALTH_AND_TIMEOUTS')
    return plan,declaration


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('q0','metadata','output'): p.add_argument('--'+name,required=True)
    p.add_argument('--duration-s',type=int,default=1800)
    p.add_argument('--profile',choices=tuple(STORAGE),default=PROFILE)
    a=p.parse_args()
    metadata=json.loads(Path(a.metadata).read_bytes())
    metadata=metadata.get('markets',metadata).get('ETH/USDT',metadata)
    plan,declaration=build_plan(json.loads(Path(a.q0).read_bytes()),metadata,duration_s=a.duration_s,profile=a.profile)
    out=Path(a.output); out.mkdir(parents=True,exist_ok=False)
    for name,value in (('PLAN_DRAFT.json',plan),(a.profile+'.json',declaration)):
        (out/name).write_text(json.dumps(value,indent=1,sort_keys=True)+'\n',encoding='utf-8')


if __name__=='__main__': main()
