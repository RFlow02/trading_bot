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
from oms.oms_files.pre_trade_capital import (
    PreTradeCapitalBudget, consume_place_budget, ProjectedCapitalBudget,
    constrain_projected_bid, projected_inventory_state, projected_inventory_report,
)
from oms.oms_files.place_gate import PlaceGate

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
    projected_inventory: dict | None = None


def build_oms_plan(
    desired: DesiredOrderSet,
    store: OrderStore,
    now_ms: int | None = None,
    reject_cooldown_ms: int = REJECT_COOLDOWN_MS,
    capital_budget: PreTradeCapitalBudget | None = None,
    place_gate: PlaceGate | None = None,
) -> tuple[PlannedAction, ...]:
    """Return diff order; fund READY PLACE actions nearest to touch on each side.

    now_ms=None disables reject cooldown. capital_budget=None preserves legacy
    funding behavior. The caller's immutable budget is never changed.
    """

    if not isinstance(desired, DesiredOrderSet):
        raise ValueError("desired must be a DesiredOrderSet")

    if not isinstance(store, OrderStore):
        raise ValueError("store must be an OrderStore")

    if now_ms is not None and (type(now_ms) is not int or now_ms < 0):
        raise ValueError("now_ms must be a non-negative integer or None")

    if type(reject_cooldown_ms) is not int or reject_cooldown_ms < 0:
        raise ValueError("reject_cooldown_ms must be a non-negative integer")
    if capital_budget is not None:
        if not isinstance(capital_budget, PreTradeCapitalBudget):
            raise ValueError("capital_budget must be a PreTradeCapitalBudget or None")
        if capital_budget.symbol != desired.symbol:
            raise ValueError("capital_budget symbol must match desired symbol")
    if place_gate is not None and not isinstance(place_gate, PlaceGate):
        raise ValueError("place_gate must be a PlaceGate or None")
    projected_inventory = (capital_budget.projected_inventory
                           if isinstance(capital_budget, ProjectedCapitalBudget) else None)
    if projected_inventory is not None:
        if projected_inventory.symbol != desired.symbol or capital_budget is None:
            raise ValueError("projected inventory requires a same-symbol capital budget")
        from fractions import Fraction
        resident = projected_inventory_state(projected_inventory)
        if (projected_inventory.maker_fee_rate != capital_budget.maker_fee_rate
                or resident["quote"] != Fraction(capital_budget.quote_quantity)):
            raise ValueError("projected inventory and available quote snapshot differ")
        reserved_base = sum((Fraction(str(o.remaining_quantity)) for o in projected_inventory.active_orders
                             if o.side == "ASK"), Fraction(0))
        if Fraction(projected_inventory.base_quantity) - reserved_base != Fraction(capital_budget.base_quantity):
            raise ValueError("projected inventory and available base snapshot differ")

    cooling_sides = frozenset()

    if now_ms is not None:
        cooling_sides = frozenset(
            order.side
            for order in store.rejected_since(
                desired.symbol, now_ms - reject_cooldown_ms
            )
        )

    actual_orders = (store.active_orders(desired.symbol) if projected_inventory is None
                     else projected_inventory.active_orders)

    actions = diff_orders(
        desired,
        actual_orders,
    )

    planned_actions = []

    for action in actions:
        plan = plan_action(action)

        if (
            place_gate is not None
            and action.action_type is ActionType.PLACE
            and plan.status is PlanStatus.READY
            and action.desired_order.side in place_gate.blocked_sides
        ):
            # Gate precedence preserves the veto reason before cooldown/funding.
            plan = PlanResult(
                status=PlanStatus.WAIT,
                commands=(),
                reason=f"risk_veto:{place_gate.reason}",
            )
        elif (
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

    if capital_budget is not None:
        # Allocate independently of diff/matching order, then update original slots.
        candidates = [
            index for index, planned in enumerate(planned_actions)
            if planned.action.action_type is ActionType.PLACE
            and planned.plan.status is PlanStatus.READY
        ]
        candidates.sort(key=lambda index: (
            planned_actions[index].action.desired_order.side,
            -planned_actions[index].action.desired_order.price
            if planned_actions[index].action.desired_order.side == "BID"
            else planned_actions[index].action.desired_order.price,
            index,
        ))
        remaining_budget = capital_budget
        admitted_bids = []
        projected_state = None if projected_inventory is None else projected_inventory_state(projected_inventory)
        for index in candidates:
            planned = planned_actions[index]
            order = planned.plan.commands[0].desired_order
            # Preserve the existing all-or-nothing funding gate. The guard clips
            # an already fundable proposal; it does not make an unfunded intent
            # executable by changing the capital policy.
            if (projected_inventory is not None and order.side == "BID"
                    and consume_place_budget(remaining_budget, order) is None):
                planned_actions[index] = PlannedAction(planned.action, PlanResult(
                    PlanStatus.WAIT, (), "insufficient_available_balance"))
                continue
            if projected_inventory is not None and order.side == "BID":
                accepted, reason = constrain_projected_bid(
                    projected_inventory, projected_state, order, remaining_budget.quote_quantity,
                )
                if accepted is None:
                    planned_actions[index] = PlannedAction(planned.action, PlanResult(PlanStatus.WAIT, (), reason))
                    continue
                if accepted != order:
                    # Preserve original diff intent for audit; prepare only the accepted terms.
                    planned = PlannedAction(planned.action, PlanResult(PlanStatus.READY, (
                        type(planned.plan.commands[0])(CommandType.PLACE, accepted, None),), reason))
                    planned_actions[index] = planned
                    order = accepted
            residual = consume_place_budget(remaining_budget, order)
            if residual is None:
                planned_actions[index] = PlannedAction(
                    action=planned.action,
                    plan=PlanResult(
                        status=PlanStatus.WAIT,
                        commands=(),
                        reason="insufficient_available_balance",
                    ),
                )
            else:
                remaining_budget = residual
                if projected_inventory is not None and order.side == "BID":
                    admitted_bids.append(order)
                    projected_state = projected_inventory_state(projected_inventory, admitted_bids)

    return tuple(planned_actions)


def run_oms_cycle(
    desired: DesiredOrderSet,
    store: OrderStore,
    id_generator: ClientOrderIdGenerator,
    audit_trail: AuditTrail,
    decision_id: str,
    processed_at_ms: int,
    capital_budget: PreTradeCapitalBudget | None = None,
    place_gate: PlaceGate | None = None,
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
        capital_budget=capital_budget,
        place_gate=place_gate,
    )

    projected_inventory = (capital_budget.projected_inventory
                           if isinstance(capital_budget, ProjectedCapitalBudget) else None)
    projection_report = (None if projected_inventory is None
                         else projected_inventory_report(projected_inventory, planned_actions))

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
        projected_inventory=projection_report,
    )
