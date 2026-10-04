from dataclasses import dataclass
from enum import Enum

from oms.oms_files.action_planner import CommandType, PlanResult
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.diff_engine import OrderAction
from oms.oms_files.order_models import OrderState
from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)



class AuditEventType(str, Enum):
    ACTION_PLANNED = "ACTION_PLANNED"
    COMMAND_PREPARED = "COMMAND_PREPARED"
    ORDER_STATE_UPDATED = "ORDER_STATE_UPDATED"
    EXECUTION_RESPONSE_RECEIVED = "EXECUTION_RESPONSE_RECEIVED"


@dataclass(frozen=True)
class AuditEntry:
    decision_id: str
    event_type: AuditEventType
    recorded_at_ms: int

    action: OrderAction | None = None
    plan: PlanResult | None = None
    prepared_command: PreparedCommand | None = None
    execution_response: ExecutionResponse | None = None
    order_state: OrderState | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.decision_id, str):
            raise ValueError("decision_id must be a string")

        if not self.decision_id.strip():
            raise ValueError(
                "decision_id cannot be empty"
            )

        if not isinstance(self.event_type, AuditEventType):
            raise ValueError("event_type must be an AuditEventType")

        if (
            not isinstance(self.recorded_at_ms, int)
            or isinstance(self.recorded_at_ms, bool)
            or self.recorded_at_ms < 0
        ):
            raise ValueError(
                "recorded_at_ms must be a non-negative integer"
            )

        if (
            self.action is not None
            and not isinstance(self.action, OrderAction)
        ):
            raise ValueError(
                "action must be OrderAction or None"
            )

        if (
            self.plan is not None
            and not isinstance(self.plan, PlanResult)
        ):
            raise ValueError(
                "plan must be PlanResult or None"
            )

        if (
            self.prepared_command is not None
            and not isinstance(
                self.prepared_command,
                PreparedCommand,
            )
        ):
            raise ValueError(
                "prepared_command must be PreparedCommand or None"
            )

        if (
            self.execution_response is not None
            and not isinstance(
                self.execution_response,
                ExecutionResponse,
            )
        ):
            raise ValueError(
                "execution_response must be ExecutionResponse or None"
            )

        if (
            self.order_state is not None
            and not isinstance(self.order_state, OrderState)
        ):
            raise ValueError(
                "order_state must be OrderState or None"
            )

        if self.event_type is AuditEventType.ACTION_PLANNED:
            if self.action is None:
                raise ValueError(
                    "ACTION_PLANNED requires action"
                )

            if self.plan is None:
                raise ValueError(
                    "ACTION_PLANNED requires plan"
                )

        if self.event_type is AuditEventType.COMMAND_PREPARED:
            if self.prepared_command is None:
                raise ValueError(
                    "COMMAND_PREPARED requires prepared_command"
                )

        if (
            self.event_type
            is AuditEventType.EXECUTION_RESPONSE_RECEIVED
        ):
            if self.execution_response is None:
                raise ValueError(
                    "EXECUTION_RESPONSE_RECEIVED requires execution_response"
                )

        if self.event_type is AuditEventType.ORDER_STATE_UPDATED:
            if self.order_state is None:
                raise ValueError(
                    "ORDER_STATE_UPDATED requires order_state"
                )


class AuditTrail:
    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    def append(self, entry: AuditEntry) -> None:
        if not isinstance(entry, AuditEntry):
            raise ValueError(
                "entry must be an AuditEntry"
            )

        if self._entries:
            last_entry = self._entries[-1]

            if entry.recorded_at_ms < last_entry.recorded_at_ms:
                raise ValueError(
                    "recorded_at_ms cannot move backward"
                )

        self._entries.append(entry)

    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    def entries_for_decision(
        self,
        decision_id: str,
    ) -> tuple[AuditEntry, ...]:

        if not isinstance(decision_id, str):
            raise ValueError("decision_id must be a string")

        if not decision_id.strip():
            raise ValueError(
                "decision_id cannot be empty"
            )

        return tuple(
            entry
            for entry in self._entries
            if entry.decision_id == decision_id
        )

    def resolve_response_decision_id(
        self,
        response: ExecutionResponse,
    ) -> str:
        if not isinstance(response, ExecutionResponse):
            raise ValueError("response must be an ExecutionResponse")
    
        if response.response_type in (
            ExecutionResponseType.CANCEL_CONFIRMED,
            ExecutionResponseType.CANCEL_REJECTED,
        ):
            target_command_type = CommandType.CANCEL
    
        elif response.response_type in (
            ExecutionResponseType.ORDER_ACCEPTED,
            ExecutionResponseType.ORDER_REJECTED,
            ExecutionResponseType.FILL_RECEIVED,
        ):
            target_command_type = CommandType.PLACE
    
        else:
            raise ValueError("unsupported execution response type")
    
        for entry in reversed(self._entries):
            if entry.event_type is not AuditEventType.COMMAND_PREPARED:
                continue
    
            prepared_command = entry.prepared_command
    
            if prepared_command is None:
                continue
    
            if (
                prepared_command.order.client_order_id == response.client_order_id
                and prepared_command.command.command_type is target_command_type
            ):
                return entry.decision_id
    
        raise ValueError(
            "no matching prepared command for execution response"
        )