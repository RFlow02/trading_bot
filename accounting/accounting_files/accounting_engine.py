from dataclasses import replace
from decimal import Decimal, localcontext

from common.quantities import add_quantities


from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from oms.oms_files.order_models import (
    FillEvent,
    OrderState,
)

from oms.oms_files.execution_response_handler import ExecutionApplyResult


def _exact_product(left: Decimal, right: Decimal) -> Decimal:
    """Keep finite cash products exact without changing the division context."""
    with localcontext() as context:
        context.prec = max(context.prec, len(left.as_tuple().digits) + len(right.as_tuple().digits))
        return left * right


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

    notional = _exact_product(quantity, price)
    fee = _exact_product(notional, fee_schedule.maker_rate)

    if order.side == "BID":
        if add_quantities(notional, fee) > state.quote_quantity:
            raise ValueError("insufficient quote balance for BID fill")
        
        base_quantity = add_quantities(state.base_quantity, quantity)
        quote_quantity = add_quantities(add_quantities(state.quote_quantity, notional.copy_negate()), fee.copy_negate())

        if state.base_quantity == 0:
            average_cost = add_quantities(notional, fee) / quantity
        else:
            old_cost = _exact_product(state.base_quantity, state.average_cost)
            total_cost = add_quantities(add_quantities(old_cost, notional), fee)
            average_cost = total_cost / base_quantity

        return replace(state, base_quantity=base_quantity, quote_quantity=quote_quantity, average_cost=average_cost, fees_paid_quote=add_quantities(state.fees_paid_quote, fee),)

    elif order.side == "ASK":
        if quantity > state.base_quantity:
            raise ValueError("insufficient base balance for ASK fill")

        new_base = add_quantities(state.base_quantity, quantity.copy_negate())
        new_quote = add_quantities(add_quantities(state.quote_quantity, notional), fee.copy_negate())

        cost_basis_sold = _exact_product(quantity, state.average_cost)
        net_proceeds = add_quantities(notional, fee.copy_negate())
        realized_delta = add_quantities(net_proceeds, cost_basis_sold.copy_negate())
        realized_pnl = add_quantities(state.realized_pnl, realized_delta)

        if new_base != 0:
            average_cost = state.average_cost
        else:
            average_cost = None

        return replace(state, base_quantity=new_base, quote_quantity=new_quote, average_cost=average_cost, realized_pnl=realized_pnl, fees_paid_quote=add_quantities(state.fees_paid_quote, fee),)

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

    




