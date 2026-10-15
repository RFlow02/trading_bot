"""Publish compact, source-bound summaries; raw per-cycle rows stay external."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
BASELINE='3a3d37a6ea2c8443958ecf95d0a693506918d7c2'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def save(path,value):Path(path).write_text(json.dumps(value,sort_keys=True,indent=1)+'\n',encoding='utf-8')


def audit(path):
    r=read(path);rows=r['rows'];n=r['completed']
    decile=max(1,len(rows)//10)
    early=sum(x['loop_ms'] for x in rows[:decile])/decile
    late=sum(x['loop_ms'] for x in rows[-decile:])/decile
    keys=('profile','requested','completed','error','counts','risk_reasons','replay_equal','replay_ms','halt_ms',
          'halt_error','quarantine','wall_s','cpu_s','peak_rss_mib','loop_ms','settings','frozen_policy_sha256')
    return {k:r[k] for k in keys}|dict(raw_sha256=sha(path),raw_file=path.name,
        rss_start_mib=rows[0]['rss_mib'],rss_end_mib=rows[-1]['rss_mib'],
        maximum_working_set=max(x.get('working_set',0) for x in rows),
        diagnostic_first_window_ms=r['windows'][0]['diagnostic_ms'],diagnostic_last_window_ms=r['windows'][-1]['diagnostic_ms'],
        first_decile_mean_ms=early,last_decile_mean_ms=late,decile_growth_ratio=late/early-1,
        windows=r['windows'],loop_comparisons={k:len(v) for k,v in r['budget_exceedances'].items()},
        gc_loop_max_ms=max((g['ms'] for g in r['gc'] if g['cycle']<n),default=0),
        gc_terminal_max_ms=max((g['ms'] for g in r['gc'] if g['cycle']>=n),default=0))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--artifacts',required=True);p.add_argument('--baseline',required=True)
    p.add_argument('--baseline-ref',default=BASELINE)
    p.add_argument('--report-directory',default=str(HERE))
    p.add_argument('--results-only',action='store_true')
    p.add_argument('--source',action='append',default=[])
    a=p.parse_args();root=Path(a.artifacts).resolve();campaign=root/'campaign';baseline=Path(a.baseline).resolve()
    baseline_ref=a.baseline_ref;reports=Path(a.report_directory).resolve()
    if not (campaign/'COMPLETE.json').is_file():raise ValueError('campaign has not completed')
    flat=read(campaign/'fwd_flat_RESULT.json')
    reconciliation=next(x for x in flat['declaration']['risk_diff']
                        if x['path']=='reconciliation_mismatch.unavailable_policy.name')
    if reconciliation['after']=='VETO_NEW_ORDERS' and (not a.results_only or reports==HERE):
        p.error('G3 follow-up requires --results-only and a distinct --report-directory; historical reports must be preserved')
    if reports!=HERE and not a.results_only:
        p.error('a distinct report directory requires --results-only')
    results=reports/'results';results.mkdir(parents=True,exist_ok=True)
    performance_status=read(root/'PERFORMANCE_STATUS.json') if (root/'PERFORMANCE_STATUS.json').is_file() else dict(
        status='PRELIMINARY',reason='Host background activity observed; operator confirmation requested, not presumed.')
    b,c=read(root/'baseline_suite.json'),read(campaign/'SUITE.json')
    summarize_suite=lambda v:dict(tests=v['tests'],failures=[r['test'] for r in v['failures']],errors=[r['test'] for r in v['errors']])
    workloads={path.parent.name:audit(path) for path in sorted(campaign.glob('verified_*/RESULT.json'))}
    negative={path.parent.name:audit(path) for path in sorted(root.glob('audit_diagnostics_*/RESULT.json'))}
    timed={}
    for path in sorted(campaign.glob('fwd_*_RESULT.json')):
        r=read(path)
        timed[r['scenario']]={k:r.get(k) for k in ('summary','requested_opening','opening_cycles_observed','evidence','preflight_blocking_ms',
            'journal_report','loop_ms','metrics','violations','skipped_slots','ack_age_ms','cancel_age_ms',
            'checkpoint_versions','genesis_checkpoint_version','wall_s','cpu_s','peak_rss_mib','qualification',
            'native_response_counts','restricted_cycles','restricted_place_intents','native_finish_ms')}
        timed[r['scenario']]['raw_sha256']=sha(path)
    equivalent=read(campaign/'EQUIVALENCE.json')
    legacy=read(campaign/'legacy/RESULTS.json')
    histories={name:read(campaign/name/'MEASUREMENT.json') for name in ('historical_baseline','historical_candidate')}
    if histories['historical_baseline']['hashes']!=histories['historical_candidate']['hashes']:
        raise AssertionError('historical economic outputs differ')
    summary=dict(baseline=baseline_ref,verdict='BLOCKED',economic_validity=False,performance_status=performance_status,
        baseline_suite=summarize_suite(b),
        candidate_suite=summarize_suite(c),workloads=workloads,
        negative_controls=dict(status='NO_ONLINE_RETIREMENT_NOT_REPRESENTATIVE_FWD',runs=negative),
        timed=timed,equivalence=equivalent,legacy=dict(cases=len(legacy),stops=dict(Counter(x['stop'] for x in legacy)),
            invariant_failures=[x for x in legacy if any(v is False for v in x['invariants'].values())]),
        crash_boundaries=read(campaign/'crash_boundaries/RESULTS.json'),
        timed_fills400=read(campaign/'timed_fills400/RESULTS.json'),
        historical=dict(byte_identical=True,scope='DECLARED_300_SECOND_ETH_SUBSET',measurements=histories),
        host_before=read(campaign/'HOST_BEFORE.json'),host_after=read(campaign/'HOST_AFTER.json'),
        controlled_host_before=read(campaign/'CONTROLLED_HOST_BEFORE.json') if (campaign/'CONTROLLED_HOST_BEFORE.json').is_file() else None,
        controlled_host_after=read(campaign/'CONTROLLED_HOST_AFTER.json') if (campaign/'CONTROLLED_HOST_AFTER.json').is_file() else None,
        limitations=['ACCELERATED_OFFLINE_NOT_REAL_TIME','NO_FRESH_Q0_OR_PUBLIC_CLOSURE','L3_L4_NOT_QUALIFIED',
                     'SHORT_FILL_REJECT_COVERAGE_NOT_GENERAL_LONG_HORIZON','RSS_RESERVATION_NOT_ENFORCED'])
    save(results/'SUMMARY.json',summary)
    plan=read(campaign/'fwd_flat/plan.json')
    save(results/'PLAN_DRAFT.json',plan);save(results/'FWD_L_SAFETY_V1.json',flat['declaration'])
    files={}
    important=['research/run_mexc_supervised_paper.py','recovery/recovery_files/fresh_session.py',
        'recovery/recovery_files/state_bridge.py','recovery/recovery_benchmarks/benchmark_paper_qualification.py',
        'research/ER05_FWD01_LIVE_PAPER_VALIDATION/journal_report.py','recovery/recovery_files/bounded_state.py',
        'recovery/recovery_files/checkpoint_v3.py','research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json',
        'research/ER05_FWD01_LIVE_PAPER_VALIDATION/PROTOCOL.json','integration/integration_files/risk_inputs_builder.py',
        'recovery/recovery_files/supervised_trial.py','research/research_tests/test_fwd_consolidation.py']
    important += [x.relative_to(REPO).as_posix() for x in HERE.glob('*.py')]
    important += a.source
    capture_bytes=read(campaign/'CAPTURE_SOURCE_BYTES.json')
    important += [x['file'] for x in capture_bytes['files']]
    for name in sorted(set(important)):
        previous=baseline/name
        files[name]=dict(candidate_sha256=sha(REPO/name),baseline_sha256=sha(previous) if previous.is_file() else None,
            candidate_lf_sha256=hashlib.sha256((REPO/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
            baseline_lf_sha256=hashlib.sha256(previous.read_bytes().replace(b'\r\n',b'\n')).hexdigest() if previous.is_file() else None,
            byte_identical=previous.is_file() and previous.read_bytes()==(REPO/name).read_bytes())
    save(results/'SOURCES.json',dict(baseline=baseline_ref,files=files,
        hash_scope='Actual tested worktree bytes; LF-normalized hashes also identify code across core.autocrlf checkouts.',
        original_mandatory_inventory_sha256=sha(root/'MANDATORY_SOURCE_INVENTORY.json'),
        capture_source_checkout_bytes=capture_bytes))
    if a.results_only:
        print(json.dumps(dict(verdict=summary['verdict'],workloads=len(workloads),timed=len(timed),suite=c['tests'],
                              report_directory=str(reports))))
        return
    lines=['# Measured performance','',f'Baseline `{BASELINE}`. Raw sources and parameters: `results/SUMMARY.json`; source hashes: `results/SOURCES.json`.',
        '',f"Performance status: **{performance_status['status']}**. {performance_status.get('reason','')}",'',
        'Corrected workloads observe native reconciliation every cycle; original runs without retirement are negative controls. Every workload runs in a fresh process, serially, on the dedicated runtime. Host CPU samples and the operator confirmation time are retained. Runs before confirmation remain preliminary; the controlled 1800-cycle repeat and later native fixtures retain the declared music/browser load. Timings are finite empirical observations, not guarantees or a real-time session.','',
        '| workload | completed | loop p50/p95/p99/max ms | end RSS / process peak MiB | CPU s | replay ms | halt ms |',
        '|---|---:|---|---|---:|---:|---:|']
    for name,r in workloads.items():
        q=r['loop_ms'];times='/'.join(f'{q[k]:.2f}' for k in ('p50','p95','p99','max'))
        lines.append(f"| {name} | {r['completed']} | {times} | {r['rss_end_mib']:.1f} / {r['peak_rss_mib']:.1f} | {r['cpu_s']:.2f} | {r['replay_ms']:.1f} | {r['halt_ms']:.1f} |")
    lines += ['', 'All 100-cycle windows, first/last deciles, diagnostic costs, GC loop/terminal pauses and every budget-comparison count are in SUMMARY; every violating cycle index is retained in raw RESULT files. Untimed loop comparisons at 65/120 ms are not route/feedback violations. Full replay and halt costs are outside ordinary loop percentiles. Process peak includes independent full-replay objects retained by this diagnostic harness during halt/quarantine; it is a conservative combined process peak, not ordinary live RSS. Native HARD_STOP within a cycle remains included. Native halt correctly refuses active exposure in the audit workloads.', '',
        'Timed supervised cases independently retain physical D→route, D→feedback and D→completion, injected native deadline violations, lateness, skipped slots, ACK/cancel ages, opening count and terminal state. Loop time includes this fixture\'s wire decode/admission, scheduling, constructed market snapshot and supervised call; the supervised call and first preflight also have separate timings. Live feature construction is not reproduced by the constructed MarketState and is not qualified. Only reached clock endpoints are measured. The flat horizon is a fixture-capacity test; a safety stop prevents full FWD qualification.', '',
        'No garbage-collector mitigation, history archival, dedup watermark or evidence-schema change is introduced. Resource planning uses a proposed 2 GiB reservation (512 MiB active + 1536 MiB transient/replay), not an enforced bound. Missing long fill/reject volume coverage and competing-load uncertainty cannot be converted into a pass.', '',
        '| supervised fixture | completed / opening | loop p99 / max ms | physical route / feedback max ms | skipped slots | native stop |',
        '|---|---:|---|---|---:|---|']
    for name,r in sorted(timed.items()):
        q=r['loop_ms'];m=r['metrics']
        endpoint=lambda key:f"{m[key]['max']:.2f}" if key in m else 'unreached'
        lines.append(f"| {name} | {r['summary']['completed_cycles']} / {r['opening_cycles_observed']} | {q['p99']:.2f} / {q['max']:.2f} | {endpoint('physical_D_to_route_ms')} / {endpoint('physical_D_to_feedback_ms')} | {r['skipped_slots']} | {r['summary']['stop_reason']} |")
    lines += ['', 'These physical endpoints and the outer loop are measured separately from injected native-clock violations. Exact injected/physical exceedance counts, opening/drain state, ACK/cancel ages and evidence classification are in SUMMARY. The late fixture intentionally injects lateness and records skipped slots. The flat fixture reaches 1800 nominal openings, then stops during drain; it has no successful cancel confirmation or clean closure.']
    (HERE/'PERFORMANCE_RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    (HERE/'EQUIVALENCE_RESULTS.md').write_text(f'''# Equivalence results

Baseline `{BASELINE}`; hashes and exact witnesses: `results/SOURCES.json` / `results/SUMMARY.json`.

The 28 native trajectories (four profiles × 0,1,2,10,25,50,100 checkpoints) compare baseline v2 with candidate v2 and candidate v3. Candidate v2 requires identical normalized logical journal bytes as well as economic/safety witnesses. Candidate v3 requires the same RiskInputs/decisions, quotes, desired orders, commands, routed orders, responses, Accounting, fills, latch and Health verdicts. It also shadows the original full reconciliation each cycle and verifies final full restore. Version-specific checkpoint bytes are deliberately not equated across versions. The new opt-in GENESIS version declaration and its configuration/prefix fingerprints are declared E1 differences; old v3 GENESIS records remain readable.

Machine verdicts: {', '.join(v['verdict']+' ('+str(v['cases'])+' cases)' for v in equivalent['candidates'].values())}. All differences and restore results are published; none is silently filtered. No SQLite-file binary equivalence is claimed.

The unchanged 42-scenario legacy harness preserves its original reduced policy and guards; it is not a new FWD-L economic qualification. Eight derived crash fixtures exercise complete checkpoints at 1/101/999/1500/2000 cycles plus START/PREPARED/FEEDBACK tails after a FULL WAL COMMIT and immediate process death. Source journal remains unchanged; incomplete tails cannot restore as complete states. The full suite additionally exercises observed mutation, deliberate C-container bypass, unseen fills, crash boundaries and random trajectories.

The declared 300-second ETH E3B-4 baseline/candidate replay has byte-identical SUMMARY.json, ORDERS.json and compressed TRACE.jsonl.gz. Git checkout had converted some capture-pinned LF sources to CRLF; the first refused attempt is retained. Only those newline conversions whose full SHA256 exactly matches the original archived pin are restored in both isolated worktrees before replay. CAPTURE_SOURCE_BYTES.json records every original/expected hash, and all source checks remain active. This is a finite historical economic regression check. No new strategy or economic sensitivity claim follows from it. Authorized Health/deadline deviations are tested as explicit behavioral differences, including the pending-cancel HARD_STOP; they are never presented as byte-equivalent to RECORD_ONLY behavior.
''',encoding='utf-8')
    (HERE/'G8_REQUALIFICATION_REPORT.md').write_text(f'''# G8 requalification

Baseline `{BASELINE}`. Raw commands/logs and hashes are externally retained; compact results: `results/SUMMARY.json`.

Baseline suite: {b['tests']} tests, {len(b['failures'])} failures, {len(b['errors'])} errors. Candidate: {c['tests']} tests, {len(c['failures'])} failures, {len(c['errors'])} errors. The driver compares failure/error identities against the measured baseline and refuses an unexplained regression. The known Windows pin mismatch (26200/26300) is reported separately, not bypassed. The existing v2-specific inherited-test skip is preserved. Risk, OMS, Paper, Accounting, integration, Recovery and new FWD tests all run through the full loader.

Eleven new tests cover strict FWD profile differences, available/unavailable/malformed Health, forecast horizons and infeasible geometry, typed checkpoint selection, exact v2 default GENESIS, explicit v3 writer/reader binding and native route/feedback/pending-cancel stops with L1/L2 evidence. Test subcases enumerate unauthorized Risk leaves rather than changing economic policy.

The runner now explicitly forwards incremental_recovery and checkpoint_version. FWD declares True/3; omission preserves False/2. Noninteger/unknown versions and v3 without incremental mode are refused. Only new opt-in v3 GENESIS configurations add checkpoint_version=3, protected by their configuration fingerprint; writer and reader reject a different checkpoint version. No checkpoint-v3 algorithm is rewritten. Existing V1 evidence/V2 execution diagnostics bind the actual v3 checkpoint payload hashes; the offline report dispatches through the existing version helper. Actual GENESIS and checkpoint versions are recorded for every new fixture.

The campaign runs 28 differential trajectories, 42 legacy scenarios, eight WAL crash cuts, the old timed_fills observer regression and {len(timed)} new supervised scenarios, including a completion fault after checkpoint COMMIT. Reports preserve native safety stops as valid safety results, not successful horizon completion. Flat clock-horizon and churn/fill behavior have separate witnesses; native guards and opening cutoffs remain in force.

L1/L2 v3 support is demonstrated by short original-wire fixtures and exact reconstruction of their complete checkpoint prefixes. The long fixture performs independent full final replay and reports any uncommitted terminal Health-latch difference explicitly. L3/L4 remain NOT_EXECUTED: no fresh capture, independently verified E2A conversion/replay or X0 bracket was manufactured. Closure is explicitly OFFLINE_NOT_REAL_CLOSURE; valid_for_economics remains false. Missing evidence is never filled with invented timestamps or a manually supplied empty mismatch list.

G8 is PARTIALLY_QUALIFIED as a component campaign. Overall FWD01_OFFLINE_QUALIFIED is withheld because the requested safety profile terminates native pending-cancel continuity and the full trial/resource/evidence requirements are not met.
''',encoding='utf-8')
    (HERE/'FINAL_READINESS.md').write_text(f'''# Final readiness: BLOCKED

Baseline `{BASELINE}`. Review `G3_HEALTH_QUALIFICATION.md`, `G4_TIMING_QUALIFICATION.md`, `G2_RESIDUALS_DISPOSITION.md`, `G8_REQUALIFICATION_REPORT.md`, measured `PERFORMANCE_RESULTS.md` and `results/SUMMARY.json` with its source/raw evidence hashes.

Implemented: explicit FWD_L_SAFETY_V1 with only the five authorized Risk deviations; strict profile validation; actual checkpoint-v3 runner forwarding, GENESIS declaration and binding; offline v3 reader compatibility; a separate long finite clock fixture; and the timed_fills harness observer correction. Frozen E3B-4 economics, protocols, native Risk/OMS/Paper/Accounting transitions, v1/v2 defaults, v3 algorithm and independent halt/restart replay are preserved.

Measured and retained: representative native workloads with reconciliation, negative controls without retirement, 1800/2700/9000 resource horizons, CPU/RSS/GC/windows/terminal peaks, native route/feedback faults, full suite, 28 differential trajectories, 42 legacy scenarios, eight crash cuts and a byte-identical historical economic subset. Exact successes and native stops are distinguished in the machine-readable summary. Eight historical Windows pin problems remain separate.

The requested profile safely stops on verified pending CANCEL unavailability; current native continuity cannot progress under its HARD_STOP latch. A declared one-cadence arming reserve allows the nominal 1800 scheduled openings while preserving the strict native cutoff and 1820-slot forecast; it does not resolve the pending-cancel conflict during churn/drain. Slower arming remains bounded and can miss the count target rather than extending itself. Full-history diagnostics, broader fill/reject volume, enforced resource budgets and missing real-time/economic evidence remain limitations. These are concrete blockers, not a reason to change thresholds or fabricate a successful session.

No new RiskInputs representation, evidence schema, structural owner history change, dependency, public acquisition, live Paper trial or real order is introduced. The direct user instruction authorizes commit/push of this reviewed offline work only. Further contract changes require the decisions in `REMAINING_BLOCKERS.md` before implementation. Do not start FWD-01A automatically.
''',encoding='utf-8')
    print(json.dumps(dict(verdict=summary['verdict'],workloads=len(workloads),timed=len(timed),suite=c['tests'])))


if __name__=='__main__':main()
