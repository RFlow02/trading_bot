from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")

def _validate_decimal(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal):
        raise ValueError(f"{name} must be a Decimal")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")



@dataclass(frozen=True)
class FeeSchedule:
    maker_rate: Decimal
    taker_rate: Decimal

    def __post_init__(self) -> None:
        _validate_decimal(self.maker_rate, "maker_rate")
        _validate_decimal(self.taker_rate, "taker_rate")

        if self.maker_rate < ZERO:
            raise ValueError("maker_rate must be non-negative")
        if self.taker_rate < ZERO:
            raise ValueError("taker_rate must be non-negative")


@dataclass(frozen=True)
class AccountingState:
    symbol: str

    base_quantity: Decimal
    quote_quantity: Decimal

    average_cost: Decimal | None

    realized_pnl: Decimal
    # Fees are already included in cash flows and realized P&L/average cost.
    # Cumulative reporting only: do not subtract these fees from P&L again.
    fees_paid_quote: Decimal

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")

        for name in ("base_quantity", "quote_quantity", "realized_pnl", "fees_paid_quote",):
            _validate_decimal(getattr(self, name), name,)

        if self.base_quantity < ZERO:
            raise ValueError("base_quantity must be non-negative")
        if self.quote_quantity < ZERO:
            raise ValueError("quote_quantity must be non-negative")
        if self.fees_paid_quote < ZERO:
            raise ValueError("fees_paid_quote must be non-negative")
        if self.average_cost is not None:
            _validate_decimal(self.average_cost, "average_cost",)
            if self.average_cost <= ZERO:
                raise ValueError("average_cost must be positive when present")
        if self.base_quantity == ZERO:
            if self.average_cost is not None:
                raise ValueError("zero base inventory must not have an average_cost")
        if self.base_quantity > ZERO:
            if self.average_cost is None:
                raise ValueError("positive base inventory requires average_cost")
        

        