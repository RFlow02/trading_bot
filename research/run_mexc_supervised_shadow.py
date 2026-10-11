"""Execution-disabled public ETH/USDT qualification runner, extending D1.4A.

Clock/P/skew remain conditional. Shadow never calls QuoteEngine, run_timed_cycle,
route, Paper.advance_to or adapter.offer/settle. Its converted events stay bounded
and unadmitted; a diagnostic conversion is never called Paper admission.
"""
import argparse
import asyncio
from collections import Counter, deque
from dataclasses import asdict, replace
import json
from pathlib import Path
import time

from integration.integration_files.clock_discipline import ClockDiscipline
from integration.integration_files.market_event_adapter import MarketEventAdapter
from integration.integration_files.public_clock import acquire_clock, closure_check, falsify_event_clock, renewal_check, check_live_clock
from integration.integration_files.shadow_consumer import percentiles
from oms.oms_files.order_normalizer import ExecutionConstraints
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from research.public_rest import PublicRESTRecorder, compare_trades
from recovery.recovery_files.trial_contract import LastTradeTracker, VenueContract
from research.run_mexc_recovery_shadow import run_shadow, validate_plan


def validate_supervised_plan(plan):
    required={'shadow','clock_samples','clock_timeout_seconds','clock_campaign_seconds',
        'closure_seconds','max_rest_requests','max_rest_bytes','max_pending_events'}
    if set(plan)-{'venue_last_trade_max_age_ms','clock_discipline'}!=required: raise ValueError('complete supervised plan required')
    if type(plan.get('venue_last_trade_max_age_ms',2000)) is not int or not 1<=plan.get('venue_last_trade_max_age_ms',2000)<=60000:
        raise ValueError('invalid supervised bound: venue_last_trade_max_age_ms')
    if 'clock_discipline' in plan:
        discipline=plan['clock_discipline']
        if set(discipline)!={'local_drift_ppm'} or type(discipline['local_drift_ppm']) is not int or not 0<=discipline['local_drift_ppm']<=1000:
            raise ValueError('explicit bounded local drift declaration required')
    validate_plan(plan['shadow'])
    for key,low,high in (('clock_samples',20,50),('clock_timeout_seconds',1,15),
        ('clock_campaign_seconds',1,60),('closure_seconds',5,30),('max_rest_requests',24,64),
        ('max_rest_bytes',1024,8*1024*1024),('max_pending_events',1,100000)):
        if type(plan[key]) is not int or not low<=plan[key]<=high: raise ValueError('invalid supervised bound: '+key)
    if plan['max_rest_requests']<2*plan['clock_samples']+6: raise ValueError('REST capacity must cover two bounded campaigns, metadata, bootstrap, closure and trades')
    if plan['shadow']['timed_profile']['publication_delay_ms']!=1000: raise ValueError('this experiment keeps candidate P=1000 ms')
    return plan


class SupervisedDiagnostics:
    """Bounded evidence observer; all authoritative state remains with native owners."""
    def __init__(self,plan):
        self.plan=validate_supervised_plan(plan)
        self.buffer=deque()
        self.adapter=None
        self.trades=[]
        self.counts=Counter()
        self.metrics={key:[] for key in ('decode_ms','receipt_to_available_ms','adapter_ms','publication_age_lower_ms',
            'publication_age_upper_ms','last_trade_age_upper_ms','event_loop_timer_lag_ms')}
        self.last_trades,self.venue=LastTradeTracker(),None
        self.result=dict(execution_enabled=False,actual_paper_admitted_events=0,
            actual_paper_deferred_events=0,frontier_advanced=False,
            missing_execution_load=['START','PREPARED','Paper routing','Paper advance','CHECKPOINT'])
        self.recorder=None
        self.discipline=None
        self.discipline_file=None
        self.discipline_bytes=0
        self.preventive_candidate=None
        self.probe_handle=None
        self.probe_fault=None

    async def qualify(self,source,deadline,shadow,directory):
        self.directory=Path(directory)
        self.probe_capacity=(shadow["duration_seconds"]+self.plan["clock_campaign_seconds"]+self.plan["closure_seconds"])*1000//shadow["poll_ms"]+100
        self._arm_probe()
        self.recorder=PublicRESTRecorder(source,self.directory/'public_rest.ndjson',
            max_requests=self.plan['max_rest_requests'],max_bytes=self.plan['max_rest_bytes'])
        self.assumptions=assumptions=dict(quantization_ms=shadow['quantization_ms'],server_event_skew_ms=shadow['server_event_skew_ms'],
            drift_ppm=shadow['drift_ppm'],wall_monotonic_tolerance_ns=shadow['wall_tolerance_ns'],
            qualification_ref='D14B6_CONDITIONAL_EXPERIMENT_NO_EXECUTION')
        q,selection=await acquire_clock(source.fetch_time,samples=self.plan['clock_samples'],
            timeout_seconds=self.plan['clock_timeout_seconds'],campaign_seconds=self.plan['clock_campaign_seconds'],
            expires_monotonic_ns=deadline+self.plan['closure_seconds']*1_000_000_000,
            assumptions=assumptions,output=self.directory/'clock_samples.ndjson')
        if self.recorder.reuses<self.plan['clock_samples']: raise ValueError('CLOCK_KEEP_ALIVE_REUSE_NOT_OBSERVED')
        self.result['clock_selection']={k:v for k,v in selection.items() if k!='rows'}
        self.result['clock_connection_reuse_observed']=True
        async with asyncio.timeout(self.plan['clock_timeout_seconds']):
            # Native spot parser and catalogue, scoped to ETH/USDT. Calling the
            # generic fetch_markets would also query futures metadata.
            source.set_markets(await source.fetch_spot_markets({'symbol':'ETHUSDT'}))
        market=source.market('ETH/USDT')
        (self.directory/'market_metadata.json').write_text(json.dumps(market,indent=2,allow_nan=False))
        if market.get('active') is not True or market.get('spot') is not True:
            raise ValueError('REFRESHED_VENUE_NOT_ACTIVE_SPOT')
        values=shadow['owner_inputs']
        if (market['precision']['price']!=values['instrument_constraints']['tick_size'] or
            market['precision']['amount']!=values['execution_constraints']['amount_step']):
            raise ValueError('REFRESHED_VENUE_GRID_DIFFERS_FROM_EXPLICIT_PLAN')
        self.result['metadata_refreshed']=True
        if 'clock_discipline' in self.plan:
            q=replace(q,local_drift_ppm=self.plan['clock_discipline']['local_drift_ppm'])
            self.discipline=ClockDiscipline(q)
            self.discipline_file=(self.directory/'clock_discipline.ndjson').open('x',encoding='utf-8')
            self.result['local_discipline_declaration']=asdict(q)
        return q

    def _arm_probe(self):
        period=self.plan['shadow']['poll_ms']/1000
        due=time.monotonic_ns()+self.plan['shadow']['poll_ms']*1_000_000
        def tick():
            values=self.metrics['event_loop_timer_lag_ms']
            if len(values)>=self.probe_capacity:
                self.probe_fault='EVENT_LOOP_PROBE_CAPACITY_EXCEEDED'
                return
            values.append(max(0,time.monotonic_ns()-due)/1e6)
            self._arm_probe()
        self.probe_handle=asyncio.get_running_loop().call_later(period,tick)

    async def before_iteration(self,source,qualification):
        if self.probe_fault:
            raise ValueError(self.probe_fault)
        if self.discipline is None:
            return
        from market_data.market_files.mexc_feed_evidence import sample_receive_clock
        observed=sample_receive_clock()
        row=self.discipline.observe(observed)
        if self.preventive_candidate is None:
            row['renewal']=self.discipline.renewal_status(observed,
                procedure_ns=self.plan['clock_campaign_seconds']*1_000_000_000,
                guard_ns=self.plan['closure_seconds']*1_000_000_000+self.plan['shadow']['max_loop_block_ms']*1_000_000,
                exchange_width_limit_ms=2*self.plan['shadow']['health_policy']['max_exchange_skew_ms'],
                reaction_ns=(self.plan['shadow']['poll_ms']+self.plan['shadow']['max_loop_block_ms'])*1_000_000)
        encoded=json.dumps(row,allow_nan=False)+'\n'
        self.discipline_bytes+=len(encoded.encode('utf-8'))
        if self.discipline_bytes>self.plan["shadow"]["max_bytes"]:
            raise ValueError('CLOCK_DIAGNOSTICS_CAPACITY_EXCEEDED')
        self.discipline_file.write(encoded);self.discipline_file.flush()
        if row.get('renewal',{}).get('action')=='ACQUIRE_CANDIDATE':
            try:
                candidate,selection=await acquire_clock(source.fetch_time,samples=self.plan['clock_samples'],
                    timeout_seconds=self.plan['clock_timeout_seconds'],campaign_seconds=self.plan['clock_campaign_seconds'],
                    expires_monotonic_ns=qualification.expires_monotonic_ns+self.plan['clock_campaign_seconds']*1_000_000_000,
                    assumptions=self.assumptions,output=self.directory/'preventive_resampling.ndjson')
                candidate=replace(candidate,local_drift_ppm=qualification.local_drift_ppm)
                check=renewal_check(qualification,candidate,sample_receive_clock())
                self.preventive_candidate=candidate
                self.result['preventive_renewal']=dict(selection={k:v for k,v in selection.items() if k!='rows'},
                    continuity=check,authority_changed=False,trigger=row['renewal'])
            except BaseException:
                self.discipline.failed=True
                raise

    def frames(self,source,qualification,batch):
        from market_data.market_files.mexc_feed_evidence import sample_receive_clock
        check_live_clock(qualification,sample_receive_clock())
        self.counts['live_clock_checks']+=1
        for frame in batch:
            receipt=frame.receipt.clock
            # sendTime is publication time; individual trade time is execution time.
            falsify_event_clock(frame.envelope.send_time_ms,receipt,qualification)
            self.counts['publication_timestamp_checks']+=1
            lower,upper=qualification.exchange_interval(receipt.monotonic_after_ns)
            self.metrics['publication_age_lower_ms'].append(lower-frame.envelope.send_time_ms)
            self.metrics['publication_age_upper_ms'].append(upper-frame.envelope.send_time_ms)
            self.metrics['decode_ms'].append((frame.decoded_at.monotonic_after_ns-receipt.monotonic_before_ns)/1e6)
            self.metrics['receipt_to_available_ms'].append((frame.available_at.monotonic_after_ns-receipt.monotonic_before_ns)/1e6)
            self.counts['frames_'+frame.book_state]+=1
            for index in frame.accepted_trade_indices:
                trade=frame.envelope.trades[index]
                falsify_event_clock(trade.exchange_timestamp_ms,receipt,qualification)
                if len(self.trades)>=self.plan['shadow']['trade_retention_limit']: raise ValueError('TRADE_COMPARISON_CAPACITY_EXCEEDED')
                self.trades.append(dict(id=trade.trade_id,time=trade.exchange_timestamp_ms,price=trade.price.text,
                    qty=trade.quantity.text,isBuyerMaker=trade.side=='SELL'))
                self.counts['trade_timestamp_checks']+=1
        if len(self.buffer)+len(batch)>self.plan['shadow']['max_frames']: raise ValueError('CONVERSION_FRAME_CAPACITY_EXCEEDED')
        self.buffer.extend(batch)
        self.counts['peak_conversion_frame_backlog']=max(self.counts['peak_conversion_frame_backlog'],len(self.buffer))
        if self.adapter is not None:
            # The native initial frontier is only known after feature warm-up.
            # Drain its retained prefix in bounded lots before snapshot copy;
            # never stall first Recovery to convert an entire minute at once.
            chunk=tuple(self.buffer[index] for index in range(min(64,len(self.buffer))))
            before=time.perf_counter_ns()
            self.adapter.admit_frames(chunk)
            for _ in chunk: self.buffer.popleft()
            self.metrics['adapter_ms'].append((time.perf_counter_ns()-before)/1e6)
        if self.venue is not None:
            # D1.4B-5 diagnostic only: would the venue gate allow openings right now?
            decision=sample_receive_clock()
            reference=self.last_trades.reference(decision)
            upper=qualification.exchange_interval(decision.monotonic_after_ns)[1]
            try: top=source.health_book().top
            except ValueError: self.counts['venue_book_unavailable']+=1
            else:
                reason=self.venue.opening_precondition(reference,exchange_upper_ms=upper,best_bid=top[0],best_ask=top[1])
                self.counts['venue_precondition_'+(reason or 'OPEN')]+=1
            if reference is not None: self.metrics['last_trade_age_upper_ms'].append(upper-reference.exchange_timestamp_ms)

    def started(self,source,qualification,owner,session_start,shadow):
        constraints=InstrumentConstraints(**shadow['owner_inputs']['instrument_constraints'])
        execution=ExecutionConstraints(constraints,**shadow['owner_inputs']['execution_constraints'])
        self.adapter=MarketEventAdapter(source,execution_constraints=execution,
            start_frontier_ms=owner.session_snapshot.paper_time_ms,session_start=session_start,
            max_pending_events=self.plan['max_pending_events'],last_trades=self.last_trades)
        self.venue=VenueContract(json.dumps(source.market('ETH/USDT'),sort_keys=True,allow_nan=False),
            self.plan.get('venue_last_trade_max_age_ms',2000),self.last_trades)
        self.result['adapter_bound_to_native_initial_frontier']=owner.session_snapshot.paper_time_ms
        # Read-only candidate diagnostic. MarketState has no qualified last-trade
        # price for the venue's percent filter; absence explicitly blocks it.
        from integration.integration_files.venue_preflight import check_candidate
        self.result['venue_candidate_preflight']=check_candidate('ETH/USDT','BID',source.health_book().top[0],
            execution.minimum_amount,source.market('ETH/USDT'),last_price=None)

    async def finish(self,source,qualification):
        async with asyncio.timeout(self.plan['closure_seconds']):
            from market_data.market_files.mexc_feed_evidence import sample_receive_clock
            if self.preventive_candidate is None:
                candidate,selection=await acquire_clock(source.fetch_time,samples=self.plan['clock_samples'],
                    timeout_seconds=self.plan['clock_timeout_seconds'],campaign_seconds=self.plan['closure_seconds'],
                    expires_monotonic_ns=qualification.expires_monotonic_ns,
                    assumptions=self.assumptions,output=self.directory/'resampling.ndjson')
                self.result['resampling']={k:v for k,v in selection.items() if k!='rows'}
                self.result['renewal_candidate']=renewal_check(qualification,candidate,sample_receive_clock())
            else:
                self.result['renewal_candidate']=renewal_check(qualification,self.preventive_candidate,sample_receive_clock())
            before=sample_receive_clock()
            server=await source.fetch_time()
            after=sample_receive_clock()
            self.result['closure']=closure_check(qualification,before,after,server)
            rest=await source.spotPublicGetTrades({'symbol':'ETHUSDT','limit':1000})
            if not isinstance(rest,list): raise ValueError('PUBLIC_RECENT_TRADES_FORMAT_INVALID')
            self.result['trade_comparison']=compare_trades(self.trades,rest)
        from integration.integration_files.venue_preflight import check_candidate
        reference=self.last_trades.reference(sample_receive_clock())
        self.result['venue_candidate_preflight_with_last_trade']=None if reference is None else [check_candidate(
            'ETH/USDT','BID',source.health_book().top[0],self.plan['shadow']['owner_inputs']['execution_constraints']['minimum_amount'],
            source.market('ETH/USDT'),last_price=price) for price in reference.prices]
        return self.result

    def close(self):
        if self.probe_handle is not None:
            self.probe_handle.cancel();self.probe_handle=None
        if self.discipline_file is not None:
            self.discipline_file.close();self.discipline_file=None
            self.result["clock_discipline"]=dict(observations=self.discipline.count,failed=self.discipline.failed,
                retained_observations=len(self.discipline.regimes),bytes=self.discipline_bytes,
                authority_changed=False,original_anchor_preserved=True)
        if self.adapter is not None and not self.result.get('adapter'):
            self.result['adapter']=self.adapter.close()
        self.result.update(counts=dict(self.counts),metrics={k:percentiles(v) for k,v in self.metrics.items()},
            buffered_frames_unconverted=len(self.buffer),rest=self.recorder.summary() if self.recorder else None)
        self.buffer.clear()
        return self.result


async def run_supervised_shadow(output,plan):
    observer=SupervisedDiagnostics(plan)
    return await run_shadow(output,plan['shadow'],observer=observer)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--plan',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    if not args.live: parser.error('public acquisition requires explicit --live')
    result=asyncio.run(run_supervised_shadow(args.output,json.loads(Path(args.plan).read_text())))
    print(json.dumps({k:result.get(k) for k in ('stop_reason','error','frames_transferred','observations')},indent=2))
    return 0 if result.get('stop_reason')=='DURATION_LIMIT' else 1


if __name__=='__main__': raise SystemExit(main())
