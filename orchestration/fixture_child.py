"""Child process of a PAPER_FIXTURE launch: the offline fixture inside the persistent Recovery domain.

Synthetic public feed, native owners (Recovery, Clock, Health, Risk, Quote, OMS, Paper,
Accounting), real journal, evidence segments, container 7 and A4. No network (offline_only).

python -E -s -B -m orchestration.fixture_child --plan PLAN.json --output EVIDENCE_DIR
Exit 0: the session ran and its result file exists (the halt may still be not clean); 2: refused or failed.
"""
import argparse
import json
from pathlib import Path
import sys
import traceback

from orchestration.contracts import strict_loads
from orchestration.planner import validate_fixture_plan


def fixture_effective_plan(market, cycles):
    """The plan offline_fixture.run builds for this market (FWD_L_SAFETY_V2 parent + multi-epoch layer)."""
    from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
    from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import PROFILE_V2
    from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import archived_shape
    from research.ER05_MULTI_EPOCH_CLOCK.offline_plan import configure
    plan, _ = build_plan(archived_shape(), market, duration_s=1800, profile=PROFILE_V2)
    return configure(plan, cycles)


def run(plan, output):
    from recovery.recovery_files.evidence_segments import DEFAULT_POLICY
    from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
    from research.ER05_MULTI_EPOCH_CLOCK import offline_fixture
    instrument = validate_fixture_plan(plan)
    segments = None if plan["segment_frames"] is None else dict(DEFAULT_POLICY, max_frames=plan["segment_frames"])
    with offline_only():
        return offline_fixture.run(output, plan["market"], duration=plan["cycles"], scenario=plan["scenario"],
                                   progressive=plan["progressive"], trade_id_store=plan["trade_id_store"],
                                   segments=segments, journal_dictionary=plan["journal_dictionary"],
                                   instrument=instrument, session_root=plan["recovery_root"],
                                   initial_accounting=plan["initial_accounting"],
                                   succession_contract=plan["succession_contract"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        plan = strict_loads(Path(args.plan).read_bytes())
        result = run(plan, Path(args.output))
    except BaseException as error:  # reported to the parent; the domain decides what it means
        print(json.dumps(dict(status="CHILD_FAILED", error=f"{type(error).__name__}: {error}",
                              trace=traceback.format_exc()[-4000:])))
        return 2
    print(json.dumps(dict(status="CHILD_COMPLETED", summary=result["summary"],
                          evidence_status=result["evidence"]["status"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
