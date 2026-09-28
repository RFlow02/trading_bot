from dataclasses import dataclass
from enum import Enum
from decimal import Decimal

from oms.oms_files.order_normalizer import DesiredOrder, DesiredOrderSet
from oms.oms_files.order_models import OrderState, OrderStatus

ACTIVE_STATUSES = (OrderStatus.PENDING_NEW, OrderStatus.OPEN, OrderStatus.PARTIAL)


class ActionType(str, Enum):
    KEEP = "KEEP"
    PLACE = "PLACE"
    CANCEL = "CANCEL"
    REPLACE = "REPLACE"


@dataclass(frozen=True)
class OrderAction:
    action_type: ActionType
    desired_order: DesiredOrder | None
    actual_order: OrderState | None

    def __post_init__(self) -> None:
        if not isinstance(self.action_type, ActionType):
            raise ValueError("action_type must be an ActionType")
        if self.desired_order is not None and not isinstance(
            self.desired_order, DesiredOrder
        ):
            raise ValueError("desired_order must be DesiredOrder or None")
        if self.actual_order is not None and not isinstance(
            self.actual_order, OrderState
        ):
            raise ValueError("actual_order must be OrderState or None")

        if self.action_type is ActionType.KEEP:
            if self.desired_order is None or self.actual_order is None:
                raise ValueError("KEEP requires both desired_order and actual_order")
        if self.action_type is ActionType.PLACE:
            if self.desired_order is None or self.actual_order is not None:
                raise ValueError("PLACE requires desired_order and no actual_order")
        if self.action_type is ActionType.CANCEL:
            if self.desired_order is not None or self.actual_order is None:
                raise ValueError("CANCEL requires actual_order and no desired_order")
        if self.action_type is ActionType.REPLACE:
            if self.desired_order is None or self.actual_order is None:
                raise ValueError("REPLACE requires both desired_order and actual_order")


def orders_match(desired: DesiredOrder, actual: OrderState) -> bool:
    if not isinstance(desired, DesiredOrder):
        raise ValueError("desired must be a DesiredOrder")
    if not isinstance(actual, OrderState):
        raise ValueError("actual must be an OrderState")

    desired_quantity = Decimal(str(desired.quantity))
    actual_quantity = Decimal(str(actual.remaining_quantity))

    return (
        desired.symbol == actual.symbol
        and desired.side == actual.side
        and desired.price == actual.price
        and desired_quantity == actual_quantity
    )


def covered_after_fills(desired: DesiredOrder, actual: OrderState) -> bool:
    """Same symbol, side and price, and only fills took remaining below desired.

    remaining <= desired <= original: the order as placed covered the desired
    size; keeping it preserves queue position instead of cancelling on every
    partial fill. A desired size above original (increase) or below remaining
    (too much exposure) is not covered and goes through REPLACE.
    """
    if not isinstance(desired, DesiredOrder):
        raise ValueError("desired must be a DesiredOrder")
    if not isinstance(actual, OrderState):
        raise ValueError("actual must be an OrderState")
    if (
        desired.symbol != actual.symbol
        or desired.side != actual.side
        or desired.price != actual.price
    ):
        return False

    remaining = Decimal(str(actual.remaining_quantity))
    desired_quantity = Decimal(str(desired.quantity))
    original = Decimal(str(actual.original_quantity))

    return remaining <= desired_quantity <= original


def diff_orders(
    desired: DesiredOrderSet, actual_orders: tuple[OrderState, ...]
) -> tuple[OrderAction, ...]:
    if not isinstance(desired, DesiredOrderSet):
        raise ValueError("desired must be a DesiredOrderSet")
    if not isinstance(actual_orders, tuple):
        raise ValueError("actual_orders must be a tuple")

    client_ids: set[str] = set()
    exchange_ids: set[str] = set()
    for actual_order in actual_orders:
        if not isinstance(actual_order, OrderState):
            raise ValueError("actual_orders must contain only OrderState")
        if actual_order.symbol != desired.symbol:
            raise ValueError("actual order symbol does not match desired symbol")
        if actual_order.status not in ACTIVE_STATUSES:
            raise ValueError("actual orders must be PENDING_NEW, OPEN or PARTIAL")
        if actual_order.client_order_id in client_ids:
            raise ValueError("actual_orders contains duplicate client_order_id")
        client_ids.add(actual_order.client_order_id)
        if actual_order.exchange_order_id is not None:
            if actual_order.exchange_order_id in exchange_ids:
                raise ValueError("actual_orders contains duplicate exchange_order_id")
            exchange_ids.add(actual_order.exchange_order_id)

    if not desired.orders and not actual_orders:
        return ()

    desired_remaining = sorted(desired.orders, key=desired_order_sort_key)
    actual_remaining = sorted(actual_orders, key=actual_order_sort_key)

    actions = []
    unmatched_desired = []

    for desired_order in desired_remaining:
        matched_actual = None

        for actual_order in actual_remaining:
            if orders_match(desired_order, actual_order):
                matched_actual = actual_order
                break

        if matched_actual is None:
            unmatched_desired.append(desired_order)
            continue

        actions.append(
            OrderAction(
                action_type=ActionType.KEEP,
                desired_order=desired_order,
                actual_order=matched_actual,
            ),
        )
        actual_remaining.remove(matched_actual)

    not_covered_desired = []

    for desired_order in unmatched_desired:
        covering_actual = None

        for actual_order in actual_remaining:
            if covered_after_fills(desired_order, actual_order):
                covering_actual = actual_order
                break

        if covering_actual is None:
            not_covered_desired.append(desired_order)
            continue

        actions.append(
            OrderAction(
                action_type=ActionType.KEEP,
                desired_order=desired_order,
                actual_order=covering_actual,
            ),
        )
        actual_remaining.remove(covering_actual)

    still_unmatched_desired = []

    for desired_order in not_covered_desired:
        replacement_actual = None

        for actual_order in actual_remaining:
            if desired_order.side == actual_order.side:
                replacement_actual = actual_order
                break

        if replacement_actual is None:
            still_unmatched_desired.append(desired_order)
            continue

        actions.append(
            OrderAction(
                action_type=ActionType.REPLACE,
                desired_order=desired_order,
                actual_order=replacement_actual,
            ),
        )
        actual_remaining.remove(replacement_actual)

    for desired_order in still_unmatched_desired:
        actions.append(
            OrderAction(
                action_type=ActionType.PLACE,
                desired_order=desired_order,
                actual_order=None,
            ),
        )
    for actual_order in actual_remaining:
        actions.append(
            OrderAction(
                action_type=ActionType.CANCEL,
                desired_order=None,
                actual_order=actual_order,
            ),
        )

    return tuple(actions)


def desired_order_sort_key(
    order: DesiredOrder,
) -> tuple:
    return (
        order.side,
        order.price,
        order.quantity,
    )


def actual_order_sort_key(
    order: OrderState,
) -> tuple:
    return (
        order.side,
        order.price,
        order.remaining_quantity,
        order.client_order_id,
    )
