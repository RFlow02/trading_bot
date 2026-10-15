from dataclasses import dataclass
from enum import Enum

from oms.oms_files.action_planner import CommandType, ExecutionCommand, PlanResult
from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.diff_engine import OrderAction
from oms.oms_files.order_models import OrderState
from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)
from oms.oms_files.observed_containers import ObservedList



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


def _prepared_is_well_formed(entry: AuditEntry) -> bool:
    """The structural predicate the Risk order-input builder applies to every
    audit entry carrying a prepared command (integration.risk_order_inputs)."""
    prepared = entry.prepared_command
    if not isinstance(prepared.command, ExecutionCommand) or not isinstance(prepared.order, OrderState):
        return False
    if prepared.command.command_type is CommandType.CANCEL:
        actual = prepared.command.actual_order
        if (actual.client_order_id, actual.symbol) != (prepared.order.client_order_id, prepared.order.symbol):
            return False
    return True


class AuditTrail:
    """Append-only audit plus provenance indexes (G2).

    The indexes are maintained by append(). Any other mutation of the entry list
    (or a replaced list) disables them and every query falls back to the
    original scans, so results never depend on index maintenance.
    """

    __slots__ = ("_observed_entries", "_index_valid", "_prefix_mutated", "_latest_prepared", "_latest_cancel",
                 "_all_prepared_well_formed", "__dict__", "__weakref__")

    def __init__(self) -> None:
        self._observed_entries = ObservedList(self._entries_mutated)
        self._entries: list[AuditEntry] = self._observed_entries
        self._index_valid = True
        self._prefix_mutated = False
        # (client_order_id, CommandType) -> position of the latest COMMAND_PREPARED
        self._latest_prepared: dict[tuple, int] = {}
        # (symbol, client_order_id) -> position of the latest COMMAND_PREPARED CANCEL
        self._latest_cancel: dict[tuple, int] = {}
        self._all_prepared_well_formed = True

    def _entries_mutated(self) -> None:
        self._index_valid = False
        self._prefix_mutated = True

    @property
    def index_usable(self) -> bool:
        return self._index_valid and self._entries is self._observed_entries

    @property
    def append_only_intact(self) -> bool:
        """True while every mutation of the entry list was an append()."""
        return not self._prefix_mutated and self._entries is self._observed_entries

    def _index(self, entry: AuditEntry, position: int) -> None:
        prepared = entry.prepared_command
        if prepared is None:
            return
        try:
            if not _prepared_is_well_formed(entry):
                self._all_prepared_well_formed = False
            if entry.event_type is AuditEventType.COMMAND_PREPARED:
                command_type = prepared.command.command_type
                if type(command_type) is not CommandType or type(prepared.order.client_order_id) is not str:
                    self._index_valid = False
                    return
                self._latest_prepared[(prepared.order.client_order_id, command_type)] = position
                if command_type is CommandType.CANCEL:
                    self._latest_cancel[(prepared.order.symbol, prepared.order.client_order_id)] = position
        except Exception:
            self._index_valid = False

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

        if self._entries is self._observed_entries:
            list.append(self._observed_entries, entry)
            if self._index_valid:
                self._index(entry, len(self._observed_entries) - 1)
        else:
            self._entries.append(entry)

    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    def entry_count(self) -> int:
        return len(self._entries)

    def entries_from(self, start: int) -> tuple[AuditEntry, ...]:
        """Entries at positions >= start, in order (an O(new) suffix read)."""
        if type(start) is not int or start < 0:
            raise ValueError("start must be a non-negative integer")
        return tuple(self._entries[start:])

    def latest_cancel_entries(self, symbol: str, client_order_ids) -> tuple[AuditEntry, ...] | None:
        """Latest COMMAND_PREPARED CANCEL entry of each ID, for the Risk order inputs (G2).

        None when the index cannot prove that this subset yields the same Risk
        readings as the full audit: a disabled index, or any prepared command the
        Risk builder would reject. Recorded times never decrease, so the latest
        entry also carries the maximum time the builder computes.
        """
        if not (self.index_usable and self._all_prepared_well_formed):
            return None
        try:
            positions = {self._latest_cancel[key] for key in ((symbol, value) for value in client_order_ids)
                         if key in self._latest_cancel}
        except TypeError:
            return None
        return tuple(self._observed_entries[position] for position in sorted(positions))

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
    
        if self.index_usable:
            try:
                position = self._latest_prepared.get((response.client_order_id, target_command_type))
            except TypeError:
                position = None
            else:
                if position is None:
                    raise ValueError(
                        "no matching prepared command for execution response"
                    )
            if position is not None:
                return self._observed_entries[position].decision_id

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