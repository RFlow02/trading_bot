"""Pure decision: ranked candidates through separate gate groups to one selection or NO_SESSION.

No I/O, no Clock, no owner. Every candidate gets every gate group evaluated (no early return
that would hide a reason). Order is the selector's own (rank, symbol); the first candidate whose
required gates all PASS is selected; UNKNOWN never passes. Ranks are not recomputed on the
admitted subset, and the second candidate is never chosen "because the first is unavailable"
without recording why the first was refused.
"""
from orchestration.contracts import ContractError, canonical_sha256, semantic_id

GROUPS = ("ranking", "data_quality", "technical", "activity", "economic", "operational")
MODES = ("RESEARCH", "PAPER_FIXTURE", "SHADOW", "PAPER")


def _gate(status, reasons=(), evidence=None):
    return dict(status=status, reasons=list(reasons), evidence=evidence)


def ranking_gate(result):
    if result is None:
        return _gate("UNKNOWN", ["NOT_IN_SELECTION"])
    if not result["eligible"]:
        failed = sorted(name for name, gate in result["gate_results"].items() if gate["status"] != "PASS")
        return _gate("FAIL", ["SELECTOR_HARD_GATE:" + name for name in failed])
    if not result["rankable"] or result["rank"] is None:
        return _gate("FAIL", ["SELECTOR_NOT_RANKABLE:" + ",".join(result["missing_ranking_features"])])
    return _gate("PASS", evidence=dict(rank=result["rank"], score=result["score"]))


def data_quality_gate(selection, symbol, now_ms):
    reasons = []
    if selection["quality_status"] != "COMPLETE":
        reasons.append("SELECTION_NOT_COMPLETE:" + str(selection["quality_status"]))
    if not selection["observed_at_ms"] <= now_ms:
        reasons.append("SELECTION_FROM_THE_FUTURE")
    if now_ms >= selection["expires_at_ms"]:
        reasons.append("SELECTION_EXPIRED")
    if [r["symbol"] for r in selection["results"]].count(symbol) != 1:
        reasons.append("SELECTION_PROFILE_NOT_UNIQUE")
    return _gate("FAIL" if reasons else "PASS", reasons)


def decide(*, mode, selection, activity, registry_resolutions, economic, operational, now_ms, policy_sha256):
    """selection: {quality_status, observed_at_ms, expires_at_ms, cohort_sha256, results:[SelectionResult dicts]}.
    activity / registry_resolutions / economic / operational: {symbol: gate dict} computed by their owners.
    Returns the decision payload; candidate is never START."""
    if mode not in MODES:
        raise ContractError("unknown mode: " + str(mode))
    results = selection["results"]
    if len({r["symbol"] for r in results}) != len(results):
        raise ContractError("duplicate profiles in one selection")
    ranked = sorted(results, key=lambda r: (r["rank"] is None, r["rank"] if r["rank"] is not None else 0, r["symbol"]))
    candidates, selected = [], None
    for result in ranked:
        symbol = result["symbol"]
        gates = dict(ranking=ranking_gate(result), data_quality=data_quality_gate(selection, symbol, now_ms))
        resolution = registry_resolutions.get(symbol)
        gates["technical"] = (_gate("UNKNOWN", ["NO_REGISTRY_RESOLUTION"]) if resolution is None else
                              _gate("PASS" if resolution["status"] in ("QUALIFIED", "QUALIFICATION_TRIAL") else "FAIL",
                                    resolution["reasons"], resolution))
        for name, source in (("activity", activity), ("economic", economic), ("operational", operational)):
            gate = source.get(symbol)
            gates[name] = _gate("UNKNOWN", ["GATE_NOT_EVALUATED:" + name]) if gate is None else gate
        admitted = all(gates[name]["status"] == "PASS" for name in GROUPS)
        reasons = [f"{name}:{reason}" for name in GROUPS for reason in gates[name]["reasons"]
                   if gates[name]["status"] != "PASS"]
        reasons += [f"{name}:{gates[name]['status']}" for name in GROUPS
                    if gates[name]["status"] != "PASS" and not gates[name]["reasons"]]
        candidates.append(dict(symbol=symbol, rank=result["rank"], score=result["score"], gates=gates,
                               admitted=admitted, reasons=reasons))
        if admitted and selected is None:
            selected = symbol
    semantic = dict(mode=mode, cohort_sha256=selection["cohort_sha256"], policy_sha256=policy_sha256,
                    candidates=candidates, selected=selected)
    return dict(decision_id=semantic_id("decision", semantic), mode=mode,
                outcome="NO_SESSION" if selected is None else "CANDIDATE_SELECTED", selected_instrument=selected,
                ordered_candidates=candidates, cohort_sha256=selection["cohort_sha256"], policy_sha256=policy_sha256,
                decided_at_ms=now_ms, expires_at_ms=selection["expires_at_ms"],
                score_semantics="RELATIVE_COHORT_NOT_EXPECTED_PROFIT",
                reason_codes=[] if selected is not None else
                ["NO_ADMISSIBLE_CANDIDATE"] + [f"{c['symbol']}:{r}" for c in candidates for r in c["reasons"]])


def decision_digest(decision):
    return canonical_sha256({k: v for k, v in decision.items() if k != "decided_at_ms"})
