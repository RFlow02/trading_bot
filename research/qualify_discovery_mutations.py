"""Offline mutation qualification in a disposable copy; never edit the working checkout.

python -B -m research.qualify_discovery_mutations --output OUTSIDE_REPO_NEW_DIR
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("spread_sort_replaces_coverage", "pair_selection/selector_files/discovery_policy.py",
     "ordered = _grid_order(clean, config)",
     "ordered = sorted(clean, key=lambda r: (-r['spread_bps'], -r['quote_volume'], r['symbol']))"),
    ("invalid_metrics_allowed", "pair_selection/selector_files/discovery_policy.py",
     'if not number(row.get("spread_bps")) or not number(row.get("quote_volume"), positive=True):', 'if False:'),
    ("observation_budget_ignored", "research/research_files/balanced_discovery.py",
     '\n        target = min(args.live_candidate_count, config.max_candidate_observations-spent)\n',
     '\n        target = args.live_candidate_count\n'),
    ("activity_windows_mixed", "orchestration/evaluation.py",
     'lambda members: recorder.rows.clear()', 'lambda members: None'),
    ("unknown_listing_passes", "pair_selection/selector_files/listing_risk.py",
     'if listing is not None and listing["status"] == "PASS":', 'if True:'),
    ("invalid_observation_counts_ignored", "research/research_files/balanced_discovery.py",
     'if any((reason or "").startswith("TECHNICAL_") for reason in failures.values()):', 'if False:'),
)
CHILD = '''import sys, unittest
def guard(event,args):
    if event == 'socket.connect' and args[1][0] not in ('127.0.0.1','::1','localhost'):
        raise AssertionError('OFFLINE_EXTERNAL_CONNECTION_FORBIDDEN')
    if event == 'socket.getaddrinfo' and args[0] not in ('127.0.0.1','::1','localhost',None):
        raise AssertionError('OFFLINE_EXTERNAL_DNS_FORBIDDEN')
sys.addaudithook(guard)
names=['research.research_tests.test_balanced_discovery_v1','orchestration.orchestration_tests.test_balanced_discovery']
r=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(names))
sys.exit(not r.wasSuccessful())
'''


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.output.resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError("mutation artifacts must be outside the source checkout")
    out.mkdir(parents=True, exist_ok=False)
    results = []
    with tempfile.TemporaryDirectory(prefix="stark-discovery-mutations-") as temp:
        base = Path(temp).resolve()
        assert base.parent == Path(tempfile.gettempdir()).resolve()
        checkout = base/"checkout"
        shutil.copytree(ROOT, checkout, ignore=shutil.ignore_patterns(
            ".git", "__pycache__", "*.pyc", "outputs", ".env", ".env.*", "secrets", ".venv"))
        for name, relative, old, new in (("baseline", None, None, None),)+CASES:
            path, original = None, None
            if relative:
                path = checkout/relative
                original = path.read_text(encoding="utf-8")
                if original.count(old) != 1:
                    raise ValueError("mutation anchor ambiguous: "+name)
                mutated = original.replace(old, new)
                ast.parse(mutated)
                path.write_text(mutated, encoding="utf-8")
            try:
                run = subprocess.run([sys.executable, "-E", "-s", "-B", "-c", CHILD],
                                     cwd=checkout, capture_output=True, text=True, timeout=120)
            finally:
                if path:
                    path.write_text(original, encoding="utf-8")
            log = (run.stdout or "")+(run.stderr or "")
            (out/(name+".log")).write_text(log, encoding="utf-8")
            status = ("PASS" if run.returncode == 0 else "FAILED") if name == "baseline" else (
                "KILLED" if run.returncode != 0 and "Ran " in log and "FAILED (" in log else "SURVIVED_OR_INVALID")
            results.append(dict(name=name, status=status, returncode=run.returncode,
                                log_sha256=hashlib.sha256(log.encode()).hexdigest()))
            if name == "baseline" and status != "PASS":
                break
    report = dict(schema="STARK_DISCOVERY_MUTATIONS_V1", baseline_revision="9e5997b",
                  source_sha256={relative: hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()
                                 for relative in sorted({c[1] for c in CASES})},
                  cases=results, external_acquisitions=0,
                  passed=len(results)==len(CASES)+1 and results[0]["status"]=="PASS"
                  and all(r["status"]=="KILLED" for r in results[1:]))
    (out/"RESULT.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
