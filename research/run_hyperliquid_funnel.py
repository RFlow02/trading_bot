"""Offline opt-in funnel diagnosis or diversified metadata sampling. No network."""
import argparse
import json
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
    f = sub.add_parser('evaluate')
    for name in ('plan', 'research', 'output'):
        f.add_argument('--'+name, type=Path, required=True)
    f.add_argument('--plan-sha256', required=True)
    a = p.parse_args(argv)
    if a.command == 'universe':
        result = diagnostic_universe(strict_loads(a.metadata.read_bytes()),
            DiagnosticUniversePolicy(**strict_loads(a.policy.read_bytes())), known_at_ms=a.known_at_ms)
    else:
        from research.research_files.hyperliquid_v2_plan import load_plan
        from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
        from research.run_hyperliquid_v2_diagnostics import diagnose
        plan = load_plan(a.plan, a.plan_sha256)
        evidence, selection = select_verified(a.research, plan)
        result = funnel_report(evidence, selection, plan, observability=diagnose(a.research, plan, evidence=evidence))
    with a.output.open('xb') as out:
        out.write(encoded(result))
    print(json.dumps(dict(output=str(a.output), operational_use=False)))


if __name__ == '__main__':
    main()
