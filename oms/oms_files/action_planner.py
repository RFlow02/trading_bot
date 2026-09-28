from dataclasses import dataclass
from enum import Enum

from oms.oms_files.diff_engine import (
    ActionType,
    OrderAction,
)

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

from oms.oms_files.order_normalizer import DesiredOrder


class CommandType(str, Enum):
    PLACE = "PLACE"
    CANCEL = "CANCEL"


class PlanStatus(str, Enum):
    NOOP = "NOOP"
    WAIT = "WAIT"
    READY = "READY"


@dataclass(frozen=True)
class ExecutionCommand:
    command_type: CommandType
    desired_order: DesiredOrder | None
    actual_order: OrderState | None

    def __post_init__(self) -> None:
        if not isinstance(self.command_type, CommandType):
            raise ValueError("command_type must be a CommandType")

        if self.desired_order is not None and not isinstance(
            self.desired_order, DesiredOrder
        ):
            raise ValueError("desired_order must be DesiredOrder or None")

        if self.actual_order is not None and not isinstance(
            self.actual_order, OrderState
        ):
            raise ValueError("actual_order must be OrderState or None")

        if self.command_type is CommandType.PLACE:
            if self.desired_order is None:
                raise ValueError("PLACE requires desired_order")

            if self.actual_order is not None:
                raise ValueError("PLACE cannot have actual_order")

        if self.command_type is CommandType.CANCEL:
            if self.desired_order is not None:
                raise ValueError("CANCEL cannot have desired_order")

            if self.actual_order is None:
                raise ValueError("CANCEL requires actual_order")


@dataclass(frozen=True)
class PlanResult:
    status: PlanStatus
    commands: tuple[ExecutionCommand, ...]
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.status, PlanStatus):
            raise ValueError("status must be a PlanStatus")

        if not isinstance(self.commands, tuple):
            raise ValueError("commands must be a tuple")

        for command in self.commands:
            if not isinstance(command, ExecutionCommand):
                raise ValueError("commands must contain only ExecutionCommand")

        if not isinstance(self.reason, str):
            raise ValueError("reason must be a string")

        if not self.reason.strip():
            raise ValueError("reason cannot be empty")

        if self.status is PlanStatus.NOOP:
            if self.commands:
                raise ValueError("NOOP cannot contain commands")

        if self.status is PlanStatus.WAIT:
            if self.commands:
                raise ValueError("WAIT cannot contain commands")

        if self.status is PlanStatus.READY:
            if not self.commands:
                raise ValueError("READY requires at least one command")


def plan_action(
    action: OrderAction,
) -> PlanResult:
    if not isinstance(action, OrderAction):
        raise ValueError("action must be an OrderAction")
    if action.action_type is ActionType.KEEP:
        if action.actual_order.cancel_pending:
            return PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason="cancel_already_pending",
            )
        return PlanResult(
            status=PlanStatus.NOOP,
            commands=(),
            reason="desired_matches_actual",
        )
    if action.action_type is ActionType.PLACE:
        return PlanResult(
            status=PlanStatus.READY,
            commands=(
                ExecutionCommand(
                    command_type=CommandType.PLACE,
                    desired_order=action.desired_order,
                    actual_order=None,
                ),
            ),
            reason="place_required",
        )

    if action.action_type is ActionType.CANCEL:
        actual = action.actual_order

        if actual.status is OrderStatus.PENDING_NEW:
            return PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason="pending_new_exchange_ack",
            )
        if actual.cancel_pending:
            return PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason="cancel_already_pending",
            )

        return PlanResult(
            status=PlanStatus.READY,
            commands=(
                ExecutionCommand(
                    command_type=CommandType.CANCEL,
                    desired_order=None,
                    actual_order=actual,
                ),
            ),
            reason="cancel_required",
        )

    if action.action_type is ActionType.REPLACE:
        actual = action.actual_order

        if actual.status is OrderStatus.PENDING_NEW:
            return PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason="pending_new_exchange_ack",
            )
        if actual.cancel_pending:
            return PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason="replace_cancel_already_pending",
            )

        return PlanResult(
            status=PlanStatus.READY,
            commands=(
                ExecutionCommand(
                    command_type=CommandType.CANCEL,
                    desired_order=None,
                    actual_order=actual,
                ),
            ),
            reason="replace_cancel_required",
        )

    raise ValueError("unsupported action_type")
