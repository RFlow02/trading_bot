"""Read-only temporal shadow on sealed preserved HL captures. No network."""
import argparse
import json
from pathlib import Path
from common.research_encoding import encoded
from orchestration.contracts import strict_loads
from research.research_files.hyperliquid_v2_plan import load_plan
from research.research_files.hyperliquid_temporal_shadow import analyze_preserved
from research.run_temporal import read_config


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('plan', 'research', 'configuration', 'capture-source-manifest', 'output'):
        p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--plan-sha256', required=True)
    a = p.parse_args(argv)
    result = analyze_preserved(a.research, load_plan(a.plan, a.plan_sha256), read_config(a.configuration).payload(),
        capture_source_manifest=strict_loads(a.capture_source_manifest.read_bytes()))
    with a.output.open('xb') as out:
        out.write(encoded(result))
    print(json.dumps(dict(output=str(a.output), failures=result['failures'], operational_use=False)))


if __name__ == '__main__':
    main()
