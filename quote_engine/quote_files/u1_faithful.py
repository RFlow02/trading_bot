"""U1-Faithful: pure Pine KAMA bands, owned inventory, no per-lot take profit.

Only closed contiguous 15m candles determine geometry. Existing eligible orders
retain exact remaining quantities; ONLY new slots share free funds. A fill or
pending cancel cannot make already-funded orders vanish from the desired book.
"""
from dataclasses import dataclass
from decimal import Decimal as D
import math
from market_data.market_files.pine_kama import pine_anchor
from oms.oms_files.hyperliquid_order_terms import canonical_price, canonical_size
from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet


@dataclass(frozen=True)
class U1Config:
    levels: int = 10
    spacing_pct: float = 1.

    def __post_init__(self):
        if type(self.levels) is not int or not 1<=self.levels<=50:
            raise ValueError('levels must be in [1,50]')
        if type(self.spacing_pct) not in (int,float) or not math.isfinite(self.spacing_pct) or self.spacing_pct<=0:
            raise ValueError('positive finite spacing required')


@dataclass(frozen=True)
class ClosedAnchor:
    value: float
    spacing_reference: float
    candle_close_ms: int
    known_at_wall_ms: int


def closed_anchor(candles,known_at_wall_ms):
    """Reject malformed/conflicting/gapped candles; never consume the forming bar."""
    if type(known_at_wall_ms) is not int or known_at_wall_ms<=0:raise ValueError('decision wall clock required')
    by_time={}
    for row in candles:
        if type(row) is not dict or type(row.get('t')) is not int or type(row.get('T')) is not int:
            raise ValueError('closed-candle time fields required')
        t,T=row['t'],row['T']
        if t%900000 or T!=t+899999:raise ValueError('15m candle alignment differs')
        if T>=known_at_wall_ms:continue
        if t in by_time and by_time[t]!=row:raise ValueError('conflicting candle duplicate')
        c=float(row['c'])
        if not math.isfinite(c) or c<=0:raise ValueError('positive finite close required')
        by_time[t]=row
    rows=[by_time[t] for t in sorted(by_time)]
    if len(rows)<76:return None
    if any(b['t']!=a['t']+900000 for a,b in zip(rows,rows[1:])):raise ValueError('KAMA candle gap')
    if rows[-1]['T']!=known_at_wall_ms//900000*900000-1:return None
    closes=[float(r['c']) for r in rows]
    value=pine_anchor(closes,15)
    return None if value is None else ClosedAnchor(value,closes[-1],rows[-1]['T'],known_at_wall_ms)


def u1_desired(instrument,anchor,market,capital,active_orders,config=U1Config(),maker_fee_rate=D('.0004')):
    if anchor is None:
        # No new intent while warming up; retain funded existing orders, Risk may still cancel.
        return DesiredOrderSet(instrument.coin,tuple(DesiredOrder(o.symbol,o.side,o.price,o.remaining_quantity)
            for o in active_orders))
    spacing=D(str(anchor.spacing_reference))*D(str(config.spacing_pct))/100
    free=capital.pre_trade_capital_budget
    if maker_fee_rate<0 or not maker_fee_rate.is_finite():raise ValueError('conservative fee reserve required')
    bid_share=free.quote_quantity/(1+maker_fee_rate)/config.levels
    ask_share=free.base_quantity/config.levels
    orders=[]
    for side in ('BID','ASK'):
        prices={}
        for j in range(1,config.levels+1):
            intent=D(str(anchor.value))+(-1 if side=='BID' else 1)*j*spacing
            if intent<=0:continue
            price=canonical_price(intent,side,instrument.sz_decimals)
            if price is None or (side=='BID' and price>=D(str(market.best_ask))) or (side=='ASK' and price<=D(str(market.best_bid))):
                continue
            prices[price]=prices.get(price,0)+1
        for price,count in prices.items():
            # Canonical collisions own a logical budget each, but an existing
            # funded order is retained exactly ONCE across those logical slots.
            matches=[o for o in active_orders if o.side==side and D(str(o.price))==price]
            if matches:
                orders.extend(DesiredOrder(o.symbol,o.side,o.price,o.remaining_quantity) for o in matches)
                continue
            raw=bid_share*count/price if side=='BID' else ask_share*count
            if raw<=0:continue
            quantity=canonical_size(raw,instrument.sz_decimals)
            if quantity>0 and quantity*price>=10:
                orders.append(DesiredOrder(instrument.coin,side,float(price),float(quantity)))
    merged={}
    for order in orders:
        key=(order.side,order.price)
        merged[key]=merged.get(key,D(0))+D(str(order.quantity))
    return DesiredOrderSet(instrument.coin,tuple(DesiredOrder(instrument.coin,s,p,float(q))
        for (s,p),q in sorted(merged.items())))
