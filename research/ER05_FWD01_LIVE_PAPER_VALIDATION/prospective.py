"""Track P offline preparation, dataset derivation and repeatable analysis.

No capture command, consent or schedule finalization exists in this module.
Draft freeze files explicitly leave UTC slots and operator approval pending.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import sqlite3

from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import validate_config, sha256_file
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import leaf_differences, EXECUTION_SECTIONS,catalog_protocol_sha
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import analyse_run
from .evidence import save
from .offline import offline_only

REPO=Path(__file__).resolve().parents[2]
PARENT=REPO/'research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json'


def pipeline_hashes():
    return {path.relative_to(REPO).as_posix():sha256_file(path) for path in sorted(REPO.rglob('*.py'))
            if not any(p in path.parts for p in ('__pycache__','.git','fwd01_artifacts'))}


def prepare(config, output):
    validate_config(config)
    out=Path(output)
    out.mkdir(parents=True,exist_ok=False)
    save(out/'CAPTURE_CONFIG_DRAFT.json',config)
    freeze=dict(schema='STARK_FWD_DRAFT_FREEZE_V1',status='DRAFT_OPERATOR_APPROVAL_REQUIRED',utc_slots=None,
        schedule_rule='four different days, rotating 00:00/06:00/12:00/18:00 UTC; no dates selected',
        protocol_sha256=sha256_file(Path(__file__).with_name('PROTOCOL.json')),pipeline_sha256=pipeline_hashes(),
        runtime=dict(python=platform.python_version(),sqlite=sqlite3.sqlite_version),
        resource_estimate=dict(raw_bytes_per_7200s=1_500_000_000,catalog_bytes_per_7200s=3_100_000_000,
                               status='ESTIMATE_FROM_E2A_NOT_A_RESERVATION'),
        session_id_rule='FWD01P-'+hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()[:16]+'-<approved UTC slot>')
    save(out/'FREEZE_DRAFT.json',freeze)
    return freeze


def derive(dataset,output):
    if Path(output).resolve().is_relative_to(Path(dataset).resolve()):
        raise ValueError('derived protocol must be outside the historical bundle')
    source=NativeSource(dataset)
    capture_validity(json.loads((Path(dataset)/'SUMMARY.json').read_bytes()),json.loads((Path(dataset)/'config.json').read_bytes()))
    first=last=None
    for frame in source:
        first=first or frame
        last=frame
    if first is None:
        raise ValueError('empty capture')
    protocol=json.loads(PARENT.read_bytes())
    parent=json.loads(PARENT.read_bytes())
    protocol['input_manifest_sha256']=source.provenance['manifest_sha256']
    span_ms=(last.receipt.clock.monotonic_after_ns-first.receipt.clock.monotonic_after_ns)//1_000_000
    session=protocol['session']
    last_offset=((span_ms-5000)//session['cadence_ms'])*session['cadence_ms']
    if last_offset<=session['first_decision_offset_ms']:
        raise ValueError('capture too short for the frozen warmup and drain')
    session.update(anchor_local_ns=first.receipt.clock.monotonic_after_ns,
        first_publication_exchange_ns=first.envelope.send_time_ms*1_000_000,
        clock_expires_local_ns=last.receipt.clock.monotonic_after_ns,
        last_decision_offset_ms=last_offset,catalog_end_receive_ns=last.receipt.clock.monotonic_after_ns,
        catalog_end_exchange_ms=first.envelope.send_time_ms+last_offset+session['drain_ms']+
            max(v['anchor_offset_ns'] for v in protocol['timing_scenarios'].values())//1_000_000)
    protocol['cohort']=list(source.universe.symbols)
    protocol['derived_from']=dict(protocol_sha256=sha256_file(PARENT),catalog_binding='DERIVED_PROTOCOL_V1',
        declared_differences=sorted(d for key in EXECUTION_SECTIONS for d in leaf_differences(parent.get(key),protocol.get(key),key)))
    # Cohort changes are explicit metadata-only, never selected by P&L.
    protocol['dataset_derivation']=dict(schema='FWD_DATASET_DERIVATION_V1',parent_cohort=parent['cohort'],
        captured_cohort=protocol['cohort'],rule='all captured markets; no outcome-based exclusions')
    if not set(protocol['cohort'])<=set(parent['cohort']):
        raise ValueError('new cohort requires a separately approved protocol')
    save(output,protocol)
    return protocol


def capture_validity(summary,config):
    capture=summary.get('capture',{})
    health=capture.get('recorder_health',{})
    if (summary.get('format')!='ER05_E2A_RUN_V1' or summary.get('status')!='COMPLETED_RECEIVE_WINDOW'
            or capture.get('status')!='COMPLETE'
            or health.get('complete') is not True or health.get('dropped_event_count')!=0
            or health.get('rejected_event_count')!=0 or capture.get('blocked_invalid_records')!=0
            or health.get('writer_failure') is not None or capture.get('record_truncated') is not False
            or not isinstance(capture.get('recovery_attempts'),dict)
            or any(capture['recovery_attempts'].values()) or summary.get('errors')!=[]
            or not summary.get('raw_frame_rows_persisted')
            or summary.get('raw_frame_rows_persisted')!=summary.get('raw_frame_total_received')
            or summary.get('raw_frame_rows_persisted')!=summary.get('raw_frame_rows_drained')
            or capture.get('receive_window_seconds',0)<.8*config['duration_seconds']):
        raise ValueError('session invalid for economics before metric calculation')
    return dict(status='VALID_CAPTURE',completeness='PUBLIC_BEST_EFFORT_NOT_PROVEN')


def analyse(dataset,protocol_path,catalog,runs,output,*,scenarios=None,symbols=None):
    out=Path(output).resolve()
    if any(out.is_relative_to(Path(root).resolve()) for root in (dataset,catalog,runs)):
        raise ValueError('derived analysis must be outside all historical inputs')
    source=NativeSource(dataset)  # mandatory evidence gate before any economics
    capture_validity(json.loads((Path(dataset)/'SUMMARY.json').read_bytes()),json.loads((Path(dataset)/'config.json').read_bytes()))
    protocol=json.loads(Path(protocol_path).read_bytes())
    if source.provenance['manifest_sha256']!=protocol['input_manifest_sha256']:
        raise ValueError('derived protocol/input binding differs')
    parent=json.loads(PARENT.read_bytes())
    if any(protocol[key]!=parent[key] for key in ('policy','timing_scenarios','fee_scenarios','runs','caps')):
        raise ValueError('frozen policy, timing, fees, scenarios or caps differ')
    expected_catalog=catalog_protocol_sha(protocol,sha256_file(protocol_path),PARENT if 'derived_from' in protocol else None)
    if json.loads((Path(catalog)/'CATALOG.json').read_bytes())['protocol_sha256']!=expected_catalog:
        raise ValueError('catalog/protocol binding differs')
    selected_scenarios=protocol['runs'] if scenarios is None else scenarios
    selected_symbols=protocol['cohort'] if symbols is None else symbols
    if not set(selected_scenarios)<=set(protocol['runs']) or not set(selected_symbols)<=set(protocol['cohort']):
        raise ValueError('analysis selection is outside the declared protocol')
    out.mkdir(parents=True,exist_ok=False)
    from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import analyse_run as execution_analysis, summarise
    from research.ER05_RCA01_COMMON_CAUSE.rca import reconstruct, analyse as cause_analysis
    from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.audit import audit_run
    for scenario in selected_scenarios:
        for symbol in selected_symbols:
            run=Path(runs)/scenario/symbol.split('/')[0]
            if json.loads((run/'SUMMARY.json').read_bytes())['protocol_sha256']!=sha256_file(protocol_path):
                raise ValueError('run belongs to a different declared protocol')
            audit=audit_run(run,dataset,protocol)
            if audit['status']!='PASS':
                save(out/f'{scenario}_{symbol.split("/")[0]}_INVALID.json',audit)
                raise ValueError('causal/accounting audit failed before economic analysis')
            economy,fills,series=analyse_run(run,catalog,protocol,dataset)
            diagnosis=execution_analysis(run,catalog,dataset,protocol,economy)
            cause=cause_analysis(reconstruct(run,catalog,dataset,protocol))
            # Existing definitions, no reimplementation of A/B/C/D or markouts.
            from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.driver import encode
            save(out/f'{scenario}_{symbol.split("/")[0]}.json',encode(dict(audit=audit,economics=economy,execution=summarise(diagnosis),causes=cause)))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('prepare','derive','analyse'))
    for name in ('config','input','protocol','catalog','runs'):
        p.add_argument('--'+name)
    p.add_argument('--output',required=True)
    p.add_argument('--scenarios',nargs='+')
    p.add_argument('--symbols',nargs='+')
    a=p.parse_args()
    with offline_only():
        if a.action=='prepare':
            prepare(json.loads(Path(a.config).read_bytes()),a.output)
        elif a.action=='derive':
            derive(a.input,a.output)
        else:
            analyse(a.input,a.protocol,a.catalog,a.runs,a.output,scenarios=a.scenarios,symbols=a.symbols)


if __name__=='__main__':
    main()
