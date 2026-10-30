"""Finite serial Hyperliquid control plane; native Selector/Registry/Risk/OMS/Paper.

Frozen shortlist and disjoint virtual buckets. No rotation with open orders or
residual inventory, no auto-liquidation, no live gateway. Replay uses the same
receive-ordered inputs, not a second execution engine.
"""
from collections import Counter
from dataclasses import asdict,replace,is_dataclass
from enum import Enum
from decimal import Decimal as D,localcontext
from pathlib import Path
import json
import heapq

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files.hyperliquid_paper import HyperliquidPaperConfig
from integration.integration_files.hyperliquid_campaign_session import CampaignPaperSession
from integration.integration_files.risk_session_state import start_risk_session
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from market_data.market_files.hyperliquid_events import trade_identity
from market_data.market_files.hyperliquid_snapshot_feed import snapshot_core
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.execution_event_ledger import Admission
from orchestration.hyperliquid_policy import CampaignConfig,paper_risk_config,resolve_paper_trial
from orchestration.portfolio import partition_virtual_capital,reconcile
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy,discover,balanced_observation_order,frozen_observation_coins
from pair_selection.selector_files.hyperliquid_observer import HyperliquidObserver,ObservationPolicy
from pair_selection.selector_files.pair_selector import SelectorConfig
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import QuoteConfig
from recovery.recovery_files.session_ownership import SessionLease
from risk.risk_files.risk_models import ControlInputs,RiskLatch,LatchPhase,HealthInputs,HealthSignal,HealthState
from pair_selection.selector_files.pair_metrics_updated import markout_bps,markout_summary
from accounting.accounting_files.balance_engine import calculate_total_reservations
from quote_engine.quote_files.u1_faithful import closed_anchor


def jsonable(value):
    def encode(item):
        if is_dataclass(item):return asdict(item)
        if isinstance(item,D):return str(item)
        if isinstance(item,Enum):return item.value
        if isinstance(item,(set,frozenset)):return sorted(item)
        raise TypeError('unsupported capture value '+type(item).__name__)
    return json.loads(json.dumps(value,default=encode,allow_nan=False))


class HyperliquidCampaign:
    ADMITTED=('QUALIFIED','QUALIFICATION_TRIAL')
    FUTURE_TOLERANCE_MS=2000
    FAST_L2_ALLOWED=False  # the finite campaign admits the fast feed only through a verified V2 plan

    def __init__(self,root,header,capture):
        fast=header.get('l2_fast',False)
        if type(fast) is not bool or (fast and not self.FAST_L2_ALLOWED and not getattr(self,'v2_plan',{}).get('l2_fast',False)):
            raise ValueError('FAST_PAPER_FEED_REQUIRES_VERIFIED_V2_PLAN')
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        if (self.root/'campaign.json').exists():raise ValueError('campaign domain exists; replay/inspect, never reset balances')
        self.capture=capture;self.header=header
        self.config=CampaignConfig(**header['config'])
        self.universe=discover(header['metadata'],UniversePolicy(**header['universe_policy']),known_at_ms=header['metadata_known_at_ms'])
        observed=frozen_observation_coins(self.universe,header.get('observation_coins'))
        self.instruments={r['coin']:HyperliquidSpotInstrument.from_payload(r['instrument'])
            for r in self.universe['universe'] if r['coin'] in observed}
        self.observer=HyperliquidObserver(self.instruments,ObservationPolicy(freshness_ms=self.config.freshness_ms))
        self.candles=dict(header.get('candles',{}));self.sessions={};self.initial={};self.entry_mids={}
        self.selection=None;self.admissions={};self.budgets=dict(allocations={},idle_quote=D(self.config.virtual_quote))
        self.start_ms=None;self.last_frame=None;self.status='OBSERVING';self.errors=[]
        self.pending={c:[] for c in self.instruments};self.frontier={c:0 for c in self.instruments}
        self._event_sequence=0;self._equity_sequence=0;self._base_latency={};self.stopping=False
        self.pending_markouts={};self.markouts={};self.markout_missing={}
        self.trade_ids={c:{} for c in self.instruments};self.counts=Counter();self.curves={};self.risk_counts={};self.risk_reasons={}
        self.lease=SessionLease(self.root)
        try:self._persist()
        except BaseException:self.lease.close();raise

    def _persist(self):
        temp=self.root/'campaign.tmp';temp.write_text(json.dumps(dict(status=self.status,
            shortlist=list(self.sessions),errors=self.errors),sort_keys=True),encoding='utf-8');temp.replace(self.root/'campaign.json')

    def select(self,frame):
        if self.selection is not None:raise ValueError('SHORTLIST_FROZEN_WITH_CAPITAL_NO_ROTATION')
        end=self.start_ms+self.config.observation_seconds*1000
        self.selection=self.observer.evaluate(self.start_ms,end,SelectorConfig(**self.config.selector),
            order_notional=float(D(self.config.per_pair_quote)/10))
        bbo={c:(float(b.snapshot.bids[0].price),float(b.snapshot.asks[0].price))
            for c,b in self.observer.books.items() if b.snapshot is not None}
        self.selection['balanced_observation_audit']=balanced_observation_order(self.universe,bbo,len(bbo))
        self._start_selection(frame)

    def _start_selection(self,frame):
        """Shared native Registry/Portfolio/U1/Risk/OMS/Paper admission after selection."""
        results={r['symbol']:r for r in self.selection['selection']}
        allowed=[]
        for coin in self.selection['ranking']:
            resolution=self._paper_admission(coin,results[coin],frame)
            known=self._exchange_now(frame,processing=False)[0]
            if resolution['status'] in self.ADMITTED:
                try:
                    if not self._policy_inputs_ready(coin,known):
                        raise ValueError('CLOSED_KAMA_WARMUP_INSUFFICIENT')
                    book=self.observer.books[coin]
                    if book.snapshot is None or frame['received_ms']-book.received_ms>self.config.freshness_ms:
                        raise ValueError('ADMISSION_BOOK_STALE_OR_MISSING')
                except ValueError as error:resolution=dict(status='REFUSED',reasons=[str(error)])
            self.admissions[coin]=resolution
            if resolution['status'] in self.ADMITTED:allowed.append(coin)
        self.budgets=partition_virtual_capital(D(self.config.virtual_quote),allowed,self.config.max_pairs,D(self.config.per_pair_quote))
        for coin,budget in list(self.budgets['allocations'].items()):
            veto='TEN_BANDS_MIN_NOTIONAL_NOT_FUNDED' if budget<D(100) else self._allocated_budget_veto(coin,budget,frame)
            if veto:
                self.admissions[coin]=dict(status='REFUSED',reasons=[veto])
                self.budgets['idle_quote']+=self.budgets['allocations'].pop(coin);continue
            instrument=self.instruments[coin];book=self.observer.books[coin]
            if book.snapshot is None:continue
            cfg=HyperliquidPaperConfig(instrument,'hl-paper-'+str(instrument.pair_index),
                QuoteConfig(3,1.,1.,.5,.5,float(budget/5),float(budget/5),.7,.7,0.),
                InventoryConfig(.5,.2,0.,1.),PaperLatencyConfig(40,70,30,60),D(self.config.maker_fee_rate),
                self.observer.policy.depth_band_bps/100,self.config.freshness_ms)
            known=self._exchange_now(frame,processing=False)[0]
            initial,extra=self._initial_allocation(coin,budget,book,known)
            session=CampaignPaperSession(cfg,initial,None,self.root/f'pair-{instrument.pair_index}.sqlite3',
                start_exchange_ms=book.snapshot.exchange_time_ms,strategy=self.config.policy,
                candles=self.candles.get(coin,[]),known_at_wall_ms=known,
                max_records=self.config.max_session_records,queue_multiplier=self.config.queue_multiplier,**extra)
            self.sessions[coin]=session  # own resources before any subsequent fallible initialization
            s=book.snapshot
            payload=dict(coin=coin,time=s.exchange_time_ms,levels=[
                [dict(px=str(x.price),sz=str(x.size),n=x.orders) for x in levels] for levels in (s.bids,s.asks)])
            session.on_l2(payload,book.received_ms)
            session.risk_session=start_risk_session(initial,session.market_state(frame['processing_ms']),
                paper_risk_config(self.config,budget),RiskLatch(LatchPhase.NORMAL,None,(),None))
            self.sessions[coin]=session;self.initial[coin]=jsonable(asdict(initial))
            self.entry_mids[coin]=(s.bids[0].price+s.asks[0].price)/2
            self.curves[coin]=[];self.risk_counts[coin]=Counter();self.risk_reasons[coin]=Counter()
            self._base_latency[coin]=cfg.latency
            self.pending_markouts[coin]=[];self.markouts[coin]={s:{1.:[],5.:[]} for s in ('BID','ASK')}
            self.markout_missing[coin]=Counter()
        self.status='PAPER_TRIAL' if self.sessions else 'NO_ADMITTED_PAIRS'
        self.capture.append('selection',jsonable(dict(universe=self.universe,selection=self.selection,
            admissions=self.admissions,budgets=self.budgets)))
        self._persist()

    def _policy_inputs_ready(self,coin,known):
        return self.config.policy not in ('U1','H1') or closed_anchor(self.candles.get(coin,[]),known) is not None

    def _initial_allocation(self,coin,budget,book,known):
        """(initial AccountingState, extra session kwargs): all quote, no base, here."""
        return AccountingState(coin,D(0),budget,None,D(0),D(0)),{}

    def _paper_admission(self,coin,profile,frame):
        return resolve_paper_trial(self.instruments[coin],self.config,profile,
            self.header.get('qualification_receipt'),frame['received_wall_ms'],
            data_origin=self.header.get('data_origin'))

    def _exchange_now(self,frame,*,processing):
        """(lower, upper) exchange-time bounds of the frame's receipt or processing: here the local wall clock."""
        wall=frame.get('processing_wall_ms',frame['received_wall_ms']) if processing else frame['received_wall_ms']
        return wall,wall

    def _extra_channel(self,frame):
        return False  # venue/runner subclasses may consume their own recorded channels

    def _on_gap(self,frame):
        if self.selection is None:self.observer.event('gap',{},frame['received_ms'])
        if self.sessions:
            self.status='QUARANTINED_GAP';self.errors.append('PUBLIC_GAP_FILL_HISTORY_UNIDENTIFIED')
            for session in self.sessions.values():session.paper.invalidate_run()
            self._persist()

    def _stale_trade(self,coin,raw,frame):
        self.counts['stale_trade_packets_not_qualified']+=1
        if self.sessions:self.quarantine('STALE_PUBLIC_TRADE_FILL_HISTORY_UNIDENTIFIED')

    def _late_event(self,coin,channel,raw):
        raise ValueError('PUBLIC_EVENT_LATER_THAN_REORDER_BUDGET')

    def _allocated_budget_veto(self,coin,budget,frame):
        return None  # venue/policy subclasses may only add admission vetoes

    def process(self,frame):
        try:return self._process(frame)
        except BaseException as error:
            self.quarantine('PROCESS_ERROR:'+type(error).__name__+':'+str(error))
            raise

    def quarantine(self,reason):
        self.status='QUARANTINED_ERROR';self.errors.append(reason)
        for session in self.sessions.values():session.paper.invalidate_run()
        self._persist()

    def _process(self,frame):
        self.lease.require_owned()
        for key in ('received_ms','received_wall_ms','processing_ms'):
            if type(frame.get(key)) is not int or frame[key]<0:raise ValueError('explicit frame clocks required')
        if frame['processing_ms']<frame['received_ms']:raise ValueError('processing cannot precede receipt')
        if self.last_frame and frame['received_ms']<self.last_frame['received_ms']:raise ValueError('receive clock rollback')
        self.last_frame=frame
        if self.start_ms is None:self.start_ms=frame['received_ms']
        self.capture.append('frame',frame);self.counts['frames']+=1
        channel,data=frame['channel'],frame['data']
        if self._extra_channel(frame):return
        if channel=='clock':
            if self.selection is None:
                self.observer.event('clock',{},frame['received_ms'])
                if frame['received_ms']>=self.start_ms+self.config.observation_seconds*1000:self.select(frame)
            elif self.status=='PAPER_TRIAL':
                self.stopping=self.stopping or bool(data.get('request_stop'))
                for coin,session in self.sessions.items():
                    self._step(coin,session.paper.current_time_ms,frame,self.stopping)
            return
        if channel=='candles':
            self.candles[data['coin']]=data['candles']
            if data['coin'] in self.sessions:self.sessions[data['coin']].candles=data['candles']
            return
        if channel=='gap':return self._on_gap(frame)
        upper=self._exchange_now(frame,processing=False)[1]
        values=data if channel=='trades' else [data]
        for raw in values:
            coin=raw.get('coin')
            if coin not in self.instruments:raise ValueError('unknown market data identity')
            if channel=='l2Book' and self.header.get('l2_fast',False):
                raw=snapshot_core(raw,self.instruments[coin],fast=True)
            if type(raw.get('time')) is not int or raw['time']<=0:raise ValueError('market exchange clock required')
            if raw['time']>upper+self.FUTURE_TOLERANCE_MS:
                self.counts['future_market_inputs_rejected']+=1
                if self.sessions:self.quarantine('PUBLIC_EVENT_IN_FUTURE')
                else:self.observer._invalidate(coin,frame['received_ms'])
                continue
            if channel=='trades' and upper-raw.get('time',0)>self.config.freshness_ms:
                if not self._stale_trade(coin,raw,frame):continue  # a subclass may admit it to the ordered path
            if self.selection is None:self.observer.event(channel,raw,frame['received_ms'])
            if coin in self.sessions and self.status=='PAPER_TRIAL':
                session=self.sessions[coin]
                try:
                    if channel=='trades':
                        key,terms=trade_identity(raw,coin)
                        previous=self.trade_ids[coin].get(key)
                        if previous is not None:
                            if previous!=terms:raise ValueError('conflicting market trade')
                            self.counts['duplicate_trades']+=1;continue
                        if len(self.trade_ids[coin])>=100000:raise ValueError('PUBLIC_TRADE_ID_BUDGET_EXHAUSTED')
                        self.trade_ids[coin][key]=terms
                    self._event_sequence+=1
                    if len(self.pending[coin])>=2000:raise ValueError('PAPER_REORDER_QUEUE_EXHAUSTED')
                    heapq.heappush(self.pending[coin],(raw['time'],self._event_sequence,channel,raw,frame['received_ms']))
                    self.frontier[coin]=max(self.frontier[coin],raw['time'])
                    self._drain(coin,self.frontier[coin]-self.config.reorder_ms,frame)
                except BaseException as error:
                    session.paper.invalidate_run();self.status='QUARANTINED_ERROR'
                    self.errors.append(type(error).__name__+':'+str(error));self._persist();raise
        if self.selection is None and frame['received_ms']>=self.start_ms+self.config.observation_seconds*1000:
            self.select(frame)

    def _drain(self,coin,watermark,frame):
        session=self.sessions[coin];queue=self.pending[coin]
        while queue and queue[0][0]<=watermark:
            at,seq,channel,raw,received=heapq.heappop(queue)
            # The session starts from the book snapshot of one venue block; that block's trades are already in it
            # (same ms, ordered before the book update Paper processed first), so they precede the session too.
            start=self.observer.books[coin].snapshot.exchange_time_ms
            before=at<start or (at==start and channel=='trades')
            if before or at<session.paper.current_time_ms:
                if before:
                    self.counts['pre_session_events_not_simulated']+=1;continue
                self._late_event(coin,channel,raw);continue
            if channel=='l2Book':
                accepted=session.on_l2(raw,received)
                if not accepted and session.book.snapshot is None:raise ValueError('INVALID_L2_DURING_PAPER')
            elif channel=='bbo':session.on_bbo(raw,received)
            else:session.on_trade(raw,received)
            # One venue block stamps book, bbo and trades with the same ms: every market event of that ms
            # must be queued before Paper advances there, or an order event at that ms is processed first.
            if not queue or queue[0][0]!=at:self._step(coin,at,frame,self.stopping)

    def _step(self,coin,exchange_ms,frame,kill=False):
        session=self.sessions[coin]
        known,wall=self._exchange_now(frame,processing=True)
        session.known_at_wall_ms=known
        lag=max(0,wall-exchange_ms)+self.config.decision_delay_ms
        base=self._base_latency[coin]
        session.config=replace(session.config,latency=PaperLatencyConfig(
            base.place_arrival_ms+lag,base.place_ack_ms+lag,base.cancel_arrival_ms+lag,base.cancel_effective_ms+lag))
        clock_ok=exchange_ms<=wall+self.FUTURE_TOLERANCE_MS and wall-exchange_ms<=self.config.freshness_ms
        session.health_inputs=HealthInputs(HealthSignal(HealthState.OK,None),HealthSignal(HealthState.OK,None),
            HealthSignal(HealthState.OK if clock_ok else HealthState.BAD,None))
        local=max(frame['processing_ms'],session.guard.last_local_ms or 0)
        decision,outcomes=session.step(decision_ms=local,feedback_ms=local,
            target_exchange_ms=max(exchange_ms,session.paper.current_time_ms),risk_control=ControlInputs(kill))
        if decision is not None:
            self.risk_counts[coin][decision.risk_result.risk_decision.action.name]+=1
            self.risk_reasons[coin].update(decision.risk_result.risk_decision.reason_codes)
        self.capture.append('decision',jsonable(dict(coin=coin,local_ms=local,exchange_ms=exchange_ms,
            desired=None if decision is None else decision.desired_orders,
            risk=None if decision is None else decision.risk_result.risk_decision,
            capital=None if decision is None else decision.capital_snapshot,
            commands=[] if decision is None else decision.oms_result.prepared_commands,
            feedback=outcomes,accounting=session.accounting,exact_cost_basis=session.exact_cost_basis)))
        market=session.market_state(local)
        if market is not None:
            equity=session.accounting.quote_quantity+session.accounting.base_quantity*D(str((market.best_bid+market.best_ask)/2))
            if len(self.curves[coin])>=self.config.max_session_records:raise ValueError('EQUITY_HISTORY_BUDGET_EXHAUSTED')
            self._equity_sequence+=1
            self.curves[coin].append((local,self._equity_sequence,str(equity)))
            for admission,response in outcomes:
                if admission is Admission.APPLY and response.response_type is ExecutionResponseType.FILL_RECEIVED:
                    order=session.store.get_by_client_id(response.client_order_id)
                    self.pending_markouts[coin].extend(dict(side=order.side,px=response.fill_price,
                        target=response.exchange_timestamp_ms+int(h*1000),horizon=h) for h in (1.,5.))
            remaining=[]
            for pending in self.pending_markouts[coin]:
                if market.ticker_timestamp_ms<pending['target']:remaining.append(pending);continue
                if market.ticker_timestamp_ms-pending['target']<=250:
                    self.markouts[coin][pending['side']][pending['horizon']].append(
                        markout_bps(pending['px'],(market.best_bid+market.best_ask)/2,pending['side']))
                else:self.markout_missing[coin][str(pending['horizon'])]+=1
            self.pending_markouts[coin]=remaining
        self.counts['simulated_fill_events']+=sum(a is Admission.APPLY and r.response_type is ExecutionResponseType.FILL_RECEIVED for a,r in outcomes)

    def finish(self,reason='STOP_REQUESTED'):
        # Only causal frontier is drained; do not invent future public data to fill/cancel orders.
        for coin,session in self.sessions.items():
            if not session.paper.failed and self.last_frame:
                self.stopping=True
                self._drain(coin,self.frontier[coin],self.last_frame)
                self._step(coin,session.paper.current_time_ms,self.last_frame,True)
        if self.status=='PAPER_TRIAL':self.status='STOPPED_WITH_HELD_CAPITAL'
        self._persist()
        report=self.report();report['stop_reason']=reason
        self.capture.append('final_report',report)
        (self.root/'report.json').write_text(json.dumps(report,sort_keys=True,indent=2),encoding='utf-8')
        self.close_resources()
        return report

    def close_resources(self):
        errors=[]
        try:
            for session in self.sessions.values():
                try:session.journal.close()
                except BaseException as error:errors.append(error)
        finally:self.lease.close()
        if errors:raise BaseExceptionGroup('campaign resource close failed',errors)

    def report(self):
        pairs={};total=D(self.budgets['idle_quote']);benchmark=D(0);marks_complete=True
        for coin,session in self.sessions.items():
            state=session.accounting
            market=session.market_state(self.last_frame['processing_ms']) if self.last_frame else None
            mid=None if market is None else (D(str(market.best_bid))+D(str(market.best_ask)))/2
            budget=self.budgets['allocations'][coin]
            equity=None if mid is None else state.quote_quantity+state.base_quantity*mid
            if equity is not None:total+=equity
            else:marks_complete=False
            hold=None if mid is None else mid/self.entry_mids[coin]-1
            if hold is not None:benchmark+=budget*hold
            curve=[D(v) for _,_,v in self.curves[coin]];peak=budget;drawdown=D(0)
            for value in curve:peak=max(peak,value);drawdown=max(drawdown,(peak-value)/peak)
            active=session.store.active_orders(coin)
            historical=tuple(session.store.orders_by_client_id.values())
            reserved=calculate_total_reservations(active,session.fee_schedule)
            filled_orders=sum(o.filled_quantity>0 for o in historical)
            # Native invariant and tolerance, with exact intermediate products:
            # default prec=28 can round a 100-unit cost at 1e-25 even though
            # base * stored-average-cost ULP is only 1e-26. No tolerance change.
            with localcontext() as context:
                context.prec=max(128,4*max(len(v.as_tuple().digits) for v in
                    (state.base_quantity,state.quote_quantity,state.average_cost or D(0),state.realized_pnl)))
                accounting_proof=reconcile(self.initial[coin],jsonable(asdict(state)))
            pairs[coin]=dict(initial_quote=str(budget),accounting=jsonable(asdict(state)),
                exact_cost_basis=str(session.exact_cost_basis),
                equity=None if equity is None else str(equity),realized_pnl=str(state.realized_pnl),
                mark_exchange_ms=None if market is None else market.ticker_timestamp_ms,
                mark_semantics='LAST_OBSERVED_BBO_OR_SNAPSHOT_MID_NO_EXIT_COST_ASSUMPTION',
                unrealized_pnl=None if mid is None else str(state.base_quantity*(mid-(state.average_cost or D(0)))),
                net_return=None if equity is None else str(equity/budget-1),
                buy_hold_return=None if hold is None else str(hold),
                alpha_vs_buy_hold=None if equity is None else str(equity/budget-1-hold),
                drawdown=str(drawdown),active_orders=jsonable([asdict(o) for o in active]),
                risk_counts=dict(self.risk_counts[coin]),risk_reasons=dict(self.risk_reasons[coin]),fees_quote=str(state.fees_paid_quote),
                token_cash_flows=session.fill_ledger.summary(),
                reconciliation=accounting_proof,
                event_ledger_counts=dict(session.ledger.counts),paper_failed=session.paper.failed,
                markout={s:{str(h):markout_summary(values) for h,values in horizons.items()}
                    for s,horizons in self.markouts[coin].items()},
                markout_missing=dict(self.markout_missing[coin]),markout_right_censored=len(self.pending_markouts[coin]),
                markout_semantics='EXCHANGE_HORIZON_SIMULATED_FILL_PUBLIC_MID_MAX_LAG_250MS',
                orders_created=len(historical),orders_with_fill=filled_orders,
                order_fill_fraction=None if not historical else filled_orders/len(historical),
                reserved_base=str(reserved[0]),reserved_quote=str(reserved[1]),
                fill_probability='UNIDENTIFIED_FROM_PUBLIC_L2',fill_model=dict(name='NATIVE_FIFO_UNKNOWN_QUEUE_CONSERVATIVE',
                    queue_multiplier=self.config.queue_multiplier,ohlc_fills=False),
                cancellations=sum(o.status.value=='CANCELLED' for o in historical),
                rejects=sum(o.status.value=='REJECTED' for o in historical))
        initial=D(self.config.virtual_quote)
        # Aggregate only observations known at that receive clock. Holding the
        # last observed equity between samples is explicit, never future data.
        history=sorted((seq,coin,D(value)) for coin,curve in self.curves.items() for at,seq,value in curve)
        latest={coin:D(self.budgets['allocations'][coin]) for coin in self.sessions}
        peak=initial;portfolio_drawdown=D(0)
        for at,coin,value in history:
            latest[coin]=value;value=sum(latest.values(),D(self.budgets['idle_quote']))
            peak=max(peak,value);portfolio_drawdown=max(portfolio_drawdown,(peak-value)/peak)
        return jsonable(dict(schema='STARK_HL_CAMPAIGN_REPORT_V1',status=self.status,policy=self.config.policy,
            data_origin=self.header.get('data_origin','UNKNOWN'),
            economic_evidence='SYNTHETIC_NO_EDGE_CLAIM' if self.header.get('data_origin')=='SYNTHETIC_TEST_ONLY' else 'PUBLIC_LOCAL_SIMULATION_NOT_LIVE_PERFORMANCE',
            config=self.config.payload(),universe=self.universe,selection=self.selection,admissions=self.admissions,
            portfolio=dict(budgets=self.budgets,equity=total if marks_complete else None,net_return=total/initial-1 if marks_complete else None,
                alpha_vs_cash=total/initial-1 if marks_complete else None,alpha_vs_buy_hold=(total-initial-benchmark)/initial if marks_complete else None,
                marks_status='OBSERVED' if marks_complete else 'UNAVAILABLE',drawdown=portfolio_drawdown,
                drawdown_semantics='LAST_OBSERVED_PAIR_EQUITY_AT_RECEIVE_TIME_NOT_INTRASAMPLE_EXTREMES',
                rotation='FROZEN_SHORTLIST_NO_AUTO_LIQUIDATION',capital_released=False),pairs=pairs,
            counts=dict(self.counts),errors=self.errors,operational_scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY',
            multi_day_qualification='NOT_COMPLETED',v2_operational=False))
