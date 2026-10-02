import unittest
from decimal import Decimal

from accounting.accounting_files.accounting_engine import apply_maker_fill
from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from oms.oms_files.order_models import (
    FillEvent,
    OrderState,
    OrderStatus,
)


D = Decimal


def make_order(
    *,
    side: str,
    price: float = 100.0,
    exchange_order_id: str = "exchange-1",
) -> OrderState:
    return OrderState(
        client_order_id="client-1",
        exchange_order_id=exchange_order_id,
        symbol="BTCUSDT",
        side=side,
        price=price,
        original_quantity=10.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )


def make_fill(
    *,
    quantity: float,
    price: float = 100.0,
    exchange_order_id: str = "exchange-1",
) -> FillEvent:
    return FillEvent(
        fill_id="fill-1",
        exchange_order_id=exchange_order_id,
        quantity=quantity,
        exchange_timestamp_ms=1100,
        price=price,
    )


def make_fee_schedule(
    maker_rate: str = "0.001",
) -> FeeSchedule:
    return FeeSchedule(
        maker_rate=D(maker_rate),
        taker_rate=D("0.002"),
    )


class TestApplyMakerFill(unittest.TestCase):
    def test_bid_from_zero_inventory_updates_balances_and_average_cost(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("0"),
            quote_quantity=D("1000"),
            average_cost=None,
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        result = apply_maker_fill(
            state,
            make_order(side="BID"),
            make_fill(quantity=2.0),
            make_fee_schedule(),
        )

        self.assertEqual(result.base_quantity, D("2.0"))
        self.assertEqual(result.quote_quantity, D("799.8000"))
        self.assertEqual(result.average_cost, D("100.100"))
        self.assertEqual(result.realized_pnl, D("0"))
        self.assertEqual(result.fees_paid_quote, D("0.2000"))

    def test_bid_existing_inventory_uses_weighted_average_cost(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("1"),
            quote_quantity=D("1000"),
            average_cost=D("90"),
            realized_pnl=D("5"),
            fees_paid_quote=D("1"),
        )

        result = apply_maker_fill(
            state,
            make_order(side="BID"),
            make_fill(quantity=2.0),
            make_fee_schedule(),
        )

        expected_average_cost = (
            D("1") * D("90")
            + D("2.0") * D("100.0")
            + D("0.2000")
        ) / D("3.0")

        self.assertEqual(result.base_quantity, D("3.0"))
        self.assertEqual(result.quote_quantity, D("799.8000"))
        self.assertEqual(result.average_cost, expected_average_cost)
        self.assertEqual(result.realized_pnl, D("5"))
        self.assertEqual(result.fees_paid_quote, D("1.2000"))

    def test_bid_rejects_insufficient_quote_balance_including_fee(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("0"),
            quote_quantity=D("200"),
            average_cost=None,
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        with self.assertRaisesRegex(
            ValueError,
            "insufficient quote balance",
        ):
            apply_maker_fill(
                state,
                make_order(side="BID"),
                make_fill(quantity=2.0),
                make_fee_schedule(),
            )

    def test_partial_ask_realizes_profit_and_keeps_average_cost(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("2"),
            quote_quantity=D("100"),
            average_cost=D("90"),
            realized_pnl=D("5"),
            fees_paid_quote=D("1"),
        )

        result = apply_maker_fill(
            state,
            make_order(side="ASK"),
            make_fill(quantity=1.0),
            make_fee_schedule(),
        )

        self.assertEqual(result.base_quantity, D("1.0"))
        self.assertEqual(result.quote_quantity, D("199.9000"))
        self.assertEqual(result.average_cost, D("90"))
        self.assertEqual(result.realized_pnl, D("14.9000"))
        self.assertEqual(result.fees_paid_quote, D("1.1000"))

    def test_full_ask_clears_average_cost(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("1"),
            quote_quantity=D("100"),
            average_cost=D("90"),
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        result = apply_maker_fill(
            state,
            make_order(side="ASK"),
            make_fill(quantity=1.0),
            make_fee_schedule(),
        )

        self.assertEqual(result.base_quantity, D("0.0"))
        self.assertEqual(result.quote_quantity, D("199.9000"))
        self.assertIsNone(result.average_cost)
        self.assertEqual(result.realized_pnl, D("9.9000"))
        self.assertEqual(result.fees_paid_quote, D("0.1000"))

    def test_ask_can_realize_negative_pnl(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("1"),
            quote_quantity=D("100"),
            average_cost=D("110"),
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        result = apply_maker_fill(
            state,
            make_order(side="ASK"),
            make_fill(quantity=1.0),
            make_fee_schedule(),
        )

        self.assertEqual(result.realized_pnl, D("-10.1000"))

    def test_ask_rejects_insufficient_base_balance(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("0.5"),
            quote_quantity=D("100"),
            average_cost=D("90"),
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        with self.assertRaisesRegex(
            ValueError,
            "insufficient base balance",
        ):
            apply_maker_fill(
                state,
                make_order(side="ASK"),
                make_fill(quantity=1.0),
                make_fee_schedule(),
            )

    def test_accounting_uses_fill_price_not_order_limit_price(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("0"),
            quote_quantity=D("1000"),
            average_cost=None,
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        result = apply_maker_fill(
            state,
            make_order(side="BID", price=105.0),
            make_fill(quantity=1.0, price=100.0),
            make_fee_schedule("0"),
        )

        self.assertEqual(result.base_quantity, D("1.0"))
        self.assertEqual(result.quote_quantity, D("900.00"))
        self.assertEqual(result.average_cost, D("100.0"))

    def test_rejects_symbol_mismatch(self):
        state = AccountingState(
            symbol="ETHUSDT",
            base_quantity=D("0"),
            quote_quantity=D("1000"),
            average_cost=None,
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        with self.assertRaisesRegex(
            ValueError,
            "symbol",
        ):
            apply_maker_fill(
                state,
                make_order(side="BID"),
                make_fill(quantity=1.0),
                make_fee_schedule(),
            )

    def test_rejects_exchange_order_id_mismatch(self):
        state = AccountingState(
            symbol="BTCUSDT",
            base_quantity=D("0"),
            quote_quantity=D("1000"),
            average_cost=None,
            realized_pnl=D("0"),
            fees_paid_quote=D("0"),
        )

        with self.assertRaisesRegex(
            ValueError,
            "exchange_order_id",
        ):
            apply_maker_fill(
                state,
                make_order(
                    side="BID",
                    exchange_order_id="exchange-1",
                ),
                make_fill(
                    quantity=1.0,
                    exchange_order_id="exchange-2",
                ),
                make_fee_schedule(),
            )


if __name__ == "__main__":
    unittest.main()