"""Serial offline qualification driver. Writes raw logs outside both repositories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

REPO=Path(__file__).resolve().parents[2]
GUARDED="""import importlib.util,runpy,sys
guard_path,script=sys.argv[1:3];sys.argv=sys.argv[2:]
spec=importlib.util.spec_from_file_location('consolidation_offline_guard',guard_path)
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
with guard.offline_only():runpy.run_path(script,run_name='__main__')
"""


def restore_capture_bytes(repositories, evidence, output):
    """Restore exact archived capture pins after Git's checkout EOL conversion.

    Already matching bytes are untouched. Only CRLF -> LF is allowed and only
    when its complete SHA256 is exactly the original archived expected hash.
    No verifier, archived input, source semantics or frozen protocol is edited.
    """
    pins=json.loads((Path(evidence)/'er05_e2a/run_20261014_102759/intent.json').read_bytes())['source_sha256']
    changes=[]
    for repository in repositories:
        for name,expected in pins.items():
            path=Path(repository)/name
            raw=path.read_bytes();before=hashlib.sha256(raw).hexdigest()
            normalized=raw if before==expected else raw.replace(b'\r\n',b'\n')
            if hashlib.sha256(normalized).hexdigest()!=expected:
                raise ValueError('capture source differs beyond checkout EOL: '+str(path))
            changes.append(dict(repository=str(repository),file=name,before_sha256=before,
                expected_sha256=expected,checkout_eol_restored=before!=expected))
            if before!=expected:path.write_bytes(normalized)
    Path(output).write_text(json.dumps(dict(only_checkout_eol=True,files=changes),indent=1)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('baseline','output','evidence'):p.add_argument('--'+name,required=True)
    p.add_argument('--baseline-suite',required=True)
    p.add_argument('--wait-for')
    a=p.parse_args();out=Path(a.output).resolve();baseline=Path(a.baseline).resolve();evidence=Path(a.evidence).resolve()
    if any(out.is_relative_to(repo) for repo in (REPO,baseline)):raise ValueError('external results required')
    out.mkdir(parents=True,exist_ok=False)
    if a.wait_for:
        deadline=time.monotonic()+7200
        while not Path(a.wait_for).is_file():
            if time.monotonic()>deadline:raise TimeoutError('finite wait for preceding benchmark expired')
            time.sleep(10)
    env=os.environ|{'PYTHONHASHSEED':'0','TEMP':str(out.parent/'tmp'),'TMP':str(out.parent/'tmp')}
    runs=[]
    # Empirical host check before definitive serial timings. Retain every
    # process delta; the report must mark measurements preliminary if another
    # substantial workload appears. This is not a timing guarantee.
    host_script="""$starkBefore=@{}; Get-Process | ForEach-Object {if ($null -ne $_.CPU) {$starkBefore[$_.Id]=$_.CPU}}
Start-Sleep -Seconds 10
Get-Process | Where-Object {$starkBefore.ContainsKey($_.Id)} | ForEach-Object {
[pscustomobject]@{name=$_.ProcessName;id=$_.Id;cpu_seconds=[math]::Round(($_.CPU-$starkBefore[$_.Id]),3)}} |
Sort-Object cpu_seconds -Descending | Select-Object -First 20 | ConvertTo-Json
"""
    def host_sample(name):
        capture=subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',host_script],
            capture_output=True,text=True,check=True)
        (out/(name+'.json')).write_text(capture.stdout,encoding='utf-8')
    host_sample('HOST_BEFORE')
    def command(name,script,args,*,seed='0',allowed_failure=False):
        cmd=[sys.executable,'-B','-s','-c',GUARDED,str(REPO/'research/ER05_FWD01_LIVE_PAPER_VALIDATION/offline.py'),
             str(script),*map(str,args)]
        with (out/(name+'.log')).open('x',encoding='utf-8') as log:
            result=subprocess.run(cmd,cwd=REPO,env=env|{'PYTHONHASHSEED':seed},stdout=log,stderr=subprocess.STDOUT)
        runs.append(dict(name=name,exit=result.returncode,allowed_known_pin_failures=allowed_failure))
        (out/'RUNS.json').write_text(json.dumps(runs,indent=1)+'\n')
        print(name,result.returncode,flush=True)
        if result.returncode and not allowed_failure:raise RuntimeError(name+' failed; inspect its raw log')
    fwd=REPO/'research/ER05_FWD01_LIVE_PAPER_VALIDATION'
    g2=REPO/'research/ER05_FWD01_G2_BOUNDED_STATE'
    audit_entry=out/'audit_entry.py'
    audit_entry.write_text('from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.audit_bench import main\nmain()\n')
    # First repeat representative workloads with current native reconciliation,
    # which enables legitimate v3 retirement. Earlier audit runs are a negative
    # control with no online retirement and must never qualify FWD performance.
    for profile in ('cancel_replace','maker_reject','partial_fills','full_fills','fill_cancel_race',
                    'pending_orders','risk_rejection','combined'):
        command('verified_'+profile,audit_entry,['--output',out/('verified_'+profile),'--profile',profile,'--cycles','200'])
    for horizon in (1800,2700,9000):
        command('verified_diagnostics_'+str(horizon),audit_entry,['--output',out/('verified_diagnostics_'+str(horizon)),
            '--profile','diagnostics','--cycles',str(horizon)])
    command('suite',fwd/'suite_runner.py',['--repository',REPO,'--output',out/'SUITE.json'],allowed_failure=True)
    suite=json.loads((out/'SUITE.json').read_bytes());base_suite=json.loads(Path(a.baseline_suite).read_bytes())
    def problems(value):return {(kind,row['test']) for kind in ('failures','errors') for row in value[kind]}
    if problems(suite)!=problems(base_suite):raise AssertionError('unexplained suite regression; inspect SUITE.json')
    for name,repo,mode in (('baseline_v2',baseline,'v2'),('candidate_v2',REPO,'v2'),('candidate_v3',REPO,'v3')):
        command(name,g2/'g2_differential.py',['--repository',repo,'--output',out/name,'--mode',mode])
    command('equivalence',g2/'g2_equivalence.py',['--reference',out/'baseline_v2','--candidates',out/'candidate_v2',out/'candidate_v3','--output',out/'EQUIVALENCE.json'])
    if any(v['verdict']!='EQUIVALENT' for v in json.loads((out/'EQUIVALENCE.json').read_bytes())['candidates'].values()):
        raise AssertionError('unexplained differential result')
    boundary_entry=out/'boundaries_entry.py'
    boundary_entry.write_text('from research.ER05_FWD01_LIVE_PAPER_VALIDATION.recovery_boundaries import main\nmain()\n')
    source_journal=next((out/'verified_diagnostics_2700').rglob('journal.sqlite3'))
    command('crash_boundaries',boundary_entry,['--journal',source_journal,'--output',out/'crash_boundaries'])
    # Real unchanged legacy harness: 42 scenarios, not the FWD-L economic policy.
    legacy=out/'legacy.py'
    legacy.write_text("from research.ER05_FWD01_LIVE_PAPER_VALIDATION.qualification import legacy_scenarios\n"
        "import json\nfrom pathlib import Path\n"
        "out=Path(__file__).with_name('legacy');out.mkdir()\n"
        "(out/'RESULTS.json').write_text(json.dumps(legacy_scenarios(out),indent=1))\n")
    command('legacy42',legacy,[])
    # Existing timed_fills formerly failed its observer assertion at cycle192.
    command('timed_fills400',g2/'g2_differential.py',['--repository',REPO,'--output',out/'timed_fills400',
        '--mode','v3','--profile','timed_fills','--cycles','400'])
    # Native v3 faults, full replay and deliberate C-container bypass are also
    # exercised by SUITE, without changing pins or weakening expected failures.
    metadata=evidence/'d1_4b6/public_shadow/market_metadata.json'
    # run_path needs absolute imports for this package entry point.
    fixture_entry=out/'timed_entry.py'
    fixture_entry.write_text('from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture import main\nmain()\n')
    for scenario in ('churn','fills','route_fault','feedback_fault','completion_fault','late','expiry','flat'):
        # Complete a declared short opening AND drain for continuity cases;
        # --limit 20 on a 1800-opening plan only tested a truncated prefix.
        ending=[] if scenario=='flat' else (['--duration','20'] if scenario in ('churn','fills') else ['--limit','20'])
        command('fwd_'+scenario,fixture_entry,['--output',out/('fwd_'+scenario),'--metadata',metadata,
            '--scenario',scenario,*ending])
    # Unchanged historical economic path: exact byte comparison on a declared
    # 300-second ETH subset, not a replacement for the 1800-cycle timed trial.
    restore_capture_bytes((baseline,REPO),evidence,out/'CAPTURE_SOURCE_BYTES.json')
    for name,repo in (('historical_baseline',baseline),('historical_candidate',REPO)):
        command(name,fwd/'historical_bench.py',['--repository',repo,'--evidence',evidence,'--output',out/name,
            '--symbol','ETH/USDT','--seconds','300'])
    host_sample('HOST_AFTER')
    (out/'COMPLETE.json').write_text(json.dumps(dict(runs=len(runs),raw_logs=True))+'\n')


if __name__=='__main__':main()
