"""Preregistered, offline sign-only study of Discovery Gate criterion D.

Run from the repository root: python -B -m research.research_files.discovery_gate_power
Results are JSON on stdout. No files, clocks, registry or network are accessed.
"""

from fractions import Fraction
from hashlib import sha256
import json
import math
import random
from statistics import NormalDist

from research.research_files import discovery_gate

GLOBAL_SEED = 20261008
REPLICATIONS = 10000
MIXTURE_ALPHA = 0.50
DIAGNOSTIC_LIMIT = 0.20
QS = (0.35, 0.40, 0.45, 0.50, 0.55, 0.60)
ZS = (0.00, 0.10, 0.30)
CELLS = ("BID 1s", "BID 5s", "ASK 1s", "ASK 5s")
PROFILES = ((10, 10, 10, 10), (30, 30, 30, 30), (60, 60, 60, 60), (10, 20, 30, 40))
MODELS = ("INDEPENDENT", "MIXED", "PERFECT")


def _probability(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("probability must be a finite number in [0,1]")
    return Fraction(str(value))


def _sample_size(n):
    if type(n) is not int or n <= 0:
        raise ValueError("sample size must be a positive integer")
    return n


def _sizes(ns):
    ns = tuple(ns)
    if len(ns) != len(CELLS):
        raise ValueError("exactly four cell sample sizes are required")
    return tuple(_sample_size(n) for n in ns)


def gate_threshold():
    """Read the authoritative current threshold; never mutate the config."""
    value = discovery_gate.GATE_CONFIG["max_negative_post_fill_ratio"]
    _probability(value)
    return value


def outcome_probabilities(q, z):
    q, z = _probability(q), _probability(z)
    return float((1-z)*q), float(z), float((1-z)*(1-q))


def outcome(uniform, p_negative, p_zero):
    """Map a valid uniform to a negative, exactly-zero or positive sign."""
    if uniform < p_negative:
        return -1
    if uniform < p_negative + p_zero:
        return 0
    return 1


def cell_passes(values):
    """Criterion D on valid synthetic signs; equality at the threshold passes."""
    values = tuple(values)
    if not values or any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
        raise ValueError("criterion D requires nonempty finite observations")
    return sum(v < 0 for v in values) / len(values) <= gate_threshold()


def binomial_pass_probability(n, q, z):
    """Exact combinatorial sum with rational decimal parameters, returned as float."""
    n = _sample_size(n)
    p = (1-_probability(z))*_probability(q)
    threshold = gate_threshold()
    return float(sum((Fraction(math.comb(n, k)) * p**k * (1-p)**(n-k)
                      for k in range(n+1) if k/n <= threshold), Fraction(0)))


def frechet_bounds(marginals):
    probabilities = tuple(float(_probability(p)) for p in marginals)
    if len(probabilities) != len(CELLS):
        raise ValueError("four marginal probabilities are required")
    return max(0.0, math.fsum(probabilities)-3), min(probabilities)


def wilson_interval(successes, trials):
    _sample_size(trials)
    if type(successes) is not int or not 0 <= successes <= trials:
        raise ValueError("success count must be an integer in [0,trials]")
    critical = NormalDist().inv_cdf(0.975)
    estimate, square = successes/trials, critical**2
    denominator = 1 + square/trials
    centre = (estimate + square/(2*trials))/denominator
    radius = critical * math.sqrt(estimate*(1-estimate)/trials + square/(4*trials**2))/denominator
    return max(0.0, centre-radius), min(1.0, centre+radius)


def scenario_seed(q, z, ns, model):
    _probability(q)
    _probability(z)
    ns = _sizes(ns)
    if model not in MODELS:
        raise ValueError("unknown dependence model")
    canonical = (f"DISCOVERY_GATE_D_POWER_V1|{GLOBAL_SEED}|q={q:.2f}|z={z:.2f}|"
                 f"n={','.join(map(str, ns))}|model={model}")
    return int.from_bytes(sha256(canonical.encode("utf-8")).digest(), "big")


def trial_outcomes(q, z, ns, model, rng):
    """One trial; each cell uses its own prefix length, with fixed draw order."""
    p_negative, p_zero, _ = outcome_probabilities(q, z)
    ns = _sizes(ns)
    if model not in MODELS:
        raise ValueError("unknown dependence model")
    cells = [[] for _ in CELLS]
    for position in range(max(ns)):
        shared = rng.random() if model != "INDEPENDENT" else None
        for i, n in enumerate(ns):
            if position >= n:
                continue
            if model == "MIXED":
                selector, independent = rng.random(), rng.random()
                uniform = shared if selector < MIXTURE_ALPHA else independent
            elif model == "PERFECT":
                uniform = shared
            else:
                uniform = rng.random()
            cells[i].append(outcome(uniform, p_negative, p_zero))
    return cells


def synthetic_label(q):
    _probability(q)
    if q <= 0.40:
        return "FAVORABLE_SIGNS"
    if q < 0.50:
        return "INTERMEDIATE"
    return "SYMMETRY_NULL" if q == 0.50 else "NEGATIVE_PREVALENCE"


def sentinel_diagnostic(q, z, ns, model, joint_pass, joint_interval):
    """Point-estimate rule and separate MC stability, exactly as preregistered."""
    if model != "MIXED" or tuple(ns) != PROFILES[-1]:
        return None
    if (q, z) == (0.35, 0.00):
        name, metric = "S1", "joint_rejection"
        estimate = 1-joint_pass
        interval = (1-joint_interval[1], 1-joint_interval[0])
        code = "LIMITED_SENSITIVITY_AT_SENTINEL"
    elif (q, z) == (0.50, 0.30):
        name, metric = "S2", "joint_pass"
        estimate, interval = joint_pass, joint_interval
        code = "TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL"
    else:
        return None
    near = interval[0] <= DIAGNOSTIC_LIMIT <= interval[1]
    return {"name": name, "metric": metric, "estimate": estimate, "interval_95": interval,
            "alert": code if estimate > DIAGNOSTIC_LIMIT else None,
            "stability": "NEAR_CRITERION" if near else "STABLE_MC"}


def analyze_scenario(q, z, ns, model, *, replications=REPLICATIONS):
    """Analytical independent case or fixed-budget dependent Monte Carlo."""
    ns = _sizes(ns)
    p_negative, _, _ = outcome_probabilities(q, z)
    if model not in MODELS:
        raise ValueError("unknown dependence model")
    exact_by_size = {n: binomial_pass_probability(n, q, z) for n in set(ns)}
    exact = tuple(exact_by_size[n] for n in ns)
    result = {"q": q, "z": z, "p_negative": p_negative, "n": ns, "model": model,
              "label": synthetic_label(q), "threshold": gate_threshold(),
              "exact_marginal_pass": exact, "frechet": frechet_bounds(exact),
              "seed": None, "replications": 0, "marginal_pass_counts": None,
              "joint_pass_count": None, "marginal_interval_95": None,
              "joint_interval_95": None, "rejection_interval_95": None, "sentinel": None}
    if model == "INDEPENDENT":
        marginals, joint = exact, math.prod(exact)
    else:
        _sample_size(replications)
        seed = scenario_seed(q, z, ns, model)
        rng = random.Random(seed)
        counts, joint_count = [0 for _ in CELLS], 0
        threshold = gate_threshold()
        for _ in range(replications):
            signs = trial_outcomes(q, z, ns, model, rng)
            passed = [sum(v < 0 for v in cell)/n <= threshold for cell, n in zip(signs, ns)]
            for i, value in enumerate(passed):
                counts[i] += value
            joint_count += all(passed)
        marginals, joint = tuple(count/replications for count in counts), joint_count/replications
        interval = wilson_interval(joint_count, replications)
        result.update(seed=seed, replications=replications, marginal_pass_counts=tuple(counts),
                      joint_pass_count=joint_count,
                      marginal_interval_95=tuple(wilson_interval(c, replications) for c in counts),
                      joint_interval_95=interval,
                      rejection_interval_95=(1-interval[1], 1-interval[0]),
                      sentinel=sentinel_diagnostic(q, z, ns, model, joint, interval))
    result.update(marginal_pass=marginals, joint_pass=joint, joint_rejection=1-joint)
    return result


def run_study():
    """Frozen 216-row grid; 144 simulated scenarios, no adaptive decisions."""
    floor = discovery_gate.GATE_CONFIG["min_samples_per_side_horizon"]
    if any(n < floor for ns in PROFILES for n in ns):
        raise ValueError("preregistered profiles do not meet the configured sample floor")
    return {"protocol": "DISCOVERY_GATE_POWER_PROTOCOL_V1", "global_seed": GLOBAL_SEED,
            "replications_per_simulated_scenario": REPLICATIONS, "mixture_alpha": MIXTURE_ALPHA,
            "cells": CELLS, "gate_threshold": gate_threshold(), "minimum_sample_floor": floor,
            "scenarios": [analyze_scenario(q, z, ns, model)
                          for q in QS for z in ZS for ns in PROFILES for model in MODELS]}


if __name__ == "__main__":
    print(json.dumps(run_study(), sort_keys=True, indent=2, allow_nan=False))
