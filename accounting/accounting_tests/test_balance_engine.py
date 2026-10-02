from decimal import Decimal

import pytest

from accounting.accounting_files.accounting_models import (
    AccountingState,
    FeeSchedule,
)
from accounting.accounting_files.balance_engine import (
    AvailableBalanceState,
    calculate_available_balance,
    calculate_order_reservation,
    calculate_total_reservations,
)

from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)


D = Decimal


def make_fee_schedule(
    maker_rate: str = "0.001",
) -> FeeSchedule:
    return FeeSchedule(
        maker_rate=D(maker_rate),
        taker_rate=D("0.002"),
    )


def make_order(
    *,
    side: str,
    original_quantity: float,
    filled_quantity: float = 0.0,
    price: float = 100.0,
    status: OrderStatus = OrderStatus.OPEN,
    cancel_pending: bool = False,
    symbol: str = "BTC/USDT",
    client_order_id: str = "client-1",
) -> OrderState:
    if status in (
        OrderStatus.PENDING_NEW,
        OrderStatus.REJECTED,
    ):
        exchange_order_id = None
    else:
        exchange_order_id = f"exchange-{client_order_id}"

    return OrderState(
        client_order_id=client_order_id,
        exchange_order_id=exchange_order_id,
        symbol=symbol,
        side=side,
        price=price,
        original_quantity=original_quantity,
        filled_quantity=filled_quantity,
        status=status,
        cancel_pending=cancel_pending,
        created_at_ms=1000,
        updated_at_ms=1000,
    )


def make_accounting_state(
    *,
    base_quantity: str = "2",
    quote_quantity: str = "1000",
    average_cost: str | None = "90",
) -> AccountingState:
    return AccountingState(
        symbol="BTC/USDT",
        base_quantity=D(base_quantity),
        quote_quantity=D(quote_quantity),
        average_cost=(
            None
            if average_cost is None
            else D(average_cost)
        ),
        realized_pnl=D("0"),
        fees_paid_quote=D("0"),
    )


def test_available_balance_state_accepts_valid_decimals():
    state = AvailableBalanceState(
        symbol="BTC/USDT",
        base_quantity=D("1.5"),
        quote_quantity=D("500"),
    )

    assert state.base_quantity == D("1.5")
    assert state.quote_quantity == D("500")


def test_available_balance_state_rejects_invalid_symbol():
    for symbol in (
        "",
        " BTC/USDT",
        "BTC/USDT ",
    ):
        with pytest.raises(ValueError, match="symbol"):
            AvailableBalanceState(
                symbol=symbol,
                base_quantity=D("0"),
                quote_quantity=D("0"),
            )


def test_available_balance_state_rejects_invalid_quantities():
    invalid_cases = (
        ("base_quantity", 1.0),
        ("quote_quantity", 1.0),
        ("base_quantity", D("NaN")),
        ("quote_quantity", D("Infinity")),
        ("base_quantity", D("-Infinity")),
        ("base_quantity", D("-1")),
        ("quote_quantity", D("-1")),
    )

    for field, value in invalid_cases:
        values = {
            "symbol": "BTC/USDT",
            "base_quantity": D("1"),
            "quote_quantity": D("100"),
        }

        values[field] = value

        with pytest.raises(ValueError):
            AvailableBalanceState(**values)


def test_bid_reservation_includes_maker_fee():
    order = make_order(
        side="BID",
        original_quantity=2.0,
    )

    reserved_base, reserved_quote = calculate_order_reservation(
        order,
        make_fee_schedule(),
    )

    assert reserved_base == D("0")
    assert reserved_quote == D("200.20")


def test_ask_reservation_uses_only_remaining_base():
    order = make_order(
        side="ASK",
        original_quantity=1.0,
        filled_quantity=0.4,
        status=OrderStatus.PARTIAL,
    )

    reserved_base, reserved_quote = calculate_order_reservation(
        order,
        make_fee_schedule(),
    )

    assert reserved_base == D("0.6")
    assert reserved_quote == D("0")


def test_partial_bid_reserves_only_remaining_quantity():
    order = make_order(
        side="BID",
        original_quantity=2.0,
        filled_quantity=0.5,
        status=OrderStatus.PARTIAL,
    )

    reserved_base, reserved_quote = calculate_order_reservation(
        order,
        make_fee_schedule(),
    )

    assert reserved_base == D("0")
    assert reserved_quote == D("150.15")


def test_cancel_pending_order_still_reserves_balance():
    order = make_order(
        side="BID",
        original_quantity=1.0,
        status=OrderStatus.OPEN,
        cancel_pending=True,
    )

    reserved_base, reserved_quote = calculate_order_reservation(
        order,
        make_fee_schedule(),
    )

    assert reserved_base == D("0")
    assert reserved_quote == D("100.10")


def test_non_active_orders_cannot_reserve_balance():
    non_active_orders = (
        make_order(
            side="BID",
            original_quantity=1.0,
            filled_quantity=1.0,
            status=OrderStatus.FILLED,
            client_order_id="filled",
        ),
        make_order(
            side="ASK",
            original_quantity=1.0,
            filled_quantity=0.4,
            status=OrderStatus.CANCELLED,
            client_order_id="cancelled",
        ),
        make_order(
            side="BID",
            original_quantity=1.0,
            filled_quantity=0.0,
            status=OrderStatus.REJECTED,
            client_order_id="rejected",
        ),
    )

    for order in non_active_orders:
        with pytest.raises(
            ValueError,
            match="only active orders",
        ):
            calculate_order_reservation(
                order,
                make_fee_schedule(),
            )


def test_total_reservations_aggregate_bid_and_ask():
    orders = (
        make_order(
            side="BID",
            original_quantity=2.0,
            client_order_id="bid-1",
        ),
        make_order(
            side="ASK",
            original_quantity=0.5,
            client_order_id="ask-1",
        ),
    )

    reserved_base, reserved_quote = calculate_total_reservations(
        orders,
        make_fee_schedule(),
    )

    assert reserved_base == D("0.5")
    assert reserved_quote == D("200.20")


def test_empty_order_set_has_zero_reservations():
    reserved_base, reserved_quote = calculate_total_reservations(
        (),
        make_fee_schedule(),
    )

    assert reserved_base == D("0")
    assert reserved_quote == D("0")


def test_total_reservations_requires_tuple():
    with pytest.raises(
        ValueError,
        match="orders must be a tuple",
    ):
        calculate_total_reservations(
            [],
            make_fee_schedule(),
        )


def test_total_reservations_validates_fee_schedule_when_empty():
    with pytest.raises(
        ValueError,
        match="fee_schedule",
    ):
        calculate_total_reservations(
            (),
            None,
        )


def test_available_balance_subtracts_active_reservations():
    state = make_accounting_state()

    orders = (
        make_order(
            side="BID",
            original_quantity=2.0,
            client_order_id="bid-1",
        ),
        make_order(
            side="ASK",
            original_quantity=0.5,
            client_order_id="ask-1",
        ),
    )

    result = calculate_available_balance(
        state,
        orders,
        make_fee_schedule(),
    )

    assert result.symbol == "BTC/USDT"
    assert result.base_quantity == D("1.5")
    assert result.quote_quantity == D("799.80")


def test_available_balance_rejects_quote_oversubscription():
    state = make_accounting_state(
        base_quantity="0",
        quote_quantity="200",
        average_cost=None,
    )

    orders = (
        make_order(
            side="BID",
            original_quantity=2.0,
        ),
    )

    with pytest.raises(
        ValueError,
        match="reserved quote exceeds",
    ):
        calculate_available_balance(
            state,
            orders,
            make_fee_schedule(),
        )


def test_available_balance_rejects_base_oversubscription():
    state = make_accounting_state(
        base_quantity="0.4",
        quote_quantity="1000",
        average_cost="90",
    )

    orders = (
        make_order(
            side="ASK",
            original_quantity=0.5,
        ),
    )

    with pytest.raises(
        ValueError,
        match="reserved base exceeds",
    ):
        calculate_available_balance(
            state,
            orders,
            make_fee_schedule(),
        )


def test_available_balance_rejects_symbol_mismatch():
    state = make_accounting_state()

    orders = (
        make_order(
            side="BID",
            original_quantity=1.0,
            symbol="ETH/USDT",
        ),
    )

    with pytest.raises(
        ValueError,
        match="symbol",
    ):
        calculate_available_balance(
            state,
            orders,
            make_fee_schedule(),
        )


def test_pending_new_order_reserves_balance():
    order = make_order(
        side="BID",
        original_quantity=1.0,
        status=OrderStatus.PENDING_NEW,
    )

    reserved_base, reserved_quote = calculate_order_reservation(
        order,
        make_fee_schedule(),
    )

    assert reserved_base == D("0")
    assert reserved_quote == D("100.10")