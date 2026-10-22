"""Trusted local offline release evidence. Never economic or live authority.

Hashes detect stale/inconsistent local artifacts, not a malicious operator who
can replace the code and the entire trusted release bundle.
"""
from copy import deepcopy
from pathlib import Path
import hashlib
import io
import json
import zipfile

from common.research_encoding import digest
from orchestration.contracts import canonical_sha256, strict_loads

SCHEMA = 'STARK_HL_OFFLINE_QUALIFICATION_V2'


def qualification_config_differences(qualified, config):
    """All CampaignConfig fields are release-bound; no implicit runtime overrides."""
    actual = config.payload()
    if type(qualified) is not dict:
        return sorted(actual)
    return sorted(key for key in set(qualified) | set(actual)
                  if key not in qualified or key not in actual or digest(qualified[key]) != digest(actual[key]))


def plan_profile_status(plan, receipt):
    """Shared native V2 research/cost profile check, without admission effects."""
    from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
    try:
        if type(receipt) is not dict or receipt.get('v2_profile_sha256') != digest(qualification_profile(plan)):
            raise ValueError('V2_RESEARCH_OR_COST_PROFILE_NOT_QUALIFIED')
        return dict(status='PASS', reasons=[])
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return dict(status='REFUSED', reasons=['V2_RESEARCH_OR_COST_PROFILE_NOT_QUALIFIED'])


def receipt_path_for_plan(plan, root):
    """One default receipt resolver for public Paper and read-only diagnostics."""
    from research.research_files.hyperliquid_observation_profile import data_profile, OBSERVATION_PROFILE
    name = ('hyperliquid_observation_paper_qualification_v1.json' if plan.get('l2_fast', False)
            else 'hyperliquid_slow_observation_paper_qualification_v1.json') if data_profile(plan) == OBSERVATION_PROFILE else 'hyperliquid_v2_paper_qualification_v1.json'
    return Path(root)/'config'/name


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def verify_suite(directory, expected_manifest):
    """Verify FULL identities, all outcomes, runtime hashes and frozen test bytes."""
    directory = Path(directory)
    report = strict_loads((directory/'suite'/'SUITE_REPORT.json').read_bytes())
    run = strict_loads((directory/'RUN.json').read_bytes())
    before = strict_loads((directory/'source_before.json').read_bytes())
    from orchestration.hyperliquid_policy import ROOT
    from orchestration.contracts import source_manifest
    paths = tuple(expected_manifest['files'])
    if source_manifest(ROOT, paths) != expected_manifest:
        raise ValueError('QUALIFICATION_SOURCE_CHANGED')
    # The suite snapshot uses raw bytes; compare every frozen file, including tests.
    if not before or any(not (ROOT/p).is_file() or _hash((ROOT/p).read_bytes()) != h for p,h in before.items()):
        raise ValueError('QUALIFICATION_TESTED_TREE_CHANGED')
    if any(p not in before for p in paths):
        raise ValueError('QUALIFICATION_SOURCE_NOT_IN_TESTED_TREE')
    import run_tests
    modules = set(run_tests.test_module_names(ROOT))
    rows = [strict_loads(line) for f in sorted((directory/'suite').glob('*.ndjson'))
            for line in f.read_text(encoding='utf-8').splitlines()]
    outcomes = [r for r in rows if r.get('kind') == 'TEST']
    ids = [r['id'] for r in outcomes]
    ended_modules = [r['module'] for r in rows if r.get('kind') == 'MODULE_END']
    if (run.get('exit') != 0 or run.get('source_changed') != [] or report.get('mode') != 'FULL'
            or report.get('verdict') != 'PASS' or report.get('identity_problems') != []
            or report.get('fixture_errors') != [] or not outcomes or len(ids) != len(set(ids))
            or sorted(ids) != sorted(report.get('test_ids', []))
            or len(ids) != report.get('tests')
            or len(ended_modules) != len(set(ended_modules)) or set(ended_modules) != modules
            or any(r.get('status') not in ('ok', 'skip') for r in outcomes)):
        raise ValueError('QUALIFICATION_FULL_SUITE_NOT_COMPLETE_AND_PASSING')
    return report, run, before


def verify_public_receipt(receipt, config, known_at_wall_ms, *, root, source_sha256):
    """Fail closed on incomplete, expired, tampered or semantically different releases."""
    try:
        if type(receipt) is not dict or receipt.get('schema') != SCHEMA:
            raise ValueError('PUBLIC_QUALIFICATION_RECEIPT_INCOMPLETE')
        unsigned = {k:v for k,v in receipt.items() if k != 'receipt_sha256'}
        if receipt.get('receipt_sha256') != digest(unsigned):
            raise ValueError('PUBLIC_QUALIFICATION_RECEIPT_INTEGRITY')
        if (receipt.get('live_trading') is not False or receipt.get('economic_edge') != 'NOT_DEMONSTRATED'
                or receipt.get('public_statistical_validation') != 'NOT_COMPLETED'
                or receipt.get('scope') != 'PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY'
                or receipt.get('network') != 'mainnet' or receipt.get('policies') != ['U1']
                or receipt.get('status') != 'OFFLINE_QUALIFIED'
                or receipt.get('source_manifest_sha256') != source_sha256):
            raise ValueError('PUBLIC_QUALIFICATION_AUTHORITY_OR_SCOPE_DIFFERS')
        created = receipt['qualified_at_wall_ms']
        expiry = receipt['valid_until_wall_ms']
        if (type(known_at_wall_ms) is not int or type(created) is not int or not 0 < created <= known_at_wall_ms
                or (expiry is not None and (type(expiry) is not int or known_at_wall_ms >= expiry))):
            raise ValueError('PUBLIC_QUALIFICATION_RECEIPT_FUTURE_OR_EXPIRED')
        profile = receipt['v2_profile']
        if (receipt.get('v2_profile_sha256') != digest(profile)
                or profile.get('schema') != 'STARK_HL_V2_QUALIFICATION_PROFILE_V1'
                or 'temporal_contract' in profile or 'source_time_contract' in profile
                or profile.get('selector') != config.selector
                or profile.get('paper_freshness_ms') != config.freshness_ms
                or profile.get('maker_fee_rate') != config.maker_fee_rate
                or profile.get('strategy') != dict(name=config.policy, levels=10, spacing_pct=1.)
                or receipt.get('profile_sha256') != canonical_sha256(dict(selector=config.selector, freshness_ms=config.freshness_ms))):
            raise ValueError('PUBLIC_QUALIFICATION_PROFILE_INTEGRITY_OR_SEMANTICS')
        qualification_config = receipt['qualification_config']
        if receipt.get('qualification_config_sha256') != digest(qualification_config):
            raise ValueError('PUBLIC_QUALIFICATION_CONFIG_INTEGRITY')
        if qualification_config_differences(qualification_config, config):
            raise ValueError('PUBLIC_QUALIFICATION_CONFIG_SEMANTICS')
        ref = receipt['release_evidence']
        path = (Path(root)/ref['path']).resolve()
        if not path.is_relative_to(Path(root).resolve()) or path.suffix != '.zip' or path.stat().st_size > 32*1024*1024:
            raise ValueError('PUBLIC_QUALIFICATION_EVIDENCE_PATH_OR_BUDGET')
        raw = path.read_bytes()
        if _hash(raw) != ref['sha256']:
            raise ValueError('PUBLIC_QUALIFICATION_EVIDENCE_HASH')
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or sum(i.file_size for i in archive.infolist()) > 128*1024*1024:
                raise ValueError('PUBLIC_QUALIFICATION_EVIDENCE_ENVELOPE')
            manifest = strict_loads(archive.read('SOURCE_MANIFEST.json'))
            suite = strict_loads(archive.read('SUITE_REPORT.json'))
            freeze = strict_loads(archive.read('FREEZE.json'))
            profile_set = strict_loads(archive.read('QUALIFIED_PROFILES.json'))
            entries = profile_set['profiles']
            if (profile_set.get('schema') != 'STARK_HL_QUALIFIED_PROFILE_SET_V1'
                    or type(entries) is not list or not entries
                    or any(type(row) is not dict for row in entries)
                    or len({row.get('v2_profile_sha256') for row in entries}) != len(entries)):
                raise ValueError('PUBLIC_QUALIFICATION_PROFILE_SET_INTEGRITY')
            approved = next((row for row in entries if row.get('v2_profile_sha256') == receipt['v2_profile_sha256']), None)
            if (approved is None or approved.get('v2_profile') != profile
                    or approved.get('qualification_config_sha256') != receipt['qualification_config_sha256']
                    or approved.get('profile_sha256') != receipt['profile_sha256']):
                raise ValueError('PUBLIC_QUALIFICATION_PROFILE_NOT_IN_RELEASE')
            if (manifest.get('sha256') != source_sha256 or canonical_sha256(manifest['files']) != source_sha256
                    or freeze.get('source_manifest_sha256') != source_sha256
                    or freeze.get('suite_sha256') != _hash(archive.read('SUITE_REPORT.json'))
                    or freeze.get('source_changed') != []
                    or suite.get('mode') != 'FULL' or suite.get('verdict') != 'PASS'
                    or suite.get('identity_problems') != [] or suite.get('fixture_errors') != []
                    or not suite.get('tests') or sum(suite['status_counts'].values()) != suite['tests']
                    or set(suite['status_counts']) - {'ok', 'skip'}):
                raise ValueError('PUBLIC_QUALIFICATION_EVIDENCE_NOT_QUALIFIED')
        return dict(status='PASS', scope=receipt['scope'], source_manifest_sha256=source_sha256)
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile, ArithmeticError) as error:
        return dict(status='REFUSED', reasons=[str(error)])


def semantic_profile(template, config):
    """Reconstruct current profile semantics; never relabel a frozen market capture."""
    from research.research_files.hyperliquid_v2_plan import ResearchLimits
    from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
    from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE
    from dataclasses import asdict
    old = template['v2_profile']
    limits = asdict(ResearchLimits())
    for key, value in zip(('ticker_ms','depth_ms','trade_ms'), old['research']['freshness_ms']):
        limits[key] = value
    limits.update(sample_ms=old['research']['sample_ms'], depth_band_bps=old['research']['depth_band_bps'])
    plan = dict(research_limits=limits, paper_config=config.payload(), economic_policy=old['economic_policy'])
    if 'data_contract' in old:
        plan.update(data_profile=OBSERVATION_PROFILE, l2_fast=old['data_contract']['feed']['fast'])
    profile = qualification_profile(plan)
    if digest(profile) != digest(old):
        raise ValueError('QUALIFICATION_TEMPLATE_SEMANTICS_CHANGED_REQUIRES_NEW_PROTOCOL')
    return profile
