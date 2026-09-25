import math

from dataclasses import dataclass

@dataclass(frozen=True)
class VolatilityConfig:
    widening_strength: float
    max_widening_factor: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.widening_strength) or self.widening_strength < 0:
            raise ValueError("widening_strength must be finite and nonnegative")

        if not math.isfinite(self.max_widening_factor) or self.max_widening_factor < 1:
            raise ValueError("max_widening_factor must be finite and >= 1")


def calculate_current_volatility_to_spread_ratio(volatility_bps: float, spread_bps: float) -> float:
    if type(volatility_bps) not in (int, float) or not math.isfinite(volatility_bps) or volatility_bps < 0:
        raise ValueError("volatility_bps must be finite and nonnegative")

    if type(spread_bps) not in (int, float) or not math.isfinite(spread_bps) or spread_bps <= 0:
        raise ValueError("spread_bps must be finite and positive")

    return volatility_bps / spread_bps


def calculate_volatility_adjusted_k(bid_k: float, ask_k: float, volatility_to_spread_ratio: float, widening_strength: float, max_widening_factor: float) -> tuple[float, float]:
    if not math.isfinite(bid_k) or bid_k <= 0:
        raise ValueError("bid_k must be finite and positive")

    if not math.isfinite(ask_k) or ask_k <= 0:
        raise ValueError("ask_k must be finite and positive")

    if not math.isfinite(volatility_to_spread_ratio) or volatility_to_spread_ratio < 0:
        raise ValueError("volatility_to_spread_ratio must be finite and nonnegative")

    if not math.isfinite(widening_strength) or widening_strength < 0:
        raise ValueError("widening_strength must be finite and nonnegative")

    if not math.isfinite(max_widening_factor) or max_widening_factor < 1:
        raise ValueError("max_widening_factor must be finite and >= 1")

    widening_factor = min(1 + (widening_strength * volatility_to_spread_ratio), max_widening_factor)

    bid_k_eff = bid_k * widening_factor
    ask_k_eff = ask_k * widening_factor

    return bid_k_eff, ask_k_eff


def calculate_volatility_adjusted_k_from_market(volatility_bps: float, spread_bps: float, bid_k: float, ask_k: float, config: VolatilityConfig) -> tuple[float, float]:
    ratio = calculate_current_volatility_to_spread_ratio(volatility_bps, spread_bps)

    return calculate_volatility_adjusted_k(bid_k, ask_k, ratio, config.widening_strength, config.max_widening_factor)