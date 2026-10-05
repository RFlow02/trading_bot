"""Opt-in public long-horizon lifecycle research; no production mitigation."""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import inspect
import json
from pathlib import Path
import platform
import time
import uuid

import aiohttp
from aiohttp.client_ws import ClientWebSocketResponse
import ccxt
import ccxt.pro
from ccxt.async_support.base.exchange import Exchange
from ccxt.async_support.base.ws.client import Client

from research.mexc_book_ab_analysis import distribution
from research.mexc_book_instrumentation import freeze_snapshot
from research.mexc_reconnect_analysis import campaign_summary,summarize_trial
from research.mexc_reconnect_lifecycle import (LifecycleEvidence,ReconnectMexc,NATIVE_COLUMNS,STRUCTURE_COLUMNS,
    abort_public_transport,band_snapshot,classify_all_provenance,compare_actual_state,digest,key_state,stale_provenance)
from research.run_mexc_book_bootstrap_ab import _save_owned_report


def load_config(mode=None):
    name='mexc_reconnect_v1_mitigation_config.json' if mode=='mitigation' else 'mexc_reconnect_v1_config.json'
    return json.loads(Path(__file__).with_name(name).read_text(encoding='utf-8'))


def validate_config(config,verify_implementation=True):
    objects={'mexc':ccxt.pro.mexc,'exchange':Exchange,'client':Client,'aiohttp_client_ws':ClientWebSocketResponse}
    if ccxt.__version__!=config['ccxt_version'] or aiohttp.__version__!=config['aiohttp_version']:
        raise ValueError('installed library version differs from frozen pin')
    if any(hashlib.sha256(inspect.getsource(obj).encode()).hexdigest()!=config['installed_source_sha256'][name] for name,obj in objects.items()):
        raise ValueError('installed lifecycle source differs from pin')
    if platform.python_version()!=config['python_version'] or platform.platform()!=config['os']:
        raise ValueError('environment differs from frozen pin')
    if config['deep_rest_limit']!=2000 or config['watch_max_retries']!=1 or config['ws_frequency']!='100ms':
        raise ValueError('pinned deep, single-attempt, normal-frequency research required')
    if config['trial_duration_seconds']<=max(row['at_seconds']+row['hold_seconds'] for row in config['outages']):
        raise ValueError('outages must finish inside horizon')
    if verify_implementation:
        if not config['implementation_commit'] or not config['implementation_source_sha256']: raise ValueError('freeze implementation before evidence')
        root=Path(__file__).resolve().parents[1]
        for relative,value in config['implementation_source_sha256'].items():
            path=(root/relative).resolve()
            if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest()!=value: raise ValueError('research source changed after freeze')


def factory(config,evidence,runtime_id):
    return ReconnectMexc(config,evidence,runtime_id)


async def run_trial(config,index,arm='NATURAL',*,exchange_factory=factory,fault=abort_public_transport,progress=None):
    evidence=LifecycleEvidence(config); started_utc=datetime.now(timezone.utc).isoformat()
    exchange=None; watcher=None; controller=None; heartbeat=None; error=None
    checkpoints=[]; exchanges=[]; ready=asyncio.Event(); rest_lock=asyncio.Lock(); ending=False
    callback_error=[]; lag=[]; expected_outage=None
    loop=asyncio.get_running_loop(); previous_exception_handler=loop.get_exception_handler()
    # Per-trial callback failures are also retained through evidence; no global handler patch.
    origin=None; ended_core=None

    async def make_exchange():
        result=exchange_factory(config,evidence,uuid.uuid4().hex)
        if any(getattr(result,key,None) for key in ('apiKey','secret','password','uid')): raise ValueError('public research disallows credentials')
        exchanges.append(result)
        await asyncio.wait_for(result.load_markets(),config['startup_timeout_seconds'])
        if result.market(config['symbol']).get('spot') is not True: raise ValueError('spot symbol required')
        return result

    async def watch():
        nonlocal exchange,expected_outage
        while True:
            try:
                book=await exchange.watch_order_book(config['symbol'])
                evidence.observe_book(exchange.orderbooks.get(config['symbol']),exchange.runtime_id)
                if book.get('nonce') is not None:
                    evidence.anchor(book,force=not ready.is_set())
                    ready.set()
                    if expected_outage and expected_outage.get('resume_started_monotonic_ns') and not expected_outage.get('first_post_state'):
                        outage=expected_outage
                        evidence.anchor(book,True)
                        outage.update(first_post_state=band_snapshot(book,evidence.bands,config['near_touch_band_bps']),
                            first_post_state_monotonic_ns=time.monotonic_ns(),new_client_object_id=id(exchange.clients.get(exchange.urls['api']['ws']['spot'])),
                            new_book_object_id=id(book),new_book_lineage=evidence.lineage,new_transport_generation=evidence.transport,
                            reseed_observed=len(evidence.seeds)>outage['seed_count_before'])
                        outage['checkpoint_label']='POST_RESEED' if outage['reseed_observed'] else 'FIRST_POST_RECONNECT_PUSH'
                        outage['reseed_status']='RESEED_OBSERVED' if outage['reseed_observed'] else 'NO_RESEED_OBSERVED'
                        evidence.event(outage['checkpoint_label'],outage_number=outage['outage_number'],book_lineage=evidence.lineage,
                                       transport_generation=evidence.transport,nonce=book['nonce'])
                        outage['_recovered'].set()
            except asyncio.CancelledError:
                if not ending:
                    evidence.watcher_errors.append(dict(exception_type='CancelledError',monotonic_ns=time.monotonic_ns(),injected=expected_outage is not None))
                raise
            except Exception as exception:
                record=dict(exception_type=type(exception).__name__,exception_text=str(exception),monotonic_ns=time.monotonic_ns(),
                            exchange_runtime_id=exchange.runtime_id,injected=expected_outage is not None)
                evidence.watcher_errors.append(record)
                outage=expected_outage
                if outage is None or outage.get('watcher_exception') or outage.get('first_post_state'): raise
                outage['watcher_exception']=record; outage['_failed'].set()
                if exchange.clients.get(exchange.urls['api']['ws']['spot']) is not None:
                    evidence.event('CLIENT_STILL_REGISTERED_AT_WATCH_ERROR',keys=key_state(exchange))
                await asyncio.sleep(max(0,(outage['hold_until_monotonic_ns']-time.monotonic_ns())/1e9))
                outage['resume_started_monotonic_ns']=time.monotonic_ns()
                evidence.event('NATURAL_RESUBSCRIBE_START' if arm=='NATURAL' else 'RESEARCH_FRESH_EXCHANGE_INVALIDATION',
                               outage_number=outage['outage_number'],runtime_id=exchange.runtime_id)
                if arm!='NATURAL':
                    await asyncio.wait_for(exchange.close(),config['request_timeout_seconds'])
                    exchange=await make_exchange()

    async def wait_until(seconds):
        await asyncio.sleep(max(0,seconds-(time.monotonic_ns()-origin)/1e9))

    async def reference(label,phase,requested=None,force_current=False):
        async with rest_lock:
            current=exchange
            anchor=evidence.choose_anchor(force_current)
            started=time.monotonic_ns()
            raw=await asyncio.wait_for(current.fetch_order_book(config['symbol'],config['deep_rest_limit']),config['request_timeout_seconds'])
            completed=time.monotonic_ns(); ref=freeze_snapshot(raw)
            pre,bracket,events=evidence.reference_pre(anchor,ref,completed,current)
            deadline=completed+int(config['bracketing_timeout_seconds']*1e9)
            while not bracket['aligned'] and bracket['reason']=='NO_NEXT_PUSH_WITHIN_TIMEOUT' and time.monotonic_ns()<deadline:
                await asyncio.sleep(.02)
                pre,bracket,events=evidence.reference_pre(anchor,ref,completed,current)
            comparison=compare_actual_state(pre,ref,bracket,events,evidence.bands,config)
            row=dict(label=label,phase=phase,requested_seconds=requested,actual_request_seconds=(started-origin)/1e9,
                request_started_monotonic_ns=started,request_completed_monotonic_ns=completed,rtt_ms=(completed-started)/1e6,
                rest_nonce=ref['nonce'],reference_sha256=digest(ref),reference_depth={side:len(ref[side]) for side in ('bids','asks')},
                anchor_monotonic_ns=anchor['monotonic_ns'],anchor_nonce=anchor['snapshot']['nonce'],book_lineage=anchor['book_lineage'],
                actual_observed_anchor_sha256=digest(anchor['snapshot']),pre_state_sha256=digest(pre) if bracket['aligned'] else None,
                unaligned_observed_state_sha256=digest(pre) if not bracket['aligned'] else None,comparison=comparison,stale_provenance_examples=[])
            row['anchor_last_raw_index']=anchor['last_raw_index']
            row['next_push']=deepcopy(events[bracket['next_event_index']]) if bracket['next_event_index'] is not None else None
            outage=next((o for o in reversed(evidence.outages) if o.get('first_post_state_monotonic_ns',float('inf'))<=started),None)
            if outage:
                touched={side:{float(price) for price,stamp in outage.get('post_reconnect_touch_first_ns',{}).get(side,{}).items() if stamp<=completed} for side in ('bids','asks')}
                row['outage_number']=outage['outage_number']
                row['stale_provenance_classification_counts'],row['stale_provenance_examples']=classify_all_provenance(
                    pre,ref,comparison,events,evidence.bands,config,outage['pre_disconnect_state'],touched)
            checkpoints.append(row)
            evidence.event('REST_CHECKPOINT',label=label,phase=phase,rest_nonce=ref['nonce'],aligned=comparison['aligned'],book_lineage=anchor['book_lineage'])
            if progress: progress(dict(trial_index=index,arm=arm,kind='CHECKPOINT',seconds=row['actual_request_seconds'],label=label,
                aligned=comparison['aligned'],unexplained=sum(side['counts']['UNEXPLAINED'][kind] for side in comparison['sides'].values() for kind in ('WS_ONLY','REST_ONLY','MATERIAL_QUANTITY_MISMATCH'))))

    async def normal_references():
        for target in config['normal_reference_times_seconds']:
            await wait_until(target)
            await reference(f'NORMAL_{target}','LONG_RUN_NORMAL',target)

    async def forced_outages():
        nonlocal expected_outage
        for number,plan in enumerate(config['outages'],1):
            await wait_until(plan['at_seconds']-config['pre_outage_lead_seconds'])
            await reference(f'PRE_OUTAGE_{number}',f'PRE_OUTAGE_{number}',plan['at_seconds']-config['pre_outage_lead_seconds'])
            await wait_until(plan['at_seconds'])
            book=exchange.orderbooks[config['symbol']]
            outage=dict(outage_number=number,planned_seconds=plan['at_seconds'],planned_hold_seconds=plan['hold_seconds'],
                requested_monotonic_ns=time.monotonic_ns(),fault_completed=False,
                pre_disconnect_state=band_snapshot(book,evidence.bands,config['near_touch_band_bps']),old_book_lineage=evidence.lineage,
                old_transport_generation=evidence.transport,seed_count_before=len(evidence.seeds),_failed=asyncio.Event(),_recovered=asyncio.Event())
            expected_outage=outage; evidence.outages.append(outage)
            # Real connection failure, not watcher cancellation or synthetic rejection.
            outage.update(fault(exchange))
            outage['fault_completed']=True
            outage['hold_until_monotonic_ns']=outage['requested_monotonic_ns']+int(plan['hold_seconds']*1e9)
            evidence.event('FORCED_TRANSPORT_ABORT',outage_number=number,book_lineage=evidence.lineage,transport_generation=evidence.transport,
                           client_object_id=outage['client_object_id'],requested_monotonic_ns=outage['requested_monotonic_ns'])
            await asyncio.wait_for(outage['_failed'].wait(),config['reconnect_timeout_seconds'])
            await asyncio.wait_for(outage['_recovered'].wait(),plan['hold_seconds']+config['reconnect_timeout_seconds'])
            expected_outage=None
            await reference(outage['checkpoint_label']+f'_{number}',f'POST_OUTAGE_{number}',None,True)
            await asyncio.sleep(config['stabilized_post_reconnect_delay_seconds'])
            await reference(f'STABILIZED_POST_OUTAGE_{number}',f'POST_OUTAGE_{number}',None)

    async def monitor():
        next_progress=60
        while True:
            start=time.monotonic()
            await asyncio.sleep(config['smoke']['heartbeat_interval_seconds'])
            lag.append(max(0,time.monotonic()-start-config['smoke']['heartbeat_interval_seconds'])*1000)
            if origin and (time.monotonic_ns()-origin)/1e9>=next_progress:
                if progress: progress(dict(trial_index=index,arm=arm,kind='PROGRESS',seconds=(time.monotonic_ns()-origin)/1e9,
                    native_frames=len(evidence.native),book_lineage=evidence.lineage,transport_generation=evidence.transport,
                    checkpoints=len(checkpoints),outages=len(evidence.outages)))
                next_progress+=60

    tasks=[]; wall,cpu=time.monotonic(),time.process_time()
    try:
        exchange=await make_exchange()
        watcher=asyncio.create_task(watch(),name=f'{arm}-{index}-watch')
        ready_wait=asyncio.create_task(ready.wait())
        try:
            done,_=await asyncio.wait((watcher,ready_wait),timeout=config['startup_timeout_seconds'],return_when=asyncio.FIRST_COMPLETED)
            if watcher in done: await watcher
            if not ready.is_set(): raise TimeoutError('deep published bootstrap timed out')
        finally:
            ready_wait.cancel(); await asyncio.gather(ready_wait,return_exceptions=True)
        origin=time.monotonic_ns(); evidence.origin_ns=origin
        heartbeat=asyncio.create_task(monitor())
        tasks=[asyncio.create_task(normal_references()),asyncio.create_task(forced_outages()),asyncio.create_task(wait_until(config['trial_duration_seconds']))]
        async def supervise(): await asyncio.gather(*tasks)
        controller=asyncio.create_task(supervise())
        done,_=await asyncio.wait((controller,watcher),return_when=asyncio.FIRST_COMPLETED)
        if watcher in done: await watcher
        await controller
    except asyncio.CancelledError:
        error='CancelledError: trial interrupted'
    except Exception as exception:
        error=f'{type(exception).__name__}: {exception}'
    finally:
        ending=True; ended_core=time.monotonic_ns()
        for task in tasks+[t for t in (controller,watcher,heartbeat) if t]: task.cancel()
        await asyncio.gather(*tasks,*[t for t in (controller,watcher,heartbeat) if t],return_exceptions=True)
        for item in exchanges:
            try: await asyncio.wait_for(item.close(),config['request_timeout_seconds'])
            except Exception as exception: error=error or f'{type(exception).__name__}: close failed: {exception}'
    runtime_cpu=(time.process_time()-cpu)/(time.monotonic()-wall)*100
    outages=[]
    for outage in evidence.outages:
        persisted={key:value for key,value in outage.items() if not key.startswith('_') and key!='post_reconnect_touch_first_ns'}
        ledger=outage.get('post_reconnect_touch_first_ns',{})
        persisted['post_reconnect_touch_ledger_summary']={side:dict(unique_price_count=len(ledger.get(side,{})),
            first_touch_monotonic_ns=min(ledger.get(side,{}).values(),default=None),
            last_first_touch_monotonic_ns=max(ledger.get(side,{}).values(),default=None)) for side in ('bids','asks')}
        persisted['touch_ledger_contract']='Full bounded native-cap price ledger used in memory for every classification; aggregate counts and bounded examples persisted'
        outages.append(persisted)
    result=dict(trial_index=index,arm=arm,started_utc=started_utc,finished_utc=datetime.now(timezone.utc).isoformat(),error=error,
        core_started_monotonic_ns=origin,core_ended_monotonic_ns=ended_core,core_seconds=(ended_core-origin)/1e9 if origin else None,
        exchange_runtime_ids=[item.runtime_id for item in exchanges],comparison_bands=evidence.bands,
        native_frames=evidence.native,structural_rows=evidence.structures,lifecycle_timeline=evidence.timeline,transports=evidence.transports,
        book_lineages=evidence.lineages,acks=evidence.acks,seeds=evidence.seeds,outages=outages,checkpoints=checkpoints,
        watcher_exceptions=evidence.watcher_errors,decoded_native_pushes_sha256=evidence.decoded_hash.hexdigest(),
        snapshot_requests=[dict(runtime_id=item.runtime_id,**row) for item in exchanges for row in item.snapshot_requests],
        health=dict(event_loop_lag_ms=distribution(lag),native_callback_ms=distribution(evidence.callback_ms),
            process_cpu_one_core_percent=runtime_cpu,cpu_contract='Process CPU; attributable only in single-instance smoke',
            writer_queue_backlog=0,input_queue_backlog=0,local_input_drop_count=0))
    result['metrics']=summarize_trial(result,config)
    return result


def smoke_decision(trial,config):
    health=trial['health']; thresholds=config['smoke']; messages=[row['exception_text'] for row in trial['watcher_exceptions'] if 'exception_text' in row]
    checks=dict(completed=trial['error'] is None,injection_observed=len(trial['outages'])==1 and bool(trial['outages'][0].get('watcher_exception')),
        natural_resume=trial['metrics']['reconnect_success_count']==1,
        external_path_works=any(row['phase']=='PRE_OUTAGE_1' and row['comparison']['aligned'] for row in trial['checkpoints']) and
            any(row['phase']=='POST_OUTAGE_1' and row['comparison']['aligned'] for row in trial['checkpoints']),
        no_429_or_throttler=not any(any(token in message.lower() for token in ('429','throttl','ratelimit')) for message in messages),
        no_runaway_runtime=len(trial['transports'])<=2 and len(trial['watcher_exceptions'])==1,
        no_duplicate_subscriptions=all(len(row.get('subscription_keys',[]))<=1 for row in trial['acks']))
    structurally_ready=all(checks.values())
    timing=dict(loop_p95=health['event_loop_lag_ms']['p95'] is not None and health['event_loop_lag_ms']['p95']<=thresholds['event_loop_lag_p95_ms_max'],
        loop_max=health['event_loop_lag_ms']['maximum'] is not None and health['event_loop_lag_ms']['maximum']<=thresholds['event_loop_lag_max_ms_max'],
        callback_p95=health['native_callback_ms']['p95'] is not None and health['native_callback_ms']['p95']<=thresholds['native_callback_p95_ms_max'],
        callback_max=health['native_callback_ms']['maximum'] is not None and health['native_callback_ms']['maximum']<=thresholds['native_callback_max_ms_max'],
        projected_three_instance_cpu=3*health['process_cpu_one_core_percent']<=thresholds['estimated_three_instance_cpu_one_core_percent_max'])
    return dict(harness_ready=structurally_ready,checks=checks,timing_checks=timing,
        selected_concurrency=thresholds['healthy_main_concurrency'] if all(timing.values()) else thresholds['unhealthy_main_concurrency'],
        causal_book_defects_do_not_count_as_harness_breakage=True)


async def run_campaign(config,arm,output,progress=print):
    validate_config(config)
    concurrency=config['selected_concurrency'] if arm=='NATURAL' else config['arm_b_concurrency']
    if concurrency not in (1,2,3): raise ValueError('freeze campaign concurrency first')
    if arm=='MITIGATION':
        natural_path=Path(output).with_name('mexc_reconnect_v1_natural.json')
        natural=json.loads(natural_path.read_text())
        omit={'implementation_commit','implementation_source_sha256','natural_configuration_sha256','measurement_revision'}
        same_protocol={k:v for k,v in natural['configuration'].items() if k not in omit}=={k:v for k,v in config.items() if k not in omit}
        if natural['status']!='COMPLETE' or not natural['summary']['conditional_arm_b_required'] or not same_protocol or config.get('natural_configuration_sha256',digest(config))!=natural['configuration_sha256']:
            raise ValueError('finish defective NATURAL campaign with identical frozen config before conditional mitigation')
    report=dict(format_id=config['experiment_id'],arm=arm,configuration=config,configuration_sha256=digest(config),
        status='RUNNING',evidence_included=True,started_utc=datetime.now(timezone.utc).isoformat(),finished_utc=None,
        native_columns=NATIVE_COLUMNS,structural_columns=STRUCTURE_COLUMNS,trials=[])
    _save_owned_report(output,report,create=True)
    count=config['trial_count'] if arm=='NATURAL' else config['arm_b_trial_count']
    def notify(row): progress(json.dumps(row))
    async def start(index,slot):
        await asyncio.sleep(slot*config['start_stagger_seconds'])
        return await run_trial(config,index,arm,progress=notify)
    for begin in range(1,count+1,concurrency):
        trials=await asyncio.gather(*(start(index,slot) for slot,index in enumerate(range(begin,min(begin+concurrency,count+1)))))
        report['trials'].extend(trials)
        _save_owned_report(output,report)
    report.update(status='COMPLETE',finished_utc=datetime.now(timezone.utc).isoformat(),summary=campaign_summary(report['trials'],config,arm))
    _save_owned_report(output,report)
    notify(dict(kind='COMPLETE',**report['summary']))
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',required=True,choices=('smoke','natural','mitigation'))
    parser.add_argument('--output',required=True)
    args=parser.parse_args(argv)
    if Path(args.output).exists(): raise FileExistsError('refuse existing report before public network work')
    config=load_config(args.mode)
    if args.mode=='smoke':
        validate_config(config,False)
        test_config=deepcopy(config)
        for key in ('trial_duration_seconds','outages','normal_reference_times_seconds'): test_config[key]=config['smoke'][key]
        initial=dict(status='RUNNING',evidence_included=False,plan_configuration_sha256=digest(config))
        _save_owned_report(args.output,initial,create=True)
        trial=asyncio.run(run_trial(test_config,1,progress=lambda row:print(json.dumps(row),flush=True)))
        report=dict(status='COMPLETE',evidence_included=False,configuration=test_config,plan_configuration_sha256=digest(config),
            native_columns=NATIVE_COLUMNS,structural_columns=STRUCTURE_COLUMNS,trial=trial,decision=smoke_decision(trial,config))
        _save_owned_report(args.output,report)
        print(json.dumps(report['decision'],indent=2),flush=True)
    else:
        asyncio.run(run_campaign(config,'NATURAL' if args.mode=='natural' else 'MITIGATION',args.output,progress=lambda row:print(row,flush=True)))


if __name__=='__main__': main()
