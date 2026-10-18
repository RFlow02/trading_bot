"""Offline V2 Research shadow: verify all fixed-plan windows; never acquire or execute."""
import argparse
import hashlib
from pathlib import Path

from pair_selection.selector_files.research_selector_v2 import evaluate_campaign
from research.research_files.research_evidence import build, read_json
from research.research_files.research_recording import encoded


def analyze_plan(path, expected_sha256):
    path = Path(path).resolve()
    if path.stat().st_size > 256*1024:
        raise ValueError('fixed plan byte budget exceeded')
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected_sha256:
        raise ValueError('fixed plan SHA-256 differs')
    plan = read_json(path,256*1024)
    if plan.get('schema') != 'STARK_RESEARCH_V2_PLAN_V1' or not 1 <= len(plan.get('windows',[])) <= 128:
        raise ValueError('bounded V2 fixed-window plan required')
    if type(plan.get('preregistered')) is not bool or type(plan.get('terminal_budget',False)) is not bool:
        raise ValueError('fixed design declarations must be booleans')
    for entry in plan['windows']:
        if any(type(entry.get(k)) is not str or not entry[k].strip()
               for k in ('id','symbol','regime','recording','acquisition_report')):
            raise ValueError('exact textual window identity, regime and local paths required')
    windows = []
    failures = []
    for entry in plan['windows']:
        symbol = entry['symbol']
        window = dict(id=entry['id'],symbol=symbol,regime=entry['regime'],start_ns=None,end_ns=None,
                      recording_sha256=None,data_status='UNAVAILABLE',acquisition_status='UNAVAILABLE',
                      channel=dict(markouts=[],simultaneous_coverage_lower_bound=None),
                      market={},admission={},v1_selector={})
        try:
            report_path = path.parent/entry['acquisition_report']
            report = read_json(report_path,32*1024*1024)
            window['acquisition_report_sha256'] = hashlib.sha256(report_path.read_bytes()).hexdigest()
            target = report['targeted_research']
            diagnostics = report.get('observation_diagnostics',{}).get(symbol,{})
            window.update(acquisition_status=report['metadata']['status'],
                          selector_config_sha256=report['configuration']['selector_config']['sha256'],
                          v1_admission=('RESEARCH_QUOTES_ONLY' if diagnostics.get('research_quotes_only_admission')
                                        else 'NATIVE_WARMUP'),
                          market=target['raw_market_metadata'].get(symbol,{}),
                          admission=next((r for r in target['admission'] if r['symbol']==symbol),{}),
                          v1_selector=next((r for r in report['selector_results'] if r['symbol']==symbol),{}))
            evidence = build(path.parent/entry['recording'],acquisition=report)
            window.update(data_status=evidence['status'],
                          start_ns=evidence['parameters']['window_monotonic_ns'][0],
                          end_ns=evidence['parameters']['window_monotonic_ns'][1],
                          recording_sha256=evidence['input_digests']['event_sha256'],
                          channel=next(r for r in evidence['schedules']['OBSERVED'] if r['symbol']==symbol))
        except Exception as error:
            failures.append(dict(window=entry['id'],reason=type(error).__name__+': '+str(error)))
        windows.append(window)
    result = evaluate_campaign(windows,plan)
    result.update(plan_file_sha256=actual,input_failures=failures,
                  source_windows=[{k:v for k,v in w.items() if k in
                                   ('id','recording_sha256','acquisition_report_sha256','start_ns','end_ns')} for w in windows])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        result = analyze_plan(args.plan,args.plan_sha256)
    except Exception as error:
        result = dict(state='DATA_INVALID',reason=type(error).__name__+': '+str(error),operational_use=False)
    with args.output.open('xb') as target:
        target.write(encoded(result))
    print(result['state'])
    return 2 if result['state'] in ('DATA_INVALID','ACQUISITION_FAILURE') else 0


if __name__ == '__main__':
    raise SystemExit(main())
