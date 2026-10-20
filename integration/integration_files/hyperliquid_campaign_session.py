"""Policy adapter over the existing HL Paper session, Risk, OMS and feedback ledger."""
from dataclasses import replace
from decimal import Decimal as D
import json
from pathlib import Path
from collections import deque
from integration.integration_files.hyperliquid_paper import HyperliquidPaperSession
from quote_engine.quote_files.u1_faithful import closed_anchor,u1_desired
from quote_engine.quote_files.anchored_grid import AnchoredGridConfig,anchored_grid_orders,OpenLot
from oms.oms_files.order_normalizer import DesiredOrderSet,DesiredOrder
from oms.oms_files.hyperliquid_order_terms import canonical_price,canonical_size
from recovery.recovery_files.durable_journal import DurableJournal
from market_data.market_files.hyperliquid_events import bbo_fields,trade_identity
from paper_execution.paper_files.paper_models import TopOfBookUpdate


class SQLitePaperJournal:
    def __init__(self,path,max_records=200000):
        path=Path(path)
        if path.exists():raise ValueError('existing runtime journal requires verified replay; no empty-state restart')
        self.owner=DurableJournal(path);self.count=0;self.max_records=max_records;self.closed=False
        self.records=[]  # construction has no prior runtime to partially restore
    def append(self,kind,**payload):
        if self.count>=self.max_records:raise ValueError('PAPER_SESSION_RECORD_BUDGET_EXHAUSTED')
        self.owner.append(session_id='hl-paper',record_id=f'r-{self.count+1}',event_type=kind,
            correlation_id='runtime',payload=json.loads(json.dumps(dict(kind=kind,**payload),default=str)))
        self.count+=1
    def close(self):
        if self.closed:return
        try:self.owner.checkpoint('TRUNCATE')
        finally:self.owner.close();self.closed=True


class CampaignPaperSession(HyperliquidPaperSession):
    def __init__(self,*args,strategy='U1',candles=(),known_at_wall_ms=0,max_records=200000,queue_multiplier=1,**kwargs):
        self.queue_multiplier=queue_multiplier
        super().__init__(*args,journal_factory=lambda p:SQLitePaperJournal(p,max_records),**kwargs)
        self.strategy=strategy;self.candles=list(candles);self.known_at_wall_ms=known_at_wall_ms
        self.h1_lots={};self.h1_levels={}
        self._public_trade_ids={};self._base_flow=deque();self._latest_bbo=None
        self.desired_order_policy=None if strategy=='TRADITIONAL' else self._policy

    def _schedule(self,at,**event):
        if self.queue_multiplier!=1 and 'book_update' in event:
            # Simulation-only stress on queue ahead. Never changes public data,
            # observation depth, selector metrics, or the recorded source payload.
            level=event['book_update']
            event['book_update']=replace(level,displayed_quantity=level.displayed_quantity*self.queue_multiplier)
        return super()._schedule(at,**event)

    def on_trade(self,raw,received_ms):
        key,terms=trade_identity(raw,self.symbol)
        if key in self._public_trade_ids:
            if self._public_trade_ids[key]!=terms:raise ValueError('conflicting trade identity')
            return False
        if len(self._public_trade_ids)>=100000:raise ValueError('PUBLIC_TRADE_ID_BUDGET_EXHAUSTED')
        super().on_trade(raw,received_ms)
        self._public_trade_ids[key]=terms
        self._base_flow.append((received_ms,raw['side'],float(raw['sz'])))
        return True

    def on_bbo(self,raw,received_ms):
        bid,ask=bbo_fields(raw,self.symbol)
        self._latest_bbo=(raw,received_ms)
        self._schedule(raw['time'],top_of_book=TopOfBookUpdate(self.symbol,bid,ask,raw['time']))

    def market_state(self,now_ms):
        state=super().market_state(now_ms)
        if state is None:return None
        # No substitution of book time for a trade that was never observed.
        state.trade_timestamp_ms=self.last_trade_ms;state.trade_received_ms=self.last_trade_received_ms
        while self._base_flow and self._base_flow[0][0]<now_ms-5000:self._base_flow.popleft()
        state.buy_volume_5s=sum(q for _,s,q in self._base_flow if s=='B')
        state.sell_volume_5s=sum(q for _,s,q in self._base_flow if s=='A')
        if self._latest_bbo and self._latest_bbo[0]['time']>=state.ticker_timestamp_ms:
            raw,received=self._latest_bbo
            state.best_bid,state.best_ask=bbo_fields(raw,self.symbol)
            state.bid_quantity=float(raw['bbo'][0]['sz']);state.ask_quantity=float(raw['bbo'][1]['sz'])
            state.ticker_timestamp_ms=raw['time'];state.ticker_received_ms=received
        return state

    def _policy(self,market,capital,constraints,active):
        anchor=closed_anchor(self.candles,self.known_at_wall_ms)
        if self.strategy=='U1':return u1_desired(self.instrument,anchor,market,capital,active,
                                                maker_fee_rate=self.fee_schedule.maker_rate)
        if anchor is None:return u1_desired(self.instrument,None,market,capital,active)
        cfg=AnchoredGridConfig(lot_notional=max(10.,float(capital.total_inventory.quote_quantity/10)))
        d=anchored_grid_orders(cfg,anchor=anchor.value,reference_price=anchor.spacing_reference,
            best_bid=market.best_bid,best_ask=market.best_ask,open_lots=tuple(self.h1_lots.values()))
        desired=[]
        for level in d.bids+d.asks:
            p=canonical_price(level.price,level.side,self.instrument.sz_decimals)
            qty=canonical_size(level.notional/float(p) if level.side=='BID' else level.quantity,self.instrument.sz_decimals)
            if qty<=0 or qty*p<10:continue
            self.h1_levels[(level.side,float(p))]=level.level
            desired.append(DesiredOrder(self.symbol,level.side,float(p),float(qty)))
        return DesiredOrderSet(self.symbol,tuple(desired))

    def _reconcile_fill(self,result,before):
        super()._reconcile_fill(result,before)
        if self.strategy!='H1':return
        order,fill=result.order,result.applied_fill
        level=self.h1_levels.get((order.side,order.price))
        if level is None:raise ValueError('H1 fill lacks level ownership')
        prior=self.h1_lots.get(level)
        if order.side=='BID':
            total=fill.quantity+(prior.quantity if prior else 0.)
            target=((prior.take_profit_price*prior.quantity if prior else 0.)+fill.price*1.01*fill.quantity)/total
            self.h1_lots[level]=OpenLot(level,total,target)
        elif prior is not None:
            remaining=D(str(prior.quantity))-D(str(fill.quantity))
            if remaining<0:raise ValueError('H1 lot oversold')
            if remaining==0:del self.h1_lots[level]
            else:self.h1_lots[level]=OpenLot(level,float(remaining),prior.take_profit_price)
