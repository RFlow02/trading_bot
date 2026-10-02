from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from accounting.accounting_files.balance_engine import (
    calculate_available_balance,
)
from oms.oms_files.order_store import OrderStore
from quote_engine.quote_files.inventory import InventoryState, ExecutableCapacity
from common.quantities import add_quantities, quantity_to_float, quantity_to_float_down
from decimal import Decimal, DecimalException, Inexact, Rounded, ROUND_FLOOR, localcontext



def build_quote_inventory_states(state: AccountingState, order_store: OrderStore, fee_schedule: FeeSchedule,) -> tuple[InventoryState, InventoryState]:
    if not isinstance(state,AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(order_store, OrderStore):
        raise ValueError("order_store must be an OrderStore")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be an FeeSchedule")

    active_orders = order_store.active_orders(state.symbol)
    available_balance = calculate_available_balance(state, active_orders, fee_schedule,)
    total_inventory = InventoryState(symbol=state.symbol, base_quantity=quantity_to_float(state.base_quantity), quote_quantity= quantity_to_float(state.quote_quantity),)
    available_inventory = InventoryState(symbol=available_balance.symbol, base_quantity=quantity_to_float(available_balance.base_quantity), quote_quantity=quantity_to_float( available_balance.quote_quantity),)

    return total_inventory, available_inventory


def build_quote_executable_capacity(
    state: AccountingState, fee_schedule: FeeSchedule,
) -> ExecutableCapacity:
    """Total capital adjusted for the current quote-currency BID maker reservation.

    Reservations never reduce this desired-book input. ASK still consumes base
    only. Decimal division floors before crossing the public float contract.
    """
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")
    try:
        denominator = add_quantities(Decimal(1), fee_schedule.maker_rate)
        with localcontext() as context:
            context.prec = max(28, len(state.quote_quantity.as_tuple().digits), len(denominator.as_tuple().digits))
            context.rounding = ROUND_FLOOR
            context.traps[Inexact] = False
            context.traps[Rounded] = False
            bid_notional = state.quote_quantity / denominator
    except DecimalException as error:
        raise ValueError("executable capacity must be representable in Decimal") from error
    return ExecutableCapacity(
        symbol=state.symbol,
        bid_notional=quantity_to_float_down(bid_notional),
        ask_base_quantity=quantity_to_float(state.base_quantity),
    )
