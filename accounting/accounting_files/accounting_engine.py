from dataclasses import replace
from decimal import Decimal


from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from oms.oms_files.order_models import (
    FillEvent,
    OrderState,
)

from oms.oms_files.execution_response_handler import ExecutionApplyResult

def apply_maker_fill(state: AccountingState, order: OrderState, fill: FillEvent, fee_schedule: FeeSchedule,) -> AccountingState:
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(order, OrderState):
        raise ValueError("order must be an OrderState")
    if not isinstance(fill, FillEvent):
        raise ValueError("fill must be a FillEvent")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")

    if state.symbol != order.symbol:
        raise ValueError("accounting state symbol must match order symbol")
    if order.exchange_order_id != fill.exchange_order_id:
        raise ValueError("fill exchange_order_id must match order")

    quantity = Decimal(str(fill.quantity))
    price = Decimal(str(fill.price))

    notional = quantity * price
    fee = notional * fee_schedule.maker_rate

    if order.side == "BID":
        if (notional + fee) > state.quote_quantity:
            raise ValueError("insufficient quote balance for BID fill")
        
        base_quantity = state.base_quantity + quantity
        quote_quantity = state.quote_quantity - notional - fee

        if state.base_quantity == 0:
            average_cost = (notional + fee) / quantity
        else:
            old_cost = state.base_quantity * state.average_cost
            total_cost = old_cost + notional + fee
            average_cost = total_cost / base_quantity

        return replace(state, base_quantity=base_quantity, quote_quantity=quote_quantity, average_cost=average_cost, fees_paid_quote=state.fees_paid_quote + fee,)

    elif order.side == "ASK":
        if quantity > state.base_quantity:
            raise ValueError("insufficient base balance for ASK fill")

        new_base = state.base_quantity - quantity
        new_quote = state.quote_quantity + notional - fee

        cost_basis_sold = quantity * state.average_cost
        net_proceeds = notional - fee
        realized_delta = net_proceeds - cost_basis_sold
        realized_pnl = state.realized_pnl + realized_delta

        if new_base != 0:
            average_cost = state.average_cost
        else:
            average_cost = None

        return replace(state, base_quantity=new_base, quote_quantity=new_quote, average_cost=average_cost, realized_pnl=realized_pnl, fees_paid_quote=state.fees_paid_quote + fee,)

    raise ValueError("unsupported order side")


def apply_execution_result(state: AccountingState, result: ExecutionApplyResult, fee_schedule: FeeSchedule,) -> AccountingState:
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(result, ExecutionApplyResult):
        raise ValueError("result must be an ExecutionApplyResult")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")
    
    if result.applied_fill is None:
        return state
    else:
       return apply_maker_fill(state, result.order, result.applied_fill, fee_schedule,)


def calculate_unrealized_pnl(state: AccountingState, mark_price: Decimal,) -> Decimal:
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(mark_price, Decimal):
        raise ValueError("mark_price must be a Decimal")
    if not mark_price.is_finite():
        raise ValueError("mark_price must be finite")
    if mark_price <= 0:
        raise ValueError("mark_price must be positive")

    if state.base_quantity == 0:
        return Decimal("0")

    return state.base_quantity * (mark_price - state.average_cost)


def calculate_total_pnl(state: AccountingState, mark_price: Decimal) -> Decimal:
    unrealized_pnl = calculate_unrealized_pnl(state, mark_price)

    return unrealized_pnl + state.realized_pnl

    




