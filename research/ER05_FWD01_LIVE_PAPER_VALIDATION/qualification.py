"""Offline G8: archive input audit, frozen-policy gate and legacy native harness.

The 42 legacy replays exercise their original reduced policy. They are owner
compatibility evidence; they never qualify the different 30-minute FWD plan.
"""
import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from integration.integration_files.risk_inputs_builder import require_timed_health_config
from research.run_mexc_recovery_shadow import risk_config
from research.run_mexc_supervised_paper import validate_paper_plan
from .evidence import save
from .offline import offline_only
from .plan import validate_policy_equivalence, REPO


def draft_readiness(plan):
    validate_paper_plan(plan)
    parent=json.loads((REPO/'research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json').read_bytes())
    validate_policy_equivalence(plan,parent)
    blockers=[]
    try:
        require_timed_health_config(risk_config(plan['risk_config']))
    except ValueError as error:
        blockers.append(dict(id='FROZEN_HEALTH_POLICY_CONFLICT',reason=str(error),
            fields=['stream_failure.unavailable_policy','reconciliation_mismatch.unavailable_policy','exchange_clock_anomaly.unavailable_policy'],
            permitted_risk_deviations=['pending_new_timeout.limit','cancel_pending_timeout.limit']))
    return dict(status='BLOCKED' if blockers else 'OFFLINE_INPUTS_ACCEPTED_NOT_LIVE_QUALIFIED',blockers=blockers)


def archive_audit(root):
    root=Path(root)
    required=[root/'final_paper_trial_qualification/final_paper_qualification.py',root/'d1_4b7/plan_candidate.json',
              root/'d1_4b6/public_shadow/summary.json',root/'d1_4b7/shadow_disabled_final/summary.json']
    required += [root/'d1_4b7/timing'/f'{p}_{c}/summary.json' for p in ('train','oos','val2') for c in ('idle','io','external')]
    return dict(missing=[str(p) for p in required if not p.is_file()],
                hashes={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in required if p.is_file()})


def legacy_scenarios(output):
    from recovery.recovery_benchmarks import benchmark_schedule as bench
    from recovery.recovery_files.trial_contract import OpeningWindow
    from integration.integration_tests.test_causal_clock import MS,observation
    from integration.integration_files.causal_clock import ClockQualification
    from replay.replay_files.raw_market_models import ClockSample
    q=ClockQualification(ClockSample(999980,10*MS,2000,1000280,310*MS),observation(330),100000*MS,
                        1,50,100,0,'SYNTHETIC_300MS_RTT_NOT_PUBLIC_QUALIFICATION')
    cutoff=q.local_ms(observation(400))+20200
    original=bench.scenario
    def scenario(name,index,rng):
        if name=='route_66' and index==6:return 1,5,(10,66,80,90)
        if name=='route_60' and index==6:return 1,5,(10,60,80,90)
        if name=='cutoff_before_place' and index==0:return 20201,5,bench.OFFSETS
        if name=='extreme_commit' and index==6:return 1,5,(10,15,20,160)
        return original(name,index,rng)
    scenarios=('nominal','small_persistent_jitter','cumulative_delay','stall_175','stall_over_cadence',
               'repeated_stalls','extreme_commit','route_66','route_60','near_clock_expiry','cutoff_before_place')
    results=[]
    with patch.object(bench,'OpeningWindow',side_effect=lambda opening:OpeningWindow(opening,cutoff)),patch.object(bench,'scenario',scenario):
        for route in (55,65):
            for name in scenarios:
                for fill in (False,True):
                    if name=='cutoff_before_place' and fill:continue
                    run=bench.scheduled_run(Path(output)/f'{route}_{name}_{fill}',calendar='ABSOLUTE',cadence=200,
                        max_step=250,scenario_name=name,opening=23,deadline_ms=1920,routing_budget_ms=route,
                        feedback_budget_ms=120,max_cycles=50,fill=fill,expires_ms=2650 if name=='near_clock_expiry' else 100000)
                    if 'error' in run or not all(v in (True,None) for v in run['invariants'].values()):
                        raise AssertionError(run)
                    successful=[r for r in run['cycles'] if 'commands' in r]
                    if any(kind=='PLACE' for r in successful if r['window_closed'] for kind,_ in r['commands']):
                        raise AssertionError('PLACE after sticky window closure')
                    benign=name not in ('extreme_commit','route_66','near_clock_expiry') and not(name=='route_60' and route==55)
                    if run['stop'] not in (('DRAINED',) if benign else ('CYCLE_FAILED','QUALIFICATION_EXPIRING')):
                        raise AssertionError(run)
                    if benign and name!='cutoff_before_place' and run['final_lag_ms']!=0:
                        raise AssertionError('unexpected final frontier lag')
                    if benign and (max(run['ack_age_ms'],default=0)>1920 or max(run['cancel_age_ms'],default=0)>1920):
                        raise AssertionError('legacy Risk deadline exceeded')
                    save(Path(output)/f'{route}_{name}_{fill}.json',run)
                    results.append(dict(route=route,scenario=name,fill=fill,stop=run['stop'],halt=run['halt'],invariants=run['invariants']))
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',required=True)
    p.add_argument('--evidence-root',required=True)
    p.add_argument('--output',required=True)
    p.add_argument('--legacy-scenarios',action='store_true')
    a=p.parse_args()
    out=Path(a.output)
    out.mkdir(parents=True,exist_ok=False)
    with offline_only():
        audit=archive_audit(a.evidence_root)
        result=dict(archive_inputs=audit,FWD_plan=draft_readiness(json.loads(Path(a.plan).read_bytes())),
                    public_preflight='NOT_AUTHORIZED_NOT_EXECUTED',network='EXTERNAL_FORBIDDEN')
        if a.legacy_scenarios:
            if audit['missing']:raise ValueError('archived qualification inputs missing: '+repr(audit['missing']))
            result['legacy_compatibility_scenarios']=legacy_scenarios(out)
    save(out/'QUALIFICATION.json',result)


if __name__=='__main__':
    main()
