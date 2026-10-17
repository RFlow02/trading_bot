"""Offline saved-snapshot comparison; no exchange import or acquisition.

python -B -m research.compare_balanced_discovery --snapshot FILE --budget 5 --output DIR
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import random
from time import perf_counter

from orchestration.contracts import strict_loads
from pair_selection.selector_files.discovery_policy import (
    BALANCED, LEGACY, PARETO, DiscoveryConfig, allocate, coverage, prepare,
)


def compare(rows, budget, config=None):
    config = config or DiscoveryConfig()
    algorithms = {}
    for name in (LEGACY, PARETO, BALANCED):
        started = perf_counter()
        result = allocate(rows, budget, config, algorithm=name)
        elapsed = perf_counter()-started
        shuffled = list(reversed(rows))
        invariant = allocate(shuffled, budget, config, algorithm=name)["allocation_sha256"] == result["allocation_sha256"]
        # Local perturbation sensitivity is reported, not hidden by claiming general stability.
        overlaps = []
        chosen = set(result["selected_symbols"])
        for seed in range(10):
            rng = random.Random(seed)
            perturbed = [dict(r, spread_bps=r["spread_bps"]*(1+rng.uniform(-.001,.001)),
                              quote_volume=r["quote_volume"]*(1+rng.uniform(-.001,.001))) for r in rows]
            new = set(allocate(perturbed, budget, config, algorithm=name)["selected_symbols"])
            overlaps.append(len(chosen & new)/len(chosen | new) if chosen | new else 1.0)
        algorithms[name] = dict(allocation=result, wall_seconds=elapsed, permutation_invariant=invariant,
                                perturbation_jaccard_min=min(overlaps), perturbation_jaccard_mean=sum(overlaps)/len(overlaps),
                                acquisitions_performed=0)
    return dict(schema="STARK_DISCOVERY_COMPARISON_V1", parameters=asdict(config), budget=budget,
                candidates=len(rows), algorithms=algorithms,
                observation_metrics=dict(usable_fraction=None, rankable_fraction=None,
                                         reason="NOT_MEASURABLE_FROM_A_TICKER_SNAPSHOT"),
                decision=dict(chosen=BALANCED, basis="MARGINAL_AND_JOINT_QUANTILE_COVERAGE_WITHOUT_MONOTONE_UTILITY",
                              limitation="DIVERSITY_IS_NOT_EXECUTABILITY_OR_PROFIT"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--budget", type=int, default=5)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    data = strict_loads(args.snapshot.read_bytes())
    rows = data["prescreen_candidates"]
    if (type(rows) is not list or data.get("pipeline_counts", {}).get("prescreen_candidate_count") != len(rows)
            or any(type(r) is not dict for r in rows)):
        raise ValueError("complete saved prescreen with reconciled candidate count required")
    config = DiscoveryConfig(**strict_loads(args.config.read_bytes())) if args.config else DiscoveryConfig()
    clean, rejected = prepare(rows, config)
    if len(clean) != len(rows) or rejected:
        raise ValueError("snapshot has invalid or duplicate candidates; audit before benchmarking")
    result = compare(rows, args.budget, config)
    raw = args.snapshot.read_bytes()
    result["source"] = dict(sha256=hashlib.sha256(raw).hexdigest(), metadata=data.get("metadata"),
                            pipeline_counts=data.get("pipeline_counts"), raw_universe_available="discovery" in data)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/"source_snapshot.json").write_bytes(raw)
    path = args.output/"comparison.json"
    path.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    (args.output/"MANIFEST.json").write_text(json.dumps({p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (args.output/"source_snapshot.json", path)}, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({name: dict(coverage=r["allocation"]["coverage"], selected=r["allocation"]["selected_symbols"],
                               seconds=r["wall_seconds"], stability=r["perturbation_jaccard_mean"])
                      for name, r in result["algorithms"].items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
