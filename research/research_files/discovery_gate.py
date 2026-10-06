"""Frozen exploratory gate; consumes reports, never executes R2 or trades."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
import math

GATE_VERSION = "DISCOVERY_GATE_V1"
SPREAD_DEFINITION = {
    "source": "pair_selector.build_spread_fields / pair_metrics_updated.time_weighted_percentile",
    "quantity": "(ask - bid) * 10000 / ((bid + ask) / 2)",
    "weighting": "hold valid book spread to next book/validity event; invalid values have no weight; final sample has no weight",
    "clock": "local_received_wall_clock_ms / 1000",
    "max_gap_seconds": 1.0,
    "quantile": 0.5,
}
GATE_CONFIG = {
    "version": GATE_VERSION,
    "reference_cell": {"tick_mode": "CONTINUOUS", "distance_bps": 3,
                       "rearm_delay_ms": 500, "requote_latency_ms": 250},
    "min_samples_per_side_horizon": 10,
    "horizons_seconds": [1, 5],
    "median_tolerance_formula": "min(spread_p50_bps / 4, distance_bps)",
    "spread_divisor": 4,
    "max_negative_post_fill_ratio": 0.50,
    "min_touch_supported_fill_ratio": 0.25,
    "min_release_ratio": 0.25,
    "max_bid_blocked_fraction": 0.75,
    "spread_definition": SPREAD_DEFINITION,
    "fields": {
        "spread": "window_spread_p50_bps.values[symbol]",
        "samples": "sides[side].ALL.valid_post_fill_move_{horizon}s_samples",
        "median": "sides[side].ALL.post_fill_move_{horizon}s_bps.p50",
        "negative_ratio": "sides[side].ALL.negative_post_fill_move_{horizon}s_ratio",
        "touch_ratio": "sides[side].touch_supported_fill_ratio",
        "acquired_base": "inventory.bid_acquired_base",
        "released_base": "inventory.ask_released_base",
        "blocked_fraction": "inventory.bid_blocked_observation_fraction",
        "observation_ms": "inventory.observation_monotonic_ms",
        "capital": "capital_budget_usdt_decimal",
    },
    "interpretation": "EXPLORATORY_UNVALIDATED; not P&L, edge or permission to trade",
}
DEFAULTS = {
    "recent_observation_ttl_hours": 72, "dynamic_failure_ttl_hours": 72,
    "warmup_failure_ttl_hours": 6, "universe_cache_ttl_hours": 24,
    "history_cache_ttl_days": 7, "confirmation_min_gap_hours": 6,
    "min_observation_minutes": 25,
}


def number(value, *, minimum=None, maximum=None):
    try:
        finite = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        return None
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        return None
    return value


def positive_decimal(value):
    with localcontext():
        try:
            result = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ValueError("capital budget must be a finite positive Decimal") from None
        if not result.is_finite() or result <= 0:
            raise ValueError("capital budget must be a finite positive Decimal")
    return result


def campaign_configuration(budget, *, intended_capture_minutes=30, min_market_history_days=None, **values):
    if set(values) - set(DEFAULTS):
        raise ValueError("unknown campaign configuration")
    config = {**DEFAULTS, **values}
    for key, value in config.items():
        if number(value, minimum=0) is None:
            raise ValueError(f"{key} must be a finite nonnegative number")
    if config["min_observation_minutes"] <= 0 or number(intended_capture_minutes, minimum=0) is None:
        raise ValueError("invalid observation/capture duration")
    if min_market_history_days is not None and (type(min_market_history_days) is not int or min_market_history_days <= 0):
        raise ValueError("min_market_history_days must be a positive integer or None")
    return {**config, "capital_budget_usdt_decimal": str(positive_decimal(budget)),
            "intended_capture_minutes": intended_capture_minutes,
            "min_market_history_days": min_market_history_days, "gate": deepcopy(GATE_CONFIG)}


def verify_campaign(config):
    if config.get("gate") != GATE_CONFIG:
        raise ValueError("GATE_CONFIG_MISMATCH: persisted gate differs from this code; use its matching version or a new campaign")
    validated = campaign_configuration(config["capital_budget_usdt_decimal"],
        intended_capture_minutes=config["intended_capture_minutes"],
        min_market_history_days=config["min_market_history_days"],
        **{key: config[key] for key in DEFAULTS})
    if validated != config:
        raise ValueError("CAMPAIGN_CONFIG_MISMATCH")


def evaluate_gate(report, symbol, campaign, *, capture_valid=True):
    """Missing evidence takes precedence over failure; reject budget mismatch."""
    verify_campaign(campaign)
    gate = campaign["gate"]
    def obj(value):
        return value if type(value) is dict else {}
    report = obj(report)
    metrics, missing, failed = {}, [], []
    def read(label, value, minimum=None, maximum=None):
        metrics[label] = value
        parsed = number(value, minimum=minimum, maximum=maximum)
        if parsed is None:
            missing.append(f"MISSING_OR_INVALID:{label}")
        return parsed
    scenarios = obj(report.get("stateful_queue_free_proxy")).get("scenarios", [])
    scenarios = scenarios if type(scenarios) is list else []
    selected = [s for s in scenarios if type(s) is dict and s.get("symbol") == symbol
                and all(s.get(k) == v for k, v in gate["reference_cell"].items())]
    if len(selected) != 1:
        return {"result": "NOT_EVALUABLE", "reason_codes": ["REFERENCE_CELL_MISSING_OR_DUPLICATED"], "metrics": {}}
    cell = selected[0]
    capital = cell.get("capital_budget_usdt_decimal")
    metrics["capital_budget_usdt_decimal"] = capital
    try:
        same_budget = positive_decimal(capital) == positive_decimal(campaign["capital_budget_usdt_decimal"])
    except ValueError:
        same_budget = False
    if not same_budget:
        return {"result": "REJECTED", "reason_codes": ["CAPITAL_BUDGET_MISMATCH"], "metrics": metrics}
    report_budget = obj(report.get("configuration")).get("capital_budget_usdt_decimal")
    try:
        if positive_decimal(report_budget) != positive_decimal(capital):
            missing.append("R2_CONFIGURATION_CAPITAL_MISMATCH")
    except ValueError:
        missing.append("R2_CONFIGURATION_CAPITAL_UNAVAILABLE")
    if not capture_valid or obj(report.get("metadata")).get("analyzer") != "QUOTE_DISTANCE_FILL_PROXY_V2_R2":
        missing.append("VALID_CAPTURE_OR_R2_REPORT_UNAVAILABLE")
    inv = obj(cell.get("inventory"))
    duration = read("observation_monotonic_ms", inv.get("observation_monotonic_ms"), 0)
    if duration is not None and duration < campaign["min_observation_minutes"] * 60_000:
        missing.append("OBSERVATION_TOO_SHORT")
    spread_info = obj(report.get("window_spread_p50_bps"))
    spread = read("spread_p50_bps", obj(spread_info.get("values")).get(symbol), 0)
    if spread_info.get("definition") != gate["spread_definition"]:
        missing.append("SPREAD_DEFINITION_MISSING_OR_MISMATCHED")
        spread = None
    tolerance = min(spread / gate["spread_divisor"], gate["reference_cell"]["distance_bps"]) if spread is not None else None
    metrics["tolerance_bps"] = tolerance
    for side in ("BID", "ASK"):
        side_metrics = obj(obj(cell.get("sides")).get(side))
        all_metrics = obj(side_metrics.get("ALL"))
        touch = read(f"{side}.touch_supported_fill_ratio", side_metrics.get("touch_supported_fill_ratio"), 0, 1)
        if touch is not None and touch < gate["min_touch_supported_fill_ratio"]:
            failed.append(f"{side}_TOUCH_RATIO_BELOW_MINIMUM")
        for horizon in gate["horizons_seconds"]:
            count = read(f"{side}.valid_post_fill_move_{horizon}s_samples", all_metrics.get(f"valid_post_fill_move_{horizon}s_samples"), 0)
            if count is not None and (type(count) is not int or count < gate["min_samples_per_side_horizon"]):
                missing.append(f"INSUFFICIENT_SAMPLES:{side}:{horizon}s")
            median = read(f"{side}.post_fill_move_{horizon}s_bps.p50", obj(all_metrics.get(f"post_fill_move_{horizon}s_bps")).get("p50"))
            if median is not None and tolerance is not None and median < -tolerance:
                failed.append(f"POST_FILL_MEDIAN_BELOW_TOLERANCE:{side}:{horizon}s")
            negative = read(f"{side}.negative_post_fill_move_{horizon}s_ratio", all_metrics.get(f"negative_post_fill_move_{horizon}s_ratio"), 0, 1)
            if negative is not None and negative > gate["max_negative_post_fill_ratio"]:
                failed.append(f"NEGATIVE_RATIO_ABOVE_MAXIMUM:{side}:{horizon}s")
    acquired = read("bid_acquired_base", inv.get("bid_acquired_base"), 0)
    released = read("ask_released_base", inv.get("ask_released_base"), 0)
    ratio = released / acquired if acquired is not None and acquired > 0 and released is not None else None
    metrics["release_ratio"] = ratio
    if ratio is None:
        missing.append("RELEASE_RATIO_NOT_EVALUABLE")
    elif ratio < gate["min_release_ratio"]:
        failed.append("RELEASE_RATIO_BELOW_MINIMUM")
    blocked = read("bid_blocked_observation_fraction", inv.get("bid_blocked_observation_fraction"), 0, 1)
    if blocked is not None and blocked > gate["max_bid_blocked_fraction"]:
        failed.append("BID_BLOCKED_FRACTION_ABOVE_MAXIMUM")
    return {"result": "NOT_EVALUABLE" if missing else "FAIL" if failed else "PASS",
            "reason_codes": sorted(set(missing + failed)) or ["ALL_FROZEN_CRITERIA_PASSED"],
            "metrics": metrics}
