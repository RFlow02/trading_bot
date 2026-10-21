"""Offline opt-in funnel diagnosis or diversified metadata sampling. No network."""
import argparse
import json
import time
from pathlib import Path
from common.research_encoding import encoded
from orchestration.contracts import strict_loads
from research.research_files.hyperliquid_funnel import funnel_report, diagnostic_universe, DiagnosticUniversePolicy


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    u = sub.add_parser('universe')
    u.add_argument('--metadata', type=Path, required=True)
    u.add_argument('--known-at-ms', type=int, required=True)
    u.add_argument('--policy', type=Path, required=True)
    u.add_argument('--output', type=Path, required=True)
    for command in ('evaluate', 'preflight'):
        f = sub.add_parser(command)
        for name in ('plan', 'output'):
            f.add_argument('--'+name, type=Path, required=True)
        if command == 'evaluate':
            f.add_argument('--research', type=Path, required=True)
        f.add_argument('--plan-sha256', required=True)
        f.add_argument('--qualification', type=Path, help='Explicit local receipt; otherwise use the same default as public Paper')
        f.add_argument('--known-at-ms', type=int, help='Explicit evaluation clock for reproducible release checks; default: current wall time')
    a = p.parse_args(argv)
    if a.command == 'universe':
        result = diagnostic_universe(strict_loads(a.metadata.read_bytes()),
            DiagnosticUniversePolicy(**strict_loads(a.policy.read_bytes())), known_at_ms=a.known_at_ms)
    else:
        from research.research_files.hyperliquid_v2_plan import load_plan
        from research.research_files.hyperliquid_preflight import preflight_from_path
        plan = load_plan(a.plan, a.plan_sha256)
        known = time.time_ns()//1000000 if a.known_at_ms is None else a.known_at_ms
        preflight = preflight_from_path(plan, known, qualification=a.qualification)
        if a.command == 'preflight':
            result = preflight
        else:
            from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
            from research.run_hyperliquid_v2_diagnostics import diagnose
            evidence, selection = select_verified(a.research, plan)
            result = funnel_report(evidence, selection, plan, observability=diagnose(a.research, plan, evidence=evidence),
                                  admission_preflight=preflight)
    with a.output.open('xb') as out:
        out.write(encoded(result))
    print(json.dumps(dict(output=str(a.output), operational_use=False)))


if __name__ == '__main__':
    main()
