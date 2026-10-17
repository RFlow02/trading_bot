"""Offline targeted mutation checks in a disposable copy. ROOT OUTPUT (new directory)."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CASES = [
    ("requested_symbols_replaced", "research/research_files/targeted_research.py",
     'live.append(row["symbol"])', 'live.append(next(iter(markets)))'),
    ("listing_veto_ignored", "research/research_files/targeted_research.py",
     '        if frequencies[symbol] > 1:',
     '        if row.get("reason") == "LISTING_RISK_VETO":\n            row.update(status="PASS", reason=None)\n        if frequencies[symbol] > 1:'),
    ("partial_buffers_lost", "market_data/market_files/market_observer.py",
     'sample_evidence[symbol]["observation_buffer"] = buffer',
     'sample_evidence[symbol]["observation_buffer"] = None'),
    ("research_mode_guard_removed", "orchestration/controller.py",
     'if getattr(research, "targeted_research", False) and (', 'if False and ('),
]
CHILD = '''import sys, unittest
def guard(event,args):
    if event == "socket.connect":
        address=args[1]
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1","localhost"):
            raise AssertionError("OFFLINE_EXTERNAL_CONNECTION_FORBIDDEN")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1","::1","localhost",None):
        raise AssertionError("OFFLINE_EXTERNAL_DNS_FORBIDDEN")
sys.addaudithook(guard)
names=["research.research_tests.test_targeted_research","orchestration.orchestration_tests.test_targeted_research"]
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(names))
sys.exit(not r.wasSuccessful())
'''


def main():
    root, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    if output == root or root in output.parents:
        raise ValueError("use a new output directory outside the checkout")
    output.mkdir(parents=True, exist_ok=False)
    results = []
    with tempfile.TemporaryDirectory(prefix="stark-targeted-mutations-") as temporary:
        checkout = Path(temporary) / "checkout"
        shutil.copytree(root, checkout, ignore=shutil.ignore_patterns(
            ".git", "__pycache__", "*.pyc", "outputs", ".env", ".env.*", "secrets", ".venv"))
        for name, relative, old, new in [("baseline", None, None, None)] + CASES:
            path, original = None, None
            if relative:
                path = checkout / relative
                original = path.read_bytes()
                text = original.decode("utf-8")
                if text.count(old) != 1:
                    raise ValueError("ambiguous mutation anchor: " + name)
                changed = text.replace(old, new)
                ast.parse(changed)
                path.write_bytes(changed.encode("utf-8"))
            try:
                run = subprocess.run([sys.executable, "-E", "-s", "-B", "-c", CHILD], cwd=checkout,
                                     capture_output=True, text=True, timeout=120)
            finally:
                if path is not None:
                    path.write_bytes(original)
            log = run.stdout + run.stderr
            (output / (name + ".log")).write_bytes(log.encode("utf-8"))
            status = ("PASS" if run.returncode == 0 else "FAILED") if name == "baseline" else (
                "KILLED" if run.returncode != 0 and "Ran " in log and "FAILED (" in log else "SURVIVED_OR_INVALID")
            results.append(dict(name=name, status=status, returncode=run.returncode,
                                log_sha256=hashlib.sha256(log.encode()).hexdigest()))
            if name == "baseline" and status != "PASS":
                break
    report = dict(schema="STARK_TARGETED_RESEARCH_MUTATIONS_V1", cases=results,
        source_sha256={s: hashlib.sha256((root / s).read_bytes()).hexdigest() for s in sorted({c[1] for c in CASES})},
        passed=len(results) == len(CASES)+1 and results[0]["status"] == "PASS"
               and all(r["status"] == "KILLED" for r in results[1:]))
    (output / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
