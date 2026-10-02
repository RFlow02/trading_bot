from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from accounting.accounting_files.balance_engine import (
    calculate_available_balance,
)
from oms.oms_files.order_store import OrderStore
from quote_engine.quote_files.inventory import InventoryState
from common.quantities import quantity_to_float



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