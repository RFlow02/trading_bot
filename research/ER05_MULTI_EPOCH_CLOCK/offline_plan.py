"""Separate finite synthetic offline plan; no frozen FWD profile is changed.

450 s stop reserve includes 400 s native full halt replay (100k pilot observed
341 s), 20 s drain, 5 s shutdown, 15 s closure and 10 s margin. These are research
bounds requiring acceptance measurements, not a claim of qualification.
"""
import asyncio
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
import time

from integration.integration_files.epoch_clock import EpochTimedProfile, ExchangeEpoch, SessionLocalClock
from integration.integration_files.epoch_renewal import ClockCampaign, EpochRenewalMonitor, RenewalLimits
from recovery.recovery_files.epoch_journal import campaign_sha256
from recovery.recovery_files.trial_contract import OpeningWindow
from research import run_mexc_supervised_paper as native

MS = 1_000_000
NAME = 'STARK_MULTI_EPOCH_OFFLINE_PLAN_V1'


def configure(plan, opening_cycles):
    # base economic/Health/Risk constants have already passed the FWD validator.
    if type(opening_cycles) is not int or not 1 <= opening_cycles <= 100_000:
        raise ValueError('finite offline capacity of 1..100000 opening cycles required')
    plan = json.loads(json.dumps(plan))
    plan['name'] = NAME
    plan['owner_inputs'].update(safety_profile=NAME, checkpoint_version=4, execution_diagnostics='V3')
    plan['trial'].update(opening_cycles=opening_cycles, max_trial_cycles=opening_cycles+20,
                         opening_deadline_ms=opening_cycles*1000+500)
    plan['renewal'] = asdict(RenewalLimits(samples=20, request_timeout_ms=1000, campaign_budget_ms=30_000,
        verification_budget_ms=30, barrier_budget_ms=65, boundary_closure_ms=1000, reaction_ms=1250,
        drain_bound_ms=20_000, halt_bound_ms=400_000, shutdown_bound_ms=5000, final_closure_ms=15_000,
        safety_margin_ms=10_000, epoch_lifetime_ms=800_000))
    plan['clock_policy_limits'] = dict(max_epochs=512, max_total_cycles=opening_cycles+20,
        max_session_duration_ms=(opening_cycles+20)*1000+plan['bootstrap_seconds']*1000+450_000,
        max_manifest_orders=128, max_manifest_events=plan['max_pending_events'], max_transition_bytes=8_000_000,
        max_campaign_rows=50, stop_reserve_ms=450_000, commit_budget_ms=65,
        segment_cycles=349, cadence_ms=1000, drain_cycles=20)
    plan.update(max_frames=2*(opening_cycles+21)+128, max_bytes=(opening_cycles+21)*6000+(1<<20),
                evidence_max_bytes=(opening_cycles+21)*16000+(1<<20))
    if opening_cycles+21 > plan['trade_retention_limit']:
        # The native runner caps a session at trade_retention_limit (<= 10000) public trades: the feed
        # driver's append-only trade-ID ledger fail-stops beyond it. A longer synthetic soak declares a
        # larger fixture-only ledger (up to two trades per cycle) and reports its size; no frozen plan changes.
        plan['fixture_driver_capacity'] = dict(max_trade_ids=2*(opening_cycles+21),
                                               max_trade_id_bytes=2*(opening_cycles+21)*2048)
    return plan


def initialize(owner, root, market, source, q, plan, t, venue, session_start, sampler, evidence_segments=None,
               journal_dictionary=None, initial_accounting=None, succession_contract=None):
    v=plan['owner_inputs']; ic=native.InstrumentConstraints(**v['instrument_constraints'])
    ec=native.ExecutionConstraints(ic, **v['execution_constraints'])
    # initial_accounting (orchestrated domain): the verified predecessor's final balances, re-checked by Recovery.
    account=(native.AccountingState('ETH/USDT',Decimal(v['base_quantity']),Decimal(v['quote_quantity']),None,Decimal(0),Decimal(0))
             if initial_accounting is None else native.state_codec.accounting(initial_accounting))
    risk=native.start_risk_session(account,market,native.risk_config(plan['risk_config']),native.RiskLatch(native.LatchPhase.NORMAL,None,(),None))
    policy={name:getattr(q,name) for name in ('quantization_ms','server_event_skew_ms','drift_ppm','wall_monotonic_tolerance_ns','local_drift_ppm')}
    policy.update(plan['clock_policy_limits'])
    horizon=q.anchor.monotonic_before_ns+policy['max_session_duration_ms']*MS
    local=SessionLocalClock(q.anchor,q.wall_monotonic_tolerance_ns,q.local_drift_ppm,horizon)
    epoch=ExchangeEpoch(0,q,campaign_sha256(dict(rows=[],anchor=asdict(q.anchor),selected_index=0)),None)
    profile=EpochTimedProfile(local=local,q0=epoch,policy=policy,clock_sampler=sampler,
        publication_delay_ms=t.publication_delay_ms,routing_budget_ms=t.routing_budget_ms,
        feedback_budget_ms=t.feedback_budget_ms,max_step_ms=t.max_step_ms,expiry_margin_ms=t.expiry_margin_ms,
        completeness_ref=plan['completeness_ref'])
    initial=q.exchange_interval(sampler().monotonic_before_ns)[0]-t.publication_delay_ms
    return owner.initialize_fresh_session(session_root=root,market_state=market,initial_exchange_ms=initial,
        accounting_state=account,risk_session=risk,risk_control=native.ControlInputs(False),
        fee_schedule=native.FeeSchedule(**{k:Decimal(x) for k,x in v['fee_schedule'].items()}),
        quote_config=native.QuoteConfig(**v['quote_config']),instrument_constraints=ic,execution_constraints=ec,
        inventory_config=native.InventoryConfig(**v['inventory_config']),latency_config=native.PaperLatencyConfig(**v['latency_config']),
        timed_profile=profile,market_data_source=source,health_policy=native.TimedHealthPolicy(**plan['health_policy']),
        opening_window=OpeningWindow(t.opening_cycles,q.local_ms(session_start)+t.opening_deadline_ms),venue=venue,
        place_arrival_policy=native.PlaceArrivalPolicy(v['place_arrival_policy']),incremental_recovery=True,checkpoint_version=4,
        **({} if evidence_segments is None else dict(evidence_segments=evidence_segments)),
        **({} if journal_dictionary is None else dict(journal_dictionary=journal_dictionary)),
        **({} if succession_contract is None else dict(succession_contract=succession_contract))),ec


class Renewer:
    def __init__(self,owner,trial,clock,loop,plan):
        self.owner,self.trial,self.clock,self.loop=owner,trial,clock,loop
        self.limits=RenewalLimits(**plan['renewal']); self.monitor=EpochRenewalMonitor(owner.clock_view)
        self.campaign=None; self.results=[]; self.draining=False

    async def endpoint(self):
        await asyncio.sleep(0)
        # Analytic synthetic exchange truth, never the expired Q0 API.
        sample=self.clock.q.sample
        middle=(sample.request_started_monotonic_ns+sample.response_received_monotonic_ns)//2
        return sample.server_timestamp_ms+(self.clock.at-middle)//MS

    async def tick(self):
        self.campaign.poll()
        for _ in range(12):
            await asyncio.sleep(0)

    def step(self,market):
        if self.draining:return
        observed=self.clock.sample(); self.monitor.observe(observed)
        status=self.monitor.assess(observed,self.limits,exchange_width_limit_ms=1000,
            remaining_campaign_ms=None if self.campaign is None else max(0,(self.campaign.deadline-observed.monotonic_after_ns)//MS))
        if status['action']=='DRAIN':
            if self.campaign is not None:
                self.close();self.owner.fail_clock_renewal('campaign no longer fits the reserved margin')
                self.trial.stop_reason='CLOCK_RENEWAL_FAILED'
            else:
                self.owner.request_clock_drain()
                self.trial.evidence.append('CLOCK_DRAIN',dict(reason=status['reason']))
                self.draining=True
            return
        if self.campaign is None and status['action']=='ACQUIRE_CANDIDATE':
            self.campaign=ClockCampaign(fetch_time=self.endpoint,clock_sampler=self.clock.sample,
                view=self.owner.clock_view,limits=self.limits,qualification_ref='SYNTHETIC_INTERLEAVED_OFFLINE_ONLY')
            self.campaign.start(observed)
        if self.campaign is None:return
        started=time.perf_counter_ns()
        try:
            self.loop.run_until_complete(self.tick())
            if self.campaign.state=='READY':
                q,campaign=self.campaign.take()
                closure=self.loop.run_until_complete(self.campaign.independent_closure())
                # Monotonic positive separation from closure and prior observations.
                at=self.clock.at
                self.clock.queue=[self.clock.observation(at+x*MS) for x in (1,2,3,4,6)]
                result=self.trial.renew(market=market(at),candidate=q,campaign=campaign,closure=closure)
                self.clock.at=at+6*MS
                self.monitor.adopt_view(self.owner.clock_view)
                self.results.append(dict(epoch=result['epoch_index'],at_ns=at,prepare_ms=result['prepare_ms'],
                    commit_to_complete_ms=result['commit_to_complete_ms'],
                    physical_procedure_ms=(time.perf_counter_ns()-started)/1e6,
                    carried_orders=result['carried_orders'],carried_events=result['carried_public_events']))
                self.loop.run_until_complete(self.campaign.close()); self.campaign=None
        except BaseException as error:
            self.owner.fail_clock_renewal(str(error))
            self.trial.stop_reason='CLOCK_RENEWAL_FAILED'
            self.trial.evidence.append('RENEWAL_FAILED',dict(error=type(error).__name__+': '+str(error)))
            self.close()

    def close(self):
        if self.campaign is not None:
            self.loop.run_until_complete(self.campaign.close());self.campaign=None
