from dataclasses import dataclass
from decimal import Decimal

from common.quantities import add_quantities
from accounting.accounting_files.accounting_engine import _exact_product

from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)

from oms.oms_files.order_models import OrderState, OrderStatus


@dataclass(frozen=True)
class AvailableBalanceState:
    symbol: str
    base_quantity: Decimal
    quote_quantity: Decimal

    def __post_init__(self) -> None:
        for name in ("base_quantity", "quote_quantity"):
            value = getattr(self, name)
            
            if not isinstance(value, Decimal):
                raise ValueError(f"{name} must be a Decimal")
            if not value.is_finite():
                raise ValueError( f"{name} must be finite")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")


def calculate_order_reservation(order: OrderState, fee_schedule: FeeSchedule,) -> tuple[Decimal, Decimal]:
        if not isinstance(order, OrderState):
            raise ValueError("order must be an OrderState")
        if not isinstance(fee_schedule, FeeSchedule):
            raise ValueError("fee_schedule must be a FeeSchedule")
        if order.status not in (OrderStatus.PENDING_NEW, OrderStatus.OPEN, OrderStatus.PARTIAL,):
             raise ValueError("only active orders can reserve balance")
        
        remaining_quantity = add_quantities(Decimal(str(order.original_quantity)), Decimal(str(order.filled_quantity)).copy_negate())

        if order.side == "BID":
            price = Decimal(str(order.price))
            notional = _exact_product(remaining_quantity, price)
            fee = _exact_product(notional, fee_schedule.maker_rate)
            reserved_quote = add_quantities(notional, fee)

            return Decimal("0"), reserved_quote
        elif order.side == "ASK":
            reserved_base = remaining_quantity

            return reserved_base, Decimal("0")

        raise ValueError("unsupported order side")


def calculate_total_reservations(orders: tuple[OrderState, ...], fee_schedule: FeeSchedule,) -> tuple[Decimal, Decimal]:
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")
    if type(orders) is not tuple:
        raise ValueError("orders must be a tuple")
    reserved_base = Decimal("0")
    reserved_quote = Decimal("0")


    for order in orders:
        order_reserved_base, order_reserved_quote = calculate_order_reservation(order, fee_schedule)
        reserved_base = add_quantities(reserved_base, order_reserved_base)
        reserved_quote = add_quantities(reserved_quote, order_reserved_quote)

    return reserved_base, reserved_quote


def calculate_available_balance(state: AccountingState, orders:tuple[OrderState, ...], fee_schedule: FeeSchedule) -> AvailableBalanceState:
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if type(orders) is not tuple:
        raise ValueError("orders must be a tuple")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")

    for order in orders:
        if not isinstance(order, OrderState):
            raise ValueError("orders must contain only OrderState objects")

        if order.symbol != state.symbol:
            raise ValueError("all orders must match accounting state symbol")
    
    reserved_base, reserved_quote = calculate_total_reservations(orders, fee_schedule)

    available_base = add_quantities(state.base_quantity, reserved_base.copy_negate())
    available_quote = add_quantities(state.quote_quantity, reserved_quote.copy_negate())

    if available_base < 0:
        raise ValueError("reserved base exceeds accounting base balance")
    if available_quote < 0:
        raise ValueError("reserved quote exceeds accounting quote balance")

    return AvailableBalanceState(symbol=state.symbol, base_quantity=available_base, quote_quantity=available_quote,)

    
