"""Synthetic fixture and observation only, using existing public runtime APIs."""
from dataclasses import fields, is_dataclass
from decimal import Decimal
from enum import Enum

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
from integration.integration_files.risk_session_state import start_risk_session
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig, create_paper_exchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, PaperEventType, TopOfBookUpdate
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from risk.risk_files.risk_config import InventoryMaxConfig, LimitConfig, RejectBurstConfig, RiskConfig, RuleConfig, StaleConfig
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskAction, RiskLatch, UnavailablePolicy

D=Decimal
SYMBOL='ETH/USDT'

def encode(value):
    """Observation serialization, not a restoration format or runtime ledger."""
    if isinstance(value, Enum): return value.value
    if isinstance(value, D): return str(value)
    if is_dataclass(value): return {field.name:encode(getattr(value,field.name)) for field in fields(value)}
    if isinstance(value, dict): return {str(key):encode(item) for key,item in value.items()}
    if isinstance(value, (set,frozenset)): return sorted(encode(item) for item in value)
    if isinstance(value, (list,tuple)): return [encode(item) for item in value]
    return value

def risk_config():
    veto=RiskAction.VETO_NEW_ORDERS; degrade=RiskAction.DEGRADE; hard=RiskAction.HARD_STOP
    critical=UnavailablePolicy.VETO_NEW_ORDERS; record=UnavailablePolicy.RECORD_ONLY
    def limit(value,action): return LimitConfig(True,critical,action,value)
    return RiskConfig(
        max_inventory=InventoryMaxConfig(True,critical,degrade,D('900'),D('.95')),
        min_inventory=limit(D('0'),degrade), max_order_notional=limit(D('200'),degrade),
        max_active_orders=limit(12,veto), capital_limit=limit(D('500'),degrade),
        reject_burst=RejectBurstConfig(True,critical,veto,1000,3),
        pending_new_timeout=limit(1000,veto), cancel_pending_timeout=limit(1000,veto),
        session_realized_loss=limit(D('50'),hard), session_drawdown=limit(D('100'),hard),
        manual_kill_switch=RuleConfig(True,critical,hard), invalid_book=RuleConfig(True,critical,veto),
        stale_ticker=StaleConfig(True,critical,veto,1000,2000), stale_depth=StaleConfig(True,critical,veto,1000,2000),
        stale_volatility=StaleConfig(True,critical,veto,1000,None),
        stale_trades=StaleConfig(True,record,record,1000,None), clock_regression=RuleConfig(True,critical,veto),
        stream_failure=RuleConfig(True,record,veto), reconciliation_mismatch=RuleConfig(True,record,hard),
        exchange_clock_anomaly=RuleConfig(True,record,veto),
        abnormal_spread=LimitConfig(False,critical,veto,None), abnormal_volatility=LimitConfig(False,critical,veto,None),
        hard_stop_unresolved_after_ms=2000,
    )

def market(exchange_ms,shift=0):
    local=exchange_ms+3000
    return MarketState(
        symbol=SYMBOL, local_timestamp_ms=local,
        ticker_timestamp_ms=exchange_ms,ticker_received_ms=local,
        depth_timestamp_ms=exchange_ms,depth_received_ms=local,
        trade_timestamp_ms=exchange_ms,trade_received_ms=local,
        best_bid=99.5+shift,best_ask=100.5+shift,bid_quantity=10.,ask_quantity=10.,
        bid_depth=1000.,ask_depth=1000.,buy_volume_5s=0.,sell_volume_5s=0.,
        volatility_bps=0.,volatility_updated_ms=local,
    )

def runtime():
    constraints=InstrumentConstraints(.01,1.)
    execution=ExecutionConstraints(constraints,.1,.1)
    accounting=AccountingState(SYMBOL,D('0'),D('1000'),None,D('0'),D('0'))
    session=start_risk_session(accounting,market(1000),risk_config(),RiskLatch(LatchPhase.NORMAL,None,(),None))
    return dict(
        accounting=accounting,fill_ids=frozenset(),store=OrderStore(),audit=AuditTrail(),
        generator=ClientOrderIdGenerator('er05b'),guard=LocalTimeGuard(),fees=FeeSchedule(D('.001'),D('.002')),
        quotes=QuoteConfig(3,2.,2.,2.,2.,300.,300.,1.,1.,0.),
        inventory=InventoryConfig(.5,0.,0.,.9),constraints=constraints,execution=execution,
        paper=create_paper_exchange(SimulatedClock(1000),EventQueue(),{SYMBOL:execution},'er05b',max_book_age_ms=1000),
        latency=PaperLatencyConfig(10,20,30,60),session=session,initial_session=session,
        trace=[],results={},events=[],shift=0,
    )

def schedule(rt,event):
    if isinstance(event,AggressiveTradeEvent): kind,key=PaperEventType.MARKET_TRADE,'trade'
    elif isinstance(event,TopOfBookUpdate): kind,key=PaperEventType.TOP_OF_BOOK_UPDATE,'top_of_book'
    else: kind,key=PaperEventType.BOOK_UPDATE,'book_update'
    rt['paper'].event_queue.schedule(event.exchange_timestamp_ms,kind,None,rt['paper'].current_time_ms,**{key:event})
    rt['events'].append(encode(event))

def seed(rt,ahead=0.):
    rt['external_ahead']=ahead
    schedule(rt,TopOfBookUpdate(SYMBOL,99.5,100.5,1000))
    schedule(rt,BookLevelUpdate(SYMBOL,'BID',99.5,10.,1000))
    schedule(rt,BookLevelUpdate(SYMBOL,'ASK',100.5,10.,1000))
    for side,prices in [('BID',(99.,98.,97.)),('ASK',(101.,102.,103.))]:
        for price in prices: schedule(rt,BookLevelUpdate(SYMBOL,side,price,ahead if side=='BID' and price==97. else 0.,1000))

def trade(rt,side,price,quantity,at,identity):
    # A small print cannot penetrate ten units still displayed at a better
    # external top. Remove that liquidity causally first, then restore it only
    # after the print (native same-ms trade-before-book priority).
    shift=rt['shift']; book_side='BID' if side=='SELL' else 'ASK'
    original_top=99.5+shift if side=='SELL' else 100.5+shift
    old_top=99.5 if side=='SELL' else 100.5
    for old_price in sorted({old_top,original_top}):
        schedule(rt,BookLevelUpdate(SYMBOL,book_side,old_price,0.,at-2))
    bid=99.5+shift;ask=100.5+shift
    if side=='SELL': bid=price if price==97. and rt.get('external_ahead',0.)>0 else price-.5
    else: ask=price+.5
    schedule(rt,TopOfBookUpdate(SYMBOL,bid,ask,at-1))
    schedule(rt,AggressiveTradeEvent(SYMBOL,side,price,quantity,at,identity))
    schedule(rt,TopOfBookUpdate(SYMBOL,99.5+shift,100.5+shift,at))
    schedule(rt,BookLevelUpdate(SYMBOL,book_side,original_top,10.,at))

def capital(rt):
    return build_capital_cycle_snapshot(rt['accounting'],rt['store'],rt['fees'])

def check_capital(rt):
    """Independent reservation sums; no mutation or alternate accounting."""
    active=rt['store'].active_orders(SYMBOL)
    quote=sum((D(str(o.remaining_quantity))*D(str(o.price))*(1+rt['fees'].maker_rate) for o in active if o.side=='BID'),D('0'))
    base=sum((D(str(o.remaining_quantity)) for o in active if o.side=='ASK'),D('0'))
    assert quote<=rt['accounting'].quote_quantity and base<=rt['accounting'].base_quantity
    snapshot=capital(rt)
    assert snapshot.pre_trade_capital_budget.quote_quantity==rt['accounting'].quote_quantity-quote
    assert snapshot.pre_trade_capital_budget.base_quantity==rt['accounting'].base_quantity-base
    assert len(active)<=12
    for side in ('BID','ASK'):
        side_orders=[o for o in active if o.side==side]
        assert sum((D(str(o.remaining_quantity))*D(str(o.price)) for o in side_orders),D('0'))<=D('500')
        assert len({o.price for o in side_orders})==len(side_orders), 'Duplicate active price in fixture'
    return snapshot

def observation(rt):
    return dict(accounting=encode(rt['accounting']),fill_ids=sorted(rt['fill_ids']),
                capital=encode(check_capital(rt)),orders=encode(rt['store'].active_orders(SYMBOL)),
                paper_orders=encode(rt['paper'].orders_snapshot()),risk_session=encode(rt['session']),
                exchange_ms=rt['paper'].current_time_ms,local_ms=rt['guard'].last_local_ms)

def step(rt,label,end,shift=None):
    if shift is not None: rt['shift']=shift
    at=rt['paper'].current_time_ms
    snapshot=market(at,rt['shift'])
    known_top=rt.get('arrival_top')
    if known_top is not None:
        assert (snapshot.best_bid,snapshot.best_ask)==(known_top.best_bid,known_top.best_ask), 'MarketState uses a top not yet observed'
    before=observation(rt); before_feedback={}
    def observe_feedback(advance,local_ms):
        assert rt['accounting']==accounting_before
        before_feedback.update(observation(rt),produced_responses=encode(advance.execution_responses),feedback_local_ms=local_ms)
    accounting_before=rt['accounting']
    result=run_paper_closed_loop_step(
        market_state=snapshot,accounting_state=rt['accounting'],processed_fill_ids=rt['fill_ids'],
        order_store=rt['store'],fee_schedule=rt['fees'],quote_config=rt['quotes'],
        instrument_constraints=rt['constraints'],execution_constraints=rt['execution'],inventory_config=rt['inventory'],
        id_generator=rt['generator'],audit_trail=rt['audit'],paper_exchange=rt['paper'],latency_config=rt['latency'],
        local_time_guard=rt['guard'],decision_id=f'er05b-{label}',decision_processed_at_ms=at+3000,
        feedback_processed_at_ms=end+3000,target_exchange_ms=end,risk_session=rt['session'],
        risk_control=ControlInputs(False),before_apply_feedback=observe_feedback,
    )
    assert result.decision_result.risk_result.risk_decision.action is RiskAction.ALLOW
    assert result.decision_result.risk_result.risk_error is None
    assert result.next_risk_session.risk_config is rt['initial_session'].risk_config
    assert result.next_risk_session.baseline_realized_pnl==D('0')
    assert result.next_risk_session.baseline_equity_quote is rt['initial_session'].baseline_equity_quote
    for prepared in result.decision_result.oms_result.prepared_commands:
        if prepared.command.command_type.value=='PLACE':
            order=prepared.order
            assert (order.price<snapshot.best_ask if order.side=='BID' else order.price>snapshot.best_bid)
            assert D(str(order.original_quantity)) % D('.1')==0
            assert D(str(order.original_quantity))*D(str(order.price))>=D('1')
    # Qualify simulated passivity at the actual arrival, against the causal
    # native TOP stream. This is an assertion, not a post-only adapter/gate.
    top=rt.get('arrival_top')
    for event in result.feedback_result.advance_result.processed_events:
        if event.event_type is PaperEventType.TOP_OF_BOOK_UPDATE:
            top=event.top_of_book
        if event.event_type is PaperEventType.PLACE_ARRIVAL:
            order=rt['paper'].get_order(event.client_order_id)
            assert top is not None
            assert (order.price<top.best_ask if order.side=='BID' else order.price>top.best_bid), 'Crossed PLACE arrival in fixture'
    rt['arrival_top']=top
    rt['accounting']=result.feedback_result.accounting_state
    rt['fill_ids']=result.feedback_result.processed_fill_ids
    rt['session']=result.next_risk_session
    rt['results'][label]=result
    rt['trace'].append(dict(label=label,market=encode(snapshot),before=before,before_feedback=before_feedback,
                            result=encode(result),after=observation(rt)))
    assert not rt['paper'].failed
    return result

def recycled():
    rt=runtime();seed(rt)
    step(rt,'initial',1020)
    trade(rt,'SELL',99.,.9,1030,'buy-partial')
    step(rt,'buy_partial',1030)
    step(rt,'ask_capacity',1050)
    trade(rt,'BUY',101.,.1,1060,'sell-partial')
    step(rt,'sell_partial',1060)
    step(rt,'sell_carried',1080)
    trade(rt,'SELL',99.,.1,1090,'finish-first-bid')
    step(rt,'first_bid_complete',1090)
    step(rt,'new_bid',1110)
    trade(rt,'SELL',99.,.2,1120,'recycled-buy')
    step(rt,'recycled_buy',1120)
    return rt

def multiple_levels(ahead=0.):
    rt=runtime();seed(rt,ahead)
    step(rt,'initial',1020)
    trade(rt,'SELL',97.,2.5,1030,'ladder-volume')
    step(rt,'multi_level_fill',1030)
    return rt

def cancel_race():
    rt=runtime();seed(rt)
    step(rt,'initial',1020)
    trade(rt,'SELL',99.,.4,1030,'keep-partial')
    step(rt,'buy_partial',1030)
    step(rt,'keep_and_asks',1050)
    schedule(rt,TopOfBookUpdate(SYMBOL,100.5,101.5,1051))
    schedule(rt,BookLevelUpdate(SYMBOL,'ASK',100.5,0.,1052))
    schedule(rt,BookLevelUpdate(SYMBOL,'BID',100.5,10.,1052))
    schedule(rt,BookLevelUpdate(SYMBOL,'ASK',101.5,10.,1052))
    for side,prices in [('BID',(100.,99.,98.)),('ASK',(102.,103.,104.))]:
        for price in prices:schedule(rt,BookLevelUpdate(SYMBOL,side,price,0.,1052))
    # Admit the changed market first using the old, known snapshot. Only the
    # next decision at exchange 1052 may use the new top received at 1051.
    step(rt,'new_market_observed',1052)
    step(rt,'replace_requested',1065,shift=1)
    trade(rt,'SELL',97.,1.8,1085,'cancel-flight-trade')
    step(rt,'cancel_in_flight_fill',1085)
    step(rt,'cancel_still_reserved',1100)
    step(rt,'cancel_confirmed',1112)
    step(rt,'replacement_placed',1132)
    return rt
