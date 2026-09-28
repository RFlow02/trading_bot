from dataclasses import dataclass

from oms.oms_files.action_planner import (
    PlanResult,
    plan_action,
)

from oms.oms_files.diff_engine import (
    OrderAction,
    diff_orders,
)

from oms.oms_files.order_normalizer import DesiredOrderSet

from oms.oms_files.order_store import OrderStore

from oms.oms_files.action_planner import CommandType

from oms.oms_files.audit_trail import (
    AuditEntry,
    AuditEventType,
    AuditTrail,
)

from oms.oms_files.command_preparer import (
    ClientOrderIdGenerator,
    PreparedCommand,
    prepare_cancel_command,
    prepare_place_command,
)


@dataclass(frozen=True)
class PlannedAction:
    action: OrderAction
    plan: PlanResult

@dataclass(frozen=True)
class OmsCycleResult:
    planned_actions: tuple[PlannedAction, ...]
    prepared_commands: tuple[PreparedCommand, ...]



def build_oms_plan(desired: DesiredOrderSet, store: OrderStore,) -> tuple[PlannedAction, ...]:

    if not isinstance(desired, DesiredOrderSet):
        raise ValueError("desired must be a DesiredOrderSet")

    if not isinstance(store, OrderStore):
        raise ValueError("store must be an OrderStore")

    actual_orders = store.active_orders(desired.symbol)

    actions = diff_orders(desired, actual_orders,)

    planned_actions = []

    for action in actions:
        plan = plan_action(action)

        planned_actions.append(PlannedAction(action=action, plan=plan,))

    return tuple(planned_actions)


def run_oms_cycle(
    desired: DesiredOrderSet,
    store: OrderStore,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    decision_id: str,
    processed_at_ms: int,
) -> OmsCycleResult:

    planned_actions = build_oms_plan(
        desired,
        store,
    )

    prepared_commands = []

    for planned in planned_actions:
        audit_trail.append(
            AuditEntry(
                decision_id=decision_id,
                event_type=AuditEventType.ACTION_PLANNED,
                recorded_at_ms=processed_at_ms,
                action=planned.action,
                plan=planned.plan,
            )
        )

        for command in planned.plan.commands:
            if command.command_type is CommandType.PLACE:
                prepared = prepare_place_command(
                    command=command,
                    store=store,
                    id_generator=id_generator,
                    processed_at_ms=processed_at_ms,
                )

            elif command.command_type is CommandType.CANCEL:
                prepared = prepare_cancel_command(
                    command=command,
                    store=store,
                    processed_at_ms=processed_at_ms,
                )

            else:
                raise ValueError(
                    "unsupported command type"
                )

            prepared_commands.append(prepared)

            audit_trail.append(
                AuditEntry(
                    decision_id=decision_id,
                    event_type=AuditEventType.COMMAND_PREPARED,
                    recorded_at_ms=processed_at_ms,
                    prepared_command=prepared,
                )
            )

            audit_trail.append(
                AuditEntry(
                    decision_id=decision_id,
                    event_type=AuditEventType.ORDER_STATE_UPDATED,
                    recorded_at_ms=processed_at_ms,
                    order_state=prepared.order,
                )
            )

    return OmsCycleResult(
        planned_actions=planned_actions,
        prepared_commands=tuple(prepared_commands),
    )