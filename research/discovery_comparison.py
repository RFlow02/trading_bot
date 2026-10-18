"""Offline, reproducible comparison of discovery policies on one recorded public snapshot.

python -B -s -m research.discovery_comparison --report RESEARCH_REPORT.json --output COMPARISON.json

Reads only the snapshot already stored in a Balanced research report (raw markets, tickers, API symbols and the
declared prescreen filters); no network. The prescreen is rebuilt with the frozen primitives and must reproduce the
recorded prescreen exactly, otherwise the comparison stops. Every policy is evaluated on the identical candidate
rows. Metrics describe the sample (diversity, cheap-snapshot liquidity, listing state, stability under small
snapshot perturbations, acquisition cost); recorded observation outcomes exist only for the symbols that were
actually observed and are reported as such. Nothing here measures edge or expected profit.
"""
import argparse
from argparse import Namespace
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import random
import statistics

from pair_selection.selector_files.discovery_policy import BALANCED, LEGACY, PARETO, DiscoveryConfig, allocate, digest
from pair_selection.selector_files.market_universe_updated import (
    filter_budget_compatible, filter_gate0, prescreen_market_making_candidates,
)
from research.research_files.balanced_discovery import audit_universe

POLICIES = (LEGACY, BALANCED, PARETO)
PERTURBATION_SEEDS = 200
PERTURBATION_SIGMA = 0.05  # multiplicative lognormal noise on spread and volume: a nearby, not a different, snapshot


def load_report(path):
    data = json.loads(Path(path).read_bytes())
    return data.get("payload", data)


def rebuild_prescreen(report):
    """The runner's Balanced prescreen path on the recorded snapshot, verified against the recorded rows."""
    discovery, prescreen = report["discovery"], report["configuration"]["prescreen"]
    args = Namespace(**prescreen)
    markets, tickers, api = discovery["raw_market_metadata"], discovery["raw_tickers"], set(discovery["api_symbols"])
    safe, audit = audit_universe(markets, api, tickers, args)
    eligible, _ = filter_gate0(safe, api)
    compatible = filter_budget_compatible(eligible, tickers, args.budget)
    rows = prescreen_market_making_candidates(compatible, tickers, args.min_quote_volume, args.min_spread_bps,
                                              args.max_spread_bps)
    recorded = sorted(r["symbol"] for r in report["prescreen_candidates"])
    if sorted(r["symbol"] for r in rows) != recorded:
        raise ValueError("rebuilt prescreen differs from the recorded prescreen; comparison refused")
    for row in rows:
        row["market_id"] = markets[row["symbol"]]["id"]
    return rows, args, audit


def snapshot_features(report, symbol, audit_by_symbol):
    ticker = report["discovery"]["raw_tickers"][symbol]

    def notional(price, quantity):
        return price * quantity if isinstance(quantity, (int, float)) and math.isfinite(quantity) else None
    bid, ask = notional(ticker["bid"], ticker.get("bidVolume")), notional(ticker["ask"], ticker.get("askVolume"))
    return dict(top_bid_notional=bid, top_ask_notional=ask,
                min_top_notional=None if bid is None or ask is None else min(bid, ask),
                listing_status=audit_by_symbol[symbol]["listing_risk"]["status"])


def summarize(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return dict(n=len(values), min=min(values), median=statistics.median(values), max=max(values))


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def evaluate(rows, budget, policy, config):
    allocation = allocate(rows, budget, config, algorithm=policy)
    return allocation, allocation["selected_symbols"]


def cells(allocation):
    return [(r["spread_bin"], r["volume_bin"]) for r in allocation["candidates"] if r["selected"]]


def outcomes(report):
    """Recorded per-symbol observation outcomes (only symbols that were really observed)."""
    result = {}
    for symbol, row in report["observation_diagnostics"].items():
        profile = next((p for p in report["profiles"] if p["symbol"] == symbol), None)
        selector = next((r for r in report["selector_results"] if r["symbol"] == symbol), None)
        result[symbol] = dict(
            warmup=row.get("warmup_status"), book_consumable=row.get("book_consumable"),
            recorded_fraction=(row["recorded_samples"] / row["sample_attempts"]
                               if row.get("sample_attempts") else None),
            coverage_ratio=None if profile is None else profile.get("coverage_ratio"),
            selector_eligible=None if selector is None else selector["eligible"],
            failed_gates=None if selector is None else sorted(
                k for k, g in selector["gate_results"].items() if g["status"] != "PASS"))
    return result


def acquisition_efficiency(report):
    """Pre-registered informativeness metric (docs/ENGINEERING_OPTIMIZATION_V1/PREREGISTRATION.md).

    A profile is COMPLETE when the selector evaluated every gate (no UNAVAILABLE gate, no missing ranking
    feature), whatever the PASS/FAIL outcome: it is information about the market, not a judgement of it.
    Slot-minutes are the budgeted observation capacity: members x requested duration, per window.
    """
    duration = report["configuration"]["requested_duration_seconds"]
    windows = (report.get("discovery") or {}).get("observation_windows") or (
        report.get("targeted_research") or {}).get("observation_windows") or (
        [dict(members=report["live_observation_symbols"])] if report["live_observation_symbols"] else [])
    slot_minutes = sum(len(w.get("members") or w.get("symbols") or []) for w in windows) * duration / 60
    complete = [r["symbol"] for r in report["selector_results"]
                if not r["missing_ranking_features"] and all(g["status"] != "UNAVAILABLE"
                                                             for g in r["gate_results"].values())]
    gates = [g for r in report["selector_results"] for g in r["gate_results"].values()]
    probe = (report.get("discovery") or {}).get("probe") or {}
    probe_seconds = probe.get("parameters", {}).get("probe_sample_attempts", 0) * report["configuration"]["sample_interval_seconds"]
    probe_minutes = sum(len(b["members"]) for b in probe.get("batches", [])) * probe_seconds / 60
    observed = len({s for w in windows for s in (w.get("members") or w.get("symbols") or [])})
    return dict(schema="STARK_ACQUISITION_EFFICIENCY_V1", windows=len(windows), observed_candidates=observed,
                slot_minutes=slot_minutes, probe_slot_minutes=probe_minutes,
                complete_profiles=len(complete), complete_symbols=sorted(complete),
                complete_profiles_per_slot_hour=(len(complete) / ((slot_minutes + probe_minutes) / 60)
                                                 if slot_minutes + probe_minutes else None),
                evaluable_gate_fraction=(sum(g["status"] != "UNAVAILABLE" for g in gates) / len(gates)
                                         if gates else None),
                eligible_profiles=sum(r["eligible"] for r in report["selector_results"]))


def compare(report, *, seeds=PERTURBATION_SEEDS, sigma=PERTURBATION_SIGMA):
    rows, args, audit = rebuild_prescreen(report)
    audit_by_symbol = {r["symbol"]: r for r in audit}
    config = DiscoveryConfig()
    budgets = sorted({args.live_candidate_count, args.prescreen_count})
    observed = outcomes(report)
    result = dict(schema="STARK_DISCOVERY_COMPARISON_V1", semantics="SAMPLE_DESCRIPTION_NOT_EDGE_OR_PROFIT",
                  snapshot=dict(snapshot_at_ms=report["discovery"]["snapshot_at_ms"],
                                universe_count=report["discovery"]["universe_count"],
                                prescreen_count=len(rows), prescreen_sha256=digest(sorted(r["symbol"] for r in rows))),
                  parameters=dict(prescreen=vars(args), discovery=asdict(config),
                                  perturbation=dict(seeds=seeds, sigma=sigma, kind="lognormal multiplicative")),
                  observed_outcomes=observed, recorded_efficiency=acquisition_efficiency(report), policies={})
    for policy in POLICIES:
        per_budget = {}
        for budget in budgets:
            allocation, selected = evaluate(rows, budget, policy, config)
            features = [snapshot_features(report, s, audit_by_symbol) for s in selected]
            by_symbol = {r["symbol"]: r for r in allocation["candidates"]}
            stability, cell_stability = [], []
            for seed in range(seeds):
                rng = random.Random(seed)
                noisy = [dict(r, spread_bps=r["spread_bps"] * math.exp(rng.gauss(0, sigma)),
                              quote_volume=r["quote_volume"] * math.exp(rng.gauss(0, sigma))) for r in rows]
                noisy_allocation, noisy_selected = evaluate(noisy, budget, policy, config)
                stability.append(jaccard(selected, noisy_selected))
                cell_stability.append(jaccard(cells(allocation), cells(noisy_allocation)))
            known = {s: observed[s] for s in selected if s in observed}
            per_budget[str(budget)] = dict(
                selected=selected, selected_sha256=digest(selected), coverage=allocation["coverage"],
                spread_bps=summarize([by_symbol[s]["spread_bps"] for s in selected]),
                quote_volume=summarize([by_symbol[s]["quote_volume"] for s in selected]),
                spread_quantile_range=(max(by_symbol[s]["spread_quantile"] for s in selected)
                                       - min(by_symbol[s]["spread_quantile"] for s in selected)) if selected else None,
                volume_quantile_range=(max(by_symbol[s]["volume_quantile"] for s in selected)
                                       - min(by_symbol[s]["volume_quantile"] for s in selected)) if selected else None,
                min_top_notional=summarize([f["min_top_notional"] for f in features]),
                listing_status={k: sum(f["listing_status"] == k for f in features)
                                for k in sorted({f["listing_status"] for f in features})},
                stability_jaccard=dict(mean=statistics.fmean(stability), min=min(stability),
                                       identical_fraction=sum(v == 1.0 for v in stability) / len(stability)),
                cell_stability_jaccard=dict(mean=statistics.fmean(cell_stability), min=min(cell_stability)),
                recorded_outcomes=dict(known=len(known), unknown=len(selected) - len(known),
                                       warmup_failed=sum(v["warmup"] == "FAILED" for v in known.values()),
                                       profiled=sum(v["coverage_ratio"] is not None for v in known.values())))
        result["policies"][policy] = per_budget
    result["comparison_sha256"] = digest(result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    raw = args.report.read_bytes()
    result = compare(load_report(args.report))
    result["input"] = dict(path=str(args.report), sha256=hashlib.sha256(raw).hexdigest())
    args.output.write_text(json.dumps(result, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    for policy, budgets in result["policies"].items():
        for budget, row in budgets.items():
            print(policy, budget, row["selected"], "cells", row["coverage"]["selected_cells"],
                  "stability", round(row["stability_jaccard"]["mean"], 3),
                  "cell_stability", round(row["cell_stability_jaccard"]["mean"], 3), "known", row["recorded_outcomes"])
    print("output:", args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
