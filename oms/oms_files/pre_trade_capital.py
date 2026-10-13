"""Decimal funding checks for new PLACE commands, independent of accounting."""

from dataclasses import dataclass, replace
from decimal import Decimal, DecimalException, Inexact, localcontext
from fractions import Fraction

from common.quantities import add_quantities
from oms.oms_files.order_normalizer import DesiredOrder, ExecutionConstraints
from oms.oms_files.order_models import OrderState, OrderStatus


@dataclass(frozen=True)
class PreTradeCapitalBudget:
    """Available balances and maker fee in quote currency for one planning cycle."""

    symbol: str
    base_quantity: Decimal
    quote_quantity: Decimal
    maker_fee_rate: Decimal

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")
        for name in ("base_quantity", "quote_quantity", "maker_fee_rate"):
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise ValueError(f"{name} must be a Decimal")
            if not value.is_finite():
                raise ValueError(f"{name} must be finite")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")


def consume_place_budget(
    budget: PreTradeCapitalBudget,
    desired_order: DesiredOrder,
) -> PreTradeCapitalBudget | None:
    """Return a new residual budget, or None if the entire PLACE is unfunded.

    BID reserves quantity * price plus its quote-currency maker fee; ASK reserves
    base quantity only. No resizing or mutation. Float order terms cross through
    Decimal(str(...)); arithmetic must not round away a fee or residual balance.
    """
    if not isinstance(budget, PreTradeCapitalBudget):
        raise ValueError("budget must be a PreTradeCapitalBudget")
    if not isinstance(desired_order, DesiredOrder):
        raise ValueError("desired_order must be a DesiredOrder")
    if desired_order.symbol != budget.symbol:
        raise ValueError("desired_order symbol must match capital budget symbol")

    quantity = Decimal(str(desired_order.quantity))
    try:
        with localcontext() as context:
            context.traps[Inexact] = True
            if desired_order.side == "BID":
                price = Decimal(str(desired_order.price))
                context.prec = max(
                    28, len(quantity.as_tuple().digits) + len(price.as_tuple().digits)
                    + len(budget.maker_fee_rate.as_tuple().digits),
                )
                notional = quantity * price
                required_quote = add_quantities(notional, notional * budget.maker_fee_rate)
                if required_quote > budget.quote_quantity:
                    return None
                return replace(
                    budget,
                    quote_quantity=add_quantities(budget.quote_quantity, required_quote.copy_negate()),
                )
            if desired_order.side == "ASK":
                if quantity > budget.base_quantity:
                    return None
                return replace(
                    budget,
                    base_quantity=add_quantities(budget.base_quantity, quantity.copy_negate()),
                )
    except DecimalException as error:
        raise ValueError("capital calculation must be representable exactly in Decimal") from error
    raise ValueError("unsupported order side")


@dataclass(frozen=True)
class ProjectedInventoryContext:
    """One immutable, caller-owned total-capital/order snapshot, never a ledger.

    All executable BID remainders count, including pending arrival and cancel.
    Limits/mark come from the same decision as quoting/Risk. None mark means
    unavailable: new BIDs must wait; existing orders and ASK funding are unchanged.
    """

    symbol: str
    base_quantity: Decimal
    quote_quantity: Decimal
    maker_fee_rate: Decimal
    mark_price: Decimal | None
    max_base_ratio: Decimal | None
    max_base_notional: Decimal | None
    execution_constraints: ExecutionConstraints
    active_orders: tuple[OrderState, ...]

    def __post_init__(self):
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("projected inventory requires an explicit symbol")
        for name in ("base_quantity", "quote_quantity", "maker_fee_rate",
                     "mark_price", "max_base_ratio", "max_base_notional"):
            value = getattr(self, name)
            if value is None and name in ("mark_price", "max_base_ratio", "max_base_notional"):
                continue
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"projected {name} must be a finite nonnegative Decimal")
        if self.mark_price is not None and self.mark_price <= 0:
            raise ValueError("projected mark_price must be positive or unavailable")
        if self.max_base_ratio is not None and self.max_base_ratio > 1:
            raise ValueError("projected max_base_ratio must be in [0,1]")
        if not isinstance(self.execution_constraints, ExecutionConstraints):
            raise ValueError("projected inventory requires ExecutionConstraints")
        if type(self.active_orders) is not tuple:
            raise ValueError("projected inventory requires an immutable active tuple")
        seen = set()
        for order in self.active_orders:
            if (not isinstance(order, OrderState) or order.symbol != self.symbol
                    or order.status not in (OrderStatus.PENDING_NEW, OrderStatus.OPEN, OrderStatus.PARTIAL)):
                raise ValueError("projected active order snapshot is incoherent")
            if order.client_order_id in seen:
                raise ValueError("projected snapshot contains duplicate order identity")
            seen.add(order.client_order_id)


@dataclass(frozen=True)
class ProjectedCapitalBudget(PreTradeCapitalBudget):
    """Existing funding DTO with an explicit, ephemeral projected constraint.

    A typed extension preserves the public OMS/Risk signatures and legacy
    funding DTO. It owns neither capital nor orders; context is the captured
    decision snapshot. Residual copies retain that same immutable context.
    """
    projected_inventory: ProjectedInventoryContext

    def __post_init__(self):
        super().__post_init__()
        if not isinstance(self.projected_inventory, ProjectedInventoryContext):
            raise ValueError("ProjectedCapitalBudget requires ProjectedInventoryContext")
        if self.symbol != self.projected_inventory.symbol:
            raise ValueError("projected capital budget symbols differ")


def projected_inventory_state(context, new_bids=()):
    """Exact all-BUY/no-SELL projection; total quote already includes reserves.

    This is a read-only calculation, not another Accounting state. New orders
    must be disjoint from the resident snapshot: PLACE after the diff only.
    """
    if not isinstance(context, ProjectedInventoryContext):
        raise ValueError("ProjectedInventoryContext required")
    orders = tuple(o for o in context.active_orders if o.side == "BID") + tuple(new_bids)
    base, quote = Fraction(context.base_quantity), Fraction(context.quote_quantity)
    fee = Fraction(context.maker_fee_rate)
    for order in orders:
        if order.symbol != context.symbol or order.side != "BID":
            raise ValueError("projected orders must be BIDs of the same symbol")
        quantity = Fraction(Decimal(str(order.remaining_quantity if isinstance(order, OrderState) else order.quantity)))
        price = Fraction(Decimal(str(order.price)))
        base += quantity
        quote -= quantity * price * (1 + fee)
    if quote < 0:
        raise ValueError("projected executable BIDs exceed total quote capital")
    value = None if context.mark_price is None else base * Fraction(context.mark_price)
    total = None if value is None else value + quote
    return dict(base=base, quote=quote, notional=value,
                ratio=None if total is None or total == 0 else value / total)


def projected_inventory_status(context, state):
    if context.mark_price is None:
        return "PROJECTED_MARK_UNAVAILABLE"
    if state["notional"] + state["quote"] == 0:
        return "PROJECTED_NO_EQUITY"
    # Equality is within the limit, although it normally leaves no BUY room.
    if ((context.max_base_ratio is not None and state["ratio"] > Fraction(context.max_base_ratio))
            or (context.max_base_notional is not None and state["notional"] > Fraction(context.max_base_notional))):
        return "NON_PREVENTABLE_RESTING_EXPOSURE"
    return "OK"


def constrain_projected_bid(context, state, desired, available_quote):
    """Clip one NEW BID exactly, with no capital/ID/order-store side effects.

    Prior admitted/funded BIDs are in state; resident BIDs are not added again.
    At fixed mark m, q*[m*(1-L)+L*p*(1+f)] <= L*(B*m+Q)-B*m.
    The same amount grid and actual minimum notional apply after flooring.
    """
    if not isinstance(desired, DesiredOrder) or desired.side != "BID" or desired.symbol != context.symbol:
        raise ValueError("projected constraint requires a NEW BID of the same symbol")
    status = projected_inventory_status(context, state)
    if status != "OK":
        return None, status
    constraints = context.execution_constraints
    price, requested = Fraction(Decimal(str(desired.price))), Fraction(Decimal(str(desired.quantity)))
    tick = Fraction(Decimal(str(constraints.quote_constraints.tick_size)))
    if price % tick:
        return None, "projected_inventory_invalid_price_grid"
    mark, fee = Fraction(context.mark_price), Fraction(context.maker_fee_rate)
    value, total = state["notional"], state["notional"] + state["quote"]
    # Cash cap is explicit and separate from the strategic ratio/notional caps.
    room = min(requested, Fraction(available_quote) / (price * (1 + fee)))
    if context.max_base_ratio is not None:
        limit = Fraction(context.max_base_ratio)
        room = min(room, max(Fraction(0), (limit * total - value)
                            / (mark * (1 - limit) + limit * price * (1 + fee))))
    if context.max_base_notional is not None:
        room = min(room, max(Fraction(0), Fraction(context.max_base_notional) / mark - state["base"]))
    step_decimal = Decimal(str(constraints.amount_step))
    step = Fraction(step_decimal)
    steps = max(0, room // step)
    # Construct a finite Decimal exactly; no ambient context or near-grid snap.
    sign, digits, exponent = step_decimal.as_tuple()
    coefficient = steps * int("".join(map(str, digits)))
    if not coefficient:
        return None, "projected_inventory_limit"
    quantity = Decimal((sign, tuple(map(int, str(coefficient))), exponent))
    if (Fraction(quantity) < Fraction(Decimal(str(constraints.minimum_amount)))
            or Fraction(quantity) * price < Fraction(Decimal(str(constraints.quote_constraints.minimum_order_notional)))):
        return None, "projected_inventory_below_minimum"
    from common.quantities import quantity_to_float
    if len(str(coefficient).rstrip("0")) > 15:
        raise ValueError("projected amount exceeds the existing Paper precision contract")
    accepted = replace(desired, quantity=quantity_to_float(quantity))
    return accepted, "place_required" if accepted == desired else "projected_inventory_trimmed"


def projected_inventory_report(context, planned_actions):
    """Observable interventions; absent for an unchanged plan for compatibility.

    Exact fractions are encoded as strings. No new audit event, Risk reason or
    durable schema is required: changed plans already carry original intent and
    accepted command quantities. A resident breach is reported even with no PLACE.
    """
    resident = projected_inventory_state(context)
    status = projected_inventory_status(context, resident)
    admissions, bids = [], []
    for planned in planned_actions:
        action = planned.action
        if action.action_type.value != "PLACE" or action.desired_order.side != "BID":
            continue
        accepted = next((c.desired_order for c in planned.plan.commands if c.command_type.value == "PLACE"), None)
        if accepted is not None:
            bids.append(accepted)
        admissions.append(dict(price=str(action.desired_order.price),
            proposed_quantity=str(action.desired_order.quantity),
            accepted_quantity="0" if accepted is None else str(accepted.quantity),
            action="DROP" if accepted is None else "ACCEPT" if accepted == action.desired_order else "TRIM",
            reason=planned.plan.reason))
    changed = any(a["reason"].startswith("projected_") or a["reason"] == "NON_PREVENTABLE_RESTING_EXPOSURE"
                  for a in admissions)
    if not changed and status == "OK":
        admitted = projected_inventory_state(context, bids)
        if projected_inventory_status(context, admitted) != "OK":
            raise ValueError("projected PLACE batch exceeds inventory limits")
        return None
    admitted = projected_inventory_state(context, bids)
    if ((status == "OK" and projected_inventory_status(context, admitted) != "OK")
            or (status != "OK" and bids)):
        raise ValueError("projected PLACE batch exceeds inventory limits")
    return dict(status=status, mark=None if context.mark_price is None else str(context.mark_price),
        max_base_ratio=None if context.max_base_ratio is None else str(context.max_base_ratio),
        max_base_notional=None if context.max_base_notional is None else str(context.max_base_notional),
        resident={k:None if v is None else str(v) for k,v in resident.items()},
        admitted={k:None if v is None else str(v) for k,v in admitted.items()},
        bids=admissions)
