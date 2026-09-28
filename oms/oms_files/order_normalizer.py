from dataclasses import dataclass
from common.numbers import is_finite_number
from decimal import Decimal, ROUND_FLOOR

from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteLevel,
    QuoteDecision,
)


@dataclass(frozen=True)
class ExecutionConstraints:
    quote_constraints: InstrumentConstraints
    amount_step: float
    minimum_amount: float

    def __post_init__(self) -> None:
        if not isinstance(self.quote_constraints, InstrumentConstraints):
            raise ValueError("quote_constraints must be an InstrumentConstraints")
        if not is_finite_number(self.minimum_amount) or self.minimum_amount < 0:
            raise ValueError("minimum_amount must be finite and nonnegative")
        if not is_finite_number(self.amount_step) or self.amount_step <= 0:
            raise ValueError("amount_step must be finite and positive")


@dataclass(frozen=True)
class DesiredOrder:
    symbol: str
    side: str
    price: float
    quantity: float

    def __post_init__(self) -> None:
        if (
            type(self.symbol) is not str
            or not self.symbol
            or self.symbol != self.symbol.strip()
        ):
            raise ValueError(
                "symbol must be a non-empty string without surrounding whitespace"
            )
        if self.side not in ("BID", "ASK"):
            raise ValueError("side must be BID or ASK")
        if not is_finite_number(self.price) or self.price <= 0:
            raise ValueError("price must be finite and positive")
        if not is_finite_number(self.quantity) or self.quantity <= 0:
            raise ValueError("quantity must be finite and positive")


@dataclass(frozen=True)
class DesiredOrderSet:
    symbol: str
    orders: tuple[DesiredOrder, ...]

    def __post_init__(self) -> None:
        if (
            type(self.symbol) is not str
            or not self.symbol
            or self.symbol != self.symbol.strip()
        ):
            raise ValueError(
                "symbol must be a non-empty string without surrounding whitespace"
            )

        if type(self.orders) is not tuple:
            raise ValueError("orders must be a tuple")

        for order in self.orders:
            if not isinstance(order, DesiredOrder):
                raise ValueError("orders must contain only DesiredOrder objects")

            if order.symbol != self.symbol:
                raise ValueError("all orders must match DesiredOrderSet symbol")


def quantize_amount_down(
    quantity: float,
    amount_step: float,
) -> float:
    """Floor quantity to step, retaining the existing 1e-12 near-integer snap."""
    if not is_finite_number(quantity) or quantity <= 0:
        raise ValueError("quantity must be finite and positive")

    if not is_finite_number(amount_step) or amount_step <= 0:
        raise ValueError("amount_step must be finite and positive")

    quantity_decimal = Decimal(str(quantity))
    step_decimal = Decimal(str(amount_step))

    steps_exact = quantity_decimal / step_decimal
    nearest = steps_exact.to_integral_value()

    if abs(steps_exact - nearest) <= Decimal("1e-12"):
        steps = nearest
    else:
        steps = steps_exact.to_integral_value(rounding=ROUND_FLOOR)

    return float(steps * step_decimal)


def normalize_quote_level(
    symbol: str,
    level: QuoteLevel,
    constraints: ExecutionConstraints,
) -> DesiredOrder | None:
    if type(symbol) is not str or not symbol or symbol != symbol.strip():
        raise ValueError(
            "symbol must be a non-empty string without surrounding whitespace"
        )

    if not isinstance(level, QuoteLevel):
        raise ValueError("level must be a QuoteLevel")

    if not isinstance(constraints, ExecutionConstraints):
        raise ValueError("constraints must be ExecutionConstraints")

    raw_quantity = level.notional / level.price

    quantity = quantize_amount_down(
        raw_quantity,
        constraints.amount_step,
    )

    if quantity <= 0:
        return None

    if quantity < constraints.minimum_amount:
        return None

    actual_notional = quantity * level.price

    if actual_notional < constraints.quote_constraints.minimum_order_notional:
        return None

    return DesiredOrder(
        symbol=symbol,
        side=level.side,
        price=level.price,
        quantity=quantity,
    )


def normalize_quote_decision(
    decision: QuoteDecision,
    constraints: ExecutionConstraints,
) -> DesiredOrderSet:
    if not isinstance(decision, QuoteDecision):
        raise ValueError("decision must be a QuoteDecision")

    if not isinstance(constraints, ExecutionConstraints):
        raise ValueError("constraints must be ExecutionConstraints")

    normalized_orders = []

    for level in decision.bids + decision.asks:
        order = normalize_quote_level(
            symbol=decision.symbol,
            level=level,
            constraints=constraints,
        )

        if order is not None:
            normalized_orders.append(order)

    return DesiredOrderSet(
        symbol=decision.symbol,
        orders=tuple(normalized_orders),
    )
