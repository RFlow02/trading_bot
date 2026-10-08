"""Deterministic algorithm checks, distinct from the preregistered study budget."""

import ast
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import inspect
import itertools
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import unittest
from unittest.mock import patch

from pair_selection.selector_files.pair_metrics_updated import negative_ratio
from research.research_files import discovery_gate
from research.research_files import discovery_gate_power as power


class ScriptedUniforms:
    def __init__(self, values):
        self.values = iter(values)
        self.draws = 0

    def random(self):
        self.draws += 1
        return next(self.values)


class DiscoveryGatePowerTests(unittest.TestCase):
    def test_threshold_is_read_from_canonical_config(self):
        self.assertEqual(power.gate_threshold(), discovery_gate.GATE_CONFIG["max_negative_post_fill_ratio"])
        with patch.dict(discovery_gate.GATE_CONFIG, max_negative_post_fill_ratio=0.20):
            self.assertEqual(power.binomial_pass_probability(10, .5, 0), 56/1024)
            self.assertTrue(power.cell_passes([-1]*2 + [0]*8))
            self.assertFalse(power.cell_passes([-1]*3 + [0]*7))
            result = power.analyze_scenario(1, 0, (10,)*4, "PERFECT", replications=5)
            self.assertEqual(result["threshold"], .20)
            self.assertEqual(result["joint_pass"], 0)

    def test_invalid_threshold_is_rejected(self):
        for threshold in (None, True, float("nan"), float("inf"), -.01, 1.01):
            with self.subTest(threshold=threshold):
                with patch.dict(discovery_gate.GATE_CONFIG, max_negative_post_fill_ratio=threshold):
                    with self.assertRaises(ValueError):
                        power.gate_threshold()

    def test_q_zero_never_generates_negative(self):
        self.assertEqual(power.outcome_probabilities(0, .30), (0, .30, .70))
        for model in power.MODELS:
            result = power.analyze_scenario(0, .30, power.PROFILES[-1], model, replications=12)
            self.assertEqual(result["joint_pass"], 1)

    def test_q_one_and_no_ties_always_reject(self):
        self.assertEqual(power.outcome_probabilities(1, 0), (1, 0, 0))
        for model in power.MODELS:
            result = power.analyze_scenario(1, 0, power.PROFILES[-1], model, replications=12)
            self.assertEqual(result["joint_pass"], 0)
            self.assertEqual(result["joint_rejection"], 1)

    def test_z_zero_has_no_zero_outcomes(self):
        for model in power.MODELS:
            signs = power.trial_outcomes(.5, 0, (60,)*4, model, random.Random(5))
            self.assertEqual(set(itertools.chain.from_iterable(signs)), {-1, 1})

    def test_z_one_all_zero_and_q_is_nominal(self):
        for q in (0, .5, 1):
            self.assertEqual(power.outcome_probabilities(q, 1), (0, 1, 0))
            self.assertEqual(power.binomial_pass_probability(11, q, 1), 1)
            signs = power.trial_outcomes(q, 1, (10, 20, 30, 40), "MIXED", random.Random(0))
            self.assertEqual(set(itertools.chain.from_iterable(signs)), {0})

    def test_symmetry_with_ties_has_point_three_five_negative_probability(self):
        self.assertEqual(power.outcome_probabilities(.50, .30), (.35, .30, .35))
        self.assertEqual(power.binomial_pass_probability(30, .50, .30),
                         power.binomial_pass_probability(30, .35, 0))

    def test_uniform_transform_preserves_three_categories_and_boundaries(self):
        self.assertEqual([power.outcome(u, .25, .25) for u in (0, .249, .25, .499, .5, .999)],
                         [-1, -1, 0, 0, 1, 1])

    def test_zero_and_negative_zero_are_not_negative(self):
        values = [-1, 0, -0.0, 1]
        self.assertEqual(negative_ratio(values), .25)
        with patch.dict(discovery_gate.GATE_CONFIG, max_negative_post_fill_ratio=.25):
            self.assertTrue(power.cell_passes(values))
            self.assertFalse(power.cell_passes([-1, 0, -1, 1]))

    def test_missing_nonfinite_and_empty_observations_are_not_valid_synthetic_signs(self):
        for values in ([], [None], [float("nan")], [float("inf")], [True]):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    power.cell_passes(values)

    def test_exact_equality_passes_and_one_more_negative_rejects(self):
        self.assertTrue(power.cell_passes([-1]*5 + [1]*5))
        self.assertFalse(power.cell_passes([-1]*6 + [1]*4))

    def test_even_and_odd_binomial_cutoffs(self):
        self.assertEqual(power.binomial_pass_probability(2, .5, 0), .75)
        self.assertEqual(power.binomial_pass_probability(3, .5, 0), .5)
        self.assertEqual(power.binomial_pass_probability(4, .5, 0), 11/16)
        self.assertFalse(power.cell_passes([-1, -1, 0]))

    def test_binomial_matches_exact_trivalent_enumeration(self):
        for threshold in (.20, .50, .70):
            with patch.dict(discovery_gate.GATE_CONFIG, max_negative_post_fill_ratio=threshold):
                for q, z in ((Fraction(1, 2), Fraction(0)), (Fraction(2, 5), Fraction(3, 10)),
                             (Fraction(1), Fraction(1))):
                    probabilities = {-1: (1-z)*q, 0: z, 1: (1-z)*(1-q)}
                    for n in range(1, 6):
                        enumerated = sum((math.prod(probabilities[v] for v in signs)
                                          for signs in itertools.product((-1, 0, 1), repeat=n)
                                          if negative_ratio(signs) <= threshold), Fraction(0))
                        self.assertAlmostEqual(power.binomial_pass_probability(n, float(q), float(z)),
                                               float(enumerated), places=14)

    def test_invalid_probabilities_are_rejected(self):
        for value in (-.1, 1.1, float("nan"), float("inf"), None, True, ".5"):
            for q, z in ((value, .3), (.5, value)):
                with self.subTest(q=q, z=z):
                    with self.assertRaises(ValueError):
                        power.outcome_probabilities(q, z)

    def test_invalid_sample_sizes_and_models_are_rejected(self):
        for ns in ((0, 10, 20, 30), (True, 10, 20, 30), (1.0, 10, 20, 30), (10,)*3):
            with self.assertRaises(ValueError):
                power.analyze_scenario(.5, 0, ns, "MIXED", replications=10)
        with self.assertRaises(ValueError):
            power.analyze_scenario(.5, 0, (10,)*4, "UNKNOWN")
        with self.assertRaises(ValueError):
            power.analyze_scenario(.5, 0, (10,)*4, "PERFECT", replications=0)

    def test_heterogeneous_profile_uses_four_distinct_marginals(self):
        result = power.analyze_scenario(.50, 0, power.PROFILES[-1], "INDEPENDENT")
        self.assertEqual(result["n"], (10, 20, 30, 40))
        self.assertEqual(result["exact_marginal_pass"],
                         tuple(power.binomial_pass_probability(n, .5, 0) for n in (10, 20, 30, 40)))
        self.assertEqual(len(set(result["exact_marginal_pass"])), 4)
        self.assertNotEqual(result["joint_pass"], result["marginal_pass"][0]**4)

    def test_analytical_probabilities_stay_in_unit_interval_over_full_grid(self):
        for q in power.QS:
            for z in power.ZS:
                for ns in power.PROFILES:
                    result = power.analyze_scenario(q, z, ns, "INDEPENDENT")
                    for p in (*result["marginal_pass"], result["joint_pass"], result["joint_rejection"]):
                        self.assertTrue(0 <= p <= 1)

    def test_independent_joint_pass_is_product_and_has_no_mc_interval(self):
        result = power.analyze_scenario(.40, .1, (10, 20, 30, 40), "INDEPENDENT")
        self.assertEqual(result["joint_pass"], math.prod(result["marginal_pass"]))
        self.assertEqual(result["replications"], 0)
        self.assertIsNone(result["joint_interval_95"])

    def test_perfect_equal_samples_have_identical_marginal_and_joint_counts(self):
        result = power.analyze_scenario(.50, .1, (10,)*4, "PERFECT", replications=256)
        self.assertEqual(result["marginal_pass_counts"], (result["joint_pass_count"],)*4)
        self.assertEqual(result["marginal_pass"], (result["joint_pass"],)*4)
        self.assertEqual(result["marginal_interval_95"], (result["joint_interval_95"],)*4)

    def test_perfect_different_samples_use_shared_prefix_without_equality_assumption(self):
        rng = ScriptedUniforms([.1]*5 + [.9]*5 + [.1]*10 + [.9]*10 + [.1]*10)
        signs = power.trial_outcomes(.5, 0, (10, 20, 30, 40), "PERFECT", rng)
        self.assertEqual(rng.draws, 40)
        self.assertEqual([len(cell) for cell in signs], [10, 20, 30, 40])
        self.assertEqual([power.cell_passes(cell) for cell in signs], [True, False, True, False])
        for i, cell in enumerate(signs):
            self.assertEqual(cell, signs[-1][:power.PROFILES[-1][i]])

    def test_mixed_draws_selector_and_independent_even_when_shared_is_selected(self):
        # Shared .1 is negative; selector .1 uses it, selector .9 uses independent .9.
        rng = ScriptedUniforms([.1, .1, .9, .9, .9, .1, .9, .9, .9])
        signs = power.trial_outcomes(.5, 0, (1,)*4, "MIXED", rng)
        self.assertEqual(signs, [[-1], [1], [-1], [1]])
        self.assertEqual(rng.draws, 9)

    def test_mixed_unequal_lengths_draw_only_for_active_cells(self):
        rng = ScriptedUniforms([.9]*24)
        signs = power.trial_outcomes(.5, 0, (1, 2, 3, 4), "MIXED", rng)
        self.assertEqual(rng.draws, 4 + 2*(1+2+3+4))
        self.assertEqual(signs, [[1], [1]*2, [1]*3, [1]*4])

    def test_fixed_seed_is_reproducible_and_does_not_use_global_random_state(self):
        state = random.getstate()
        first = power.analyze_scenario(.45, .30, (10, 20, 30, 40), "MIXED", replications=64)
        random.seed(12345)
        try:
            second = power.analyze_scenario(.45, .30, (10, 20, 30, 40), "MIXED", replications=64)
            self.assertEqual(first, second)
        finally:
            random.setstate(state)

    def test_seed_matches_preregistered_canonical_sha256(self):
        canonical = "DISCOVERY_GATE_D_POWER_V1|20261008|q=0.35|z=0.00|n=10,20,30,40|model=MIXED"
        self.assertEqual(power.scenario_seed(.35, 0, (10, 20, 30, 40), "MIXED"),
                         int.from_bytes(sha256(canonical.encode("utf-8")).digest(), "big"))
        self.assertNotEqual(power.scenario_seed(.35, 0, (10, 20, 30, 40), "MIXED"),
                            power.scenario_seed(.35, 0, (10, 20, 30, 40), "PERFECT"))

    def test_new_processes_and_hash_seeds_have_identical_results(self):
        script = ("import json; from research.research_files import discovery_gate_power as p; "
                  "print(json.dumps([p.analyze_scenario(.35,0,(10,20,30,40),m,replications=64) "
                  "for m in p.MODELS],sort_keys=True))")
        root = Path(__file__).resolve().parents[2]
        outputs = [subprocess.check_output([sys.executable, "-B", "-c", script], cwd=root,
                                          env={**os.environ, "PYTHONHASHSEED": seed})
                   for seed in ("0", "12345")]
        self.assertEqual(outputs[0], outputs[1])
        expected = [power.analyze_scenario(.35, 0, (10, 20, 30, 40), m, replications=64) for m in power.MODELS]
        self.assertEqual(json.loads(outputs[0]), json.loads(json.dumps(expected)))

    def test_frechet_limits_and_independent_joint_are_consistent(self):
        lower, upper = power.frechet_bounds((.9,)*4)
        self.assertAlmostEqual(lower, .6)
        self.assertEqual(upper, .9)
        self.assertEqual(power.frechet_bounds((.1, .2, .3, .4)), (0, .1))
        for q in power.QS:
            result = power.analyze_scenario(q, .3, (10, 20, 30, 40), "INDEPENDENT")
            lower, upper = result["frechet"]
            self.assertLessEqual(lower, result["joint_pass"] + 1e-14)
            self.assertLessEqual(result["joint_pass"], upper + 1e-14)

    def test_frechet_requires_four_valid_probabilities(self):
        for values in ((.5,)*3, (.5, .5, .5, 1.1)):
            with self.assertRaises(ValueError):
                power.frechet_bounds(values)

    def test_wilson_interval_and_rejection_complement(self):
        lower, upper = power.wilson_interval(50, 100)
        self.assertAlmostEqual(lower, .4038315303659957)
        self.assertAlmostEqual(upper, .5961684696340043)
        for count in (0, 100):
            lower, upper = power.wilson_interval(count, 100)
            self.assertTrue(0 <= lower <= count/100 <= upper <= 1)
        result = power.analyze_scenario(.5, .3, (10, 20, 30, 40), "MIXED", replications=64)
        self.assertEqual(result["rejection_interval_95"],
                         (1-result["joint_interval_95"][1], 1-result["joint_interval_95"][0]))

    def test_synthetic_classification_uses_conditional_q_not_unconditional_negative_probability(self):
        self.assertEqual([power.synthetic_label(q) for q in power.QS],
                         ["FAVORABLE_SIGNS", "FAVORABLE_SIGNS", "INTERMEDIATE", "SYMMETRY_NULL",
                          "NEGATIVE_PREVALENCE", "NEGATIVE_PREVALENCE"])
        self.assertEqual(power.analyze_scenario(.5, .3, (10,)*4, "INDEPENDENT")["label"], "SYMMETRY_NULL")

    def test_sentinel_labels_alerts_and_stability_are_deterministic(self):
        s1 = power.sentinel_diagnostic(.35, 0, power.PROFILES[-1], "MIXED", .75, (.74, .76))
        self.assertEqual((s1["name"], s1["metric"], s1["alert"], s1["stability"]),
                         ("S1", "joint_rejection", "LIMITED_SENSITIVITY_AT_SENTINEL", "STABLE_MC"))
        s2 = power.sentinel_diagnostic(.5, .3, power.PROFILES[-1], "MIXED", .8, (.79, .81))
        self.assertEqual((s2["name"], s2["metric"], s2["alert"], s2["stability"]),
                         ("S2", "joint_pass", "TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL", "STABLE_MC"))
        s1_clear = power.sentinel_diagnostic(.35, 0, power.PROFILES[-1], "MIXED", .9, (.89, .91))
        self.assertIsNone(s1_clear["alert"])
        self.assertIsNone(power.sentinel_diagnostic(.5, .3, (10,)*4, "MIXED", .8, (.79, .81)))
        self.assertIsNone(power.sentinel_diagnostic(.5, .3, power.PROFILES[-1], "PERFECT", .8, (.79, .81)))

    def test_sentinel_equality_has_no_alert_and_near_criterion_is_explicit(self):
        s2 = power.sentinel_diagnostic(.5, .3, power.PROFILES[-1], "MIXED", .20, (.19, .21))
        self.assertIsNone(s2["alert"])
        self.assertEqual(s2["stability"], "NEAR_CRITERION")
        s2 = power.sentinel_diagnostic(.5, .3, power.PROFILES[-1], "MIXED", .201, (.19, .21))
        self.assertEqual(s2["alert"], "TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL")
        self.assertEqual(s2["stability"], "NEAR_CRITERION")

    def test_frozen_grid_budget_seed_and_sample_floor(self):
        self.assertEqual(power.GLOBAL_SEED, 20261008)
        self.assertEqual(power.REPLICATIONS, 10000)
        self.assertEqual(power.MIXTURE_ALPHA, .5)
        self.assertEqual(power.DIAGNOSTIC_LIMIT, .2)
        self.assertEqual(power.QS, (.35, .40, .45, .50, .55, .60))
        self.assertEqual(power.ZS, (0, .1, .3))
        self.assertEqual(power.PROFILES, ((10,)*4, (30,)*4, (60,)*4, (10, 20, 30, 40)))
        self.assertTrue(all(n >= discovery_gate.GATE_CONFIG["min_samples_per_side_horizon"]
                            for ns in power.PROFILES for n in ns))

    def test_study_dispatches_each_preregistered_scenario_once_at_fixed_budget(self):
        with patch.object(power, "analyze_scenario", return_value={}) as analyze:
            result = power.run_study()
        self.assertEqual(len(result["scenarios"]), 216)
        self.assertEqual(analyze.call_count, 216)
        keys = {call.args for call in analyze.call_args_list}
        self.assertEqual(len(keys), 216)
        self.assertEqual(sum(args[-1] != "INDEPENDENT" for args in keys), 144)
        self.assertEqual(inspect.signature(power.analyze_scenario).parameters["replications"].default, 10000)

    def test_simulator_has_only_standard_library_and_gate_imports(self):
        tree = ast.parse(inspect.getsource(power))
        modules = {node.module if isinstance(node, ast.ImportFrom) else alias.name
                   for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                   for alias in node.names}
        self.assertEqual(modules, {"fractions", "hashlib", "json", "math", "random", "statistics",
                                   "research.research_files"})
        self.assertEqual([alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                          and node.module == "research.research_files" for alias in node.names],
                         ["discovery_gate"])
        self.assertFalse(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                             and node.func.id in {"open", "eval", "exec", "__import__"} for node in ast.walk(tree)))

    def test_simulation_does_not_access_network_clock_or_files(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("offline simulator accessed an external resource")
        with patch("builtins.open", forbidden), patch("socket.socket", forbidden), \
             patch("socket.create_connection", forbidden), patch("time.time", forbidden), \
             patch("time.monotonic", forbidden), patch("time.perf_counter", forbidden):
            for model in power.MODELS:
                power.analyze_scenario(.50, .30, (10, 20, 30, 40), model, replications=8)

    def test_config_is_never_modified(self):
        before = deepcopy(discovery_gate.GATE_CONFIG)
        for model in power.MODELS:
            power.analyze_scenario(.35, 0, (10, 20, 30, 40), model, replications=8)
        self.assertEqual(discovery_gate.GATE_CONFIG, before)


if __name__ == "__main__":
    unittest.main()
