"""Offline, compact-summary acceptance analysis. Never opens a market connection."""
import argparse
import hashlib
import json
from pathlib import Path

from research.mexc_adoption_probe import FORMAT
from market_data.market_files.validated_mexc import SOURCE_PINS, CCXT_VERSION


def analyze(summary):
    failures=[];insufficient=[];config=summary.get('configuration',{});symbols=config.get('symbols',[])
    counters=summary.get('counters',{});metrics=summary.get('metrics',{});faults=summary.get('faults',[])
    def require(condition,message):
        if not condition:failures.append(message)
    def evidence(condition,message):
        if not condition:insufficient.append(message)
    require(summary.get('format')==FORMAT,'unsupported summary format')
    evidence(summary.get('evidence_kind')=='USER_RUN_LIVE','offline fixture is not live acceptance evidence')
    require(summary.get('configuration_sha256')==hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest(),'configuration fingerprint mismatch')
    require(len(symbols)>=2 and len(set(symbols))==len(symbols),'two distinct symbols required')
    provenance=summary.get('provenance',{})
    require(provenance.get('ccxt_version')==CCXT_VERSION and provenance.get('installed_source_sha256')==SOURCE_PINS,'source/version pin mismatch')
    require(bool(provenance.get('repository_source_sha256')),'missing adopted source provenance')
    require(summary.get('runtime_complete') is True,'campaign incomplete/interrupted/startup failed')
    evidence(summary.get('observed_duration_seconds',0)>=config.get('duration_seconds',0)>0,'requested duration not observed')
    require(not summary.get('errors') and not summary.get('bootstrap_errors'),'runtime/bootstrap error retained')
    for key in ('active_structural_failures','active_known_gap','invalid_depth_exposed','stale_lineage_exposed','unexplained_near_failures'):
        require(type(counters.get(key)) is int and counters[key]==0,key+' must be observed zero')
    for key in ('rest_checks','rest_aligned','rest_unaligned','near_comparable_checks','rest_errors'):
        require(type(counters.get(key)) is int and counters[key]>=0,key+' missing/invalid')
    require(counters.get('rest_checks',-1)==counters.get('rest_aligned',0)+counters.get('rest_unaligned',0),'REST accounting mismatch')
    evidence(counters.get('near_comparable_checks',0)>0,'no fully comparable near-touch reference')
    require(counters.get('rest_errors',1)==0,'REST request errors')
    evidence(all(summary.get('aligned_by_symbol',{}).get(s,0)>0 for s in symbols),'aligned REST evidence missing for a symbol')
    for key,threshold in (('callback_ms',20),('event_loop_lag_ms',100)):
        values=metrics.get(key,{})
        evidence(values.get('count',0)>0 and type(values.get('p95')) in (int,float),key+' missing')
        if values.get('p95') is not None:require(values['p95']<=threshold,key+' p95 exceeds '+str(threshold)+' ms')
    evidence(metrics.get('callback_samples_complete') is True and metrics.get('loop_samples_complete') is True,'performance sample retention incomplete')
    require(metrics.get('callback_observation_count')==metrics.get('callback_ms',{}).get('count'),'callback sample accounting mismatch')
    require(metrics.get('loop_observation_count')==metrics.get('event_loop_lag_ms',{}).get('count'),'loop sample accounting mismatch')
    require(len(faults)==len(config.get('fault_times_seconds',[])),'configured fault count mismatch')
    scope_results={}
    for scope,policy in (('local',config.get('book_policy')),('transport',config.get('transport_policy'))):
        scoped=[f for f in faults if (f.get('kind')=='transport')==(scope=='transport')]
        if not scoped:scope_results[scope]='NOT_EXERCISED';continue
        if policy=='FAIL_STOP':
            scope_results[scope]='FAIL_STOP_EXERCISED; RECOVERY_NOT_SELECTED'
            evidence(False,scope+' recovery candidate not selected');continue
        scope_results[scope]='CHECKED'
        for fault in scoped:
            label='fault '+str(fault.get('fault_id'))+': '
            affected=symbols if scope=='transport' else [config.get('fault_symbol')]
            require(fault.get('pre_active') is True and fault.get('completed') is True and fault.get('recovered') is True,label+'recovery incomplete')
            require(set(fault.get('invalidated_symbols',[]))==set(affected),label+'wrong invalidation scope')
            expected_channels={'ticker','trades','depth'} if scope=='transport' else {'depth'}
            require(all(set(fault.get('invalidation_channels',{}).get(s,[]))==expected_channels for s in affected),label+'wrong invalid channel scope')
            old=fault.get('old_lineages',{});new=fault.get('new_lineages',{})
            require(all(new.get(s,0)>old.get(s,0)>0 for s in affected),label+'trusted new lineage missing')
            if scope=='local':
                require(fault.get('synthetic') is True,label+'local injection label missing')
                require(fault.get('unaffected_active') is True and all(new.get(s)==old.get(s) for s in symbols if s not in affected),label+'healthy symbol disturbed')
                require(fault.get('new_transport_generation')==fault.get('old_transport_generation'),label+'local reset replaced transport')
            else:
                mechanism=fault.get('mechanism',{})
                require(fault.get('synthetic') is False and isinstance(mechanism,dict) and mechanism.get('mechanism')=='aiohttp websocket writer transport.abort()',label+'genuine transport abort evidence missing')
                require(fault.get('new_transport_generation',0)>fault.get('old_transport_generation',0),label+'fresh shared context missing')
            evidence(all(fault.get('post_fault_rest',{}).get(s,0)>0 for s in affected),label+'no aligned comparable REST after recovery for all affected symbols')
    evidence(bool(faults),'no faults exercised')
    for row in summary.get('rest_checks',[]):
        if row.get('aligned') and row.get('near_comparable'):
            total=sum(side.get('unexplained_near_touch',{}).get(k,0) for side in row.get('sides',{}).values() for k in ('WS_ONLY','REST_ONLY','MATERIAL_QUANTITY_MISMATCH'))
            require(total==row.get('near_failures')==0,'retained aligned near-touch failure / counter mismatch')
    recorder=summary.get('recorder',{});health=recorder.get('health') or {}
    evidence(recorder.get('enabled') is True,'recorder-disabled campaign cannot validate adoption storage')
    if recorder.get('enabled'):
        require(health.get('dropped_event_count')==0 and health.get('rejected_event_count')==0 and health.get('writer_failure') is None,'recorder loss/rejection/writer failure')
        require(recorder.get('schema_version')==2 and recorder.get('record_truncated') is False and recorder.get('explicit_gap_semantics') is True,'invalid recording contract')
        require(recorder.get('counts',{}).get('SESSION_END')==1,'missing recorder footer')
        evidence(recorder.get('counts',{}).get('MARKET_BOOK',0)>0,'no recorded validated book')
    for key,breaker in summary.get('breakers',{}).items():
        require(type(breaker.get('attempts')) is int and breaker['attempts']<=len(faults)+len(summary.get('recoveries',[])),key+' unbounded/invalid recovery accounting')
        require(breaker.get('trips')==0,key+' breaker tripped during selected acceptance campaign')
    require(all(r.get('success') is True for r in summary.get('recoveries',[])),'failed recovery retained')
    if not failures and not insufficient:status='PASS_RECORDED_CRITERIA_REVIEW_REQUIRED'
    else:status='FAIL' if failures else 'INSUFFICIENT_EVIDENCE'
    return dict(format='MEXC_BOOK_ADOPTION_ANALYSIS_V1',status=status,failures=failures,insufficient_evidence=insufficient,
        scope_results=scope_results,rest_alignment=dict(aligned=counters.get('rest_aligned'),unaligned=counters.get('rest_unaligned'),
        fully_comparable_near=counters.get('near_comparable_checks'),unexplained_near=counters.get('unexplained_near_failures')),
        performance=dict(callback_p95_ms=metrics.get('callback_ms',{}).get('p95'),loop_p95_ms=metrics.get('event_loop_lag_ms',{}).get('p95')),
        mixed_30min_coverage=config.get('duration_seconds',0)>=1800 and all(scope_results.get(k)=='CHECKED' for k in ('local','transport')),
        production_defaults='FAIL_STOP remains unchanged; this analyzer does not change policy',
        replay_note='planned invalid gaps are skipped; missed trades are not reconstructible; complete=false alone is expected after faults')


def report_text(result,summary_path):
    lines=['# MEXC adoption — manual soak analysis','',result['status'],'','Source: '+str(summary_path),'',
           'Scope: '+json.dumps(result['scope_results']), 'REST: '+json.dumps(result['rest_alignment']),
           'Performance: '+json.dumps(result['performance']),'',result['production_defaults'],'',result['replay_note']]
    for label,key in (('Failures','failures'),('Insufficient evidence','insufficient_evidence')):
        lines.extend(['','## '+label,'']);lines.extend('- '+item for item in result[key]);
        if not result[key]:lines.append('None.')
    return '\n'.join(lines)+'\n'


def main(argv=None):
    parser=argparse.ArgumentParser(description='Offline analyzer; compact summary only, no raw capture or network required.')
    parser.add_argument('summary',type=Path)
    args=parser.parse_args(argv)
    if args.summary.stat().st_size>2000000:raise ValueError('summary exceeds compact input guard (2 MB)')
    summary=json.loads(args.summary.read_text(encoding='utf-8'));result=analyze(summary)
    name=str(args.summary)
    prefix=name[:-len('.summary.json')] if name.endswith('.summary.json') else name
    analysis=Path(prefix+'.analysis.json');report=Path(prefix+'.report.md')
    result['source_summary_sha256']=hashlib.sha256(args.summary.read_bytes()).hexdigest()
    analysis.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');report.write_text(report_text(result,args.summary),encoding='utf-8')
    print(json.dumps(dict(status=result['status'],analysis=str(analysis),report=str(report)),indent=2))
    return 0 if result['status']=='PASS_RECORDED_CRITERIA_REVIEW_REQUIRED' else 1


if __name__=='__main__':raise SystemExit(main())
