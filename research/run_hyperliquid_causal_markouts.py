"""Offline preserved-capture causal diagnostics. No network or Paper execution."""
import argparse,json
from pathlib import Path
from common.research_encoding import encoded
from research.research_files.research_evidence import read_json
from research.research_files.hyperliquid_v2_plan import load_plan
from research.research_files.hyperliquid_causal_analysis import analyze_preserved_causal


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('plan','research','capture-source-manifest','output'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--plan-sha256',required=True)
    a=p.parse_args(argv)
    plan=load_plan(a.plan,a.plan_sha256)
    result=analyze_preserved_causal(a.research,plan,capture_source_manifest=read_json(a.capture_source_manifest,4*1024*1024))
    with a.output.open('xb') as out:out.write(encoded(result))
    print(json.dumps(dict(output=str(a.output),cells=len(result['cells']),operational_use=False)))


if __name__=='__main__':main()
