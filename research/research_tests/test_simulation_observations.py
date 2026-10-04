from decimal import Decimal
from types import SimpleNamespace

import pytest

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files.paper_simulation_runner import (
    PaperSimulationResult,
    PaperSimulationStep,
)
from market_data.market_files.market_state import MarketState
from oms.oms_files.action_planner import CommandType
from research.research_files.simulation_observations import (
    extract_simulation_observations,
)


def test_extracts_step_fill_and_placed_order_observations():
    market_state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=5000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=5000,
        depth_timestamp_ms=1000,
        depth_received_ms=5000,
        trade_timestamp_ms=1000,
        trade_received_ms=5000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=2.0,
        ask_quantity=2.0,
        bid_depth=10.0,
        ask_depth=10.0,
        buy_volume_5s=5.0,
        sell_volume_5s=4.0,
    )

    step = PaperSimulationStep(
        market_state=market_state,
        market_events=(),
        decision_id="decision-1",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5100,
        target_exchange_ms=1100,
    )

    accounting_state = AccountingState(
        symbol="BTC/USDT",
        base_quantity=Decimal("0.4"),
        quote_quantity=Decimal("960"),
        average_cost=Decimal("100"),
        realized_pnl=Decimal("1.25"),
        fees_paid_quote=Decimal("0.05"),
    )

    quote_decision = SimpleNamespace(
        bids=(
            SimpleNamespace(price=99.95),
        ),
        asks=(
            SimpleNamespace(price=100.05),
        ),
    )

    placed_order = SimpleNamespace(
        client_order_id="order-place",
        symbol="BTC/USDT",
        side="BID",
        price=99.95,
        original_quantity=0.4,
        created_at_ms=5000,
    )

    cancelled_order = SimpleNamespace(
        client_order_id="order-cancel",
        symbol="BTC/USDT",
        side="ASK",
        price=100.05,
        original_quantity=0.3,
        created_at_ms=4900,
    )

    place_prepared_command = SimpleNamespace(
        command=SimpleNamespace(
            command_type=CommandType.PLACE,
        ),
        order=placed_order,
    )

    cancel_prepared_command = SimpleNamespace(
        command=SimpleNamespace(
            command_type=CommandType.CANCEL,
        ),
        order=cancelled_order,
    )

    response = SimpleNamespace(
        client_order_id="order-place",
        processed_at_ms=5100,
    )

    applied_fill = SimpleNamespace(
        fill_id="fill-1",
        price=99.95,
        quantity=0.4,
        exchange_timestamp_ms=1050,
    )

    filled_order = SimpleNamespace(
        symbol="BTC/USDT",
        side="BID",
    )

    apply_result = SimpleNamespace(
        applied_fill=applied_fill,
        order=filled_order,
    )

    decision_result = SimpleNamespace(
        quote_decision=quote_decision,
        oms_result=SimpleNamespace(
            prepared_commands=(
                place_prepared_command,
                cancel_prepared_command,
            ),
        ),
    )

    feedback_result = SimpleNamespace(
        accounting_state=accounting_state,
        remapped_responses=(response,),
        apply_results=(apply_result,),
    )

    step_result = SimpleNamespace(
        decision_result=decision_result,
        feedback_result=feedback_result,
    )

    result = PaperSimulationResult(
        step_results=(step_result,),
        final_accounting_state=accounting_state,
        final_processed_fill_ids=frozenset({"fill-1"}),
    )

    observations = extract_simulation_observations(
        steps=(step,),
        result=result,
    )

    assert len(observations.steps) == 1
    assert len(observations.fills) == 1
    assert len(observations.placed_orders) == 1

    step_observation = observations.steps[0]

    assert step_observation.sequence == 1
    assert step_observation.decision_id == "decision-1"
    assert step_observation.symbol == "BTC/USDT"

    assert step_observation.decision_processed_at_ms == 5000
    assert step_observation.feedback_processed_at_ms == 5100
    assert step_observation.target_exchange_ms == 1100
    assert step_observation.ticker_timestamp_ms == 1000

    assert step_observation.best_bid == 99.95
    assert step_observation.best_ask == 100.05

    assert step_observation.quote_bid_prices == (99.95,)
    assert step_observation.quote_ask_prices == (100.05,)

    assert step_observation.base_quantity == Decimal("0.4")
    assert step_observation.quote_quantity == Decimal("960")
    assert step_observation.average_cost == Decimal("100")
    assert step_observation.realized_pnl == Decimal("1.25")
    assert step_observation.fees_paid_quote == Decimal("0.05")

    fill_observation = observations.fills[0]

    assert fill_observation.sequence == 1
    assert fill_observation.fill_id == "fill-1"
    assert fill_observation.client_order_id == "order-place"
    assert fill_observation.symbol == "BTC/USDT"
    assert fill_observation.side == "BID"

    assert fill_observation.fill_price == 99.95
    assert fill_observation.fill_quantity == 0.4
    assert fill_observation.exchange_timestamp_ms == 1050
    assert fill_observation.processed_at_ms == 5100

    order_observation = observations.placed_orders[0]

    assert order_observation.sequence == 1
    assert order_observation.client_order_id == "order-place"
    assert order_observation.symbol == "BTC/USDT"
    assert order_observation.side == "BID"
    assert order_observation.price == 99.95
    assert order_observation.original_quantity == 0.4
    assert order_observation.created_at_ms == 5000


def test_observation_extraction_rejects_divergent_response_and_apply_lengths():
    market_state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=5000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=5000,
        depth_timestamp_ms=1000,
        depth_received_ms=5000,
        trade_timestamp_ms=1000,
        trade_received_ms=5000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=2.0,
        ask_quantity=2.0,
        bid_depth=10.0,
        ask_depth=10.0,
        buy_volume_5s=5.0,
        sell_volume_5s=4.0,
    )
    step = PaperSimulationStep(
        market_state=market_state,
        market_events=(),
        decision_id="strict-observations",
        decision_processed_at_ms=5000,
        feedback_processed_at_ms=5100,
        target_exchange_ms=1100,
    )
    state = AccountingState(
        symbol="BTC/USDT", base_quantity=Decimal("0"), quote_quantity=Decimal("1000"),
        average_cost=None, realized_pnl=Decimal("0"), fees_paid_quote=Decimal("0"),
    )
    response = SimpleNamespace(client_order_id="ack-order", processed_at_ms=5100)
    apply_result = SimpleNamespace(applied_fill=None)
    decision_result = SimpleNamespace(
        quote_decision=SimpleNamespace(bids=(), asks=()),
        oms_result=SimpleNamespace(prepared_commands=()),
    )
    for response_count, apply_count in ((1, 0), (0, 1), (2, 1), (1, 2), (1, 1)):
        feedback_result = SimpleNamespace(
            accounting_state=state,
            remapped_responses=(response,) * response_count,
            apply_results=(apply_result,) * apply_count,
        )
        result = PaperSimulationResult(
            step_results=(
                SimpleNamespace(decision_result=decision_result, feedback_result=feedback_result),
            ),
            final_accounting_state=state,
            final_processed_fill_ids=frozenset(),
        )
        if response_count != apply_count:
            with pytest.raises(ValueError, match="zip"):
                extract_simulation_observations((step,), result)
        else:
            observations = extract_simulation_observations((step,), result)
            assert len(observations.steps) == 1
            assert observations.fills == ()
            assert observations.placed_orders == ()
