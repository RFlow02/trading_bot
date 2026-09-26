"""Exchange-agnostic profile construction, hard gates and relative v1 ranking."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal

from .pair_metrics_updated import (
    time_weighted_spread_profile,
    temporal_depth_profile,
    time_weighted_percentile,
    full_volatility_profile,
    weighted_intervals,
)


def _is_finite(value: float | None) -> bool:
    """Missing and nonfinite observations cannot support a gate or ranking."""
    try:
        return not isinstance(value, bool) and math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class PairProfile:
    """Measurements for one symbol in one observation window, not a permanent label."""

    symbol: str
    window_start: float
    window_end: float
    window_duration: float
    valid_observation_time: float
    coverage_ratio: float
    sample_count: int

    spread_mean_bps: float | None
    spread_p25_bps: float | None
    spread_p50_bps: float | None
    spread_p75_bps: float | None
    spread_p90_bps: float | None
    spread_threshold_bps: float
    spread_persistence_ratio: float | None

    order_notional: float
    max_depth_participation_ratio: float
    required_depth: float

    bid_depth_p25: float | None
    bid_depth_p50: float | None
    ask_depth_p25: float | None
    ask_depth_p50: float | None

    bid_depth_persistence_ratio: float | None
    ask_depth_persistence_ratio: float | None
    two_sided_depth_persistence: float | None

    bid_replenishment_ratio: float | None
    ask_replenishment_ratio: float | None
    two_sided_replenishment_ratio: float | None

    volatility_horizon_seconds: float
    volatility_window_size: int
    return_count: int
    volatility_count: int

    sigma_q50_bps: float | None
    sigma_q75_bps: float | None
    sigma_q90_bps: float | None
    sigma_q95_bps: float | None
    sigma_q99_bps: float | None
    heteroskedasticity_ratio: float | None

    volatility_to_spread_ratio: float | None

    markout_profile: dict | None = None
    post_fill_move_profile: dict | None = None


@dataclass(frozen=True)
class SelectorConfig:
    """Finite hard-gate thresholds; invalid configuration raises ValueError."""

    min_window_duration: float
    min_coverage_ratio: float
    min_spread_mean_bps: float
    min_spread_persistence_ratio: float
    min_two_sided_depth_persistence: float
    max_volatility_to_spread_ratio: float
    markout_horizon_seconds: float
    min_markout_samples_per_side: int

    def __post_init__(self) -> None:
        if not _is_finite(self.min_window_duration) or self.min_window_duration <= 0:
            raise ValueError("min_window_duration must be positive and finite.")
        for name in (
            "min_coverage_ratio",
            "min_spread_persistence_ratio",
            "min_two_sided_depth_persistence",
        ):
            value = getattr(self, name)
            if not _is_finite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be finite and in [0, 1].")
        for name in ("min_spread_mean_bps", "max_volatility_to_spread_ratio"):
            value = getattr(self, name)
            if not _is_finite(value) or value < 0:
                raise ValueError(f"{name} must be nonnegative and finite.")

            if (
                not _is_finite(self.markout_horizon_seconds)
                or self.markout_horizon_seconds <= 0
            ):
                raise ValueError("markout_horizon_seconds must be positive and finite")

            if (
                type(self.min_markout_samples_per_side) is not int
                or self.min_markout_samples_per_side <= 0
            ):
                raise ValueError(
                    "min_markout_samples_per_side must be a positive integer"
                )


@dataclass(frozen=True)
class GateResult:
    name: str
    status: Literal["PASS", "FAIL", "UNAVAILABLE"]
    observed: float | None
    threshold: float
    rule: Literal["min", "max"]
    margin: float | None


@dataclass(frozen=True)
class SelectionResult:
    symbol: str
    window_start: float
    window_end: float
    eligible: bool
    rankable: bool
    missing_ranking_features: tuple[str, ...]
    gate_results: dict[str, GateResult]
    ranking_features: dict[str, float | None]
    category_scores: dict[str, float]
    score: float | None
    rank: int | None


def evaluate_min_gate(
    name: str, observed: float | None, threshold: float
) -> GateResult:
    if not _is_finite(threshold):
        raise ValueError("Gate threshold must be finite.")
    if not _is_finite(observed):
        return GateResult(
            name=name,
            status="UNAVAILABLE",
            observed=observed,
            threshold=threshold,
            rule="min",
            margin=None,
        )
    margin = observed - threshold
    status = "PASS" if margin >= 0 else "FAIL"
    return GateResult(
        name=name,
        status=status,
        observed=observed,
        threshold=threshold,
        rule="min",
        margin=margin,
    )


def evaluate_max_gate(
    name: str, observed: float | None, threshold: float
) -> GateResult:
    if not _is_finite(threshold):
        raise ValueError("Gate threshold must be finite.")
    if not _is_finite(observed):
        return GateResult(
            name=name,
            status="UNAVAILABLE",
            observed=observed,
            threshold=threshold,
            rule="max",
            margin=None,
        )
    margin = threshold - observed
    status = "PASS" if margin >= 0 else "FAIL"
    return GateResult(
        name=name,
        status=status,
        observed=observed,
        threshold=threshold,
        rule="max",
        margin=margin,
    )


def build_post_fill_move_fields(
    profile: PairProfile, horizon_seconds: float
) -> dict[str, float | None]:

    empty = {
        "post_fill_move_min_sample_count": None,
        "post_fill_move_weaker_median_bps": None,
        "post_fill_move_worst_negative_ratio": None,
    }

    post_fill_profile = profile.post_fill_move_profile

    if not isinstance(post_fill_profile, dict):
        return empty

    bid_stats = post_fill_profile.get("BID", {}).get(horizon_seconds)
    ask_stats = post_fill_profile.get("ASK", {}).get(horizon_seconds)

    if not isinstance(bid_stats, dict) or not isinstance(ask_stats, dict):
        return empty

    bid_count = bid_stats.get("count")
    ask_count = ask_stats.get("count")

    bid_median = bid_stats.get("median_markout_bps")
    ask_median = ask_stats.get("median_markout_bps")

    bid_negative_ratio = bid_stats.get("negative_ratio")
    ask_negative_ratio = ask_stats.get("negative_ratio")

    min_sample_count = None

    if _is_finite(bid_count) and _is_finite(ask_count):
        min_sample_count = min(bid_count, ask_count)

    weaker_median = None

    if _is_finite(bid_median) and _is_finite(ask_median):
        weaker_median = min(bid_median, ask_median)

    worst_negative_ratio = None

    if _is_finite(bid_negative_ratio) and _is_finite(ask_negative_ratio):
        worst_negative_ratio = max(bid_negative_ratio, ask_negative_ratio)

    return {
        "post_fill_move_min_sample_count": min_sample_count,
        "post_fill_move_weaker_median_bps": weaker_median,
        "post_fill_move_worst_negative_ratio": worst_negative_ratio,
    }

def evaluate_hard_gates(
    profile: PairProfile, config: SelectorConfig
) -> dict[str, GateResult]:
    post_fill_move_fields = build_post_fill_move_fields(profile, config.markout_horizon_seconds)
    gate_results = {
        "window_duration": evaluate_min_gate(
            name="window_duration",
            observed=profile.window_duration,
            threshold=config.min_window_duration,
        ),
        "coverage_ratio": evaluate_min_gate(
            name="coverage_ratio",
            observed=profile.coverage_ratio,
            threshold=config.min_coverage_ratio,
        ),
        "spread_mean_bps": evaluate_min_gate(
            name="spread_mean_bps",
            observed=profile.spread_mean_bps,
            threshold=config.min_spread_mean_bps,
        ),
        "spread_persistence_ratio": evaluate_min_gate(
            name="spread_persistence_ratio",
            observed=profile.spread_persistence_ratio,
            threshold=config.min_spread_persistence_ratio,
        ),
        "two_sided_depth_persistence": evaluate_min_gate(
            name="two_sided_depth_persistence",
            observed=profile.two_sided_depth_persistence,
            threshold=config.min_two_sided_depth_persistence,
        ),
        "volatility_to_spread_ratio": evaluate_max_gate(
            name="volatility_to_spread_ratio",
            observed=profile.volatility_to_spread_ratio,
            threshold=config.max_volatility_to_spread_ratio,
        ),
        "post_fill_move_sample_count": evaluate_min_gate(
            name="post_fill_move_sample_count",
            observed=post_fill_move_fields["post_fill_move_min_sample_count"],
            threshold=config.min_markout_samples_per_side,
        ),
    }
    return gate_results


def is_eligible(gate_results: dict[str, GateResult]) -> bool:
    return all(gate.status == "PASS" for gate in gate_results.values())


def is_rankable(ranking_features: dict[str, float | None]) -> bool:
    """All declared ranking inputs must be available and finite."""
    return all(_is_finite(value) for value in ranking_features.values())


# Single source of truth: category -> feature -> preferred direction.
RANKING_CATEGORIES: dict[str, dict[str, Literal["higher", "lower"]]] = {
    "spread": {
        "spread_p25_bps": "higher",
        "spread_p50_bps": "higher",
        "spread_p75_bps": "higher",
        "spread_p90_bps": "higher",
    },
    "depth": {
        "bid_depth_p25": "higher",
        "bid_depth_p50": "higher",
        "ask_depth_p25": "higher",
        "ask_depth_p50": "higher",
    },
    "replenishment": {"two_sided_replenishment_ratio": "higher"},
    "volatility": {"volatility_to_spread_ratio": "lower"},
    "post_fill_move": {
        "post_fill_move_weaker_median_bps": "higher",
        "post_fill_move_worst_negative_ratio": "lower",
    },
}
# Derived views; keep feature membership and direction in sync.
RANKING_DIRECTIONS = {
    name: direction
    for features in RANKING_CATEGORIES.values()
    for name, direction in features.items()
}
RANKING_FEATURE_NAMES = tuple(RANKING_DIRECTIONS)


def build_ranking_features(
    profile: PairProfile, config: SelectorConfig
) -> dict[str, float | None]:

    post_fill_move_fields = build_post_fill_move_fields(profile, config.markout_horizon_seconds)

    features = {}

    for name in RANKING_FEATURE_NAMES:
        if name in post_fill_move_fields:
            features[name] = post_fill_move_fields[name]
        else:
            features[name] = getattr(profile, name)

    return features


def missing_ranking_features(
    ranking_features: dict[str, float | None],
) -> tuple[str, ...]:
    """Include nonfinite values as unavailable ranking observations."""
    return tuple(
        name for name, value in ranking_features.items() if not _is_finite(value)
    )


def rank_values(values: dict[str, float], *, higher_is_better: bool) -> dict[str, int]:
    """Competition ranks (1, 1, 3), with deterministic symbol order for ties."""
    if any(not _is_finite(value) for value in values.values()):
        raise ValueError("Ranking values must be finite.")
    ordered = sorted(
        values.items(),
        key=lambda item: (-item[1] if higher_is_better else item[1], item[0]),
    )
    ranks = {}
    previous_value = None
    current_rank = 0
    for position, (symbol, value) in enumerate(ordered, start=1):
        if previous_value is None or value != previous_value:
            current_rank = position
        ranks[symbol] = current_rank
        previous_value = value
    return ranks


def rank_descending(values: dict[str, float]) -> dict[str, int]:
    """Preserve the higher-is-better ranking helper for existing callers."""
    return rank_values(values, higher_is_better=True)


def normalize_ranks(ranks: dict[str, int]) -> dict[str, float]:
    """Use 1 - (rank - 1) / N; a singleton receives 1.0."""
    n = len(ranks)
    if n == 0:
        return {}
    normalized = {}
    for symbol, rank in ranks.items():
        score = 1 - (rank - 1) / n
        normalized[symbol] = score
    return normalized


def build_selection_result(
    profile: PairProfile, config: SelectorConfig
) -> SelectionResult:
    """Evaluate availability and gates; cohort-dependent scores are assigned later."""
    gate_results = evaluate_hard_gates(profile, config)
    eligible = is_eligible(gate_results)
    ranking_features = build_ranking_features(profile, config)
    rankable = eligible and is_rankable(ranking_features)
    missing = missing_ranking_features(ranking_features)
    return SelectionResult(
        symbol=profile.symbol,
        window_start=profile.window_start,
        window_end=profile.window_end,
        eligible=eligible,
        rankable=rankable,
        gate_results=gate_results,
        ranking_features=ranking_features,
        missing_ranking_features=missing,
        category_scores={},
        score=None,
        rank=None,
    )


def feature_scores(
    results: list[SelectionResult], feature_name: str
) -> dict[str, float]:
    """Normalize competition ranks within the eligible, rankable population."""
    direction = RANKING_DIRECTIONS[feature_name]
    values = {}
    for result in results:
        if not (result.eligible and result.rankable):
            continue
        value = result.ranking_features[feature_name]
        if not _is_finite(value):
            raise ValueError(
                f"{result.symbol} is rankable but {feature_name} is unavailable."
            )
        values[result.symbol] = value
    ranks = rank_values(values, higher_is_better=direction == "higher")
    return normalize_ranks(ranks)


def category_scores(
    results: list[SelectionResult], feature_names: tuple[str, ...]
) -> dict[str, float]:
    if not feature_names:
        raise ValueError("A ranking category requires at least one feature.")
    feature_score_maps = {}
    for feature_name in feature_names:
        feature_score_maps[feature_name] = feature_scores(results, feature_name)
    category_score_map = {}
    for result in results:
        if not (result.eligible and result.rankable):
            continue
        scores = []
        for feature_name in feature_names:
            score = feature_score_maps[feature_name][result.symbol]
            scores.append(score)
        category_score = sum(scores) / len(scores)
        category_score_map[result.symbol] = category_score
    return category_score_map


def build_category_score_maps(
    results: list[SelectionResult],
) -> dict[str, dict[str, float]]:
    if not RANKING_CATEGORIES:
        raise ValueError("At least one ranking category is required.")
    category_score_maps = {}
    for category_name, feature_names in RANKING_CATEGORIES.items():
        category_score_maps[category_name] = category_scores(
            results, tuple(feature_names)
        )
    return category_score_maps


def build_final_scores(
    results: list[SelectionResult], category_score_maps: dict[str, dict[str, float]]
) -> dict[str, float]:
    if not category_score_maps:
        raise ValueError("At least one ranking category is required.")
    final_scores = {}
    for result in results:
        if not (result.eligible and result.rankable):
            continue
        scores = []
        for category_scores_map in category_score_maps.values():
            score = category_scores_map[result.symbol]
            scores.append(score)
        final_score = sum(scores) / len(scores)
        final_scores[result.symbol] = final_score
    return final_scores


def build_final_ranks(final_scores: dict[str, float]) -> dict[str, int]:
    return rank_descending(final_scores)


def rank_selection_results(results: list[SelectionResult]) -> list[SelectionResult]:
    """Rank one profile per symbol; ties share rank and sort by symbol."""
    symbols = set()
    for result in results:
        if result.symbol in symbols:
            raise ValueError(
                f"Duplicate symbol {result.symbol!r}; select one window per symbol per batch."
            )
        symbols.add(result.symbol)
        if result.rankable and not result.eligible:
            raise ValueError(f"{result.symbol} cannot be rankable while rejected.")
    category_score_maps = build_category_score_maps(results)
    final_scores = build_final_scores(results, category_score_maps)
    final_ranks = build_final_ranks(final_scores)
    updated_results = []
    for result in results:
        if not (result.eligible and result.rankable):
            updated_results.append(
                replace(result, category_scores={}, score=None, rank=None)
            )
            continue
        result_category_scores = {
            category_name: score_map[result.symbol]
            for category_name, score_map in category_score_maps.items()
        }
        updated_result = replace(
            result,
            category_scores=result_category_scores,
            score=final_scores[result.symbol],
            rank=final_ranks[result.symbol],
        )
        updated_results.append(updated_result)
    updated_results.sort(
        key=lambda result: (
            result.rank is None,
            result.rank if result.rank is not None else float("inf"),
            result.symbol,
        )
    )
    return updated_results


def two_sided_min(bid_value: float | None, ask_value: float | None) -> float | None:
    """Use the weaker side; both sides must be available and finite."""
    if not _is_finite(bid_value) or not _is_finite(ask_value):
        return None
    return min(bid_value, ask_value)


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    """Return a finite ratio only with available inputs and a positive denominator."""
    if not _is_finite(numerator) or not _is_finite(denominator) or denominator <= 0:
        return None
    ratio = numerator / denominator
    return ratio if _is_finite(ratio) else None


def build_depth_fields(
    bid_depth_samples: list[tuple[float, float | None]],
    ask_depth_samples: list[tuple[float, float | None]],
    required_depth: float,
    max_gap_seconds: float | None,
) -> dict[str, float | None]:
    bid_profile = temporal_depth_profile(
        bid_depth_samples, required_depth, max_gap_seconds
    )
    ask_profile = temporal_depth_profile(
        ask_depth_samples, required_depth, max_gap_seconds
    )
    bid_p25 = time_weighted_percentile(bid_depth_samples, 0.25, max_gap_seconds)
    bid_p50 = time_weighted_percentile(bid_depth_samples, 0.5, max_gap_seconds)
    ask_p25 = time_weighted_percentile(ask_depth_samples, 0.25, max_gap_seconds)
    ask_p50 = time_weighted_percentile(ask_depth_samples, 0.5, max_gap_seconds)
    bid_persistence = bid_profile["depth_persistence_ratio"]
    ask_persistence = ask_profile["depth_persistence_ratio"]
    bid_replenishment = bid_profile["replenishment_ratio"]
    ask_replenishment = ask_profile["replenishment_ratio"]
    two_sided_persistence = two_sided_min(bid_persistence, ask_persistence)
    two_sided_replenishment = two_sided_min(bid_replenishment, ask_replenishment)
    return {
        "bid_depth_p25": bid_p25,
        "bid_depth_p50": bid_p50,
        "ask_depth_p25": ask_p25,
        "ask_depth_p50": ask_p50,
        "bid_depth_persistence_ratio": bid_persistence,
        "ask_depth_persistence_ratio": ask_persistence,
        "two_sided_depth_persistence": two_sided_persistence,
        "bid_replenishment_ratio": bid_replenishment,
        "ask_replenishment_ratio": ask_replenishment,
        "two_sided_replenishment_ratio": two_sided_replenishment,
    }


def build_volatility_fields(
    returns: list[float] | None,
    volatilities: list[float] | None,
    thresholds_bps: list[float],
    horizon_seconds: float,
    window_size: int,
    spread_p50_bps: float | None,
) -> dict[str, float | int | None]:
    volatility_profile = full_volatility_profile(
        returns, volatilities, thresholds_bps, horizon_seconds, window_size
    )
    volatility_to_spread_ratio = safe_ratio(
        volatility_profile["sigma_q90_bps"], spread_p50_bps
    )
    return {
        "volatility_horizon_seconds": volatility_profile["horizon_seconds"],
        "volatility_window_size": volatility_profile["rolling_window_size"],
        "return_count": volatility_profile["return_count"],
        "volatility_count": volatility_profile["volatility_count"],
        "sigma_q50_bps": volatility_profile["sigma_q50_bps"],
        "sigma_q75_bps": volatility_profile["sigma_q75_bps"],
        "sigma_q90_bps": volatility_profile["sigma_q90_bps"],
        "sigma_q95_bps": volatility_profile["sigma_q95_bps"],
        "sigma_q99_bps": volatility_profile["sigma_q99_bps"],
        "heteroskedasticity_ratio": volatility_profile["heteroskedasticity_ratio"],
        "volatility_to_spread_ratio": volatility_to_spread_ratio,
    }


def build_spread_fields(
    spread_samples: list[tuple[float, float | None]],
    spread_threshold_bps: float,
    max_gap_seconds: float | None,
) -> dict[str, float | None]:
    spread_profile = time_weighted_spread_profile(
        spread_samples, spread_threshold_bps, max_gap_seconds
    )
    if spread_profile is None:
        return {
            "spread_mean_bps": None,
            "spread_p25_bps": None,
            "spread_p50_bps": None,
            "spread_p75_bps": None,
            "spread_p90_bps": None,
            "spread_persistence_ratio": None,
        }
    return {
        "spread_mean_bps": spread_profile["time_weighted_mean_bps"],
        "spread_p25_bps": spread_profile["p25_time_weighted_bps"],
        "spread_p50_bps": spread_profile["p50_time_weighted_bps"],
        "spread_p75_bps": spread_profile["p75_time_weighted_bps"],
        "spread_p90_bps": spread_profile["p90_time_weighted_bps"],
        "spread_persistence_ratio": spread_profile["spread_persistence_ratio"],
    }


def build_pair_profile(
    symbol: str,
    window_start: float,
    window_end: float,
    spread_samples: list[tuple[float, float | None]],
    bid_depth_samples: list[tuple[float, float | None]],
    ask_depth_samples: list[tuple[float, float | None]],
    returns: list[float] | None,
    volatilities: list[float] | None,
    spread_threshold_bps: float,
    order_notional: float,
    max_depth_participation_ratio: float,
    volatility_thresholds_bps: list[float],
    volatility_horizon_seconds: float,
    volatility_window_size: int,
    max_gap_seconds: float | None = None,
    markout_profile=None,
    post_fill_move_profile=None,
) -> PairProfile:
    """Build window measurements from preprocessed, chronological samples.

    Times use seconds; depth and order size use matching notional units.
    Samples must lie inside the window, with ties allowed and None for missing
    values. Coverage preserves min(valid spread time, bid time, ask time) /
    window duration. This is not the exact simultaneous temporal intersection.
    Returns and volatilities must already belong to this observation window.
    """
    returns = [] if returns is None else returns
    volatilities = [] if volatilities is None else volatilities
    if not _is_finite(window_start) or not _is_finite(window_end):
        raise ValueError("window_start and window_end must be finite.")
    window_duration = window_end - window_start
    if not _is_finite(window_duration) or window_duration <= 0:
        raise ValueError(
            "window_end must exceed window_start by a finite positive duration."
        )
    for name, value in (
        ("order_notional", order_notional),
        ("max_depth_participation_ratio", max_depth_participation_ratio),
        ("volatility_horizon_seconds", volatility_horizon_seconds),
    ):
        if not _is_finite(value) or value <= 0:
            raise ValueError(f"{name} must be positive and finite.")
    if not _is_finite(spread_threshold_bps) or spread_threshold_bps < 0:
        raise ValueError("spread_threshold_bps must be nonnegative and finite.")
    if type(volatility_window_size) is not int or volatility_window_size <= 0:
        raise ValueError("volatility_window_size must be a positive integer.")
    if max_gap_seconds is not None and (
        not _is_finite(max_gap_seconds) or max_gap_seconds <= 0
    ):
        raise ValueError("max_gap_seconds must be positive and finite, or None.")
    for name, samples in (
        ("spread_samples", spread_samples),
        ("bid_depth_samples", bid_depth_samples),
        ("ask_depth_samples", ask_depth_samples),
    ):
        previous_time = window_start
        for timestamp, value in samples:
            if (
                not _is_finite(timestamp)
                or not previous_time <= timestamp <= window_end
            ):
                raise ValueError(
                    f"{name} timestamps must be finite, nondecreasing and inside the window."
                )
            if value is not None and (not _is_finite(value) or value < 0):
                raise ValueError(
                    f"{name} values must be nonnegative and finite, or None."
                )
            previous_time = timestamp
    for name, values in (
        ("returns", returns),
        ("volatilities", volatilities),
        ("volatility_thresholds_bps", volatility_thresholds_bps),
    ):
        for value in values:
            if not _is_finite(value) or (name != "returns" and value < 0):
                raise ValueError(
                    f"{name} must contain finite numbers; only returns may be negative."
                )
    required_depth = order_notional / max_depth_participation_ratio
    if not _is_finite(required_depth) or required_depth <= 0:
        raise ValueError("required_depth must be positive and finite.")

    spread_fields = build_spread_fields(
        spread_samples, spread_threshold_bps, max_gap_seconds
    )
    depth_fields = build_depth_fields(
        bid_depth_samples, ask_depth_samples, required_depth, max_gap_seconds
    )
    volatility_fields = build_volatility_fields(
        returns,
        volatilities,
        volatility_thresholds_bps,
        volatility_horizon_seconds,
        volatility_window_size,
        spread_fields["spread_p50_bps"],
    )
    sample_count = min(
        len(spread_samples), len(bid_depth_samples), len(ask_depth_samples)
    )
    spread_valid_time = sum(
        duration for _, duration in weighted_intervals(spread_samples, max_gap_seconds)
    )
    bid_valid_time = sum(
        duration
        for _, duration in weighted_intervals(bid_depth_samples, max_gap_seconds)
    )
    ask_valid_time = sum(
        duration
        for _, duration in weighted_intervals(ask_depth_samples, max_gap_seconds)
    )
    valid_observation_time = min(spread_valid_time, bid_valid_time, ask_valid_time)
    coverage_ratio = valid_observation_time / window_duration
    return PairProfile(
        symbol=symbol,
        window_start=window_start,
        window_end=window_end,
        window_duration=window_duration,
        valid_observation_time=valid_observation_time,
        coverage_ratio=coverage_ratio,
        sample_count=sample_count,
        spread_threshold_bps=spread_threshold_bps,
        order_notional=order_notional,
        max_depth_participation_ratio=max_depth_participation_ratio,
        required_depth=required_depth,
        **spread_fields,
        **depth_fields,
        **volatility_fields,
        markout_profile=markout_profile,
        post_fill_move_profile=post_fill_move_profile,
    )


def select_pairs(
    profiles: list[PairProfile], config: SelectorConfig
) -> list[SelectionResult]:
    """Evaluate one window per symbol; rank eligible pairs with all ranking features."""
    results = [build_selection_result(profile, config) for profile in profiles]
    return rank_selection_results(results)
