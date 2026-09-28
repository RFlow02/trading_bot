from dataclasses import dataclass

from oms.oms_files.action_planner import (
    CommandType,
    ExecutionCommand,
)

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_store import OrderStore
from oms.oms_files.order_state_machine import request_cancel


@dataclass
class ClientOrderIdGenerator:
    prefix: str
    next_sequence: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.prefix, str):
            raise ValueError(
                "prefix must be a string"
            )

        if not self.prefix.strip():
            raise ValueError(
                "prefix cannot be empty"
            )

        if (
            not isinstance(self.next_sequence, int)
            or isinstance(self.next_sequence, bool)
        ):
            raise ValueError(
                "next_sequence must be an integer"
            )

        if self.next_sequence < 1:
            raise ValueError(
                "next_sequence must be at least 1"
            )

    def next_id(self) -> str:
        client_order_id = (
            f"{self.prefix}-{self.next_sequence:08d}"
        )

        self.next_sequence += 1

        return client_order_id


@dataclass(frozen=True)
class PreparedCommand:
    command: ExecutionCommand
    order: OrderState



def prepare_place_command(
    command: ExecutionCommand,
    store: OrderStore,
    id_generator: ClientOrderIdGenerator,
    processed_at_ms: int,
) -> PreparedCommand:

    if not isinstance(command, ExecutionCommand):
        raise ValueError(
            "command must be an ExecutionCommand"
        )

    if command.command_type is not CommandType.PLACE:
        raise ValueError(
            "command must be PLACE"
        )

    if not isinstance(store, OrderStore):
        raise ValueError(
            "store must be an OrderStore"
        )

    if not isinstance(id_generator, ClientOrderIdGenerator):
        raise ValueError(
            "id_generator must be a ClientOrderIdGenerator"
        )

    if (
        not isinstance(processed_at_ms, int)
        or isinstance(processed_at_ms, bool)
        or processed_at_ms < 0
    ):
        raise ValueError(
            "processed_at_ms must be a non-negative integer"
        )

    desired = command.desired_order

    client_order_id = id_generator.next_id()

    order = OrderState(
        client_order_id=client_order_id,
        exchange_order_id=None,
        symbol=desired.symbol,
        side=desired.side,
        price=desired.price,
        original_quantity=desired.quantity,
        filled_quantity=0.0,
        status=OrderStatus.PENDING_NEW,
        cancel_pending=False,
        created_at_ms=processed_at_ms,
        updated_at_ms=processed_at_ms,
        last_exchange_event_ms=None,
    )

    store.add(order)

    return PreparedCommand(
        command=command,
        order=order,
    )


def prepare_cancel_command(
    command: ExecutionCommand,
    store: OrderStore,
    processed_at_ms: int,
) -> PreparedCommand:

    if not isinstance(command, ExecutionCommand):
        raise ValueError(
            "command must be an ExecutionCommand"
        )

    if command.command_type is not CommandType.CANCEL:
        raise ValueError(
            "command must be CANCEL"
        )

    if not isinstance(store, OrderStore):
        raise ValueError(
            "store must be an OrderStore"
        )

    if (
        not isinstance(processed_at_ms, int)
        or isinstance(processed_at_ms, bool)
        or processed_at_ms < 0
    ):
        raise ValueError(
            "processed_at_ms must be a non-negative integer"
        )

    actual = command.actual_order

    current_order = store.get_by_client_id(
        actual.client_order_id
    )

    if current_order is None:
        raise ValueError(
            "order does not exist in store"
        )

    updated_order = request_cancel(
        current_order,
        processed_at_ms,
    )

    store.update(updated_order)

    return PreparedCommand(
        command=command,
        order=updated_order,
    )