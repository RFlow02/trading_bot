"""Build the OMS funding budget at the accounting/orchestration boundary."""

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from accounting.accounting_files.balance_engine import calculate_available_balance
from oms.oms_files.order_store import OrderStore
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget


def build_pre_trade_capital_budget(
    state: AccountingState,
    order_store: OrderStore,
    fee_schedule: FeeSchedule,
) -> PreTradeCapitalBudget:
    """Subtract active reservations, including cancel-pending, without float conversion.

    Call with a current state/store snapshot before each gated planning cycle.
    Pending cancellations do not release funds here.
    """
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(order_store, OrderStore):
        raise ValueError("order_store must be an OrderStore")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")
    active_orders = order_store.active_orders(state.symbol)
    available = calculate_available_balance(state, active_orders, fee_schedule)
    return PreTradeCapitalBudget(
        symbol=available.symbol,
        base_quantity=available.base_quantity,
        quote_quantity=available.quote_quantity,
        maker_fee_rate=fee_schedule.maker_rate,
    )
