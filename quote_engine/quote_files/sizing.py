import math

from dataclasses import dataclass

@dataclass(frozen=True)
class SizingConfig:
    max_depth_participation_ratio: float
    def __post_init__(self):
        if not math.isfinite(self.max_depth_participation_ratio) or not 0 < self.max_depth_participation_ratio <= 1:
            raise ValueError("max_depth_participation_ratio must be finite and inside interval (0, 1]")



def cap_target_notionals_by_depth(bid_depth, ask_depth, bid_target_notional, ask_target_notional, max_depth_participation_ratio):
    for name, value in (("bid_depth", bid_depth), ("ask_depth", ask_depth), ("bid_target_notional", bid_target_notional), ("ask_target_notional", ask_target_notional)):
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be a finite nonnegative number")

    if not math.isfinite(max_depth_participation_ratio) or  max_depth_participation_ratio <= 0 or max_depth_participation_ratio > 1:
        raise ValueError("max_depth_participation_ratio must be finite and inside (0, 1]")


    bid_capacity = bid_depth * max_depth_participation_ratio
    ask_capacity = ask_depth * max_depth_participation_ratio

    effective_bid = min(bid_capacity, bid_target_notional)
    effective_ask = min(ask_capacity, ask_target_notional)

    return effective_bid, effective_ask
