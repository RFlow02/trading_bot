"""Exact received-token fee bridge into the native AccountingState (local Paper).

Rebates alter the received balance; fees_paid_quote remains cumulative positive
fees as required by AccountingState. Never subtract that reporting field again.
"""
from dataclasses import replace
from decimal import Decimal as D
from common.quantities import add_quantities as add
from accounting.accounting_files.accounting_engine import _exact_product as mul


def apply_received_token_fill(state,fill,instrument,*,cost_basis):
    """Return (native state, exact remaining historical cost pool).

    Average cost is a rounded view of the pool. Reusing that rounded view as
    the next authoritative pool accumulates drift over partial buys and sells.
    """
    if state.symbol!=fill.coin or fill.coin!=instrument.coin:raise ValueError('fill/accounting identity differs')
    buy=fill.side=='BUY'
    if fill.side not in ('BUY','SELL') or fill.fee_token!=(instrument.base if buy else instrument.quote):
        raise ValueError('received-token fee required by this simulation profile')
    notional=mul(fill.price,fill.size)
    fee_quote=mul(fill.fee,fill.price) if buy else fill.fee
    paid=add(state.fees_paid_quote,max(D(0),fee_quote))
    if buy:
        received=add(fill.size,-fill.fee)
        if received<=0 or notional>state.quote_quantity:raise ValueError('unfunded received-token buy')
        base=add(state.base_quantity,received);quote=add(state.quote_quantity,-notional)
        cost_basis=add(cost_basis,notional)
        return replace(state,base_quantity=base,quote_quantity=quote,average_cost=cost_basis/base,
                       fees_paid_quote=paid),cost_basis
    if fill.size>state.base_quantity:raise ValueError('received-token inventory oversold')
    base=add(state.base_quantity,-fill.size);proceeds=add(notional,-fill.fee)
    cost=cost_basis if not base else mul(cost_basis,fill.size)/state.base_quantity
    remaining_cost=add(cost_basis,-cost)
    return replace(state,base_quantity=base,quote_quantity=add(state.quote_quantity,proceeds),
        average_cost=remaining_cost/base if base else None,
        realized_pnl=add(state.realized_pnl,add(proceeds,-cost)),fees_paid_quote=paid),remaining_cost
