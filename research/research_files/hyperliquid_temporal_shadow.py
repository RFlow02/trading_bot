"""Post-hoc temporal analysis of authentic preserved captures, never promotion.

The original plan and capture-source manifest remain unchanged. The current
analysis sources are recorded separately; historical sources are not relabelled.
"""
from copy import deepcopy
from pathlib import Path

from common.research_encoding import digest
from common.temporal_config import TemporalConfig
from orchestration.contracts import canonical_sha256
from research.research_files.hyperliquid_v2_plan import validate_plan, ResearchLimits
from research.research_files.hyperliquid_v2_resources import bounded_json_size, check_rss
from research.research_files.hyperliquid_v2_evidence import code_manifest, _replay_window
from research.research_files.hyperliquid_observation_profile import data_profile, OBSERVATION_PROFILE, observed_quote_events
from research.research_files.temporal_adapter import analyze_records, evaluate_temporal_campaign
from research.research_files.hyperliquid_clock import modern,CampaignClockChain


def analyze_preserved(root, plan, configuration, *, capture_source_manifest):
    validate_plan(plan)
    if 'temporal_config' in plan:
        raise ValueError('SEPARATE_SHADOW_REQUIRES_ORIGINAL_NATIVE_PLAN')
    config = TemporalConfig.from_payload(configuration)
    if (type(capture_source_manifest) is not dict or set(capture_source_manifest) != {'files', 'sha256'}
            or not capture_source_manifest['files']
            or canonical_sha256(capture_source_manifest['files']) != capture_source_manifest['sha256']):
        raise ValueError('SHADOW_CAPTURE_SOURCE_MANIFEST_INTEGRITY')
    source_plan_sha = digest(plan)
    windows = {i['coin']:[] for i in plan['instruments']}; failures = []
    analysis_sources = code_manifest()
    limits = ResearchLimits(**plan['research_limits']); evidence_bytes = 0; anchors = []
    chain = CampaignClockChain(plan)
    for window in plan['windows']:
        try:
            header, manifest, state, start, end, deadlines = _replay_window(
                Path(root)/window['id'], plan, window, capture_source_manifest=capture_source_manifest)
            if not modern(plan) and anchors and header['clock_anchor'] != anchors[0]:
                raise ValueError('SHADOW_CAMPAIGN_CLOCK_ANCHOR_CHANGED')
            if modern(plan):chain.accept(dict(id=window['id'],clock_evidence=state.clock_evidence))
            anchors.append(header['clock_anchor'])
            events = observed_quote_events(state.events, freshness_ms=state.limits.ticker_ms) if data_profile(plan) == OBSERVATION_PROFILE else state.events
            window_rows = {}
            for coin in windows:
                temporal = analyze_records([r for r in events if r.symbol == coin], config,
                    venue='HYPERLIQUID_SPOT_MAINNET_PUBLIC', clock_domain=plan['clock_domain_id'],
                    start_ns=start, end_ns=end, source_manifest_sha256=analysis_sources['sha256'],
                    paper_config=plan['paper_config'], instruments=(coin,))
                window_rows[coin] = dict(id=window['id'], regime=window['regime'], start_ns=start, end_ns=end,
                    acquisition_status='COMPLETE', temporal_evidence=temporal,
                    # Channel coverage is not established by temporal matching; never invent it.
                    channel=dict(simultaneous_coverage_lower_bound=None),
                    recording_sha256=manifest['database_sha256'])
            evidence_bytes += bounded_json_size(window_rows, limits.max_evidence_mib*1024*1024-evidence_bytes)
            check_rss(limits)
            for coin in windows:
                windows[coin].append(window_rows[coin])
        except (ValueError, KeyError, TypeError, OSError, ArithmeticError) as error:
            failures.append(dict(window=window['id'], reason=type(error).__name__+':'+str(error)))
            for coin in windows:
                windows[coin].append(dict(id=window['id'], regime=window['regime'], start_ns=None, end_ns=None,
                    acquisition_status='FAILED'))
    # Only an analysis specification is extended. It is never sent to capture verification or selection.
    analysis_specification = deepcopy(plan)
    analysis_specification['temporal_config'] = config.payload()
    result = dict(schema='STARK_HL_PRESERVED_TEMPORAL_SHADOW_V1', capture_plan_sha256=source_plan_sha,
        capture_source_manifest=capture_source_manifest, analysis_source_manifest=analysis_sources,
        analysis_configuration=config.payload(), analysis_configuration_sha256=config.sha256,
        windows=windows, failures=failures,
        temporal_shadow={coin:evaluate_temporal_campaign(rows, analysis_specification) for coin,rows in windows.items()},
        analysis_timing='POSTHOC_RESEARCH_NOT_PREREGISTERED_VALIDATION', native_plan_modified=False,
        native_ranking_modified=False, operational_use=False, selection_authority='NONE',
        authorization='NO_REGISTRY_PORTFOLIO_RISK_OMS_OR_PAPER_AUTHORITY')
    if digest(plan) != source_plan_sha:
        raise ValueError('SHADOW_MUTATED_ORIGINAL_PLAN')
    bounded_json_size(result, limits.max_evidence_mib*1024*1024)
    result['sha256'] = digest(result)
    return result
