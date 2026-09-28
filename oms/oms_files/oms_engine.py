from dataclasses import dataclass

from oms.oms_files.action_planner import (
    CommandType,
    PlanResult,
    PlanStatus,
    plan_action,
)

from oms.oms_files.diff_engine import (
    ActionType,
    OrderAction,
    diff_orders,
)

from oms.oms_files.order_normalizer import DesiredOrderSet

from oms.oms_files.order_store import OrderStore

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

# After a REJECTED order, no new PLACE on that side for this long (local clock).
# Without it a persistent rejection (balance, price band, min notional) turns
# into PLACE -> REJECTED -> PLACE every cycle.
REJECT_COOLDOWN_MS = 5_000


@dataclass(frozen=True)
class PlannedAction:
    action: OrderAction
    plan: PlanResult


@dataclass(frozen=True)
class OmsCycleResult:
    planned_actions: tuple[PlannedAction, ...]
    prepared_commands: tuple[PreparedCommand, ...]


def build_oms_plan(
    desired: DesiredOrderSet,
    store: OrderStore,
    now_ms: int | None = None,
    reject_cooldown_ms: int = REJECT_COOLDOWN_MS,
) -> tuple[PlannedAction, ...]:
    """now_ms=None plans without the reject cooldown (pure preview)."""

    if not isinstance(desired, DesiredOrderSet):
        raise ValueError("desired must be a DesiredOrderSet")

    if not isinstance(store, OrderStore):
        raise ValueError("store must be an OrderStore")

    if now_ms is not None and (type(now_ms) is not int or now_ms < 0):
        raise ValueError("now_ms must be a non-negative integer or None")

    if type(reject_cooldown_ms) is not int or reject_cooldown_ms < 0:
        raise ValueError("reject_cooldown_ms must be a non-negative integer")

    cooling_sides = frozenset()

    if now_ms is not None:
        cooling_sides = frozenset(
            order.side
            for order in store.rejected_since(
                desired.symbol, now_ms - reject_cooldown_ms
            )
        )

    actual_orders = store.active_orders(desired.symbol)

    actions = diff_orders(
        desired,
        actual_orders,
    )

    planned_actions = []

    for action in actions:
        plan = plan_action(action)

        if (
            action.action_type is ActionType.PLACE
            and action.desired_order.side in cooling_sides
        ):
            plan = PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason="recent_reject_cooldown",
            )

        planned_actions.append(
            PlannedAction(
                action=action,
                plan=plan,
            )
        )

    return tuple(planned_actions)


def run_oms_cycle(
    desired: DesiredOrderSet,
    store: OrderStore,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    decision_id: str,
    processed_at_ms: int,
) -> OmsCycleResult:
    """processed_at_ms must come from a monotonic local clock (the adapter's
    job): the state machine and the audit trail reject local time going
    backwards, so a wall-clock step back (NTP) would stop the OMS."""

    if not isinstance(id_generator, ClientOrderIdGenerator):
        raise ValueError("id_generator must be a ClientOrderIdGenerator")
    if not isinstance(audit_trail, AuditTrail):
        raise ValueError("audit_trail must be an AuditTrail")
    if not isinstance(decision_id, str) or not decision_id.strip():
        raise ValueError("decision_id must be a non-empty string")
    if type(processed_at_ms) is not int or processed_at_ms < 0:
        raise ValueError("processed_at_ms must be a non-negative integer")

    planned_actions = build_oms_plan(
        desired,
        store,
        now_ms=processed_at_ms,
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
                raise ValueError("unsupported command type")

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
