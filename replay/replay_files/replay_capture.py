from pathlib import Path
import time

from market_data.market_files.market_state import MarketState

from quote_engine.quote_files.inventory import (
    InventoryState,
    ExecutableCapacity,
    InventoryConfig,
)

from quote_engine.quote_files.quote_engine import (
    QuoteConfig,
    QuoteDecision,
    InstrumentConstraints,
    generate_quotes,
)

from quote_engine.quote_files.volatility import VolatilityConfig
from quote_engine.quote_files.sizing import SizingConfig

from replay.replay_files.replay_models import ReplayFrame, ReplayConfig
from replay.replay_files.replay_recorder import append_replay_frame

from collections.abc import Callable, Mapping




def capture_quote_evaluation(
    *,
    sequence: int,
    recorded_at_ms: int,
    config_id: str,
    constraints_id: str,
    market_state: MarketState,
    quote_config: QuoteConfig,
    constraints: InstrumentConstraints,
    inventory_state: InventoryState | None,
    available_inventory: InventoryState | None = None,
    executable_capacity: ExecutableCapacity | None = None,
    inventory_config: InventoryConfig | None,
    volatility_config: VolatilityConfig | None,
    sizing_config: SizingConfig | None,
    frames_path: str | Path,
) -> QuoteDecision:
    decision = generate_quotes(
        market_state=market_state,
        config=quote_config,
        constraints=constraints,
        inventory=inventory_state,
        executable_capacity=executable_capacity,
        inventory_config=inventory_config,
        volatility_config=volatility_config,
        sizing_config=sizing_config,
    )

    frame = ReplayFrame(
        sequence=sequence,
        recorded_at_ms=recorded_at_ms,
        config_id=config_id,
        constraints_id=constraints_id,
        market_state=market_state,
        inventory_state=inventory_state,
        available_inventory_state=available_inventory,
        executable_capacity=executable_capacity,
        observed_quote_decision=decision,
    )

    append_replay_frame(frames_path, frame)

    return decision



class ReplayCapture:
    def __init__(self, frames_path: str | Path):
        self.frames_path = Path(frames_path)
        self._sequence = 0

    def capture(
        self,
        *,
        config_id: str,
        constraints_id: str,
        market_state: MarketState,
        quote_config: QuoteConfig,
        constraints: InstrumentConstraints,
        inventory_state: InventoryState | None,
        available_inventory: InventoryState | None = None,
        executable_capacity: ExecutableCapacity | None = None,
        inventory_config: InventoryConfig | None,
        volatility_config: VolatilityConfig | None,
        sizing_config: SizingConfig | None,
    ) -> QuoteDecision:
        next_sequence = self._sequence + 1
        recorded_at_ms = time.time_ns() // 1_000_000

        decision = capture_quote_evaluation(
            sequence=next_sequence,
            recorded_at_ms=recorded_at_ms,
            config_id=config_id,
            constraints_id=constraints_id,
            market_state=market_state,
            quote_config=quote_config,
            constraints=constraints,
            inventory_state=inventory_state,
            available_inventory=available_inventory,
            executable_capacity=executable_capacity,
            inventory_config=inventory_config,
            volatility_config=volatility_config,
            sizing_config=sizing_config,
            frames_path=self.frames_path,
        )

        self._sequence = next_sequence

        return decision


def build_replay_hook(
    *,
    capture: ReplayCapture,
    config_id: str,
    replay_config: ReplayConfig,
    constraints_by_symbol: Mapping[str, InstrumentConstraints],
    constraints_ids_by_symbol: Mapping[str, str],
) -> Callable[[MarketState], None]:

    def replay_hook(state: MarketState) -> None:
        symbol = state.symbol

        if symbol not in constraints_by_symbol:
            raise ValueError(
                f"missing InstrumentConstraints for {symbol}"
            )

        if symbol not in constraints_ids_by_symbol:
            raise ValueError(
                f"missing constraints_id for {symbol}"
            )

        capture.capture(
            config_id=config_id,
            constraints_id=constraints_ids_by_symbol[symbol],
            market_state=state,
            quote_config=replay_config.quote_config,
            constraints=constraints_by_symbol[symbol],
            inventory_state=None,
            inventory_config=None,
            volatility_config=replay_config.volatility_config,
            sizing_config=replay_config.sizing_config,
        )

    return replay_hook