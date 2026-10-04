"""Independent passive-fill cash/quantity evidence; no Accounting engine calls."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from common.numbers import is_finite_number
from common.quantities import add_quantities, to_decimal
from research.research_files.simulation_observations import SimulationFillObservation


@dataclass(frozen=True)
class BalanceReconciliationResult:
    expected_base_quantity: Decimal
    actual_base_quantity: Decimal
    expected_quote_quantity: Decimal
    actual_quote_quantity: Decimal
    expected_fees_paid_quote: Decimal
    actual_fees_paid_quote: Decimal
    matches: bool


def _exact_product(*values: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = max(context.prec, sum(len(v.as_tuple().digits) for v in values))
        result = Decimal("1")
        for value in values:
            result *= value
        return result


def reconcile_simulation_balances(
    initial_state: AccountingState,
    fills: tuple[SimulationFillObservation, ...],
    fee_schedule: FeeSchedule,
    final_state: AccountingState,
) -> BalanceReconciliationResult:
    """Rebuild base, cash and cumulative fees using only initial state and fills.

    BID buys base and spends notional plus maker fee. ASK sells base and receives
    notional less maker fee. All current Paper fills are passive maker fills.
    Products/sums preserve Decimal precision, with exact equality and no tolerance.
    Existing initial cumulative fees are retained. Final state is used only as
    the comparison target, never as a reconstruction input. This deliberately
    does not reconstruct average cost or realized P&L, or correct domain state.
    Input fills must be the ordered applied-fill observations, not proxy trades.
    """
    if not isinstance(initial_state, AccountingState) or not isinstance(final_state, AccountingState):
        raise ValueError("initial and final states must be AccountingState values")
    if not isinstance(fee_schedule, FeeSchedule):
        raise ValueError("fee_schedule must be a FeeSchedule")
    if initial_state.symbol != final_state.symbol:
        raise ValueError("initial and final accounting symbols must match")
    if type(fills) is not tuple:
        raise ValueError("fills must be a tuple of applied fill observations")
    base, quote, fees = initial_state.base_quantity, initial_state.quote_quantity, initial_state.fees_paid_quote
    seen = set()
    previous_sequence = 0
    for fill in fills:
        if not isinstance(fill, SimulationFillObservation):
            raise ValueError("fills must contain SimulationFillObservation values")
        if fill.symbol != initial_state.symbol or fill.side not in ("BID", "ASK"):
            raise ValueError("applied fill symbol/side must match the accounting contract")
        if not isinstance(fill.fill_id, str) or not fill.fill_id.strip() or fill.fill_id in seen:
            raise ValueError("applied fill ids must be non-empty and unique")
        if type(fill.sequence) is not int or fill.sequence < 1 or fill.sequence < previous_sequence:
            raise ValueError("applied fill sequences must be positive and non-decreasing")
        for value in (fill.fill_price, fill.fill_quantity):
            if not is_finite_number(value) or value <= 0:
                raise ValueError("applied fill prices/quantities must be finite and positive")
        quantity, price = to_decimal(fill.fill_quantity), to_decimal(fill.fill_price)
        notional = _exact_product(quantity, price)
        fee = _exact_product(notional, fee_schedule.maker_rate)
        if fill.side == "BID":
            base = add_quantities(base, quantity)
            quote = add_quantities(quote, notional.copy_negate())
        else:
            base = add_quantities(base, quantity.copy_negate())
            quote = add_quantities(quote, notional)
        quote = add_quantities(quote, fee.copy_negate())
        fees = add_quantities(fees, fee)
        seen.add(fill.fill_id)
        previous_sequence = fill.sequence
    return BalanceReconciliationResult(
        base, final_state.base_quantity, quote, final_state.quote_quantity,
        fees, final_state.fees_paid_quote,
        base == final_state.base_quantity and quote == final_state.quote_quantity and fees == final_state.fees_paid_quote,
    )
