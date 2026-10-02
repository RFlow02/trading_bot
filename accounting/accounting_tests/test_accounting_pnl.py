import unittest
from decimal import Decimal

from accounting.accounting_files.accounting_engine import (
    calculate_total_pnl,
    calculate_unrealized_pnl,
)
from accounting.accounting_files.accounting_models import AccountingState


D = Decimal


def make_state(
    *,
    base_quantity: str = "2",
    quote_quantity: str = "1000",
    average_cost: str | None = "90",
    realized_pnl: str = "0",
    fees_paid_quote: str = "0",
) -> AccountingState:
    return AccountingState(
        symbol="BTCUSDT",
        base_quantity=D(base_quantity),
        quote_quantity=D(quote_quantity),
        average_cost=(
            None
            if average_cost is None
            else D(average_cost)
        ),
        realized_pnl=D(realized_pnl),
        fees_paid_quote=D(fees_paid_quote),
    )


class TestAccountingPnl(unittest.TestCase):
    def test_zero_inventory_has_zero_unrealized_pnl(self):
        state = make_state(
            base_quantity="0",
            average_cost=None,
        )

        result = calculate_unrealized_pnl(
            state,
            D("100"),
        )

        self.assertEqual(result, D("0"))

    def test_unrealized_pnl_is_positive_above_average_cost(self):
        state = make_state(
            base_quantity="2",
            average_cost="90",
        )

        result = calculate_unrealized_pnl(
            state,
            D("100"),
        )

        self.assertEqual(result, D("20"))

    def test_unrealized_pnl_is_negative_below_average_cost(self):
        state = make_state(
            base_quantity="2",
            average_cost="90",
        )

        result = calculate_unrealized_pnl(
            state,
            D("80"),
        )

        self.assertEqual(result, D("-20"))

    def test_unrealized_pnl_is_zero_at_average_cost(self):
        state = make_state(
            base_quantity="2",
            average_cost="90",
        )

        result = calculate_unrealized_pnl(
            state,
            D("90"),
        )

        self.assertEqual(result, D("0"))

    def test_total_pnl_combines_realized_and_unrealized(self):
        state = make_state(
            base_quantity="2",
            average_cost="90",
            realized_pnl="5",
        )

        result = calculate_total_pnl(
            state,
            D("100"),
        )

        self.assertEqual(result, D("25"))

    def test_total_pnl_equals_realized_when_inventory_is_zero(self):
        state = make_state(
            base_quantity="0",
            average_cost=None,
            realized_pnl="12.50",
        )

        result = calculate_total_pnl(
            state,
            D("100"),
        )

        self.assertEqual(result, D("12.50"))

    def test_unrealized_pnl_rejects_non_decimal_mark_price(self):
        state = make_state()

        with self.assertRaisesRegex(
            ValueError,
            "mark_price must be a Decimal",
        ):
            calculate_unrealized_pnl(
                state,
                100.0,
            )

    def test_unrealized_pnl_rejects_non_finite_mark_price(self):
        state = make_state()

        for mark_price in (
            D("NaN"),
            D("Infinity"),
            D("-Infinity"),
        ):
            with self.subTest(mark_price=mark_price):
                with self.assertRaisesRegex(
                    ValueError,
                    "mark_price must be finite",
                ):
                    calculate_unrealized_pnl(
                        state,
                        mark_price,
                    )

    def test_unrealized_pnl_rejects_non_positive_mark_price(self):
        state = make_state()

        for mark_price in (
            D("0"),
            D("-1"),
        ):
            with self.subTest(mark_price=mark_price):
                with self.assertRaisesRegex(
                    ValueError,
                    "mark_price must be positive",
                ):
                    calculate_unrealized_pnl(
                        state,
                        mark_price,
                    )


if __name__ == "__main__":
    unittest.main()