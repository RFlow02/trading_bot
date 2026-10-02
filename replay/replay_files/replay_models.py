from __future__ import annotations

from dataclasses import dataclass

from market_data.market_files.market_state import MarketState
from quote_engine.quote_files.inventory import InventoryState, InventoryConfig, ExecutableCapacity, validate_executable_capacity
from quote_engine.quote_files.quote_engine import QuoteDecision, QuoteLevel, QuoteConfig, SizingConfig, VolatilityConfig, InstrumentConstraints

from collections.abc import Mapping
from types import MappingProxyType


@dataclass(frozen=True)
class ReplayFrame:
    sequence: int
    recorded_at_ms: int
    config_id: str
    constraints_id: str
    market_state: MarketState
    inventory_state: InventoryState | None 
    observed_quote_decision: QuoteDecision
    available_inventory_state: InventoryState | None = None
    executable_capacity: ExecutableCapacity | None = None
    def __post_init__(self) -> None:
        if type(self.sequence) is not int or self.sequence <= 0:
            raise ValueError("sequence must be a positive integer")
        if type(self.recorded_at_ms) is not int or self.recorded_at_ms <= 0:
            raise ValueError("recorded_at_ms must be a positive integer")
        if type(self.config_id) is not str or not self.config_id or  self.config_id != self.config_id.strip():
             raise ValueError("config_id must be a non-empty string")
        if type(self.constraints_id) is not str or not self.constraints_id or  self.constraints_id != self.constraints_id.strip():
            raise ValueError("constraints_id must be a non-empty string")
        if not isinstance(self.market_state, MarketState):
            raise ValueError("market_state must be a MarketState")
        if self.inventory_state is not None and not isinstance(self.inventory_state, InventoryState):
            raise ValueError("inventory_state must be an InventoryState or None")
        if self.available_inventory_state is not None and not isinstance(self.available_inventory_state, InventoryState):
            raise ValueError("available_inventory_state must be an InventoryState or None")
        if not isinstance(self.observed_quote_decision, QuoteDecision):
            raise ValueError("observed_quote_decision must be a QuoteDecision")

        if self.market_state.symbol != self.observed_quote_decision.symbol:
            raise ValueError("market_state symbol must be same as obsvered_quote_decision_symbol")
        if self.inventory_state is not None and self.inventory_state.symbol != self.market_state.symbol:
            raise ValueError("inventory_state symbol must be same as market_state symbol")
        if self.available_inventory_state is not None and self.available_inventory_state.symbol != self.market_state.symbol:
            raise ValueError("available_inventory_state symbol must be same as market_state symbol")
        if self.available_inventory_state is not None:
            if self.inventory_state is None:
                raise ValueError("available_inventory_state requires inventory_state")
            if self.available_inventory_state.base_quantity > self.inventory_state.base_quantity:
                raise ValueError("available base quantity cannot exceed total base quantity")
            if self.available_inventory_state.quote_quantity > self.inventory_state.quote_quantity:
                raise ValueError("available quote quantity cannot exceed total quote quantity")
        validate_executable_capacity(self.executable_capacity, self.inventory_state)


@dataclass(frozen=True)
class ReplaySession:
    schema_version: int
    session_id: str
    created_at_ms: int
    quote_engine_version: str
    symbols: tuple[str, ...]
    config_registry: Mapping[str, ReplayConfig]
    constraints_registry: Mapping[str, InstrumentConstraints]

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version <= 0:
            raise ValueError("schema_version must be a positive integer")

        if type(self.session_id) is not str or not self.session_id or self.session_id != self.session_id.strip():
            raise ValueError("session_id must be a non-empty string without surrounding whitespace")

        if type(self.created_at_ms) is not int or self.created_at_ms <= 0:
            raise ValueError("created_at_ms must be a positive integer")

        if type(self.quote_engine_version) is not str or not self.quote_engine_version or self.quote_engine_version != self.quote_engine_version.strip():
            raise ValueError("quote_engine_version must be a non-empty string without surrounding whitespace")

        if not isinstance(self.symbols, tuple) or not self.symbols:
            raise ValueError("symbols must be a non-empty tuple")

        for symbol in self.symbols:
            if type(symbol) is not str or not symbol or symbol != symbol.strip():
                raise ValueError("each symbol must be a non-empty string without surrounding whitespace")

        if len(set(self.symbols)) != len(self.symbols):
            raise ValueError("symbols must not contain duplicates")

        if not isinstance(self.config_registry, Mapping) or not self.config_registry:
            raise ValueError("config_registry must be a non-empty mapping")

        for config_id, config in self.config_registry.items():
            if type(config_id) is not str or not config_id or config_id != config_id.strip():
                raise ValueError("config_registry keys must be non-empty strings without surrounding whitespace")

            if not isinstance(config, ReplayConfig):
                raise ValueError("config_registry values must be ReplayConfig instances")

        object.__setattr__(self, "config_registry", freeze_config_registry(self.config_registry),)

        if not isinstance(self.constraints_registry, Mapping) or not self.constraints_registry:
            raise ValueError("constraints_registry must be a non-empty mapping")

        for constraints_id, constraints in self.constraints_registry.items():
            if type(constraints_id) is not str or not constraints_id or constraints_id != constraints_id.strip():
                raise ValueError("constraints_registry keys must be non-empty strings without surrounding whitespace")

            if not isinstance(constraints, InstrumentConstraints):
                raise ValueError("constraints_registry values must be InstrumentConstraints instances")

        object.__setattr__(self, "constraints_registry", freeze_constraints_registry(self.constraints_registry),)


@dataclass(frozen=True)
class ReplayConfig:
    quote_config: QuoteConfig
    inventory_config: InventoryConfig | None
    volatility_config: VolatilityConfig | None
    sizing_config: SizingConfig | None

    def __post_init__(self) -> None:
        if not isinstance(self.quote_config, QuoteConfig):
            raise ValueError("quote_config must be a QuoteConfig")

        if self.inventory_config is not None and not isinstance(self.inventory_config, InventoryConfig):
            raise ValueError("inventory_config must be an InventoryConfig or None")

        if self.volatility_config is not None and not isinstance(self.volatility_config, VolatilityConfig):
            raise ValueError("volatility_config must be a VolatilityConfig or None")

        if self.sizing_config is not None and not isinstance(self.sizing_config, SizingConfig):
            raise ValueError("sizing_config must be a SizingConfig or None")

def inventory_state_to_dict(inventory_state: InventoryState | None) -> dict | None:
    if inventory_state is None:
        return None

    return{
        "symbol" : inventory_state.symbol,
        "base_quantity" : inventory_state.base_quantity,
        "quote_quantity" : inventory_state.quote_quantity,
    }


def market_state_to_dict(market_state: MarketState) -> dict:
    return {
        "symbol": market_state.symbol,
        "local_timestamp_ms": market_state.local_timestamp_ms,

        "ticker_timestamp_ms": market_state.ticker_timestamp_ms,
        "ticker_received_ms": market_state.ticker_received_ms,

        "depth_timestamp_ms": market_state.depth_timestamp_ms,
        "depth_received_ms": market_state.depth_received_ms,

        "trade_timestamp_ms": market_state.trade_timestamp_ms,
        "trade_received_ms": market_state.trade_received_ms,

        "best_bid": market_state.best_bid,
        "best_ask": market_state.best_ask,
        "bid_quantity": market_state.bid_quantity,
        "ask_quantity": market_state.ask_quantity,

        "bid_depth": market_state.bid_depth,
        "ask_depth": market_state.ask_depth,

        "buy_volume_5s": market_state.buy_volume_5s,
        "sell_volume_5s": market_state.sell_volume_5s,

        "volatility_bps": market_state.volatility_bps,
        "volatility_updated_ms": market_state.volatility_updated_ms,
    }

def quote_level_to_dict(level: QuoteLevel) -> dict:
    return {
        "side": level.side,
        "level": level.level,
        "price": level.price,
        "notional": level.notional,
        "distance_bps": level.distance_bps,
    }


def quote_decision_to_dict(decision: QuoteDecision) -> dict:
    return {
        "should_quote": decision.should_quote,
        "symbol": decision.symbol,
        "reference_price": decision.reference_price,
        "spread_bps": decision.spread_bps,

        "bids": [quote_level_to_dict(level) for level in decision.bids],

        "asks" : [quote_level_to_dict(level) for level in decision.asks],

        "reason": decision.reason,
    }


def replay_frame_to_dict(frame: ReplayFrame) -> dict:
    return{
        "sequence" : frame.sequence,
        "recorded_at_ms" : frame.recorded_at_ms,
        "config_id" : frame.config_id,
        "constraints_id" : frame.constraints_id,
        "market_state" : market_state_to_dict(frame.market_state),
        "inventory_state" : inventory_state_to_dict(frame.inventory_state),
        "available_inventory_state" : inventory_state_to_dict(frame.available_inventory_state),
        "executable_capacity": executable_capacity_to_dict(frame.executable_capacity),
        "observed_quote_decision" : quote_decision_to_dict(frame.observed_quote_decision)
    }


def executable_capacity_to_dict(capacity: ExecutableCapacity | None) -> dict | None:
    if capacity is None:
        return None
    return {
        "symbol": capacity.symbol,
        "bid_notional": capacity.bid_notional,
        "ask_base_quantity": capacity.ask_base_quantity,
    }


def executable_capacity_from_dict(data: dict | None) -> ExecutableCapacity | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("executable_capacity must be a dict or None")
    return ExecutableCapacity(
        symbol=data["symbol"], bid_notional=data["bid_notional"],
        ask_base_quantity=data["ask_base_quantity"],
    )


def quote_level_from_dict(data) -> QuoteLevel:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    return QuoteLevel(side=data["side"], level=data["level"], price=data["price"], notional=data["notional"], distance_bps=data["distance_bps"])

def quote_decision_from_dict(data: dict) -> QuoteDecision:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    bids = tuple(quote_level_from_dict(level_data) for level_data in data["bids"])
    asks = tuple(quote_level_from_dict(level_data) for level_data in data["asks"])

    return QuoteDecision(should_quote=data["should_quote"], symbol=data["symbol"], reference_price=data["reference_price"], spread_bps=data["spread_bps"], bids=bids, asks=asks, reason=data["reason"])

def inventory_state_from_dict(data: dict | None) -> InventoryState | None:
    if data is None:
        return None
    if not isinstance(data, dict):
         raise ValueError("data must be a dict or None")

    return InventoryState(symbol=data["symbol"], base_quantity=data["base_quantity"], quote_quantity=data["quote_quantity"])

def market_state_from_dict(data: dict) -> MarketState:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    return MarketState(
        symbol=data["symbol"],
        local_timestamp_ms=data["local_timestamp_ms"],

        ticker_timestamp_ms=data["ticker_timestamp_ms"],
        ticker_received_ms=data["ticker_received_ms"],

        depth_timestamp_ms=data["depth_timestamp_ms"],
        depth_received_ms=data["depth_received_ms"],

        trade_timestamp_ms=data["trade_timestamp_ms"],
        trade_received_ms=data["trade_received_ms"],

        best_bid=data["best_bid"],
        best_ask=data["best_ask"],
        bid_quantity=data["bid_quantity"],
        ask_quantity=data["ask_quantity"],

        bid_depth=data["bid_depth"],
        ask_depth=data["ask_depth"],

        buy_volume_5s=data["buy_volume_5s"],
        sell_volume_5s=data["sell_volume_5s"],

        volatility_bps=data["volatility_bps"],
        volatility_updated_ms=data["volatility_updated_ms"],
    )

def replay_frame_from_dict(data: dict) -> ReplayFrame:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    return ReplayFrame(
        sequence=data["sequence"],
        recorded_at_ms=data["recorded_at_ms"],
        config_id=data["config_id"],
        constraints_id=data["constraints_id"],
        market_state=market_state_from_dict(data["market_state"]),
        inventory_state=inventory_state_from_dict(data["inventory_state"]),
        available_inventory_state=inventory_state_from_dict(data.get("available_inventory_state")),
        executable_capacity=executable_capacity_from_dict(data.get("executable_capacity")),
        observed_quote_decision=quote_decision_from_dict(
            data["observed_quote_decision"]
        ),
    )


def replay_session_to_dict(session: ReplaySession) -> dict:
    return {
        "schema_version": session.schema_version,
        "session_id": session.session_id,
        "created_at_ms": session.created_at_ms,
        "quote_engine_version": session.quote_engine_version,
        "symbols": list(session.symbols),

        "config_registry": {
            config_id: replay_config_to_dict(config)
            for config_id, config in session.config_registry.items()
        },

        "constraints_registry": {
            constraints_id: instrument_constraints_to_dict(constraints)
            for constraints_id, constraints in session.constraints_registry.items()
        },
    }


def replay_session_from_dict(data: dict) -> ReplaySession:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    config_registry = {
        config_id: replay_config_from_dict(config_data)
        for config_id, config_data in data["config_registry"].items()
    }

    constraints_registry = {
        constraints_id: instrument_constraints_from_dict(constraints_data)
        for constraints_id, constraints_data in data["constraints_registry"].items()
    }

    return ReplaySession(
        schema_version=data["schema_version"],
        session_id=data["session_id"],
        created_at_ms=data["created_at_ms"],
        quote_engine_version=data["quote_engine_version"],
        symbols=tuple(data["symbols"]),
        config_registry=config_registry,
        constraints_registry=constraints_registry,
    )


def quote_config_to_dict(config: QuoteConfig) -> dict:
    return {
        "num_levels": config.num_levels,
        "bid_k": config.bid_k,
        "ask_k": config.ask_k,
        "bid_step": config.bid_step,
        "ask_step": config.ask_step,
        "bid_target_notional": config.bid_target_notional,
        "ask_target_notional": config.ask_target_notional,
        "bid_size_decay": config.bid_size_decay,
        "ask_size_decay": config.ask_size_decay,
        "min_spread_bps": config.min_spread_bps,
    }


def inventory_config_to_dict(config: InventoryConfig | None) -> dict | None:
    if config is None:
        return None

    return {
        "target_base_ratio": config.target_base_ratio,
        "k_skew_strength": config.k_skew_strength,
        "min_base_ratio": config.min_base_ratio,
        "max_base_ratio": config.max_base_ratio,
    }


def volatility_config_to_dict(config: VolatilityConfig | None) -> dict | None:
    if config is None:
        return None

    return {
        "widening_strength": config.widening_strength,
        "max_widening_factor": config.max_widening_factor,
    }


def sizing_config_to_dict(config: SizingConfig | None) -> dict | None:
    if config is None:
        return None

    return {
        "max_depth_participation_ratio": config.max_depth_participation_ratio,
    }


def replay_config_to_dict(config: ReplayConfig) -> dict:
    return {
        "quote_config": quote_config_to_dict(config.quote_config),
        "inventory_config": inventory_config_to_dict(config.inventory_config),
        "volatility_config": volatility_config_to_dict(config.volatility_config),
        "sizing_config": sizing_config_to_dict(config.sizing_config),
    }

def quote_config_from_dict(data: dict) -> QuoteConfig:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    return QuoteConfig(
        num_levels=data["num_levels"],
        bid_k=data["bid_k"],
        ask_k=data["ask_k"],
        bid_step=data["bid_step"],
        ask_step=data["ask_step"],
        bid_target_notional=data["bid_target_notional"],
        ask_target_notional=data["ask_target_notional"],
        bid_size_decay=data["bid_size_decay"],
        ask_size_decay=data["ask_size_decay"],
        min_spread_bps=data["min_spread_bps"],
    )


def inventory_config_from_dict(data: dict | None) -> InventoryConfig | None:
    if data is None:
        return None

    if not isinstance(data, dict):
        raise ValueError("data must be a dict or None")

    return InventoryConfig(
        target_base_ratio=data["target_base_ratio"],
        k_skew_strength=data["k_skew_strength"],
        min_base_ratio=data["min_base_ratio"],
        max_base_ratio=data["max_base_ratio"],
    )


def volatility_config_from_dict(data: dict | None) -> VolatilityConfig | None:
    if data is None:
        return None

    if not isinstance(data, dict):
        raise ValueError("data must be a dict or None")

    return VolatilityConfig(
        widening_strength=data["widening_strength"],
        max_widening_factor=data["max_widening_factor"],
    )


def sizing_config_from_dict(data: dict | None) -> SizingConfig | None:
    if data is None:
        return None

    if not isinstance(data, dict):
        raise ValueError("data must be a dict or None")

    return SizingConfig(
        max_depth_participation_ratio=data["max_depth_participation_ratio"],
    )


def replay_config_from_dict(data: dict) -> ReplayConfig:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    return ReplayConfig(
        quote_config=quote_config_from_dict(data["quote_config"]),
        inventory_config=inventory_config_from_dict(data["inventory_config"]),
        volatility_config=volatility_config_from_dict(data["volatility_config"]),
        sizing_config=sizing_config_from_dict(data["sizing_config"]),
    )

def freeze_config_registry(registry: Mapping[str, ReplayConfig],) -> Mapping[str, ReplayConfig]:
    return MappingProxyType(dict(registry))


def instrument_constraints_to_dict(constraints: InstrumentConstraints,) -> dict:
    return {
        "tick_size": constraints.tick_size,
        "minimum_order_notional": constraints.minimum_order_notional,
    }


def instrument_constraints_from_dict(data: dict,) -> InstrumentConstraints:
    if not isinstance(data, dict):
        raise ValueError("data must be a dict")

    return InstrumentConstraints(tick_size=data["tick_size"], minimum_order_notional=data["minimum_order_notional"],)

def freeze_constraints_registry(registry: Mapping[str, InstrumentConstraints],) -> Mapping[str, InstrumentConstraints]:
    return MappingProxyType(dict(registry))


def validate_replay_dataset(
    session: ReplaySession,
    frames: list[ReplayFrame],
) -> None:
    if not isinstance(session, ReplaySession):
        raise ValueError("session must be a ReplaySession")

    if not isinstance(frames, list):
        raise ValueError("frames must be a list")

    previous_sequence = 0

    for frame in frames:
        if not isinstance(frame, ReplayFrame):
            raise ValueError("frames must contain only ReplayFrame instances")

        if frame.config_id not in session.config_registry:
            raise ValueError(
                f"unknown config_id: {frame.config_id}"
            )

        if frame.constraints_id not in session.constraints_registry:
            raise ValueError(
                f"unknown constraints_id: {frame.constraints_id}"
            )

        if frame.market_state.symbol not in session.symbols:
            raise ValueError(
                f"frame symbol not declared in session: {frame.market_state.symbol}"
            )

        if frame.sequence <= previous_sequence:
            raise ValueError(
                "frame sequences must be strictly increasing"
            )

        previous_sequence = frame.sequence