"""Long-run qualification: the unchanged 42-scenario legacy schedule harness under v3 and v4.

research.ER05_FWD01_LIVE_PAPER_VALIDATION.qualification.legacy_scenarios is run three
times in fresh output directories: with the sessions it creates left at their default
checkpoint, opted into v3, and opted into v4. Its own assertions (invariants, stops,
lag, Risk deadlines) must hold in every mode, and the per-scenario stop, halt and
invariant outcomes must be identical across the three modes.
"""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    if out.is_relative_to(REPO):
        parser.error("evidence must be outside the source tree")
    out.mkdir(parents=True, exist_ok=False)
    from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
    from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
    from research.ER05_FWD01_LIVE_PAPER_VALIDATION.qualification import legacy_scenarios
    original = RecoveryCoordinator.initialize_fresh_session
    results = {}
    for mode in ("default", "v3", "v4"):
        def initialize(owner, _mode=mode, **kw):
            if _mode != "default":
                kw.update(incremental_recovery=True, checkpoint_version=int(_mode[1]))
            return original(owner, **kw)
        directory = out / mode
        directory.mkdir()
        try:
            with offline_only(), patch.object(RecoveryCoordinator, "initialize_fresh_session", initialize):
                results[mode] = dict(status="PASSED", scenarios=legacy_scenarios(directory))
        except Exception as error:
            results[mode] = dict(status="FAILED", error=f"{type(error).__name__}: {str(error)[:2000]}")
        print(mode, results[mode]["status"], len(results[mode].get("scenarios", ())), flush=True)
    passed = [mode for mode in results if results[mode]["status"] == "PASSED"]
    identical = len(passed) == 3 and results["default"]["scenarios"] == results["v3"]["scenarios"] == results["v4"]["scenarios"]
    summary = dict(schema="STARK_LONG_RUN_LEGACY42_V1", results=results, identical_outcomes=identical,
                   scenarios=len(results.get("v4", {}).get("scenarios", ())))
    (out / "LEGACY42.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(json.dumps(dict(passed=passed, identical_outcomes=identical, scenarios=summary["scenarios"])))


if __name__ == "__main__":
    main()
