import unittest
from decimal import Decimal

from accounting.accounting_files.accounting_engine import (
    apply_execution_result,
)
from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from oms.oms_files.execution_response import (
    ExecutionResponse,
    ExecutionResponseType,
)
from oms.oms_files.execution_response_handler import (
    ExecutionApplyResult,
    apply_execution_response,
)
from oms.oms_files.order_models import (
    FillEvent,
    OrderState,
    OrderStatus,
)
from oms.oms_files.order_store import OrderStore


D = Decimal


def make_fee_schedule() -> FeeSchedule:
    return FeeSchedule(
        maker_rate=D("0.001"),
        taker_rate=D("0.002"),
    )


def make_accounting_state() -> AccountingState:
    return AccountingState(
        symbol="BTCUSDT",
        base_quantity=D("0"),
        quote_quantity=D("1000"),
        average_cost=None,
        realized_pnl=D("0"),
        fees_paid_quote=D("0"),
    )


def make_open_order() -> OrderState:
    return OrderState(
        client_order_id="client-1",
        exchange_order_id="exchange-1",
        symbol="BTCUSDT",
        side="BID",
        price=100.0,
        original_quantity=2.0,
        filled_quantity=0.0,
        status=OrderStatus.OPEN,
        cancel_pending=False,
        created_at_ms=1000,
        updated_at_ms=1000,
    )


class TestAccountingExecutionBridge(unittest.TestCase):
    def test_new_applied_fill_updates_accounting(self):
        order = OrderState(
            client_order_id="client-1",
            exchange_order_id="exchange-1",
            symbol="BTCUSDT",
            side="BID",
            price=100.0,
            original_quantity=2.0,
            filled_quantity=1.0,
            status=OrderStatus.PARTIAL,
            cancel_pending=False,
            created_at_ms=1000,
            updated_at_ms=1100,
        )

        fill = FillEvent(
            fill_id="fill-1",
            exchange_order_id="exchange-1",
            quantity=1.0,
            price=100.0,
            exchange_timestamp_ms=1050,
        )

        execution_result = ExecutionApplyResult(
            order=order,
            processed_fill_ids=frozenset({"fill-1"}),
            applied_fill=fill,
        )

        result = apply_execution_result(
            make_accounting_state(),
            execution_result,
            make_fee_schedule(),
        )

        self.assertEqual(result.base_quantity, D("1.0"))
        self.assertEqual(result.quote_quantity, D("899.9000"))
        self.assertEqual(result.average_cost, D("100.100"))
        self.assertEqual(result.realized_pnl, D("0"))
        self.assertEqual(result.fees_paid_quote, D("0.1000"))

    def test_none_applied_fill_is_exact_accounting_noop(self):
        state = make_accounting_state()

        execution_result = ExecutionApplyResult(
            order=make_open_order(),
            processed_fill_ids=frozenset(),
            applied_fill=None,
        )

        result = apply_execution_result(
            state,
            execution_result,
            make_fee_schedule(),
        )

        self.assertIs(result, state)

    def test_duplicate_fill_is_accounted_exactly_once(self):
        store = OrderStore()
        store.add(make_open_order())

        response = ExecutionResponse(
            response_type=ExecutionResponseType.FILL_RECEIVED,
            client_order_id="client-1",
            exchange_order_id="exchange-1",
            processed_at_ms=1100,
            exchange_timestamp_ms=1050,
            fill_id="fill-1",
            fill_quantity=1.0,
            fill_price=100.0,
        )

        processed_fill_ids = frozenset()
        accounting_state = make_accounting_state()

        first_result = apply_execution_response(
            response=response,
            store=store,
            processed_fill_ids=processed_fill_ids,
        )

        self.assertIsNotNone(first_result.applied_fill)

        accounting_after_first = apply_execution_result(
            accounting_state,
            first_result,
            make_fee_schedule(),
        )

        duplicate_result = apply_execution_response(
            response=response,
            store=store,
            processed_fill_ids=first_result.processed_fill_ids,
        )

        self.assertIsNone(duplicate_result.applied_fill)

        accounting_after_duplicate = apply_execution_result(
            accounting_after_first,
            duplicate_result,
            make_fee_schedule(),
        )

        self.assertIs(accounting_after_duplicate, accounting_after_first)

        self.assertEqual(
            accounting_after_duplicate.base_quantity,
            D("1.0"),
        )
        self.assertEqual(
            accounting_after_duplicate.quote_quantity,
            D("899.9000"),
        )
        self.assertEqual(
            accounting_after_duplicate.fees_paid_quote,
            D("0.1000"),
        )
        self.assertEqual(
            accounting_after_duplicate.realized_pnl,
            D("0"),
        )


if __name__ == "__main__":
    unittest.main()