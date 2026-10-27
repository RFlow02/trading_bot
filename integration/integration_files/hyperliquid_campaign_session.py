"""Policy adapter over the existing HL Paper session, Risk, OMS and feedback ledger."""
from dataclasses import replace
from decimal import Decimal as D
import json
import hashlib
from pathlib import Path
from collections import deque
from integration.integration_files.hyperliquid_paper import HyperliquidPaperSession,PAPER_ACCOUNT,TICK_HEADROOM
from accounting.accounting_files.hyperliquid_fills import parse_spot_fill
from accounting.accounting_files.hyperliquid_accounting import apply_received_token_fill
from common.quantities import add_quantities
from accounting.accounting_files.accounting_engine import _exact_product
from quote_engine.quote_files.u1_faithful import closed_anchor,u1_desired
from quote_engine.quote_files.anchored_grid import AnchoredGridConfig,anchored_grid_orders,OpenLot
from quote_engine.quote_files.adaptive_grid import (BUYBACK_KEY0,Lot,add_buyback,closed_g2_inputs,desired_orders,
    grid_spacing,keep_resting)
G2_CANDLE_MS=300000  # G2 decides on closed 5m candles (closed_g2_inputs default)
from oms.oms_files.order_normalizer import DesiredOrderSet,DesiredOrder
from oms.oms_files.hyperliquid_order_terms import canonical_price,canonical_size,price_quantum
from recovery.recovery_files.durable_journal import DurableJournal
from market_data.market_files.hyperliquid_events import bbo_fields,trade_identity
from paper_execution.paper_files.paper_models import TopOfBookUpdate
from oms.oms_files.action_planner import CommandType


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
    def __init__(self,*args,strategy='U1',candles=(),known_at_wall_ms=0,max_records=200000,queue_multiplier=1,g2=None,**kwargs):
        self.queue_multiplier=queue_multiplier
        config,*rest=args
        self.signed_maker_rate=config.maker_fee_rate
        # Native reserve and provisional accounting remain conservative and keep
        # their frozen nonnegative FeeSchedule contract. The token bridge below
        # installs the actual signed cash flows before any subsequent decision.
        config=replace(config,maker_fee_rate=max(D(0),self.signed_maker_rate))
        super().__init__(config,*rest,journal_factory=lambda p:SQLitePaperJournal(p,max_records),**kwargs)
        self.initial_balances={self.instrument.base:self.accounting.base_quantity,
                               self.instrument.quote:self.accounting.quote_quantity}
        self.exact_cost_basis=_exact_product(self.accounting.base_quantity,self.accounting.average_cost or D(0))
        self.strategy=strategy;self.candles=list(candles);self.known_at_wall_ms=known_at_wall_ms
        self.h1_lots={};self.h1_levels={};self.h1_order_owners={};self._h1_exact={}
        self._public_trade_ids={};self._base_flow=deque();self._latest_bbo=None
        if (strategy=='G2')!=(g2 is not None):raise ValueError('G2 requires its settings and only G2 takes them')
        # G2 lots: key -> (net quantity, target). Bid level j >= 1, seeded start lots j <= -1.
        self.g2=g2;self.g2_lots={} if g2 is None else {k:(q,t) for k,q,t in g2['seed']}
        self.g2_keys={};self.g2_spacing={};self.g2_owner={};self.g2_order_spacing={};self._g2_inputs=None
        self.g2_released=set()  # asks still resting after their lot was released as dust: their rest sells that dust
        # A8: key -> (price, notional) to buy back; each ask order's sales go to one buyback key.
        self.g2_buybacks={};self.g2_buyback_of={};self._g2_next_buyback=BUYBACK_KEY0;self._g2_spacing_now=None
        self.desired_order_policy=None if strategy in ('TRADITIONAL','U2') else self._policy

    def _before_route(self,market):
        check=super()._before_route(market)
        def owned(commands,risk_result):
            check(commands,risk_result)
            if self.strategy=='G2':
                for prepared in commands:
                    if prepared.command.command_type is CommandType.CANCEL:continue
                    order=prepared.order;key=self.g2_keys.get((order.side,order.price))
                    if key is None:raise ValueError('G2 prepared order lacks lot ownership')
                    self.g2_owner[order.client_order_id]=key
                    if order.side=='BID':self.g2_order_spacing[order.client_order_id]=self.g2_spacing[key]
            if self.strategy=='H1':
                for prepared in commands:
                    if prepared.command.command_type is CommandType.CANCEL:continue
                    order=prepared.order;levels=self.h1_levels.get((order.side,order.price))
                    if not levels:raise ValueError('H1 prepared order lacks immutable ownership')
                    self.h1_order_owners[order.client_order_id]=tuple(levels)
        return owned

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
        if self._latest_bbo and raw['time']<=self._latest_bbo[0]['time']:
            old=self._latest_bbo[0]
            if raw['time']==old['time'] and (bbo_fields(old,self.symbol)!=[bid,ask] or
                    any(D(a['sz'])!=D(b['sz']) for a,b in zip(raw['bbo'],old['bbo']))):
                raise ValueError('conflicting BBO')
            return False
        self._latest_bbo=(raw,received_ms)
        self._schedule(raw['time'],top_of_book=TopOfBookUpdate(self.symbol,bid,ask,raw['time']))
        return True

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
        if self.strategy=='G2':return self._g2_policy(market,capital,active)
        anchor=closed_anchor(self.candles,self.known_at_wall_ms)
        if self.strategy=='U1':return u1_desired(self.instrument,anchor,market,capital,active,
                                                maker_fee_rate=self.fee_schedule.maker_rate)
        if anchor is None:return u1_desired(self.instrument,None,market,capital,active)
        cfg=AnchoredGridConfig(lot_notional=max(10.,float(capital.total_inventory.quote_quantity/10)))
        d=anchored_grid_orders(cfg,anchor=anchor.value,reference_price=anchor.spacing_reference,
            best_bid=market.best_bid,best_ask=market.best_ask,open_lots=tuple(self.h1_lots.values()))
        desired={};owners={}
        for level in d.bids+d.asks:
            exact=self._h1_exact.get(level.level)
            intent=max(D(str(level.price)),exact[1]) if level.side=='ASK' and exact else D(str(level.price))
            p=canonical_price(intent,level.side,self.instrument.sz_decimals)
            if p is None:continue
            raw=D(str(level.notional))/p if level.side=='BID' else (exact[0] if exact else D(str(level.quantity)))
            qty=canonical_size(raw,self.instrument.sz_decimals)
            if qty<=0 or qty*p<10:continue
            key=(level.side,float(p))
            if key in desired and level.side=='BID':continue  # one unambiguous lot owns this coarse bid
            desired[key]=add_quantities(desired.get(key,D(0)),qty)
            owners.setdefault(key,[]).append(level.level)
        self.h1_levels=owners
        return DesiredOrderSet(self.symbol,tuple(DesiredOrder(self.symbol,s,p,float(q)) for (s,p),q in sorted(desired.items())))

    def _closed_g2_inputs(self):
        """closed_g2_inputs depends only on the candle list and the 5m boundary of the decision time: recompute the
        full-history KAMA once per new candle set or boundary, not at every decision (94% of CPU before)."""
        key=self.known_at_wall_ms//G2_CANDLE_MS
        cached=self._g2_inputs
        if cached is None or cached[0] is not self.candles or cached[1]!=len(self.candles) or cached[2]!=key:
            cached=self._g2_inputs=(self.candles,len(self.candles),key,closed_g2_inputs(self.candles,self.known_at_wall_ms))
        return cached[3]

    def _g2_policy(self,market,capital,active):
        """docs/GRID_V2_ECONOMICS: the tested G2 decision on total inventory, canonicalized for the venue."""
        config,sz=self.g2['config'],self.instrument.sz_decimals
        inputs=self._closed_g2_inputs()
        if inputs is None:  # stale or warming candles: keep funded orders, add nothing; Risk may still cancel
            return DesiredOrderSet(self.symbol,tuple(DesiredOrder(o.symbol,o.side,o.price,o.remaining_quantity)
                for o in active))
        anchor,sigma,_,trend=inputs;spacing=grid_spacing(config,sigma);self._g2_spacing_now=spacing
        inventory=capital.total_inventory
        bids,asks=desired_orders(config,anchor=anchor,reference=(market.best_bid+market.best_ask)/2,spacing=spacing,
            quote=float(inventory.quote_quantity),base=float(inventory.base_quantity),
            lots=[Lot(k,float(q),float(t)) for k,(q,t) in self.g2_lots.items()],lot_notional=float(self.g2['lot_notional']),
            trend=trend,buybacks=[(k,p,n) for k,(p,n) in self.g2_buybacks.items()])
        desired,keys={},{}
        # The session's OMS checks one book-wide tick (the venue quantum at best ask * headroom): coarser than the
        # venue grid only across a power of ten. Bids floor and asks ceil to it, still valid venue prices.
        tick=price_quantum(D(repr(market.best_ask))*TICK_HEADROOM,sz)
        resting={self.g2_owner.get(o.client_order_id):o.price for o in active if o.side=='BID'}
        for level,price,amount in bids:
            p=canonical_price(D(repr(price)),'BID',sz)
            p=None if p is None else (p//tick)*tick
            if p and keep_resting(config,float(p),resting.get(level),spacing):
                p=D(repr(resting[level]))  # A3: within hysteresis the resting order keeps its price (and queue)
            if not p or p>=D(str(market.best_ask)):continue
            q=canonical_size(D(repr(amount))/p,sz);key=('BID',float(p))
            if q<=0 or q*p<10 or key in keys:continue
            keys[key]=level;self.g2_spacing[level]=spacing;desired[key]=q
        for lot,price,_ in asks:
            p=canonical_price(D(repr(price)),'ASK',sz)
            p=None if p is None else -((-p)//tick)*tick
            if p is None or p<=D(str(market.best_bid)):continue
            q=canonical_size(self.g2_lots[lot][0],sz);key=('ASK',float(p))
            if q<=0 or q*p<10 or key in keys:continue
            keys[key]=lot;desired[key]=q
        for order in active:  # an order already resting at a desired price keeps its exact remaining quantity
            if (order.side,order.price) in desired:desired[(order.side,order.price)]=D(str(order.remaining_quantity))
        self.g2_keys=keys
        return DesiredOrderSet(self.symbol,tuple(DesiredOrder(self.symbol,s,p,float(q)) for (s,p),q in sorted(desired.items())))

    def _g2_fill(self,order,price,size,fee):
        key=self.g2_owner.get(order.client_order_id)
        if key is None:raise ValueError('G2 fill lacks lot ownership')
        if order.side=='BID':
            net=add_quantities(size,-fee)  # the venue charges a buy in the received base token
            target=price*(1+D(repr(self.g2_order_spacing[order.client_order_id])))
            prior=self.g2_lots.get(key)
            if prior:
                total=add_quantities(prior[0],net);target=(prior[0]*prior[1]+net*target)/total
            else:total=net
            self.g2_lots[key]=(total,target)
            if key in self.g2_buybacks:  # A8: what this bid bought leaves its buyback
                bought,left=self.g2_buybacks[key]
                left-=float(size*price)
                if left<10:del self.g2_buybacks[key]
                else:self.g2_buybacks[key]=(bought,left)
                self.journal.append('g2_buyback',key=key,buyback=self.g2_buybacks.get(key))
        else:
            if self.g2['config'].buyback:
                bkey=self.g2_buyback_of.setdefault(order.client_order_id,self._g2_next_buyback)
                if bkey==self._g2_next_buyback:self._g2_next_buyback+=1
                add_buyback(self.g2['config'],self.g2_buybacks,bkey,float(price),float(size*price),self._g2_spacing_now)
                self.journal.append('g2_buyback',key=bkey,buyback=self.g2_buybacks.get(bkey))
            if order.client_order_id in self.g2_released:
                # Live 2026-10-25: a partial fill left 5.5 USDC (dust, released below) while the ask still rested;
                # the next partial fill of the same order found no lot and stopped the run.
                self.journal.append('g2_lot',key=key,lot=None,released_dust_sold=str(size));return
            held,target=self.g2_lots[key]
            if size>held:raise ValueError('G2 lot oversold')
            left=add_quantities(held,-size)
            if left*target<10:  # below the venue minimum: dust stays as base, never sold by a new G2 ask
                del self.g2_lots[key]
                if order.remaining_quantity>0:self.g2_released.add(order.client_order_id)
            else:self.g2_lots[key]=(left,target)
        self.journal.append('g2_lot',key=key,lot=None if key not in self.g2_lots else [str(v) for v in self.g2_lots[key]])

    def _reconcile_fill(self,result,before):
        order,fill=result.order,result.applied_fill
        price,size=D(str(fill.price)),D(str(fill.quantity));buy=order.side=='BID'
        fee=(size if buy else size*price)*self.signed_maker_rate
        raw=dict(coin=self.symbol,px=str(price),sz=str(size),side='B' if buy else 'A',time=fill.exchange_timestamp_ms,
            oid=int(hashlib.sha256(fill.exchange_order_id.encode()).hexdigest()[:12],16),
            tid=int(hashlib.sha256(fill.fill_id.encode()).hexdigest()[:12],16),hash='0x'+'0'*64,
            crossed=False,fee=str(fee),feeToken=self.instrument.base if buy else self.instrument.quote)
        token_fill=parse_spot_fill(raw,account=PAPER_ACCOUNT,instrument=self.instrument)
        next_state,next_cost=apply_received_token_fill(before,token_fill,self.instrument,cost_basis=self.exact_cost_basis)
        if not self.fill_ledger.apply(token_fill):raise ValueError('duplicate reached accounting bridge')
        for token,balance in ((self.instrument.base,next_state.base_quantity),(self.instrument.quote,next_state.quote_quantity)):
            if balance!=add_quantities(self.initial_balances[token],self.fill_ledger.balances[token]):
                raise ValueError('received-token balances diverged')
        self.accounting=next_state
        self.exact_cost_basis=next_cost
        self.journal.append('fill',fill_id=fill.fill_id,side=order.side,px=str(price),sz=str(size),
            fee=str(fee),fee_token=raw['feeToken'],fee_quote_value=str(fee*price if buy else fee),
            accounting=dict(base=str(next_state.base_quantity),quote=str(next_state.quote_quantity),cost_basis=str(next_cost)))
        if self.strategy=='G2':return self._g2_fill(order,price,size,fee)
        if self.strategy!='H1':return
        order,fill=result.order,result.applied_fill
        levels=self.h1_order_owners.get(order.client_order_id)
        if not levels:raise ValueError('H1 fill lacks level ownership')
        if order.side=='BID':
            level=levels[0];prior=self._h1_exact.get(level)
            net=add_quantities(size,-fee)
            total=add_quantities(net,prior[0] if prior else D(0))
            target=((prior[1]*prior[0] if prior else D(0))+price*D('1.01')*net)/total
            self._h1_exact[level]=(total,target)
        else:
            remaining=size
            for level in levels:
                prior=self._h1_exact.get(level)
                if prior is None:continue
                sold=min(remaining,prior[0]);remaining=add_quantities(remaining,-sold)
                left=add_quantities(prior[0],-sold)
                if left:self._h1_exact[level]=(left,prior[1])
                else:del self._h1_exact[level]
                if not remaining:break
            if remaining:raise ValueError('H1 immutable lots oversold')
        self.h1_lots={level:OpenLot(level,float(q),float(tp)) for level,(q,tp) in self._h1_exact.items()}
