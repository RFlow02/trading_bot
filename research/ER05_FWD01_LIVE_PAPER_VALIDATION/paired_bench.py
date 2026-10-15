"""Fresh-process serial ETH/APR comparison using exactly the same workload."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('baseline','candidate','evidence','output'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--seconds',type=int,default=1200)
    parser.add_argument('--repeats',type=int,default=2)
    parser.add_argument('--hashseed',default='0')
    args=parser.parse_args()
    if not 1<=args.repeats<=4 or not 1<=args.seconds<=6500:
        parser.error('bounded repeats 1..4 and seconds 1..6500 required')
    output=Path(args.output).resolve()
    repositories=dict(baseline=Path(args.baseline).resolve(),optimized=Path(args.candidate).resolve())
    if any(output.is_relative_to(repo) for repo in repositories.values()):
        parser.error('benchmark output must be outside source trees')
    output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for repeat in range(args.repeats):
        for symbol in ('ETH/USDT','APR/USDT'):
            pair={}
            for version in (('baseline','optimized') if repeat%2==0 else ('optimized','baseline')):
                out=output/f'{symbol.split("/")[0]}_{version}_{repeat}'
                command=[sys.executable,'-B','-s',str(Path(__file__).with_name('historical_bench.py')),
                    '--repository',str(repositories[version]),'--evidence',args.evidence,
                    '--output',str(out),'--symbol',symbol,'--seconds',str(args.seconds)]
                clean={key:value for key,value in os.environ.items() if not key.upper().startswith('PYTHON')}
                with (output/f'{out.name}.log').open('x',encoding='utf-8') as log:
                    subprocess.run(command,cwd=repositories[version],env=clean|{'PYTHONHASHSEED':args.hashseed},
                                   stdout=log,stderr=subprocess.STDOUT,check=True)
                pair[version]=json.loads((out/'MEASUREMENT.json').read_bytes())
                print(symbol,version,repeat,pair[version]['wall_seconds'],flush=True)
            identical=pair['baseline']['hashes']==pair['optimized']['hashes']
            rows.append(dict(symbol=symbol,repeat=repeat,measurements=pair,byte_identical=identical,
                wall_speedup=pair['baseline']['wall_seconds']/pair['optimized']['wall_seconds'],
                cpu_speedup=pair['baseline']['cpu_seconds']/pair['optimized']['cpu_seconds']))
            (output/'PAIRED_RESULTS.json').write_text(json.dumps(rows,indent=1,sort_keys=True)+'\n',encoding='utf-8')
            if not identical:
                raise AssertionError('SUMMARY / ORDERS / TRACE bytes differ')


if __name__=='__main__':
    main()
