"""Decimal funding checks for new PLACE commands, independent of accounting."""

from dataclasses import dataclass, replace
from decimal import Decimal, DecimalException, Inexact, localcontext

from common.quantities import add_quantities
from oms.oms_files.order_normalizer import DesiredOrder


@dataclass(frozen=True)
class PreTradeCapitalBudget:
    """Available balances and maker fee in quote currency for one planning cycle."""

    symbol: str
    base_quantity: Decimal
    quote_quantity: Decimal
    maker_fee_rate: Decimal

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")
        for name in ("base_quantity", "quote_quantity", "maker_fee_rate"):
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise ValueError(f"{name} must be a Decimal")
            if not value.is_finite():
                raise ValueError(f"{name} must be finite")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")


def consume_place_budget(
    budget: PreTradeCapitalBudget,
    desired_order: DesiredOrder,
) -> PreTradeCapitalBudget | None:
    """Return a new residual budget, or None if the entire PLACE is unfunded.

    BID reserves quantity * price plus its quote-currency maker fee; ASK reserves
    base quantity only. No resizing or mutation. Float order terms cross through
    Decimal(str(...)); arithmetic must not round away a fee or residual balance.
    """
    if not isinstance(budget, PreTradeCapitalBudget):
        raise ValueError("budget must be a PreTradeCapitalBudget")
    if not isinstance(desired_order, DesiredOrder):
        raise ValueError("desired_order must be a DesiredOrder")
    if desired_order.symbol != budget.symbol:
        raise ValueError("desired_order symbol must match capital budget symbol")

    quantity = Decimal(str(desired_order.quantity))
    try:
        with localcontext() as context:
            context.traps[Inexact] = True
            if desired_order.side == "BID":
                price = Decimal(str(desired_order.price))
                context.prec = max(
                    28, len(quantity.as_tuple().digits) + len(price.as_tuple().digits)
                    + len(budget.maker_fee_rate.as_tuple().digits),
                )
                notional = quantity * price
                required_quote = add_quantities(notional, notional * budget.maker_fee_rate)
                if required_quote > budget.quote_quantity:
                    return None
                return replace(
                    budget,
                    quote_quantity=add_quantities(budget.quote_quantity, required_quote.copy_negate()),
                )
            if desired_order.side == "ASK":
                if quantity > budget.base_quantity:
                    return None
                return replace(
                    budget,
                    base_quantity=add_quantities(budget.base_quantity, quantity.copy_negate()),
                )
    except DecimalException as error:
        raise ValueError("capital calculation must be representable exactly in Decimal") from error
    raise ValueError("unsupported order side")
