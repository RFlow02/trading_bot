"""Synchronous OMS routing; the caller owns Paper advancement and OMS application.

Build PaperExchange with create_paper_exchange so its lot grid comes from the same
OMS ExecutionConstraints. Routing preserves prepared terms and uses Paper's current
exchange clock. Response remapping requires the caller's local processing time; it
never invents exchange time. LocalTimeGuard keeps that local time non-decreasing.
"""

from dataclasses import dataclass, replace

from oms.oms_files.action_planner import CommandType, ExecutionCommand
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.execution_response import ExecutionResponse
from oms.oms_files.order_models import OrderState
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import PaperOrder, PlaceArrivalPolicy


@dataclass(frozen=True)
class PaperLatencyConfig:
    """Exchange-side delays in ms, measured from each command's submission."""

    place_arrival_ms: int
    place_ack_ms: int
    cancel_arrival_ms: int
    cancel_effective_ms: int

    def __post_init__(self) -> None:
        for name in (
            "place_arrival_ms",
            "place_ack_ms",
            "cancel_arrival_ms",
            "cancel_effective_ms",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative built-in integer")
        if self.place_ack_ms < self.place_arrival_ms:
            raise ValueError("place_ack_ms must be >= place_arrival_ms")
        if self.cancel_effective_ms < self.cancel_arrival_ms:
            raise ValueError("cancel_effective_ms must be >= cancel_arrival_ms")



def create_paper_exchange(
    clock: SimulatedClock,
    event_queue: EventQueue,
    execution_constraints: dict[str, ExecutionConstraints],
    execution_session_id: str,
    max_book_age_ms: int = 1000,
    *,
    place_arrival_policy: PlaceArrivalPolicy = PlaceArrivalPolicy.HISTORICAL_REST,
) -> PaperExchange:
    """Build Paper from the OMS constraints, so both sides share one lot grid.

    Each symbol's amount_step is copied from its ExecutionConstraints; symbol and
    step validation stay in PaperExchange. place_arrival_policy is explicit
    (ER05-D3); the default keeps the frozen historical arrival semantics.
    """
    if type(execution_session_id) is not str or not execution_session_id or execution_session_id != execution_session_id.strip():
        raise ValueError("execution_session_id must be a non-empty string without surrounding whitespace")
    if type(execution_constraints) is not dict or not execution_constraints:
        raise ValueError("execution_constraints must be a non-empty dict of ExecutionConstraints")
    for symbol, constraints in execution_constraints.items():
        if not isinstance(constraints, ExecutionConstraints):
            raise ValueError(f"execution_constraints[{symbol!r}] must be an ExecutionConstraints")
    return PaperExchange(
        clock,
        event_queue,
        max_book_age_ms=max_book_age_ms,
        amount_steps={
            symbol: constraints.amount_step
            for symbol, constraints in execution_constraints.items()
        },
        execution_session_id=execution_session_id,
        place_arrival_policy=place_arrival_policy,
    )

def route_prepared_command(
    prepared_command: PreparedCommand,
    exchange: PaperExchange,
    latency_config: PaperLatencyConfig,
) -> PaperOrder:
    """Submit PLACE/CANCEL once, or return the existing Paper snapshot on retry.

    Exact immutable terms must match any existing client ID. The first submission
    fixes lifecycle timing, including on retries after completion. Paper remains
    authoritative for grid/lifecycle validation; exceptions propagate and failed
    runs refuse retries. No responses are consumed or applied here.
    """
    if not isinstance(exchange, PaperExchange):
        raise ValueError("exchange must be a PaperExchange")
    # A retry must not bypass fail-stop just because it needs no new submission.
    if exchange.failed:
        raise RuntimeError("PaperExchange stopped after an error: this run is invalid")
    if not isinstance(latency_config, PaperLatencyConfig):
        raise ValueError("latency_config must be a PaperLatencyConfig")
    if not isinstance(prepared_command, PreparedCommand):
        raise ValueError("prepared_command must be a PreparedCommand")

    command = prepared_command.command
    order = prepared_command.order
    if not isinstance(command, ExecutionCommand) or not isinstance(order, OrderState):
        raise ValueError("PreparedCommand requires ExecutionCommand and OrderState")

    terms = (order.symbol, order.side, order.price, order.original_quantity)
    if command.command_type is CommandType.PLACE:
        desired = command.desired_order
        if desired is None or (
            desired.symbol, desired.side, desired.price, desired.quantity
        ) != terms:
            raise ValueError("prepared PLACE terms do not match desired_order")
    elif command.command_type is CommandType.CANCEL:
        actual = command.actual_order
        # The actual snapshot may be older: compare identity/terms, not lifecycle.
        if actual is None or (
            actual.client_order_id, actual.symbol, actual.side,
            actual.price, actual.original_quantity,
        ) != (order.client_order_id, *terms):
            raise ValueError("prepared CANCEL identity/terms do not match actual_order")
    else:
        raise ValueError("unsupported prepared command type")

    existing = exchange.get_order(order.client_order_id)
    if existing is not None:
        if (existing.symbol, existing.side, existing.price, existing.quantity) != terms:
            raise ValueError("client_order_id already exists with different immutable terms")
        if (
            order.exchange_order_id is not None
            and order.exchange_order_id != existing.exchange_order_id
        ):
            raise ValueError("exchange_order_id does not match Paper order")
        if command.command_type is CommandType.PLACE:
            return existing
        if existing.cancel_submitted_at_ms is not None:
            return existing

    if command.command_type is CommandType.PLACE:
        return exchange.submit_place(
            client_order_id=order.client_order_id,
            symbol=order.symbol,
            side=order.side,
            price=order.price,
            quantity=order.original_quantity,
            arrival_latency_ms=latency_config.place_arrival_ms,
            ack_latency_ms=latency_config.place_ack_ms,
        )
    return exchange.submit_cancel(
        client_order_id=order.client_order_id,
        arrival_latency_ms=latency_config.cancel_arrival_ms,
        effective_latency_ms=latency_config.cancel_effective_ms,
    )


def remap_execution_response(
    response: ExecutionResponse,
    local_processed_at_ms: int,
) -> ExecutionResponse:
    """Copy a Paper report, replacing only its local processing timestamp.

    The caller supplies a local time suitable for OMS/audit monotonicity. Exchange
    timestamps (including None), identities and economic fields remain unchanged.
    """
    if not isinstance(response, ExecutionResponse):
        raise ValueError("response must be an ExecutionResponse")
    if type(local_processed_at_ms) is not int or local_processed_at_ms < 0:
        raise ValueError("local_processed_at_ms must be a non-negative built-in integer")
    return replace(response, processed_at_ms=local_processed_at_ms)


class LocalTimeGuard:
    """One non-decreasing local OMS clock for cycles and remapped Paper reports.

    Equal times are allowed (several reports handled in the same cycle). An
    earlier time is rejected and leaves the guard unchanged.
    """

    def __init__(self) -> None:
        self._last_local_ms: int | None = None

    @property
    def last_local_ms(self) -> int | None:
        return self._last_local_ms

    def accept(self, local_ms: int) -> int:
        """Validate and record a local time, such as an OMS cycle's processed_at_ms."""
        if type(local_ms) is not int or local_ms < 0:
            raise ValueError("local_ms must be a non-negative built-in integer")
        if self._last_local_ms is not None and local_ms < self._last_local_ms:
            raise ValueError(
                f"local time {local_ms} is earlier than the last accepted {self._last_local_ms}"
            )
        self._last_local_ms = local_ms
        return local_ms

    def remap(self, response: ExecutionResponse, local_processed_at_ms: int) -> ExecutionResponse:
        """remap_execution_response, plus the non-decreasing check."""
        remapped = remap_execution_response(response, local_processed_at_ms)
        self.accept(local_processed_at_ms)
        return remapped
