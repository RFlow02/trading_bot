from dataclasses import dataclass
from enum import Enum
from common.numbers import is_finite_number

from common.quantities import (
    add_quantities,
    quantity_to_float,
    to_decimal,
)


class OrderStatus(str, Enum):
    PENDING_NEW = "PENDING_NEW"
    OPEN = "OPEN"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class OrderState:
    """Immutable OMS knowledge; quantities and price are finite built-in numbers."""

    client_order_id: str
    exchange_order_id: str | None

    symbol: str
    side: str

    price: float
    original_quantity: float
    filled_quantity: float

    status: OrderStatus
    cancel_pending: bool

    # Local clock: when the OMS created/last processed this order. Monotonic per order.
    created_at_ms: int
    updated_at_ms: int

    # Exchange clock: latest event time reported by the exchange (fills, acks).
    # Diagnostics only (e.g. fill-report latency); never compared with local times.
    last_exchange_event_ms: int | None = None

    @property
    def remaining_quantity(self) -> float:
        remaining = add_quantities(to_decimal(self.original_quantity), to_decimal(self.filled_quantity).copy_negate(),)

        return quantity_to_float(remaining)

    def __post_init__(self) -> None:
        if (
            type(self.client_order_id) is not str
            or not self.client_order_id
            or self.client_order_id != self.client_order_id.strip()
        ):
            raise ValueError(
                "client_order_id must be a non-empty string without surrounding whitespace"
            )
        if self.exchange_order_id is not None:
            if (
                type(self.exchange_order_id) is not str
                or not self.exchange_order_id
                or self.exchange_order_id != self.exchange_order_id.strip()
            ):
                raise ValueError(
                    "exchange_order_id must be None or a non-empty string without surrounding whitespace"
                )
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
            raise ValueError("price must be a finite positive number")
        if not is_finite_number(self.original_quantity) or self.original_quantity <= 0:
            raise ValueError("original_quantity must be a finite positive number")
        if not is_finite_number(self.filled_quantity) or self.filled_quantity < 0:
            raise ValueError("filled_quantity must be a finite nonnegative number")
        if type(self.created_at_ms) is not int or self.created_at_ms < 0:
            raise ValueError("created_at_ms must be a nonnegative integer")
        if type(self.updated_at_ms) is not int or self.updated_at_ms < 0:
            raise ValueError("updated_at_ms must be a nonnegative integer")
        if not isinstance(self.status, OrderStatus):
            raise ValueError("status must be an OrderStatus")
        if type(self.cancel_pending) is not bool:
            raise ValueError("cancel_pending must be a bool")
        if self.last_exchange_event_ms is not None and (
            type(self.last_exchange_event_ms) is not int
            or self.last_exchange_event_ms < 0
        ):
            raise ValueError(
                "last_exchange_event_ms must be None or a nonnegative integer"
            )
        if self.updated_at_ms < self.created_at_ms:
            raise ValueError(
                "updated_at_ms must be greater than or equal to created_at_ms"
            )
        if self.filled_quantity > self.original_quantity:
            raise ValueError("filled_quantity cannot exceed original_quantity")

        if self.status is OrderStatus.PARTIAL:
            if not 0 < self.filled_quantity < self.original_quantity:
                raise ValueError(
                    "PARTIAL order must have filled_quantity between zero and original_quantity"
                )
        if self.status is OrderStatus.FILLED:
            if self.original_quantity != self.filled_quantity:
                raise ValueError(
                    "FILLED order must have filled_quantity equal to original_quantity"
                )
        if self.status is OrderStatus.OPEN:
            if self.filled_quantity != 0:
                raise ValueError("OPEN order must have filled_quantity equal to zero")
        if self.status is OrderStatus.PENDING_NEW:
            if self.filled_quantity != 0:
                raise ValueError(
                    "PENDING_NEW order must have filled_quantity equal to zero"
                )
            if self.exchange_order_id is not None:
                raise ValueError("PENDING_NEW order must not have an exchange_order_id")
        if self.status in (
            OrderStatus.OPEN,
            OrderStatus.PARTIAL,
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
        ):
            if self.exchange_order_id is None:
                raise ValueError("accepted order states require an exchange_order_id")
        if self.cancel_pending and self.status not in (
            OrderStatus.OPEN,
            OrderStatus.PARTIAL,
        ):
            raise ValueError(
                "cancel_pending can only be true for OPEN or PARTIAL orders"
            )
        if self.status is OrderStatus.REJECTED:
            if self.filled_quantity != 0:
                raise ValueError(
                    "REJECTED order must have filled_quantity equal to zero"
                )
        if self.status is OrderStatus.CANCELLED:
            if self.filled_quantity >= self.original_quantity:
                raise ValueError("CANCELLED order must have remaining quantity")


@dataclass(frozen=True)
class FillEvent:
    fill_id: str
    exchange_order_id: str
    quantity: float
    exchange_timestamp_ms: int  # exchange clock
    price: float

    def __post_init__(self) -> None:
        if (
            type(self.fill_id) is not str
            or not self.fill_id
            or self.fill_id != self.fill_id.strip()
        ):
            raise ValueError(
                "fill_id must be a non-empty string without surrounding whitespace"
            )

        if (
            type(self.exchange_order_id) is not str
            or not self.exchange_order_id
            or self.exchange_order_id != self.exchange_order_id.strip()
        ):
            raise ValueError(
                "exchange_order_id must be a non-empty string without surrounding whitespace"
            )

        if not is_finite_number(self.quantity) or self.quantity <= 0:
            raise ValueError("quantity must be finite and positive")

        if not is_finite_number(self.price) or self.price <= 0:
            raise ValueError("price must be finite and positive")

        if (
            type(self.exchange_timestamp_ms) is not int
            or self.exchange_timestamp_ms < 0
        ):
            raise ValueError("exchange_timestamp_ms must be a nonnegative integer")
