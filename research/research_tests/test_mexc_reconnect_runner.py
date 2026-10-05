"""Deterministic transport simulation; this is not live network-failure evidence."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
import time

import ccxt

from research.mexc_book_instrumentation import freeze_snapshot
from research.mexc_reconnect_lifecycle import ReconnectMexc,abort_public_transport
from research.research_tests.test_mexc_book_coverage_models import seed,update
from research.run_mexc_reconnect_integrity import load_config,run_trial,smoke_decision


def short_config():
    config=load_config()
    config.update(trial_duration_seconds=.85,outages=[dict(at_seconds=.24,hold_seconds=.03),dict(at_seconds=.54,hold_seconds=.06)],
        pre_outage_lead_seconds=.035,stabilized_post_reconnect_delay_seconds=.03,normal_reference_times_seconds=[.04,.15,.4,.75])
    return config


class Simulated(ReconnectMexc):
    def __init__(self,config,evidence,runtime_id,server=None):
        super().__init__(config,evidence,runtime_id)
        self.clients={}
        self.server=server if server is not None else self.order_book(seed())
        self.initial=freeze_snapshot(self.server)
        self.failed=False; self.closed_flag=False; self.watch_calls=0
    async def load_markets(self): return {}
    def market(self,symbol): return dict(spot=True)
    def simulated_abort(self):
        self.failed=True
        self.server['bids'].store(99.99,0)
        self.server['asks'].store(100.02,20)
        self.server['bids'].store(99.7,4)
        self.server['nonce']+=30
    def ensure_client(self):
        url=self.urls['api']['ws']['spot']
        if url not in self.clients:
            transport=SimpleNamespace(abort=self.simulated_abort)
            client=SimpleNamespace(url=url,connection=SimpleNamespace(_writer=SimpleNamespace(transport=transport)),
                closed=lambda:False,subscriptions={'orderbook:BTC/USDT':True})
            self.clients[url]=client
            self.evidence.observe_client(client,self.runtime_id)
            self.evidence.transports[-1]['connected_monotonic_ns']=time.monotonic_ns()
    async def watch_order_book(self,symbol):
        self.watch_calls+=1
        await asyncio.sleep(.008)
        if self.failed:
            self.failed=False
            self.clients.clear()
            raise ccxt.NetworkError('OFFLINE simulated abrupt transport failure')
        self.ensure_client()
        if symbol not in self.orderbooks:
            self.orderbooks[symbol]=self.order_book()
            self.evidence.observe_book(self.orderbooks[symbol],self.runtime_id)
            nonce=self.initial['nonce']
            delta=update(nonce-2,nonce+4,bids=[(99.9,7)])
            self._observe(delta,symbol,receive_ns=time.monotonic_ns(),phase='BUFFERED')
            self._finalize(self.version_frames[-1],delta)
            assert self.get_cache_index(self.initial,[delta])==0
            self.orderbooks[symbol].reset(self.initial)
        else:
            nonce=self.server['nonce']
            delta=update(nonce+1,nonce+3,bids=[(99.9,7)])
            self._observe(delta,symbol,receive_ns=time.monotonic_ns(),phase='LIVE')
        self.handle_delta(self.orderbooks[symbol],delta)
        self._apply_delta_impl(self.server,delta)
        self.evidence.callback_ms.append(.05)
        return self.orderbooks[symbol]
    async def fetch_order_book(self,symbol,limit=None,params=None):
        result=freeze_snapshot(self.server)
        self.snapshot_requests.append(dict(phase='REFERENCE',limit=limit))
        await asyncio.sleep(.001)
        return result
    async def close(self): self.closed_flag=True


def run_simulated(arm):
    config=short_config(); instances=[]
    def factory(c,e,r):
        instance=Simulated(c,e,r,instances[-1].server if instances else None)
        instances.append(instance)
        return instance
    result=asyncio.run(run_trial(config,1,arm,exchange_factory=factory,fault=abort_public_transport))
    return config,result,instances


def test_natural_resume_same_exchange_two_real_lineage_gaps_and_stale_external_state():
    config,result,instances=run_simulated('NATURAL')
    assert result['error'] is None and result['metrics']['interpretable']
    assert len(instances)==1 and instances[0].closed_flag
    assert len(result['outages'])==2 and result['metrics']['reconnect_success_count']==2
    assert result['metrics']['rest_reseed_count']==0 and result['metrics']['no_reseed_observed_count']==2
    assert result['metrics']['book_lineages']==1 and result['metrics']['transport_generations']==3
    assert result['metrics']['within_lineage_gap_count']==2 and result['metrics']['maximum_gap_size']==30
    assert result['metrics']['pre_first_outage_clean'] and result['metrics']['reconnect_lifecycle_defect']
    assert result['metrics']['stale_survival_candidate_examples']>0
    assert result['metrics']['blackout_appearance_candidate_examples']>0
    assert not result['metrics']['natural_pass'] and result['metrics']['conditional_arm_b_trigger']
    assert all(row['watcher_exception']['exception_type']=='NetworkError' for row in result['outages'])


def test_conditional_fresh_exchange_reseed_restores_clean_lineage_without_old_cancelled_price():
    config,result,instances=run_simulated('MITIGATION')
    assert result['error'] is None and len(instances)==3 and all(instance.closed_flag for instance in instances)
    assert result['metrics']['rest_reseed_count']==2 and result['metrics']['book_lineages']==3
    assert result['metrics']['within_lineage_gap_count']==0 and result['metrics']['reseed_to_version_correct']
    assert result['metrics']['arm_b_clean']
    assert all(row['checkpoint_label']=='POST_RESEED' for row in result['outages'])
    assert all(99.99 not in dict(row['first_post_state']['band_levels']['bids']) for row in result['outages'])


def test_reconnect_failure_not_automatically_retried_or_replaced():
    class FailedResume(Simulated):
        async def watch_order_book(self,symbol):
            if self.watch_calls and not self.clients and len(self.evidence.watcher_errors):
                raise RuntimeError('OFFLINE reconnect attempt failed')
            return await super().watch_order_book(symbol)
    config=short_config(); instances=[]
    def factory(c,e,r):
        instances.append(FailedResume(c,e,r)); return instances[-1]
    result=asyncio.run(run_trial(config,1,exchange_factory=factory))
    assert 'reconnect attempt failed' in result['error'] and len(instances)==1
    assert len(result['watcher_exceptions'])==2 and not result['metrics']['interpretable']


def test_smoke_harness_decision_separates_book_defect_from_broken_injection():
    config,result,_=run_simulated('NATURAL')
    # Excluded one-outage smoke policy applied to the first recorded fault.
    smoke=deepcopy(result); smoke['outages']=smoke['outages'][:1]
    smoke['metrics']['reconnect_success_count']=1; smoke['transports']=smoke['transports'][:2]
    smoke['watcher_exceptions']=smoke['watcher_exceptions'][:1]
    decision=smoke_decision(smoke,config)
    assert decision['harness_ready'] and decision['causal_book_defects_do_not_count_as_harness_breakage']
    smoke['outages'][0]['watcher_exception']=None
    assert not smoke_decision(smoke,config)['harness_ready']


def test_unavailable_fault_injection_retains_failed_attempt_and_outage_record():
    config=short_config()
    def unavailable(exchange): raise RuntimeError('OFFLINE abort unavailable')
    result=asyncio.run(run_trial(config,1,exchange_factory=Simulated,fault=unavailable))
    assert 'abort unavailable' in result['error']
    assert len(result['outages'])==1 and not result['outages'][0]['fault_completed']
    assert not result['metrics']['interpretable']
