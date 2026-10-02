from decimal import Decimal

import pytest

from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)


def test_fee_schedule_accepts_zero_and_positive_rates():
    zero_fee = FeeSchedule(
        maker_rate=Decimal("0"),
        taker_rate=Decimal("0"),
    )

    normal_fee = FeeSchedule(
        maker_rate=Decimal("0.0002"),
        taker_rate=Decimal("0.001"),
    )

    assert zero_fee.maker_rate == Decimal("0")
    assert normal_fee.taker_rate == Decimal("0.001")


def test_fee_schedule_rejects_negative_rates():
    for maker, taker in (
        (Decimal("-0.0001"), Decimal("0")),
        (Decimal("0"), Decimal("-0.0001")),
    ):
        try:
            FeeSchedule(
                maker_rate=maker,
                taker_rate=taker,
            )
        except ValueError:
            continue

        raise AssertionError(
            "negative fee rate must be rejected"
        )


def test_fee_schedule_requires_decimal_values():
    for maker, taker in (
        (0.0, Decimal("0")),
        (Decimal("0"), 0.0),
        ("0", Decimal("0")),
    ):
        try:
            FeeSchedule(
                maker_rate=maker,
                taker_rate=taker,
            )
        except ValueError:
            continue

        raise AssertionError(
            "fee rates must use Decimal"
        )


def test_empty_accounting_state_is_valid():
    state = AccountingState(
        symbol="BTC/USDT",
        base_quantity=Decimal("0"),
        quote_quantity=Decimal("1000"),
        average_cost=None,
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )

    assert state.base_quantity == Decimal("0")
    assert state.quote_quantity == Decimal("1000")
    assert state.average_cost is None


def test_existing_base_inventory_requires_explicit_average_cost():
    state = AccountingState(
        symbol="BTC/USDT",
        base_quantity=Decimal("1.5"),
        quote_quantity=Decimal("500"),
        average_cost=Decimal("100"),
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )

    assert state.base_quantity == Decimal("1.5")
    assert state.average_cost == Decimal("100")


def test_positive_base_without_average_cost_is_rejected():
    try:
        AccountingState(
            symbol="BTC/USDT",
            base_quantity=Decimal("1"),
            quote_quantity=Decimal("1000"),
            average_cost=None,
            realized_pnl=Decimal("0"),
            fees_paid_quote=Decimal("0"),
        )
    except ValueError:
        return

    raise AssertionError(
        "positive base inventory requires average_cost"
    )


def test_zero_base_with_average_cost_is_rejected():
    try:
        AccountingState(
            symbol="BTC/USDT",
            base_quantity=Decimal("0"),
            quote_quantity=Decimal("1000"),
            average_cost=Decimal("100"),
            realized_pnl=Decimal("0"),
            fees_paid_quote=Decimal("0"),
        )
    except ValueError:
        return

    raise AssertionError(
        "zero base inventory must not retain average_cost"
    )


def test_negative_realized_pnl_is_valid():
    state = AccountingState(
        symbol="BTC/USDT",
        base_quantity=Decimal("0"),
        quote_quantity=Decimal("900"),
        average_cost=None,
        realized_pnl=Decimal("-100"),
        fees_paid_quote=Decimal("1"),
    )

    assert state.realized_pnl == Decimal("-100")


def test_negative_balances_and_fees_are_rejected():
    invalid_cases = (
        {
            "base_quantity": Decimal("-1"),
            "quote_quantity": Decimal("1000"),
            "average_cost": None,
            "fees_paid_quote": Decimal("0"),
        },
        {
            "base_quantity": Decimal("0"),
            "quote_quantity": Decimal("-1"),
            "average_cost": None,
            "fees_paid_quote": Decimal("0"),
        },
        {
            "base_quantity": Decimal("0"),
            "quote_quantity": Decimal("1000"),
            "average_cost": None,
            "fees_paid_quote": Decimal("-1"),
        },
    )

    for case in invalid_cases:
        try:
            AccountingState(
                symbol="BTC/USDT",
                realized_pnl=Decimal("0"),
                **case,
            )
        except ValueError:
            continue

        raise AssertionError(
            f"invalid accounting state accepted: {case}"
        )


def test_accounting_state_rejects_non_finite_decimals():
    valid_fields = {
        "symbol": "BTC/USDT",
        "base_quantity": Decimal("1"),
        "quote_quantity": Decimal("1000"),
        "average_cost": Decimal("100"),
        "realized_pnl": Decimal("0"),
        "fees_paid_quote": Decimal("0"),
    }
    for field in (
        "base_quantity", "quote_quantity", "average_cost",
        "realized_pnl", "fees_paid_quote",
    ):
        for value in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
            with pytest.raises(ValueError, match=f"{field} must be finite"):
                AccountingState(**{**valid_fields, field: value})


def test_fee_schedule_rejects_non_finite_maker_rate():
    for value in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(ValueError, match="maker_rate must be finite"):
            FeeSchedule(maker_rate=value, taker_rate=Decimal("0"))


def test_fee_schedule_rejects_non_finite_taker_rate():
    for value in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(ValueError, match="taker_rate must be finite"):
            FeeSchedule(maker_rate=Decimal("0"), taker_rate=value)
