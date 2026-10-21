"""Exhaustive read-only Hyperliquid funnel reports; no selection authority."""
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal

from common.research_encoding import digest
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy, discover

GATE_THRESHOLDS = {
    'window_duration': ('min_window_duration', 'min'),
    'coverage_ratio': ('min_coverage_ratio', 'min'),
    'spread_mean_bps': ('min_spread_mean_bps', 'min'),
    'spread_persistence_ratio': ('min_spread_persistence_ratio', 'min'),
    'two_sided_depth_persistence': ('min_two_sided_depth_persistence', 'min'),
    'volatility_to_spread_ratio': ('max_volatility_to_spread_ratio', 'max'),
    'post_fill_move_sample_count': ('min_markout_samples_per_side', 'min'),
}


def window_gates(window, selector):
    from pair_selection.selector_files.pair_selector import SelectorConfig
    config = asdict(SelectorConfig(**selector))
    native = window.get('v2_gate_evidence', window.get('v1_selector', {}))
    output = []
    for name, (key, rule) in GATE_THRESHOLDS.items():
        gate = native.get('gate_results', {}).get(name, {})
        status = gate.get('status', 'UNAVAILABLE')
        more = ('ADDITIONAL_OBSERVATIONS_MAY_RESOLVE' if name in ('window_duration', 'coverage_ratio', 'post_fill_move_sample_count')
                else 'REQUIRES_NEW_PREREGISTERED_EVIDENCE; NO_GUARANTEE_OF_IMPROVEMENT')
        output.append(dict(name=name, status=status, observed=gate.get('observed'), threshold=config[key],
            rule=rule, margin=gate.get('margin'), proof=gate.get('proof'),
            rejection_reason=None if status == 'PASS' else 'NATIVE_GATE_'+status+':'+name,
            additional_observations=more, provenance=dict(window=window['id'],
                recording_sha256=window.get('recording_sha256'), selector_config_sha256=window.get('selector_config_sha256'),
                contract=native.get('profile', 'NATIVE_EXACT_FULL_BAND_V1'))))
    return output


def exclusion_reasons(windows, shadow):
    """All exclusions survive the summary, including non-statistical property gates."""
    reasons = [shadow['state']] if shadow['state'] != 'RESEARCH_CANDIDATE' else []
    reasons += [reason for group in shadow['reason_classes'].values() for reason in group]
    for window in windows:
        native = window.get('v2_gate_evidence', window.get('v1_selector', {}))
        for name in GATE_THRESHOLDS:
            status = native.get('gate_results', {}).get(name, {}).get('status', 'UNAVAILABLE')
            if status != 'PASS':
                reasons.append('NATIVE_GATE_'+status+':'+window['id']+':'+name)
    return sorted(set(reasons))


def funnel_report(evidence, selection, plan, *, receipt_status=None, runtime_report=None, observability=None, admission_preflight=None):
    from research.research_files.hyperliquid_v2_evidence import code_manifest
    if evidence['plan_sha256'] != digest(plan) or selection['plan_sha256'] != digest(plan):
        raise ValueError('FUNNEL_PLAN_PROVENANCE_DIFFERS')
    if selection['evidence_sha256'] != digest(evidence):
        raise ValueError('FUNNEL_SELECTION_EVIDENCE_DIFFERS')
    selected = {r['symbol']:r for r in selection['selection']}
    if set(selected) != {i['coin'] for i in plan['instruments']}:
        raise ValueError('FUNNEL_FROZEN_UNIVERSE_DIFFERS')
    preflight_by_coin = {}
    if admission_preflight is not None:
        unsigned = {k:v for k,v in admission_preflight.items() if k != 'sha256'}
        if (admission_preflight.get('schema') != 'STARK_HL_RELEASE_PREFLIGHT_V1'
                or admission_preflight.get('sha256') != digest(unsigned)
                or admission_preflight.get('plan_sha256') != digest(plan)
                or admission_preflight.get('source_manifest_sha256') != code_manifest()['sha256']
                or admission_preflight.get('operational_use') is not False):
            raise ValueError('FUNNEL_PREFLIGHT_PROVENANCE_DIFFERS')
        preflight_by_coin = {row['symbol']:row for row in admission_preflight['instruments']}
        if set(preflight_by_coin) != set(selected):
            raise ValueError('FUNNEL_PREFLIGHT_UNIVERSE_DIFFERS')
        receipt_status = admission_preflight['receipt_verification']
    rows = []
    for instrument in plan['instruments']:
        coin = instrument['coin']; windows = evidence['windows'][coin]; shadow = evidence['shadow'][coin]
        result = selected[coin]
        exclusions = sorted(set(result['reasons'] + exclusion_reasons(windows, shadow)))
        runtime = (runtime_report or {}).get('pairs', {}).get(coin)
        admission = (runtime_report or {}).get('admissions', {}).get(coin)
        rows.append(dict(instrument=instrument, symbol=coin, status=result['status'],
            research_candidate=shadow['state'] == 'RESEARCH_CANDIDATE', scenario_qualified=result['eligible'],
            exclusions=exclusions,
            native_windows=[dict(window=w['id'], acquisition_status=w['acquisition_status'],
                data_status=w['data_status'], gates=window_gates(w, plan['paper_config']['selector']),
                coverage=w.get('channel', {}).get('simultaneous_coverage_lower_bound'),
                proxy_count=w.get('channel', {}).get('proxy_count'),
                markout_matching=w.get('channel', {}).get('event_markout_summary'),
                provenance=w.get('provenance')) for w in windows],
            design_validity=shadow['reason_classes']['design'], assumptions=shadow['reason_classes']['assumption'],
            observation_completeness=dict(reasons=shadow['reason_classes']['observation'],
                failed_windows=[w['id'] for w in windows if w['acquisition_status'] != 'COMPLETE']),
            statistical_sufficiency=shadow['dimensions']['statistical_sufficiency'],
            classification=shadow['dimensions']['instrument_eligibility'],
            economic_scenario=dict(status='PASS' if 'economics' in result else 'UNAVAILABLE',
                result=result.get('economics'), reasons=result['reasons'],
                expected_return='UNIDENTIFIED', execution_probability='UNIDENTIFIED', queue_position='UNIDENTIFIED',
                realized_spread_capture='UNIDENTIFIED', own_order_fills='NOT_IDENTIFIED_FROM_PUBLIC_TRADE_PROXIES',
                maker_fee_rate=plan['paper_config']['maker_fee_rate'],
                cost_assumptions=plan['economic_policy'], inventory_exposure='REQUIRES_NATIVE_PORTFOLIO_AND_RISK',
                min_notional_quote='10', funded_bands=10, per_pair_quote=plan['paper_config']['per_pair_quote'],
                allocation_recheck='REQUIRED_AFTER_PORTFOLIO_ALLOCATION'),
            qualification_receipt=receipt_status or dict(status='NOT_EVALUATED'),
            admission_preflight=preflight_by_coin.get(coin),
            registry=dict(status='NOT_EVALUATED' if admission is None else admission['status'], observed=admission),
            portfolio=dict(status='NOT_EVALUATED' if runtime_report is None else 'SEE_OBSERVED_RUNTIME',
                observed=(runtime_report or {}).get('portfolio')),
            risk=dict(status='NOT_EVALUATED' if runtime is None else 'OBSERVED_RUNTIME',
                counts=None if runtime is None else runtime.get('risk_counts'),
                reasons=None if runtime is None else runtime.get('risk_reasons')),
            market_data_observability=[dict(window=w['window']['id'], metrics=w.get('instruments', {}).get(coin),
                errors=w['errors']) for w in (observability or {}).get('windows', [])]))
    counts = Counter(r for row in rows for r in row['exclusions'])
    report = dict(schema='STARK_HL_MARKET_SELECTION_FUNNEL_DIAGNOSTIC_V1',
        plan_sha256=digest(plan), evidence_sha256=digest(evidence), selection_sha256=digest(selection),
        source_manifest=evidence['source_manifest'], analysis_source_manifest=code_manifest(), origin=plan['purpose'], instruments=rows,
        accounting=dict(frozen=len(rows), reconstructed=sum(not r['observation_completeness']['failed_windows'] for r in rows),
            research_candidates=sum(r['research_candidate'] for r in rows),
            economic_scenarios=sum(r['scenario_qualified'] for r in rows), excluded=sum(bool(r['exclusions']) for r in rows)),
        exclusion_counts=dict(sorted(counts.items())), native_ranking=list(selection['ranking']),
        admission_preflight=admission_preflight,
        operational_use=False, selection_authority='NONE', v1_fallback=False)
    report['sha256'] = digest(report)
    return report


@dataclass(frozen=True)
class DiagnosticUniversePolicy:
    """Declare before collecting observations; volume strata buy coverage, not edge."""
    min_day_notional: str = '20000'
    max_candidates: int = 24
    rule: str = 'ROUND_ROBIN_NOTIONAL_STRATA_V1'

    def __post_init__(self):
        UniversePolicy(min_day_notional=self.min_day_notional, max_candidates=self.max_candidates)
        if self.rule != 'ROUND_ROBIN_NOTIONAL_STRATA_V1':
            raise ValueError('EXPLICIT_SUPPORTED_DIAGNOSTIC_RULE_REQUIRED')


def diagnostic_universe(metadata, policy, *, known_at_ms):
    if not isinstance(policy, DiagnosticUniversePolicy):
        raise ValueError('OPT_IN_DIAGNOSTIC_UNIVERSE_POLICY_REQUIRED')
    native = discover(metadata, UniversePolicy(min_day_notional=policy.min_day_notional, max_candidates=100), known_at_ms=known_at_ms)
    rows = []; buckets = {k:[] for k in range(4)}
    for original in native['universe']:
        row = dict(original, reasons=[r for r in original['reasons'] if r != 'OBSERVATION_BUDGET_CUTOFF'])
        row.update(observation_selected=False, qualification='RESEARCH_ONLY_NOT_ADMISSION')
        if not row['reasons']:
            volume = Decimal(row['day_notional'])
            stratum = sum(volume >= Decimal(bound) for bound in ('100000', '1000000', '10000000'))
            row['notional_stratum'] = stratum
            buckets[stratum].append(row)
        rows.append(row)
    for bucket in buckets.values():
        bucket.sort(key=lambda r:(-Decimal(r['day_notional']), r['instrument']['base_token_id'], r['instrument']['pair_index']))
    chosen = []
    while len(chosen) < policy.max_candidates and any(buckets.values()):
        for bucket in buckets.values():
            if bucket and len(chosen) < policy.max_candidates:
                row = bucket.pop(0); row['observation_selected'] = True; chosen.append(row['coin'])
    for row in rows:
        if not row['reasons'] and not row['observation_selected']:
            row['reasons'].append('DIAGNOSTIC_OBSERVATION_BUDGET_CUTOFF')
    report = dict(schema='STARK_HL_RESEARCH_UNIVERSE_DIAGNOSTIC_V1', policy=asdict(policy),
        metadata_sha256=native['metadata_sha256'], known_at_ms=known_at_ms,
        universe=rows, candidates=chosen, operational_use=False, selection_authority='NONE',
        observations='NOT_COLLECTED', validation='REQUIRES_NEW_PLAN_FROZEN_BEFORE_OBSERVATIONS',
        unavailable_attributes=['SPREAD','SPREAD_PERSISTENCE','DEPTH','UPDATE_FREQUENCY','TRADE_FREQUENCY','FRESHNESS','ASSET_NATURE_VERIFICATION'])
    report['sha256'] = digest(report)
    return report
