"""Read-only candidate checks. No Risk duplication, price repair or routing."""
from decimal import Decimal, InvalidOperation, localcontext

from common.instrument import ETH_USDT


def check_candidate(symbol, side, price, quantity, market, *, last_price=None, instrument=ETH_USDT):
    reasons=[]
    def decimal(value):
        result=Decimal(str(value))
        if not result.is_finite() or result<=0: raise ValueError('positive finite decimal required')
        return result
    try:
        p,q=decimal(price),decimal(quantity)
        if (symbol!=instrument.symbol or market['symbol']!=symbol or market.get('id',instrument.market_id)!=instrument.market_id
                or not market['active'] or not market['spot']):
            reasons.append('VENUE_SYMBOL_NOT_ACTIVE_SPOT')
        if side not in ('BID','ASK'): reasons.append('VENUE_SIDE_INVALID')
        for value,step,code in ((p,market['precision']['price'],'VENUE_PRICE_OFF_GRID'),(q,market['precision']['amount'],'VENUE_QUANTITY_OFF_GRID')):
            with localcontext() as context:
                context.prec=max(28,len(value.as_tuple().digits)+abs(value.as_tuple().exponent)+10)
                if value%decimal(step): reasons.append(code)
        minimum=market['limits']['amount']['min']
        if minimum is None: reasons.append('VENUE_MINIMUM_QUANTITY_UNAVAILABLE')
        elif q<decimal(minimum): reasons.append('VENUE_MINIMUM_QUANTITY')
        with localcontext() as context:
            context.prec=max(28,len(p.as_tuple().digits)+len(q.as_tuple().digits)+10)
            notional=p*q
        bounds=market['limits']['cost']
        if bounds['min'] is None or bounds['max'] is None: reasons.append('VENUE_NOTIONAL_BOUNDS_UNAVAILABLE')
        else:
            if notional<decimal(bounds['min']): reasons.append('VENUE_MINIMUM_NOTIONAL')
            if notional>decimal(bounds['max']): reasons.append('VENUE_MAXIMUM_NOTIONAL')
        info=market['info']
        if info.get('tradeSideType')!=1: reasons.append('VENUE_SIDE_PERMISSION_UNQUALIFIED')
        if info.get('isSpotTradingAllowed') is not True or 'LIMIT' not in info.get('orderTypes',()): reasons.append('VENUE_ORDER_TYPE_NOT_ALLOWED')
        for rule in info['filters']:
            if rule['filterType']!='PERCENT_PRICE_BY_SIDE': reasons.append('VENUE_FILTER_UNSUPPORTED:'+rule['filterType']); continue
            if last_price is None: reasons.append('VENUE_LAST_PRICE_UNAVAILABLE'); continue
            last=decimal(last_price)
            bid,ask=decimal(rule['bidMultiplierUp']),decimal(rule['askMultiplierDown'])
            with localcontext() as context:
                context.prec=max(28,len(last.as_tuple().digits)+len(bid.as_tuple().digits)+len(ask.as_tuple().digits)+10)
                if side=='BID' and p>last*(1+bid): reasons.append('VENUE_BID_PERCENT_PRICE')
                if side=='ASK' and p<last*(1-ask): reasons.append('VENUE_ASK_PERCENT_PRICE')
    except (KeyError,ValueError,TypeError,InvalidOperation,ArithmeticError):
        reasons.append('VENUE_METADATA_OR_CANDIDATE_INVALID')
    return dict(allowed=not reasons,reasons=reasons,modified_price=False,modified_quantity=False,routed=False)
