"""Policy adapter over the existing HL Paper session, Risk, OMS and feedback ledger."""
from dataclasses import replace
from decimal import Decimal as D
import json
from pathlib import Path
from integration.integration_files.hyperliquid_paper import HyperliquidPaperSession
from quote_engine.quote_files.u1_faithful import closed_anchor,u1_desired
from quote_engine.quote_files.anchored_grid import AnchoredGridConfig,anchored_grid_orders,OpenLot
from oms.oms_files.order_normalizer import DesiredOrderSet,DesiredOrder
from oms.oms_files.hyperliquid_order_terms import canonical_price,canonical_size
from recovery.recovery_files.durable_journal import DurableJournal


class SQLitePaperJournal:
    def __init__(self,path,max_records=200000):
        path=Path(path)
        if path.exists():raise ValueError('existing runtime journal requires verified replay; no empty-state restart')
        self.owner=DurableJournal(path);self.count=0;self.max_records=max_records
        self.records=[]  # construction has no prior runtime to partially restore
    def append(self,kind,**payload):
        if self.count>=self.max_records:raise ValueError('PAPER_SESSION_RECORD_BUDGET_EXHAUSTED')
        self.owner.append(session_id='hl-paper',record_id=f'r-{self.count+1}',event_type=kind,
            correlation_id='runtime',payload=json.loads(json.dumps(dict(kind=kind,**payload),default=str)))
        self.count+=1
    def close(self):self.owner.checkpoint('TRUNCATE');self.owner.close()


class CampaignPaperSession(HyperliquidPaperSession):
    def __init__(self,*args,strategy='U1',candles=(),known_at_wall_ms=0,max_records=200000,**kwargs):
        super().__init__(*args,journal_factory=lambda p:SQLitePaperJournal(p,max_records),**kwargs)
        self.strategy=strategy;self.candles=list(candles);self.known_at_wall_ms=known_at_wall_ms
        self.h1_lots={};self.h1_levels={}
        self.desired_order_policy=None if strategy=='TRADITIONAL' else self._policy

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
