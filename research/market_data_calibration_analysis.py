"""Offline analysis of a Market Data Calibration campaign under its pre-registered decision rule.

python -B -s -m research.market_data_calibration_analysis --plan PLAN.json --evidence-root DIR --output DIR

Reads the append-only ledger, each window's verified readout (temporal.json) and its acquisition (digest checked
against the ledger). Every window is reported, failures included; only QUALIFIED windows enter the A/C comparison.
The pooled 1 s markout lag uses the readout's own matching function (temporal_trace) on the native buffers.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics

from research.markout_tolerance_diagnostic import temporal_trace


def quantile(values, q):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * q) - 1)] if ordered else None


def window_metrics(directory, row, plan):
    readout = json.loads((directory / "readout" / "temporal.json").read_bytes())
    raw = (directory / "session.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["acquisition_sha256"] or readout["input_sha256"] != row["acquisition_sha256"]:
        raise ValueError(f"{row['label']}: acquisition digest differs from the ledger/readout")
    session = json.loads(raw)
    pair = readout["pairs"][0]
    obs, warm = pair["observation"], pair["warmup"]
    span = readout["phase_costs_measured"]["OBSERVATION"]["monotonic_span_ns"] / 1e9
    accepted = obs["outcomes"].get("ACCEPTED", 0)
    attempts = obs["attempt_rows"]
    buffer = session["targeted_research"]["sample_evidence"][pair["symbol"]]["observation_buffer"]
    tolerance = plan["markout_tolerance_ms"] / 1000
    pooled = {}
    for horizon in (1.0, 5.0):
        trace = temporal_trace(buffer["fill_proxy_samples"], buffer["mid_samples"], horizon, tolerance)
        lags = [r["lag_ms"] for r in trace if r["post_fill_move_bps"] is not None]
        pooled[str(horizon)] = dict(samples=len(lags), lag_p50_ms=statistics.median(lags) if lags else None,
                                    lag_p95_ms=quantile(lags, .95), raw_proxies=len(trace))
    markouts = {f"{m['horizon_seconds']}s_{m['side']}": dict(raw=m["raw_proxies"], matches=m["temporal_matches"],
                post_fill=m["post_fill_samples"], lag_p95_ms=m["accepted_lag_ms"]["p95"])
                for m in pair["markouts"] if m["tolerance_ms"] == plan["markout_tolerance_ms"]}
    distinct = accepted - obs["identical_count"]
    return dict(
        observation_span_seconds=span, attempts=attempts, accepted=accepted,
        accepted_fraction=accepted / attempts if attempts else None,
        accepted_per_second=accepted / span, distinct_snapshots_per_second=distinct / span,
        new_watch_return_records_per_second=pair["accepted_record_feed_comparisons"]["with_new_watch_return"] / span,
        identical_ratio=obs["identical_ratio"], rejections=obs["reasons"],
        rejection_fraction=(attempts - accepted) / attempts if attempts else None,
        ages_ms={k: dict(p50=v["p50"], p95=v["p95"], p99=v["p99"], max=v["max"]) for k, v in obs["ages_ms"].items()},
        oversleep_p95_ms=obs["scheduler_oversleep_ms"]["p95"], oversleep_p50_ms=obs["scheduler_oversleep_ms"]["p50"],
        final_drift_ms=obs["final_cumulative_wake_delay_ms"],
        drift_per_attempt_ms=obs["final_cumulative_wake_delay_ms"] / attempts if attempts else None,
        loop_body_p95_ms=obs["loop_body_before_dispatch_ms"]["p95"], callback_p95_ms=obs["callback_ms"]["p95"],
        record_p95_ms=obs["record_ms"]["p95"],
        record_wall_gap_p95_s=pair["record_wall_gaps_seconds"]["p95"],
        record_wall_gap_max_s=pair["record_wall_gaps_seconds"]["max"],
        gaps_over_one_second=pair["gaps_over_one_second"],
        native_coverage=pair["coverage"]["native_coverage_ratio"],
        intersection_coverage=pair["coverage"]["intersection_coverage_ratio"],
        markouts=markouts, pooled_markout=pooled,
        warmup_attempts=warm["native_evaluations"], warmup_outcomes=warm["outcomes"],
        warmup_seconds=readout["phase_costs_measured"]["WARMUP"]["monotonic_span_ns"] / 1e9,
        runner_wall_seconds=row["runner"]["wall_seconds"], runner_cpu_seconds=row["runner"]["cpu_seconds"],
        runner_peak_working_set=row["runner"]["peak_working_set"],
        observation_cpu_seconds=readout["phase_costs_measured"]["OBSERVATION"]["process_cpu_ns"] / 1e9,
        writer_cpu_seconds=readout["resources_measured"]["writer_thread_cpu_ns"] / 1e9,
        telemetry_bytes=readout["disk"]["evidence_bytes"], evidence_bytes=row["evidence_bytes"],
        session_json_bytes=len(raw),
        profile_build_ms=readout["phase_costs_measured"]["PROFILE_BUILD"]["monotonic_span_ns"] / 1e6)


def mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def decide(windows, plan):
    """Block-level comparison of the pre-registered criteria (protocol: every qualified block must agree)."""
    blocks = {}
    for name, members in plan["blocks"].items():
        labels = {label: config for label, config in members}
        rows = [w for w in windows if w["label"] in labels and w["qualified"]]
        a = [w["metrics"] for w in rows if w["config"] == "A"]
        c = [w["metrics"] for w in rows if w["config"] == "C"]
        if not a or not c:
            blocks[name] = dict(status="NOT_COMPARABLE", qualified_A=len(a), qualified_C=len(c))
            continue
        lag = lambda ms: mean([m["pooled_markout"]["1.0"]["lag_p95_ms"] for m in ms])
        gap = lambda ms: mean([m["record_wall_gap_p95_s"] for m in ms])
        info = lambda ms: mean([m["new_watch_return_records_per_second"] for m in ms])
        distinct = lambda ms: mean([m["distinct_snapshots_per_second"] for m in ms])
        all_in = [w for w in windows if w["label"] in labels]
        failures = lambda config: sum(not w["qualified"] for w in all_in if w["config"] == config)
        budget = plan["resource_budget_per_window"]
        within = all(m["runner_peak_working_set"] <= budget["peak_working_set_bytes"]
                     and m["runner_cpu_seconds"] <= budget["process_cpu_fraction_of_wall"] * m["runner_wall_seconds"]
                     and m["evidence_bytes"] <= budget["evidence_bytes"] for m in c)
        criteria = dict(
            c1_markout_lag_p95_lower=None if lag(a) is None or lag(c) is None else lag(c) < lag(a),
            c1_record_gap_p95_lower=gap(c) < gap(a),
            c2_new_watch_return_rate_higher=info(c) > info(a),
            c3_costs_within_budget=within,
            c4_reliability_not_worse=failures("C") <= failures("A"),
            c5_readouts_complete=True)
        blocks[name] = dict(status="COMPARED", qualified_A=len(a), qualified_C=len(c), criteria=criteria,
                            values=dict(markout_lag_p95_1s_ms=dict(A=lag(a), C=lag(c)),
                                        record_gap_p95_s=dict(A=gap(a), C=gap(c)),
                                        new_watch_return_records_per_s=dict(A=info(a), C=info(c)),
                                        secondary_distinct_snapshots_per_s=dict(A=distinct(a), C=distinct(c)),
                                        failures=dict(A=failures("A"), C=failures("C"))))
    compared = [b for b in blocks.values() if b["status"] == "COMPARED"]
    if len(compared) < 2:
        verdict = "INSUFFICIENT_EVIDENCE"
    elif any(v is None for b in compared for v in b["criteria"].values()):
        verdict = "INSUFFICIENT_EVIDENCE"
    elif all(all(b["criteria"].values()) for b in compared):
        verdict = "C_RECOMMENDED_UNDER_PROTOCOL"
    else:
        verdict = "NOT_DEMONSTRATED"
    return dict(blocks=blocks, verdict=verdict,
                caveats=["block-level sign agreement over <=3 blocks: one-sided sign test cannot go below p=0.125",
                         "windows at different times: no causal attribution to the sampling interval alone",
                         "criterion 2 saturates when the ticker channel returns at every attempt (see report)"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    plan_raw = args.plan.read_bytes()
    plan = json.loads(plan_raw)
    rows = [json.loads(l) for l in (args.evidence_root / "ledger.ndjson").read_text(encoding="utf-8").splitlines()]
    if any(r["plan_sha256"] != hashlib.sha256(plan_raw).hexdigest() for r in rows):
        raise SystemExit("plan differs from the one recorded in the ledger")
    windows = []
    for row in rows:
        directory = args.evidence_root / "windows" / f"{row['index']:02d}_{row['label']}"
        entry = dict(label=row["label"], config=row["config"], index=row["index"], window_class=row["window_class"],
                     qualified=row["qualified"], reasons=row["reasons"], started_utc=row["started_utc"],
                     git_head=row["git_head"], runner=row["runner"], evidence_bytes=row["evidence_bytes"])
        if row["qualified"]:
            entry["metrics"] = window_metrics(directory, row, plan)
        windows.append(entry)
    result = dict(schema="STARK_MARKET_DATA_CALIBRATION_ANALYSIS_V1",
                  plan_sha256=hashlib.sha256(plan_raw).hexdigest(), windows=windows, decision=decide(windows, plan))
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "analysis.json").write_text(json.dumps(result, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(result["decision"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
