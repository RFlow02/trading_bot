"""Read-only release compatibility, separate from actual Registry/Risk admission.

A PASS answers only whether the release accepts this exact configuration and
research/cost profile. It never asserts a real candidate, consumes a trial,
allocates capital, evaluates live Risk or constructs a Paper session.
"""
from pathlib import Path

from common.research_encoding import digest
from orchestration.hyperliquid_policy import ROOT, CampaignConfig
from orchestration.hyperliquid_qualification import (
    verify_public_receipt, qualification_config_differences, plan_profile_status, receipt_path_for_plan)
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_v2_plan import validate_plan, classify_hl
from research.research_files.research_evidence import read_json


def release_preflight(plan, receipt, known_at_wall_ms, *, root=ROOT, receipt_path=None):
    config = CampaignConfig(**plan['paper_config'])
    source = code_manifest()
    verified = verify_public_receipt(receipt, config, known_at_wall_ms, root=root, source_sha256=source['sha256'])
    profile = plan_profile_status(plan, receipt)
    differences = qualification_config_differences(receipt.get('qualification_config') if type(receipt) is dict else None, config)
    reasons = list(verified.get('reasons', [])) + profile['reasons']
    try:
        validate_plan(plan)
        design = dict(status='PASS', reasons=[])
    except (ValueError, KeyError, TypeError, ArithmeticError) as error:
        design = dict(status='REFUSED', reasons=['PLAN_INVALID:'+str(error)])
    reasons += design['reasons']
    if type(known_at_wall_ms) is not int or known_at_wall_ms < plan.get('created_wall_ms', 0):
        reasons.append('PREFLIGHT_CLOCK_PRECEDES_PLAN')
    if plan.get('purpose') != 'VALIDATION':
        reasons.append('PUBLIC_PAPER_REQUIRES_VALIDATION_PLAN')
    if not config.paper_trial_authorized:
        reasons.append('PAPER_TRIAL_NOT_AUTHORIZED')
    if 'temporal_config' in plan:
        reasons.append('TEMPORAL_PROFILE_REQUIRES_SEPARATE_QUALIFICATION')
    instruments = []
    for instrument in plan['instruments']:
        classification = classify_hl(dict(instrument=instrument), dict(status='PASS', symbol=instrument['coin']), plan['classification_registry'])
        instrument_reasons = list(reasons)
        if classification['status'] != 'HL_SPOT_RESEARCH_CLASSIFIED':
            instrument_reasons.append(classification.get('reason', 'HL_ASSET_NATURE_UNVERIFIED'))
        instruments.append(dict(symbol=instrument['coin'], instrument=instrument,
            receipt_status=verified['status'], classification=classification,
            conditional_release_status='REFUSED' if instrument_reasons else 'COMPATIBLE_IF_RESEARCH_QUALIFIED',
            reasons=sorted(set(instrument_reasons)),
            registry=dict(status='NOT_EVALUATED', reason='NATIVE_REGISTRY_ADMISSION_NOT_INVOKED'),
            portfolio=dict(status='NOT_EVALUATED', reason='NO_ALLOCATION_OR_ORDER_STATE'),
            risk=dict(status='NOT_EVALUATED', reason='LIVE_STATE_AND_NATIVE_RISK_REQUIRED')))
    result = dict(schema='STARK_HL_RELEASE_PREFLIGHT_V1', plan_sha256=digest(plan),
        source_manifest_sha256=source['sha256'], known_at_wall_ms=known_at_wall_ms,
        receipt_path=None if receipt_path is None else str(receipt_path),
        receipt_sha256=digest(receipt), receipt_verification=verified, research_profile=profile,
        configuration_binding=dict(mode='EXACT_ALL_CAMPAIGN_CONFIG_FIELDS', mismatched_fields=differences,
            runtime_sha256=digest(config.payload()),
            qualified_sha256=receipt.get('qualification_config_sha256') if type(receipt) is dict else None),
        plan_validation=design, reasons=sorted(set(reasons)), instruments=instruments,
        operational_use=False, selection_authority='NONE', trial_consumed=False,
        registry_admission_invoked=False, paper_session_started=False,
        interpretation='CONDITIONAL_RELEASE_COMPATIBILITY_ONLY; NOT_RESEARCH_QUALIFICATION_OR_TRADING_PERMISSION')
    result['sha256'] = digest(result)
    return result


def preflight_from_path(plan, known_at_wall_ms, *, qualification=None, root=ROOT):
    path = receipt_path_for_plan(plan, root) if qualification is None else Path(qualification)
    try:
        receipt = read_json(path, 1024*1024)
    except (OSError, ValueError, TypeError):
        receipt = None
    return release_preflight(plan, receipt, known_at_wall_ms, root=root, receipt_path=path)
