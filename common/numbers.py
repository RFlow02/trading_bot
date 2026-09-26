"""Shared numeric validation."""

import math


def is_finite_number(value: object) -> bool:
    """Accept built-in int/float values, excluding bool and unrepresentable integers."""
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False
