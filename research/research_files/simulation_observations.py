from dataclasses import dataclass
from decimal import Decimal

from integration.integration_files.paper_simulation_runner import (
    PaperSimulationResult,
    PaperSimulationStep,
)
from oms.oms_files.action_planner import CommandType


@dataclass(frozen=True)
class SimulationStepObservation:
    """Post-feedback balances paired with the decision's market/quote snapshot.

    Ticker time uses the run's Paper exchange coordinates; decision and feedback
    processed times are local. The midpoint is not an end-of-step market mark.
    """

    sequence: int
    decision_id: str
    symbol: str

    decision_processed_at_ms: int
    feedback_processed_at_ms: int
    target_exchange_ms: int
    ticker_timestamp_ms: int

    best_bid: float
    best_ask: float

    quote_bid_prices: tuple[float, ...]
    quote_ask_prices: tuple[float, ...]

    base_quantity: Decimal
    quote_quantity: Decimal
    average_cost: Decimal | None
    realized_pnl: Decimal
    fees_paid_quote: Decimal


@dataclass(frozen=True)
class SimulationFillObservation:
    """A newly applied fill, with Paper exchange time and separate local processing time."""

    sequence: int
    fill_id: str
    client_order_id: str
    symbol: str
    side: str

    fill_price: float
    fill_quantity: float

    exchange_timestamp_ms: int
    processed_at_ms: int


@dataclass(frozen=True)
class SimulationOrderObservation:
    sequence: int
    client_order_id: str
    symbol: str
    side: str

    price: float
    original_quantity: float

    created_at_ms: int


@dataclass(frozen=True)
class SimulationObservations:
    steps: tuple[SimulationStepObservation, ...]
    fills: tuple[SimulationFillObservation, ...]
    placed_orders: tuple[SimulationOrderObservation, ...]


def extract_simulation_observations(
    steps: tuple[PaperSimulationStep, ...],
    result: PaperSimulationResult,
) -> SimulationObservations:
    if len(steps) != len(result.step_results):
        raise ValueError(
            "steps and result.step_results must have the same length"
        )

    step_observations = []
    fill_observations = []
    placed_orders = []

    for sequence, (step, step_result) in enumerate(
        zip(steps, result.step_results),
        start=1,
    ):
        quote_decision = (
            step_result.decision_result.quote_decision
        )

        accounting_state = (
            step_result.feedback_result.accounting_state
        )

        step_observations.append(
            SimulationStepObservation(
                sequence=sequence,
                decision_id=step.decision_id,
                symbol=step.market_state.symbol,
                decision_processed_at_ms=(
                    step.decision_processed_at_ms
                ),
                feedback_processed_at_ms=(
                    step.feedback_processed_at_ms
                ),
                target_exchange_ms=step.target_exchange_ms,
                ticker_timestamp_ms=(
                    step.market_state.ticker_timestamp_ms
                ),
                best_bid=step.market_state.best_bid,
                best_ask=step.market_state.best_ask,
                quote_bid_prices=tuple(
                    level.price
                    for level in quote_decision.bids
                ),
                quote_ask_prices=tuple(
                    level.price
                    for level in quote_decision.asks
                ),
                base_quantity=accounting_state.base_quantity,
                quote_quantity=accounting_state.quote_quantity,
                average_cost=accounting_state.average_cost,
                realized_pnl=accounting_state.realized_pnl,
                fees_paid_quote=accounting_state.fees_paid_quote,
            )
        )

        for prepared_command in (
            step_result.decision_result.oms_result.prepared_commands
        ):
            if (
                prepared_command.command.command_type
                is not CommandType.PLACE
            ):
                continue

            order = prepared_command.order

            placed_orders.append(
                SimulationOrderObservation(
                    sequence=sequence,
                    client_order_id=order.client_order_id,
                    symbol=order.symbol,
                    side=order.side,
                    price=order.price,
                    original_quantity=order.original_quantity,
                    created_at_ms=order.created_at_ms,
                )
            )

        for response, apply_result in zip(
            step_result.feedback_result.remapped_responses,
            step_result.feedback_result.apply_results,
            strict=True,
        ):
            applied_fill = apply_result.applied_fill

            if applied_fill is None:
                continue

            order = apply_result.order

            fill_observations.append(
                SimulationFillObservation(
                    sequence=sequence,
                    fill_id=applied_fill.fill_id,
                    client_order_id=response.client_order_id,
                    symbol=order.symbol,
                    side=order.side,
                    fill_price=applied_fill.price,
                    fill_quantity=applied_fill.quantity,
                    exchange_timestamp_ms=(
                        applied_fill.exchange_timestamp_ms
                    ),
                    processed_at_ms=response.processed_at_ms,
                )
            )

    return SimulationObservations(
        steps=tuple(step_observations),
        fills=tuple(fill_observations),
        placed_orders=tuple(placed_orders),
    )
