"""Offline counterfactual of saved Targeted Research; never acquires data or changes policy.

python -B -s -m research.markout_tolerance_diagnostic --input SAVED.json --output NEW_DIR
"""
import argparse
import copy
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path
import statistics

from market_data.market_files.market_observer import build_markout_samples, build_post_fill_move_samples
from pair_selection.selector_files.pair_metrics_updated import (
    entry_edge_bps, fixed_horizon_returns, markout_curve, markout_profile, rolling_volatility,
)
from pair_selection.selector_files.pair_selector import (
    SelectorConfig, build_pair_profile, build_post_fill_move_fields, select_pairs,
)

TOLERANCES_MS = (250, 350, 400, 500, 750)
HORIZONS = (1.0, 5.0)
SIDES = ("BID", "ASK")


def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def exported(value):
    """Same JSON representation as the acquired runner: nonfinite values are unavailable."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): exported(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [exported(v) for v in value]
    return value


def canonical(value):
    return json.dumps(exported(value), sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def distribution(values):
    """Nearest-rank empirical quantiles, arithmetic median; no temporal interpolation."""
    ordered = sorted(values)
    if not ordered:
        return dict(count=0, min=None, p25=None, median=None, p75=None, p95=None, max=None)
    def quantile(q):
        return ordered[max(0, math.ceil(len(ordered)*q)-1)]
    return dict(count=len(ordered), min=ordered[0], p25=quantile(.25), median=statistics.median(ordered),
                p75=quantile(.75), p95=quantile(.95), max=ordered[-1])


def temporal_trace(proxies, mids, horizon, tolerance_seconds):
    """Trace the native first-at/after rule, retaining order, exact floats and invalid first prices."""
    trace = []
    for index, proxy in enumerate(proxies):
        target = proxy["fill_time"] + horizon
        candidate = next(((i, t, mid) for i, (t, mid) in enumerate(mids) if t >= target), None)
        curve = markout_curve(proxy["fill_time"], proxy["fill_price"], proxy["side"], mids,
                              [horizon], tolerance_seconds)
        gross = curve.get(horizon)
        edge = entry_edge_bps(proxy["fill_price"], proxy.get("entry_mid"), proxy["side"])
        lag = None if candidate is None else candidate[1]-target
        temporal = lag is not None and lag <= tolerance_seconds
        reason = ("NO_SAMPLE_AT_OR_AFTER_TARGET" if candidate is None else
                  "LAG_EXCEEDED" if not temporal else "GROSS_MARKOUT_UNAVAILABLE" if gross is None else
                  "ENTRY_EDGE_UNAVAILABLE" if edge is None else "VALID")
        post_fill = gross-edge if reason == "VALID" else None
        previous = None if candidate is None or candidate[0] == 0 else mids[candidate[0]-1][0]
        trace.append(dict(proxy_index=index, side=proxy["side"], fill_time=proxy["fill_time"], target_time=target,
            candidate_index=None if candidate is None else candidate[0],
            available_at=None if candidate is None else candidate[1],
            lag_seconds=lag, lag_ms=None if lag is None else lag*1000,
            effective_horizon_seconds=None if candidate is None else candidate[1]-proxy["fill_time"],
            previous_sample_time=previous,
            containing_gap_ms=None if previous is None else (candidate[1]-previous)*1000,
            temporal_match=temporal, reason=reason, gross_markout_bps=gross, post_fill_move_bps=post_fill))
    return trace


def validate_buffer(symbol, buffer):
    if type(buffer) is not dict or buffer.get("symbol") != symbol:
        raise ValueError(f"{symbol}: raw observation buffer missing or identity differs")
    for name in ("mid_samples", "spread_samples", "bid_depth_samples", "ask_depth_samples"):
        rows = buffer.get(name)
        if type(rows) is not list or not rows:
            raise ValueError(f"{symbol}: {name} unavailable")
        previous = -math.inf
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) != 2 or not finite(row[0]) or row[0] < previous:
                raise ValueError(f"{symbol}: invalid or nonchronological {name}; input is never sorted or repaired")
            if row[1] is not None and not finite(row[1]):
                raise ValueError(f"{symbol}: invalid numeric sample")
            previous = row[0]
    proxies = buffer.get("fill_proxy_samples")
    if type(proxies) is not list:
        raise ValueError(f"{symbol}: raw fill proxies unavailable")
    for p in proxies:
        if (type(p) is not dict or p.get("side") not in SIDES or not finite(p.get("fill_time"))
                or any(p.get(k) is not None and not finite(p[k]) for k in ("fill_price", "entry_mid"))
                or "fill_price" not in p):
            raise ValueError(f"{symbol}: invalid fill proxy")


def rebuild_profile(symbol, buffer, observation, gross, post_fill):
    returns = fixed_horizon_returns(buffer["mid_samples"], observation["volatility_horizon_seconds"],
                                    observation["max_return_lag_seconds"])
    volatility = rolling_volatility(returns, observation["volatility_window_size"])
    return build_pair_profile(symbol=symbol, window_start=buffer["window_start"], window_end=buffer["window_end"],
        spread_samples=buffer["spread_samples"], bid_depth_samples=buffer["bid_depth_samples"],
        ask_depth_samples=buffer["ask_depth_samples"], returns=returns, volatilities=volatility,
        **{k: observation[k] for k in ("spread_threshold_bps", "order_notional", "max_depth_participation_ratio",
            "volatility_thresholds_bps", "volatility_horizon_seconds", "volatility_window_size", "max_gap_seconds")},
        markout_profile=markout_profile(gross["BID"], gross["ASK"]),
        post_fill_move_profile=markout_profile(post_fill["BID"], post_fill["ASK"]))


def analyze(document):
    """Reconstruct the frozen baseline before exposing any counterfactual as qualified."""
    if type(document) is not dict or type(document.get("payload", document)) is not dict:
        raise ValueError("the report must be a JSON object")
    report = document.get("payload", document)
    if type(report.get("metadata")) is not dict or report["metadata"].get("execution_mode") != "TARGETED_RESEARCH":
        raise ValueError("a complete saved TARGETED_RESEARCH report is required")
    observation = report["configuration"]["observation"]
    if observation["markout_max_lag_seconds"] != .25 or observation["markout_horizons"] != list(HORIZONS):
        raise ValueError("this diagnostic requires the recorded 250 ms baseline at horizons 1 and 5 seconds")
    for value in (observation["sample_interval_seconds"], report["configuration"]["requested_duration_seconds"]):
        if not finite(value) or value <= 0:
            raise ValueError("recorded duration and sample interval must be positive finite numbers")
    config = SelectorConfig(**report["configuration"]["selector_config"]["contents"])
    saved_profiles = report["profiles"]
    symbols = [p["symbol"] for p in saved_profiles]
    if not symbols or len(symbols) != len(set(symbols)) or symbols != report["live_observation_symbols"]:
        raise ValueError("one saved profile and raw buffer for every observed symbol is required, in observation order")
    evidence = report["targeted_research"]["sample_evidence"]
    buffers, profiles, checks = {}, [], []
    for symbol, saved in zip(symbols, saved_profiles):
        buffer = evidence.get(symbol, {}).get("observation_buffer")
        validate_buffer(symbol, buffer)
        buffers[symbol] = buffer
        gross = build_markout_samples(buffer["fill_proxy_samples"], buffer["mid_samples"], HORIZONS, .25)
        post = build_post_fill_move_samples(buffer["fill_proxy_samples"], buffer["mid_samples"], HORIZONS, .25)
        profile = rebuild_profile(symbol, buffer, observation, gross, post)
        profiles.append(profile)
        for name, observed, acquired in (("gross_samples", gross, evidence[symbol].get("markout_samples")),
                ("post_fill_samples", post, evidence[symbol].get("post_fill_move_samples")),
                ("full_profile", asdict(profile), saved)):
            checks.append(dict(symbol=symbol, component=name, exact=canonical(observed) == canonical(acquired),
                               recomputed_sha256=sha(observed), acquired_sha256=sha(acquired)))
    selection = [asdict(r) for r in select_pairs(profiles, config)]
    checks.append(dict(symbol="COHORT", component="full_selector_results",
                       exact=canonical(selection) == canonical(report["selector_results"]),
                       recomputed_sha256=sha(selection), acquired_sha256=sha(report["selector_results"])))
    passed = all(c["exact"] for c in checks)
    output = dict(schema="STARK_MARKOUT_TOLERANCE_DIAGNOSTIC_V1", baseline_verification=dict(passed=passed, checks=checks),
        source_git_head=report["metadata"].get("git_head"), selector_config=asdict(config),
        semantics=dict(clock="LOCAL_RECEIVE_TIME_SECONDS_AS_RECORDED", match="FIRST_RECORDED_SAMPLE_AT_OR_AFTER_TARGET",
            boundary="lag_seconds <= tolerance_ms / 1000; no rounding before comparison",
            post_fill="native gross markout minus native entry edge, in bps of fill price",
            orders="FILL_PROXIES_ONLY", interpolation=False, source_freshness_reconstruction="UNAVAILABLE_PER_SAMPLE",
            selector_horizon_seconds=config.markout_horizon_seconds, production_policy_changed=False),
        rows=[], selector_counterfactuals=[], sampling={})
    if not passed:
        output["status"] = "BASELINE_MISMATCH_NO_QUALIFIED_COUNTERFACTUAL"
        return output
    for tolerance in TOLERANCES_MS:
        changed_profiles = []
        for original in profiles:
            symbol, buffer = original.symbol, buffers[original.symbol]
            proxies, mids = buffer["fill_proxy_samples"], buffer["mid_samples"]
            gross = build_markout_samples(proxies, mids, HORIZONS, tolerance/1000)
            post = build_post_fill_move_samples(proxies, mids, HORIZONS, tolerance/1000)
            changed = replace(original, markout_profile=markout_profile(gross["BID"], gross["ASK"]),
                              post_fill_move_profile=markout_profile(post["BID"], post["ASK"]))
            changed_profiles.append(changed)
            for horizon in HORIZONS:
                trace = temporal_trace(proxies, mids, horizon, tolerance/1000)
                for side in SIDES:
                    subset = [r for r in trace if r["side"] == side]
                    usable = [r["post_fill_move_bps"] for r in subset if r["reason"] == "VALID"]
                    if usable != post[side][horizon]:
                        raise AssertionError("trace and native post-fill calculation disagree")
                    stats = changed.post_fill_move_profile[side][horizon]
                    lags = [r["lag_ms"] for r in subset if r["lag_ms"] is not None]
                    accepted = [r["lag_ms"] for r in subset if r["temporal_match"]]
                    output["rows"].append(dict(symbol=symbol, side=side, horizon_seconds=horizon, tolerance_ms=tolerance,
                        raw_proxies=len(subset), temporal_matches=len(accepted), temporal_discarded=len(subset)-len(accepted),
                        no_sample_after_target=sum(r["candidate_index"] is None for r in subset),
                        lag_exceeded=sum(r["reason"] == "LAG_EXCEEDED" for r in subset), usable_post_fill_samples=len(usable),
                        post_fill_unavailable_after_temporal_match=sum(r["temporal_match"] and r["reason"] != "VALID" for r in subset),
                        post_fill_stats=stats, negative_percent=None if stats is None else 100*stats["negative_ratio"],
                        negative_count=None if stats is None else sum(v < 0 for v in usable),
                        gross_stats=changed.markout_profile[side][horizon],
                        all_candidate_lag_ms=distribution(lags), accepted_lag_ms=distribution(accepted),
                        rejected_lag_ms=distribution([r["lag_ms"] for r in subset if r["lag_ms"] is not None and not r["temporal_match"]]),
                        horizon_feature_readout=build_post_fill_move_fields(changed, horizon), trace=subset))
        output["selector_counterfactuals"].append(dict(tolerance_ms=tolerance,
            results=[asdict(r) for r in select_pairs(changed_profiles, config)]))
    for original in profiles:
        buffer = buffers[original.symbol]
        mids = buffer["mid_samples"]
        gaps = [(mids[i][0]-mids[i-1][0])*1000 for i in range(1, len(mids))]
        output["sampling"][original.symbol] = dict(recorded_samples=len(mids), coverage_ratio=original.coverage_ratio,
            window_duration_seconds=original.window_duration, spread_median_bps=original.spread_p50_bps,
            recorded_mid_gap_ms=distribution(gaps), gaps_over_max_gap=sum(g>observation["max_gap_seconds"]*1000 for g in gaps),
            diagnostics=copy.deepcopy(report["observation_diagnostics"].get(original.symbol, {})))
    duration = report["configuration"]["requested_duration_seconds"]
    interval = observation["sample_interval_seconds"]
    output["sampling_alternatives"] = [dict(interval_ms=ms,
        nominal_attempts_per_symbol=math.ceil(duration/(ms/1000)),
        nominal_work_and_buffer_multiplier=interval/(ms/1000),
        idealized_uniform_phase_acceptance_at_250ms=min(1., .25/(ms/1000))) for ms in (500,250,200,100)]
    output["status"] = "BASELINE_VERIFIED_COUNTERFACTUAL_ONLY"
    return exported(output)


def markdown(report):
    lines = ["# Markout tolerance — diagnostico offline", "",
        f"Baseline 250 ms: **{'EXACT MATCH' if report['baseline_verification']['passed'] else 'MISMATCH'}**.",
        "Confronto canonico JSON di campioni, profili integrali e risultati integrali del Selector. Nessuna acquisizione o modifica di policy.", ""]
    if not report["baseline_verification"]["passed"]:
        return "\n".join(lines) + "\nControfattuale non qualificato: consultare i confronti JSON.\n"
    def fmt(value):
        return "UNAVAILABLE" if value is None else f"{value:.6g}"
    lines += ["| Coppia | Lato | Orizzonte s | Tolleranza ms | Proxy | Match | Scartati | Mediana post-fill bps | Negativi % | Lag accettato med/max ms |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in report["rows"]:
        stats = r["post_fill_stats"] or {}
        lag = r["accepted_lag_ms"]
        lines.append(f"| {r['symbol']} | {r['side']} | {r['horizon_seconds']:g} | {r['tolerance_ms']} | {r['raw_proxies']} | "
            f"{r['temporal_matches']} | {r['temporal_discarded']} | {fmt(stats.get('median_markout_bps'))} | "
            f"{fmt(r['negative_percent'])} | {fmt(lag['median'])}/{fmt(lag['max'])} |")
    lines += ["", "## Selector: configurazione originale invariata", "",
        "| Tolleranza ms | Coppia | Feature mancanti | Eligible | Rankable | Gate non PASS |", "|---:|---|---|---|---|---|"]
    for scenario in report["selector_counterfactuals"]:
        for r in scenario["results"]:
            failed = ", ".join(k+":"+v["status"] for k,v in r["gate_results"].items() if v["status"] != "PASS")
            lines.append(f"| {scenario['tolerance_ms']} | {r['symbol']} | {', '.join(r['missing_ranking_features']) or 'nessuna'} | "
                         f"{r['eligible']} | {r['rankable']} | {failed or 'nessuno'} |")
    lines += ["", "Il readout delle feature a 5 s nel JSON è diagnostico: l'orizzonte del Selector resta quello acquisito. "
        "La coverage, la freshness e gli altri gate non vengono ricalcolati con limiti più larghi. "
        "Le distribuzioni e ogni proxy (target, primo campione, lag, causa di scarto e tempo effettivo) sono nel JSON.", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new directory; never overwrite the input")
    args = parser.parse_args(argv)
    try:
        raw = args.input.read_bytes()
        from orchestration.contracts import strict_loads
        document = strict_loads(raw)
        result = analyze(document)
        source_paths = [Path(__file__), Path(__file__).resolve().parents[1]/"market_data/market_files/market_observer.py",
                        Path(__file__).resolve().parents[1]/"pair_selection/selector_files/pair_metrics_updated.py",
                        Path(__file__).resolve().parents[1]/"pair_selection/selector_files/pair_selector.py"]
        result["provenance"] = dict(input_sha256=hashlib.sha256(raw).hexdigest(), input_path=str(args.input.resolve()),
            source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths})
        args.output.mkdir(parents=True, exist_ok=False)
        payload = json.dumps(result, indent=2, allow_nan=False).encode("utf-8") + b"\n"
        (args.output/"diagnostic.json").write_bytes(payload)
        (args.output/"diagnostic.md").write_bytes(markdown(result).encode("utf-8"))
        print(result["status"], args.output.resolve())
        return 0 if result["baseline_verification"]["passed"] else 2
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"OFFLINE_DIAGNOSTIC_UNAVAILABLE: {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
