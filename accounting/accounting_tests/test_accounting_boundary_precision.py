"""Accepted finite amounts must not lose cash, base lots or fees to context rounding."""

from decimal import Decimal, localcontext

from accounting.accounting_files.accounting_engine import apply_maker_fill
from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from accounting.accounting_files.balance_engine import calculate_available_balance, calculate_order_reservation
from oms.oms_files.order_models import FillEvent, OrderState, OrderStatus

D = Decimal
FEES = FeeSchedule(D("0.001"), D("0.002"))


def _order(side, quantity=1.0, price=100.0, filled=0.0):
    return OrderState("precision", "exchange-precision", "X/USDT", side, price, quantity, filled,
                      OrderStatus.PARTIAL if filled else OrderStatus.OPEN, False, 0, 0)


def test_bid_preserves_exact_cash_base_fee_and_notional_at_wide_scales():
    for base, quantity, price in ((D("0"), 1.0, 100.0), (D("1e30"), 1.0, 100.0),
                                  (D("0"), 99999999.9999999, 99999999.9999999)):
        state = AccountingState("X/USDT", base, D("1e30"), D("90") if base else None, D("0"), D("1e30"))
        with localcontext() as context:
            context.prec = 80
            notional = D(str(quantity)) * D(str(price))
            fee = notional * FEES.maker_rate
            expected = (base + D(str(quantity)), state.quote_quantity - notional - fee, state.fees_paid_quote + fee)
        with localcontext() as context:
            context.prec = 28
            result = apply_maker_fill(state, _order("BID", quantity, price),
                                      FillEvent("fill", "exchange-precision", quantity, 1, price), FEES)
        assert (result.base_quantity, result.quote_quantity, result.fees_paid_quote) == expected


def test_ask_preserves_exact_cash_realized_pnl_and_fee_at_wide_scales():
    state = AccountingState("X/USDT", D("2"), D("1e30"), D("90"), D("1e30"), D("1e30"))
    with localcontext() as context:
        context.prec = 80
        expected = (D("1"), state.quote_quantity + D("99.9"), state.realized_pnl + D("9.9"), state.fees_paid_quote + D("0.1"))
    with localcontext() as context:
        context.prec = 28
        result = apply_maker_fill(state, _order("ASK"), FillEvent("fill", "exchange-precision", 1.0, 1, 100.0), FEES)
    assert (result.base_quantity, result.quote_quantity, result.realized_pnl, result.fees_paid_quote) == expected


def test_reservations_and_available_balance_preserve_small_residual_terms():
    state = AccountingState("X/USDT", D("1e35"), D("1e35"), D("90"), D("0"), D("0"))
    bid, ask = _order("BID", 1e30, 1.0, 1.0), _order("ASK", 1e30, 1.0, 1.0)
    with localcontext() as context:
        context.prec = 80
        remaining = D("1e30") - D("1")
        quote_reserved = remaining * D("1.001")
        expected_base = state.base_quantity - remaining
        expected_quote = state.quote_quantity - quote_reserved
    with localcontext() as context:
        context.prec = 28
        assert calculate_order_reservation(bid, FEES) == (D("0"), quote_reserved)
        assert calculate_order_reservation(ask, FEES) == (remaining, D("0"))
        available = calculate_available_balance(state, (bid, ask), FEES)
    assert (available.base_quantity, available.quote_quantity) == (expected_base, expected_quote)
