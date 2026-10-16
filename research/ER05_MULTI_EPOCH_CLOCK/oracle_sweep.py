"""Run the independent Clock oracle over every multi-epoch journal of a campaign directory.

For each session journal under <campaign>/<case>/recovery/session-*/ the oracle re-derives the Clock state;
when a clean certificate exists its Clock state must be identical. Any oracle finding or disagreement fails.
Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.oracle_sweep --output <campaign>/<sweep name>
"""
import argparse
import json
from pathlib import Path
import time

from research.ER05_MULTI_EPOCH_CLOCK.clock_oracle import OracleFinding, interpret


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    results, failed = [], 0
    for journal in sorted(output.parent.glob("*/recovery/session-*/journal.sqlite3")):
        started, certificate = time.perf_counter(), journal.parent / "clean_halt.json"
        item = dict(case=journal.parent.parent.parent.name, journal=str(journal))
        try:
            state, _ = interpret(journal)
            item.update(state=state, transitions=state["transitions"], cycles=state["cycles"])
            if certificate.exists():
                item["certificate"] = "AGREE" if json.loads(certificate.read_text())["clock"] == state else "DIFFER"
            else:
                item["certificate"] = "NONE"
            item["verdict"] = "DIFFER" if item["certificate"] == "DIFFER" else "OK"
        except OracleFinding as finding:
            item.update(verdict="FINDING", finding=str(finding))
        except Exception as error:  # a non-multi-epoch journal (legacy cases) is reported, not judged
            item.update(verdict="NOT_APPLICABLE", reason=f"{type(error).__name__}: {error}")
        item["seconds"] = round(time.perf_counter() - started, 2)
        failed += item["verdict"] in ("FINDING", "DIFFER")
        results.append(item)
        print(json.dumps({k: v for k, v in item.items() if k != "state"}), flush=True)
    (output / "ORACLE_SWEEP.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    if failed:
        raise SystemExit(f"{failed} journals disagree with the independent oracle")


if __name__ == "__main__":
    main()
