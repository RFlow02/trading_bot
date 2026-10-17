"""Economic evaluation, separate from ranking and from operational eligibility.

The Pair Selector's score is a rank inside one cohort, not expected profit. Economic judgement
is a replaceable evaluator: the frozen baseline below never claims an edge. A future evaluator
(markout, volatility, liquidity, inventory risk, adverse selection) implements the same
interface and is selected by name and version in the campaign configuration; it may only add
reasons to refuse or to mark evidence, never relax a technical or operational gate, and it never
updates its own policy from session results (policy_updates stays empty).
"""
from orchestration.contracts import ContractError

POLICIES = ("CONTROLLED_RESEARCH_ONLY", "REQUIRE_VALIDATED_EDGE")


class FrozenBaselineEvaluator:
    """E3B-4 / FWD_L baseline: no validated edge exists, so only controlled research may run."""
    name, version = "FROZEN_BASELINE_NO_EDGE_CLAIM", 1

    def __init__(self, policy):
        if policy not in POLICIES:
            raise ContractError("unknown economic policy: " + str(policy))
        self.policy = policy

    def evaluate(self, *, symbol, selection, activity):
        """Returns {status, economic_status, reasons, evidence}; status is a gate (PASS/FAIL/UNKNOWN)."""
        evidence = dict(evaluator=self.name, version=self.version, policy=self.policy,
                        score_semantics="RELATIVE_COHORT_NOT_EXPECTED_PROFIT",
                        rank=None if selection is None else selection.get("rank"),
                        score=None if selection is None else selection.get("score"))
        if self.policy == "REQUIRE_VALIDATED_EDGE":
            return dict(status="FAIL", economic_status="NO_VALIDATED_EDGE_EVIDENCE",
                        reasons=["NO_APPLICABLE_VALIDATED_EDGE_EVIDENCE"], evidence=evidence)
        return dict(status="PASS", economic_status="ECONOMIC_UNVALIDATED", reasons=[], evidence=evidence)


EVALUATORS = {FrozenBaselineEvaluator.name: FrozenBaselineEvaluator}


def economic_evaluator(name, policy):
    if name not in EVALUATORS:
        raise ContractError("unknown economic evaluator: " + str(name))
    return EVALUATORS[name](policy)
