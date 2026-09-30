"""Quantity rules shared by the OMS and the PaperExchange.

Both sides must agree on when an order is complete, otherwise the simulated
venue says FILLED while the OMS stays PARTIAL (or crashes on its invariants).
"""

from decimal import Decimal


def to_decimal(value: float) -> Decimal:
    """Exact decimal view of a float quantity (Decimal(str(x)))."""
    return Decimal(str(value))


def fill_completes(new_filled: Decimal, original_quantity: float) -> bool:
    """True when the cumulative fill completes the order.

    Complete when the exact Decimal sum reaches the original quantity, or when
    its float, the value both sides store and exchange, already equals it:
    long decimals such as 0.12345678901234568 + 0.8765432109876543 sum to
    0.99999999999999998 in Decimal but to 1.0 as a float.
    """
    return new_filled >= to_decimal(original_quantity) or float(new_filled) >= original_quantity
