"""Compare a full-suite log with the baseline log by problem identity, cause and normalized trace.

The same NUMBER of failures is not enough: every FAIL/ERROR must have the same test ID and the
same traceback after replacing the worktree root. Writes the comparison JSON next to --output.
Usage: python -m research.ER05_MULTI_EPOCH_CLOCK.suite_compare --baseline LOG --candidate LOG --output JSON
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

# Worktree roots: this machine's checkouts and the Codex project worktrees.
ROOT = re.compile(r"C:\\Users\\flavi\\(?:Documents\\Python\\Progetti\\trading_bot[A-Za-z0-9_]*"
                  r"|\.codex\\\.chatgpt-projects\\[^\\]+\\[^\\]+)")


def problems(path):
    log = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    count = re.search(r"^Ran (\d+) tests in ([\d.]+)s", log, re.M)
    if not count:
        raise SystemExit(f"{path}: suite incomplete")
    found = {}
    for piece in re.split(r"\n={60,}\n", log):
        if not piece.startswith(("ERROR: ", "FAIL: ")):
            continue
        head, body = piece.split("\n", 1)
        trace = re.split(r"\n-{60,}\nRan ", body.split("\n", 1)[1])[0].strip()
        trace = ROOT.sub("<WORKTREE>", trace)
        found[head] = dict(cause=trace.splitlines()[-1], trace_sha256=hashlib.sha256(trace.encode()).hexdigest())
    return int(count.group(1)), float(count.group(2)), found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    base_tests, _, base = problems(args.baseline)
    tests, seconds, found = problems(args.candidate)
    comparison = {key: dict(cause=value["cause"], same_trace=key in base and value["trace_sha256"] == base[key]["trace_sha256"])
                  for key, value in found.items()}
    identical = set(found) == set(base) and all(item["same_trace"] for item in comparison.values())
    result = dict(baseline=dict(log=args.baseline, tests=base_tests, problems=len(base)),
                  candidate=dict(log=args.candidate, tests=tests, seconds=seconds, problems=len(found)),
                  comparison=comparison, new_ids=sorted(set(found) - set(base)), missing_ids=sorted(set(base) - set(found)),
                  status="IDENTICAL_HISTORICAL_PROBLEMS" if identical else "DIFFERENT_OR_NEW_FAILURES")
    Path(args.output).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "new_ids", "missing_ids")} | dict(tests=tests)))


if __name__ == "__main__":
    main()
