"""Pure R3.2 adapters from total Accounting inventory to Risk-owned inputs."""

from decimal import (
    Context, Decimal, DivisionByZero, Inexact, InvalidOperation, MAX_EMAX,
    MIN_EMIN, Overflow, ROUND_HALF_EVEN, Rounded, localcontext,
)

from accounting.accounting_files.accounting_models import AccountingState
from risk.risk_files.risk_models import (
    PositionInputs, Reading, SessionInputs, SignalStatus, validate_decimal,
    validate_reading,
)


def _validate_accounting_and_mark(accounting_state, mark_price):
    if not isinstance(accounting_state, AccountingState):
        raise ValueError("accounting_state must be AccountingState")
    validate_reading(mark_price, "mark_price", Decimal, nonnegative=True)
    if mark_price.status is SignalStatus.AVAILABLE and mark_price.value <= 0:
        raise ValueError("mark_price must be positive")


def build_position_inputs(
    accounting_state: AccountingState,
    mark_price: Reading[Decimal],
) -> PositionInputs:
    """Expose total inventory and preserve the validated mark Reading unchanged."""
    _validate_accounting_and_mark(accounting_state, mark_price)
    return PositionInputs(
        base_quantity=Reading.available(accounting_state.base_quantity),
        quote_quantity=Reading.available(accounting_state.quote_quantity),
        mark_price=mark_price,
    )


def compute_equity_quote(
    accounting_state: AccountingState,
    mark_price: Reading[Decimal],
) -> Reading[Decimal]:
    """Canonical equity calculation for both session-start baseline and current equity.

    An unavailable mark always yields NO_VALID_MARK, including zero base inventory.
    With a valid mark, multiplication and addition are exact: precision covers all
    operand digits and exponent alignment, and unexpected rounding raises.
    """
    _validate_accounting_and_mark(accounting_state, mark_price)
    if mark_price.status is SignalStatus.UNAVAILABLE:
        return Reading.unavailable("NO_VALID_MARK")

    base = accounting_state.base_quantity
    quote = accounting_state.quote_quantity
    mark = mark_price.value
    base_parts, quote_parts, mark_parts = base.as_tuple(), quote.as_tuple(), mark.as_tuple()
    # A product needs at most the sum of coefficient lengths. Aligning the sum
    # to its smallest exponent also needs room for a possible leading carry.
    product_digits = len(base_parts.digits) + len(mark_parts.digits)
    product_exponent = base_parts.exponent + mark_parts.exponent
    highest_adjusted = max(quote.adjusted(), product_exponent + product_digits - 1)
    lowest_exponent = min(quote_parts.exponent, product_exponent)
    precision = max(product_digits, highest_adjusted - lowest_exponent + 2)
    # Specify every Context setting: inherit neither the caller nor DefaultContext.
    # add_quantities only isolates precision, so its ambient exponent limits and
    # traps would not satisfy this adapter's context-independence contract.
    context = Context(
        prec=precision, rounding=ROUND_HALF_EVEN, Emax=MAX_EMAX, Emin=MIN_EMIN,
        capitals=1, clamp=0, flags=[],
        traps=[Inexact, Rounded, InvalidOperation, DivisionByZero, Overflow],
    )
    with localcontext(context):
        equity = quote + base * mark
    return Reading.available(equity)


def build_session_inputs(
    accounting_state: AccountingState,
    mark_price: Reading[Decimal],
    baseline_realized_pnl: Decimal,
    baseline_equity_quote: Reading[Decimal],
) -> SessionInputs:
    """Preserve explicit caller baselines and cumulative PnL, which already includes fees."""
    validate_decimal(baseline_realized_pnl, "baseline_realized_pnl")
    validate_reading(baseline_equity_quote, "baseline_equity_quote", Decimal, nonnegative=True)
    equity = compute_equity_quote(accounting_state, mark_price)
    return SessionInputs(
        baseline_realized_pnl=baseline_realized_pnl,
        realized_pnl=Reading.available(accounting_state.realized_pnl),
        baseline_equity_quote=baseline_equity_quote,
        equity_quote=equity,
    )
