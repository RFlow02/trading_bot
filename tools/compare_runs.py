"""Compare two suite runs test by test (identity and outcome), never by totals alone.

python -B -s -m tools.compare_runs REFERENCE CANDIDATE [--output DIFF.json]
Each input is a tools.test_profile JSON (sequential reference) or a tools.run_suite SUITE_REPORT.json directory/file.
Exit 0 only when both runs contain exactly the same test identities, each once, with the same status.
"""
import argparse
import json
from pathlib import Path
import sys


def outcomes(path):
    path = Path(path)
    if path.is_dir():
        path = path / "SUITE_REPORT.json"
    data = json.loads(path.read_bytes())
    if data.get("schema") == "STARK_SUITE_RUN_V1":
        rows = {}
        for ndjson in sorted(path.parent.glob("*.ndjson")):
            for line in ndjson.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                if row["kind"] == "TEST":
                    rows[row["id"]] = row["status"]
        if sorted(rows) != data["test_ids"]:
            raise ValueError("report test ids differ from its worker streams")
        return rows, dict(kind="parallel", wall_seconds=data["wall_seconds"], identity_problems=data["identity_problems"],
                          fixture_errors=len(data["fixture_errors"]))
    # tools.test_profile: FunctionTestCase ids carry a "function:" prefix there.
    rows = {key.removeprefix("function:"): row["status"] for key, row in data["tests"].items()}
    if len(rows) != data["tests_run"]:
        raise ValueError("profile rows differ from tests_run")
    return rows, dict(kind="sequential", wall_seconds=data["wall_seconds"])


def compare(reference, candidate):
    a, meta_a = outcomes(reference)
    b, meta_b = outcomes(candidate)
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    changed = sorted((k, a[k], b[k]) for k in set(a) & set(b) if a[k] != b[k])
    nonpass = lambda rows: sorted((k, v) for k, v in rows.items() if v != "ok")
    return dict(reference=meta_a, candidate=meta_b, reference_tests=len(a), candidate_tests=len(b),
                only_in_reference=only_a, only_in_candidate=only_b, status_changed=changed,
                reference_non_ok=nonpass(a), candidate_non_ok=nonpass(b),
                identical=not only_a and not only_b and not changed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference")
    parser.add_argument("candidate")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    result = compare(args.reference, args.candidate)
    if args.output:
        Path(args.output).write_bytes((json.dumps(result, indent=1) + "\n").encode("utf-8"))
    print(json.dumps({k: result[k] for k in ("reference_tests", "candidate_tests", "identical")}))
    for key in ("only_in_reference", "only_in_candidate", "status_changed"):
        for item in result[key][:20]:
            print(key, item)
    return 0 if result["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
