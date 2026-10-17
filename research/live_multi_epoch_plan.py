"""Live supervised Paper plan with the multi-epoch Clock (runner key `multi_epoch`). NOT an authorization.

The economic, Risk, Health, timing and owner parameters are those of the qualified FWD_L_SAFETY_V2
plan (build_plan), unchanged. Only the session length is extended and the opt-in long-run layers
are declared, with the same values the integrated campaign qualified (offline_plan.configure):
- multi-epoch Clock: Q0 is epoch 0; bounded renewal campaigns against the PUBLIC MEXC time endpoint;
- checkpoint v4, diagnostics V3, progressive verification (D-LR-9);
- on-disk trade-ID store (A4);
- sealed evidence segments with disk budget and provisional verification (D-LR-10);
- journal container 7 (dictionary-compressed payloads).
The frozen safety-profile marker is removed: frozen profiles refuse every one of these keys by design,
so this plan is a NEW, separately declared profile and must be qualified as such by its first sessions.

Running it live is the operator's decision: execution-disabled first (no consent), then a consented
paper-simulated session. No private client exists in this path. Operator sequence and checks:
docs/LIVE_PAPER_MULTI_EPOCH_RUNBOOK.md.

Usage: python -B -s -m research.live_multi_epoch_plan --metadata FILE --hours 1 --output PLAN.json
"""
import argparse
import copy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from integration.integration_files.epoch_renewal import RenewalLimits
from recovery.recovery_files.evidence_segments import DEFAULT_POLICY
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import PROFILE_V2
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import archived_shape
from research.run_mexc_supervised_paper import canonical_sha256, validate_paper_plan

NAME = "STARK_LIVE_MULTI_EPOCH_PAPER_V1"
DICTIONARY = "783ced56088fae507fb7f60d7801b75818a5159e23cfee3d3295926cabf85009"
MAX_HOURS = 24  # 512 epochs (renewal roughly every 6 minutes) and the declared stop reserve cover 24 h


def build(metadata, hours, *, segment_budget_bytes=16 << 30):
    if type(hours) is not int or not 1 <= hours <= MAX_HOURS:
        raise ValueError(f"declared session of 1..{MAX_HOURS} hours required")
    base, declaration = build_plan(archived_shape(), metadata, duration_s=1800, profile=PROFILE_V2)
    plan = copy.deepcopy(base)
    cycles = hours * 3600
    plan["owner_inputs"].pop("safety_profile")
    plan["owner_inputs"].update(progressive_verification=True)
    plan["trial"].update(opening_cycles=cycles, max_trial_cycles=cycles + 20, opening_deadline_ms=cycles * 1000 + 500)
    renewal = asdict(RenewalLimits(samples=plan["clock"]["samples"], request_timeout_ms=1000, campaign_budget_ms=30_000,
        verification_budget_ms=30, barrier_budget_ms=65, boundary_closure_ms=1000, reaction_ms=1250,
        drain_bound_ms=20_000, halt_bound_ms=400_000, shutdown_bound_ms=5000, final_closure_ms=15_000,
        safety_margin_ms=10_000, epoch_lifetime_ms=800_000))
    plan["trade_id_store"] = dict(max_rows=20_000_000, max_bytes=4 << 30, cache_kib=16384)
    plan["multi_epoch"] = dict(
        clock_policy_limits=dict(max_epochs=512, max_total_cycles=cycles + 20,
            max_session_duration_ms=(cycles + 20) * 1000 + plan["bootstrap_seconds"] * 1000 + 450_000,
            max_manifest_orders=128, max_manifest_events=plan["max_pending_events"], max_transition_bytes=8_000_000,
            max_campaign_rows=50, stop_reserve_ms=450_000, commit_budget_ms=65, segment_cycles=349,
            cadence_ms=plan["trial"]["cadence_ms"], drain_cycles=20),
        renewal=renewal, exchange_width_limit_ms=1000, evidence_segments=dict(DEFAULT_POLICY),
        segment_budget_bytes=segment_budget_bytes, provisional_verification=True, journal_dictionary=DICTIONARY)
    validate_paper_plan(plan)
    parent = canonical_sha256(base)
    return plan, dict(profile=NAME, status="DECLARED_NOT_QUALIFIED_LIVE_NOT_AN_AUTHORIZATION", hours=hours,
                      parent_profile=PROFILE_V2, parent_plan_sha256=parent, plan_sha256=canonical_sha256(plan),
                      parent_declaration=declaration,
                      changes_from_parent=["owner_inputs.safety_profile removed (frozen profiles refuse the long-run keys)",
                                           "owner_inputs.progressive_verification=True",
                                           f"trial.opening_cycles={cycles}, max_trial_cycles={cycles + 20}",
                                           "trade_id_store (A4)", "multi_epoch (Clock renewal, segments, budget, "
                                           "provisional verification, journal container 7)"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--hours", type=int, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    metadata = json.loads(Path(args.metadata).read_bytes())
    metadata = metadata.get("markets", metadata).get("ETH/USDT", metadata)
    plan, declaration = build(metadata, args.hours)
    output = Path(args.output)
    output.write_text(json.dumps(plan, indent=1, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    output.with_name(output.stem + "_DECLARATION.json").write_text(json.dumps(declaration, indent=1, sort_keys=True) + "\n",
                                                                   encoding="utf-8")
    print(json.dumps(dict(plan=str(output), plan_sha256=declaration["plan_sha256"], hours=args.hours)))


if __name__ == "__main__":
    main()
