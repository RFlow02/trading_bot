"""Seeded exogenous stress markets. These processes are not venue calibrations."""

from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
import math
import random

from common.numbers import is_finite_number
from integration.integration_files.paper_simulation_runner import PaperSimulationStep
from market_data.market_files.market_state import MarketState
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent,
    BookLevelUpdate,
    TopOfBookUpdate,
)


class ScenarioRegime(str, Enum):
    CALM = "CALM"
    CHOPPY = "CHOPPY"
    TREND_UP = "TREND_UP"
    TREND_DOWN = "TREND_DOWN"
    HIGH_VOL = "HIGH_VOL"
    TOXIC_FLOW = "TOXIC_FLOW"


@dataclass(frozen=True)
class SyntheticScenarioConfig:
    symbol: str
    regime: ScenarioRegime
    seed: int
    step_count: int
    initial_exchange_ms: int
    decision_interval_ms: int
    reference_price: float
    tick_size: float
    baseline_spread_ticks: int
    book_levels: int
    displayed_quantity: float
    trade_intensity: float  # Expected aggressive prints per decision interval.
    trade_quantity: float  # Base lot, multiplied by an integer (1..3; HIGH_VOL 1..6).

    def __post_init__(self) -> None:
        if type(self.symbol) is not str or not self.symbol or self.symbol != self.symbol.strip():
            raise ValueError("symbol must be non-empty without surrounding whitespace")
        if not isinstance(self.regime, ScenarioRegime):
            raise ValueError("regime must be a ScenarioRegime")
        if type(self.seed) is not int:
            raise ValueError("seed must be a built-in integer")
        for name, minimum in (("step_count", 1), ("initial_exchange_ms", 0),
                              ("decision_interval_ms", 4), ("baseline_spread_ticks", 1),
                              ("book_levels", 1)):
            value = getattr(self, name)
            if type(value) is not int or value < minimum:
                raise ValueError(f"{name} must be a built-in integer >= {minimum}")
        for name in ("reference_price", "tick_size", "displayed_quantity", "trade_quantity"):
            value = getattr(self, name)
            if not is_finite_number(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        if not is_finite_number(self.trade_intensity) or self.trade_intensity < 0:
            raise ValueError("trade_intensity must be finite and non-negative")
        ticks = Decimal(str(self.reference_price)) / Decimal(str(self.tick_size))
        if ticks != ticks.to_integral_value():
            raise ValueError("reference_price must be on the tick grid")
        if int(ticks) <= self.book_levels + (self.baseline_spread_ticks + 4) // 2:
            raise ValueError("reference_price must leave room for a positive bid ladder")


def _tick_change(regime: ScenarioRegime, center: int, reference: int,
                 aggressor: int, rng: random.Random) -> int:
    if regime is ScenarioRegime.CALM:
        return rng.choice((-1, 0, 1))
    if regime is ScenarioRegime.CHOPPY:
        deviation = center - reference
        pull = -(1 if deviation > 0 else -1) if deviation else 0
        return pull if rng.randrange(4) < 3 else rng.choice((-1, 0, 1))
    if regime is ScenarioRegime.TREND_UP:
        return 1 + rng.choice((-1, 0, 1))
    if regime is ScenarioRegime.TREND_DOWN:
        return -1 + rng.choice((-1, 0, 1))
    if regime is ScenarioRegime.HIGH_VOL:
        return rng.randint(-8, 8)
    return 2 * aggressor + rng.choice((-1, 0, 1))


def generate_synthetic_scenario(config: SyntheticScenarioConfig) -> tuple[PaperSimulationStep, ...]:
    """Build causal steps without strategy orders, global RNG or wall-clock time.

    A snapshot describes the start book and trailing five-second flow only.
    Refresh the known ladder before trades; move price strictly after trades at
    the target. The next snapshot sees that end book. TOXIC_FLOW prints share
    one aggressor and are followed by a 1..3 tick move in its direction.
    Local decision/feedback coordinates start at zero and advance by 2 per step,
    independent of the exchange epoch and interval. No clock conversion occurs.
    Prices evolve in integer ticks; quantities are integer multiples of input
    lots, which the caller must align with OMS's amount step.
    """
    if not isinstance(config, SyntheticScenarioConfig):
        raise ValueError("config must be a SyntheticScenarioConfig")
    rng = random.Random(config.seed)
    tick = Decimal(str(config.tick_size))
    reference = int(Decimal(str(config.reference_price)) / tick)
    center = reference
    spread = config.baseline_spread_ticks
    displayed = config.displayed_quantity
    recent_trades = deque()
    steps = []

    def price(ticks: int) -> float:
        value = float(tick * ticks)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("generated price is not representable as a positive finite float")
        return value

    def touch(at_center: int, at_spread: int) -> tuple[int, int]:
        bid = at_center - at_spread // 2
        ask = bid + at_spread
        if price(ask) <= price(bid):
            raise ValueError("tick_size is too small for distinct float quotes")
        return bid, ask

    def book_events(bid: int, ask: int, quantity: float, time_ms: int) -> tuple:
        return (TopOfBookUpdate(config.symbol, price(bid), price(ask), time_ms),) + tuple(
            BookLevelUpdate(config.symbol, side, price(level), quantity, time_ms)
            for side, levels in (("BID", range(bid, bid - config.book_levels, -1)),
                                 ("ASK", range(ask, ask + config.book_levels)))
            for level in levels
        )

    for index in range(config.step_count):
        current = config.initial_exchange_ms + index * config.decision_interval_ms
        target = current + config.decision_interval_ms
        bid, ask = touch(center, spread)
        while recent_trades and recent_trades[0].exchange_timestamp_ms < current - 5000:
            recent_trades.popleft()
        local_decision = 2 * index
        snapshot = MarketState(
            symbol=config.symbol, local_timestamp_ms=local_decision,
            ticker_timestamp_ms=current, ticker_received_ms=local_decision,
            depth_timestamp_ms=current, depth_received_ms=local_decision,
            trade_timestamp_ms=(recent_trades[-1].exchange_timestamp_ms if recent_trades else current),
            trade_received_ms=local_decision, best_bid=price(bid), best_ask=price(ask),
            bid_quantity=displayed, ask_quantity=displayed,
            bid_depth=sum(price(bid - level) * displayed for level in range(config.book_levels)),
            ask_depth=sum(price(ask + level) * displayed for level in range(config.book_levels)),
            buy_volume_5s=sum(t.quantity for t in recent_trades if t.taker_side == "BUY"),
            sell_volume_5s=sum(t.quantity for t in recent_trades if t.taker_side == "SELL"),
        )
        # Only the first step starts with market events at the boundary. Later
        # steps avoid appending market events after previous same-ms ACKs/cancels.
        events = list(book_events(bid, ask, displayed, current if index == 0 else current + 1))
        dominant = rng.choice((-1, 1))
        change = _tick_change(config.regime, center, reference, dominant, rng)
        next_spread = config.baseline_spread_ticks
        next_displayed = config.displayed_quantity
        intensity = config.trade_intensity
        if config.regime is ScenarioRegime.HIGH_VOL:
            next_spread += rng.randint(0, 4)
            next_displayed = float(Decimal(str(config.displayed_quantity)) * rng.randint(1, 3))
            intensity *= rng.choice((0, 1, 2, 3))
        prints = math.floor(intensity) + int(rng.random() < intensity % 1)
        for trade_index in range(prints):
            direction = dominant if config.regime is ScenarioRegime.TOXIC_FLOW else rng.choice((-1, 1))
            # All trades are strictly after the refresh and before the price move.
            at = current + 2 + trade_index * (config.decision_interval_ms - 3) // max(1, prints)
            quantity = float(Decimal(str(config.trade_quantity)) * rng.randint(
                1, 6 if config.regime is ScenarioRegime.HIGH_VOL else 3))
            event = AggressiveTradeEvent(
                config.symbol, "BUY" if direction > 0 else "SELL",
                price(ask if direction > 0 else bid), quantity, at,
                trade_id=f"synthetic-{config.seed}-{index}-{trade_index}",
            )
            events.append(event)
            recent_trades.append(event)
        center = max(config.book_levels + next_spread // 2 + 1, center + change)
        spread, displayed = next_spread, next_displayed
        next_bid, next_ask = touch(center, spread)
        events.extend(book_events(next_bid, next_ask, displayed, target))
        steps.append(PaperSimulationStep(
            market_state=snapshot, market_events=tuple(events),
            decision_id=f"synthetic-{config.regime.value}-{config.seed}-{index}",
            decision_processed_at_ms=local_decision, feedback_processed_at_ms=local_decision + 1,
            target_exchange_ms=target,
        ))
    return tuple(steps)
