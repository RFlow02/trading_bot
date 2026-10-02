"""Exact quantity arithmetic shared by the OMS and PaperExchange."""

from decimal import Decimal, localcontext
import math
from common.numbers import is_finite_number


def to_decimal(value: float) -> Decimal:
    """Exact decimal view of a float quantity (Decimal(str(x)))."""
    return Decimal(str(value))


def add_quantities(left: Decimal, right: Decimal) -> Decimal:
    """Add without losing small lots to the default Decimal context precision."""
    precision = max(left.adjusted(), right.adjusted()) - min(
        left.as_tuple().exponent, right.as_tuple().exponent
    ) + 2
    with localcontext() as context:
        context.prec = max(28, precision)
        return left + right


def quantity_to_float(quantity: Decimal) -> float:
    """Reject a quantity that the public float contract cannot preserve exactly."""
    value = float(quantity)
    if not is_finite_number(value) or to_decimal(value) != quantity:
        raise ValueError("quantity cannot be represented exactly by the float contract")
    return value


def quantity_to_float_down(quantity: Decimal) -> float:
    """Conservative capacity in the public Decimal(str(float)) quantity contract.

    Round down by one representable float when the normal conversion overshoots;
    underflow to zero is safe, overflow is rejected. No economic tolerance.
    """
    if not isinstance(quantity, Decimal) or not quantity.is_finite() or quantity < 0:
        raise ValueError("capacity must be a finite nonnegative Decimal")
    value = float(quantity)
    if not is_finite_number(value):
        raise ValueError("capacity cannot be represented by a finite float")
    if to_decimal(value) > quantity:
        value = math.nextafter(value, 0.0)
    return value


def fill_completes(new_filled: Decimal, original_quantity: float) -> bool:
    """Completion requires the exact economic quantity, without any tolerance."""
    return new_filled >= to_decimal(original_quantity)
