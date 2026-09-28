from dataclasses import dataclass
from enum import Enum
import math


class ExecutionResponseType(str, Enum):
    ORDER_ACCEPTED = "ORDER_ACCEPTED"
    ORDER_REJECTED = "ORDER_REJECTED"
    CANCEL_CONFIRMED = "CANCEL_CONFIRMED"
    CANCEL_REJECTED = "CANCEL_REJECTED"
    FILL_RECEIVED = "FILL_RECEIVED"


@dataclass(frozen=True)
class ExecutionResponse:
    response_type: ExecutionResponseType
    client_order_id: str
    exchange_order_id: str | None
    processed_at_ms: int

    exchange_timestamp_ms: int | None = None
    reason: str | None = None
    fill_id: str | None = None
    fill_quantity: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(
            self.response_type,
            ExecutionResponseType,
        ):
            raise ValueError(
                "response_type must be an ExecutionResponseType"
            )

        if not isinstance(self.client_order_id, str):
            raise ValueError(
                "client_order_id must be a string"
            )

        if not self.client_order_id.strip():
            raise ValueError(
                "client_order_id cannot be empty"
            )

        if (
            self.exchange_order_id is not None
            and (
                not isinstance(self.exchange_order_id, str)
                or not self.exchange_order_id.strip()
            )
        ):
            raise ValueError(
                "exchange_order_id must be a non-empty string or None"
            )

        if (
            not isinstance(self.processed_at_ms, int)
            or isinstance(self.processed_at_ms, bool)
            or self.processed_at_ms < 0
        ):
            raise ValueError(
                "processed_at_ms must be a non-negative integer"
            )

        if (
            self.exchange_timestamp_ms is not None
            and (
                not isinstance(self.exchange_timestamp_ms, int)
                or isinstance(self.exchange_timestamp_ms, bool)
                or self.exchange_timestamp_ms < 0
            )
        ):
            raise ValueError(
                "exchange_timestamp_ms must be a non-negative integer or None"
            )

        if (
            self.reason is not None
            and not isinstance(self.reason, str)
        ):
            raise ValueError(
                "reason must be a string or None"
            )

        if (
            self.fill_id is not None
            and (
                not isinstance(self.fill_id, str)
                or not self.fill_id.strip()
            )
        ):
            raise ValueError(
                "fill_id must be a non-empty string or None"
            )

        if self.fill_quantity is not None:
            if (
                not isinstance(self.fill_quantity, (int, float))
                or isinstance(self.fill_quantity, bool)
                or not math.isfinite(self.fill_quantity)
                or self.fill_quantity <= 0
            ):
                raise ValueError(
                    "fill_quantity must be finite and positive or None"
                )

        if self.response_type is ExecutionResponseType.ORDER_ACCEPTED:
            if self.exchange_order_id is None:
                raise ValueError(
                    "ORDER_ACCEPTED requires exchange_order_id"
                )

        if self.response_type is ExecutionResponseType.CANCEL_CONFIRMED:
            if self.exchange_order_id is None:
                raise ValueError(
                    "CANCEL_CONFIRMED requires exchange_order_id"
                )

        if self.response_type is ExecutionResponseType.CANCEL_REJECTED:
            if self.exchange_order_id is None:
                raise ValueError(
                    "CANCEL_REJECTED requires exchange_order_id"
                )

        if self.response_type is ExecutionResponseType.FILL_RECEIVED:
            if self.exchange_order_id is None:
                raise ValueError(
                    "FILL_RECEIVED requires exchange_order_id"
                )

            if self.fill_id is None:
                raise ValueError(
                    "FILL_RECEIVED requires fill_id"
                )

            if self.fill_quantity is None:
                raise ValueError(
                    "FILL_RECEIVED requires fill_quantity"
                )

            if self.exchange_timestamp_ms is None:
                raise ValueError(
                    "FILL_RECEIVED requires exchange_timestamp_ms"
                )