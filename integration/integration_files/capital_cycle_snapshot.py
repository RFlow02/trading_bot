"""Coherent capital views for one cycle, without planning or execution policy."""

from dataclasses import dataclass

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from accounting.accounting_files.balance_engine import calculate_available_balance
from common.quantities import quantity_to_float, to_decimal
from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
from oms.oms_files.order_store import OrderStore
from oms.oms_files.order_models import OrderState
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget
from quote_engine.quote_files.inventory import (
    ExecutableCapacity,
    InventoryState,
    validate_executable_capacity,
)


@dataclass(frozen=True)
class CapitalCycleSnapshot:
    """Total strategy, physical capacity and available funding remain separate."""

    total_inventory: InventoryState
    available_inventory: InventoryState
    executable_capacity: ExecutableCapacity
    pre_trade_capital_budget: PreTradeCapitalBudget

    def __post_init__(self) -> None:
        views = (
            ("total_inventory", self.total_inventory, InventoryState),
            ("available_inventory", self.available_inventory, InventoryState),
            ("executable_capacity", self.executable_capacity, ExecutableCapacity),
            ("pre_trade_capital_budget", self.pre_trade_capital_budget, PreTradeCapitalBudget),
        )
        for name, value, expected_type in views:
            if not isinstance(value, expected_type):
                raise ValueError(f"{name} must be a {expected_type.__name__}")
        if any(value.symbol != self.total_inventory.symbol for _, value, _ in views):
            raise ValueError("all capital snapshot symbols must agree")
        validate_executable_capacity(self.executable_capacity, self.total_inventory)
        for name in ("base_quantity", "quote_quantity"):
            available = getattr(self.available_inventory, name)
            if available > getattr(self.total_inventory, name):
                raise ValueError(f"available {name} cannot exceed total {name}")
            if getattr(self.pre_trade_capital_budget, name) != to_decimal(available):
                raise ValueError(f"pre_trade_capital_budget {name} must match available inventory")


def build_capital_cycle_snapshot(
    state: AccountingState,
    order_store: OrderStore,
    fee_schedule: FeeSchedule,
    active_orders: tuple[OrderState, ...] | None = None,
) -> CapitalCycleSnapshot:
    """Use caller active snapshot, or read once in the legacy path.

    Executable capacity uses total accounting capital. Pending cancellations
    continue to reserve funds through the existing accounting calculation.
    An explicit tuple is passed unchanged to the existing balance calculation.
    """
    if not isinstance(state, AccountingState):
        raise ValueError("state must be an AccountingState")
    if not isinstance(order_store, OrderStore):
        raise ValueError("order_store must be an OrderStore")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")

    if active_orders is None:
        active_orders = order_store.active_orders(state.symbol)
    # The balance engine validates tuple, element types, symbols and active
    # statuses. An explicit empty tuple is a captured snapshot, not a reread.
    available = calculate_available_balance(state, active_orders, fee_schedule)

    return CapitalCycleSnapshot(
        total_inventory=InventoryState(
            symbol=state.symbol,
            base_quantity=quantity_to_float(state.base_quantity),
            quote_quantity=quantity_to_float(state.quote_quantity),
        ),
        available_inventory=InventoryState(
            symbol=available.symbol,
            base_quantity=quantity_to_float(available.base_quantity),
            quote_quantity=quantity_to_float(available.quote_quantity),
        ),
        executable_capacity=build_quote_executable_capacity(state, fee_schedule),
        pre_trade_capital_budget=PreTradeCapitalBudget(
            symbol=available.symbol,
            base_quantity=available.base_quantity,
            quote_quantity=available.quote_quantity,
            maker_fee_rate=fee_schedule.maker_rate,
        ),
    )
