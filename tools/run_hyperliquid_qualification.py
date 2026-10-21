"""Regenerate offline V2 Paper release evidence only after a frozen passing FULL."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import zipfile

from common.research_encoding import digest, encoded
from orchestration.contracts import canonical_sha256, strict_loads
from orchestration.hyperliquid_policy import ROOT, CampaignConfig
from research.research_files.hyperliquid_v2_evidence import code_manifest
from orchestration.hyperliquid_qualification import SCHEMA, verify_suite, semantic_profile


def qualify(suite_directory, baseline_directory, evidence_path, templates, config, *, now_ms):
    manifest = code_manifest()
    report, run, before = verify_suite(suite_directory, manifest)
    from tools.compare_runs import compare
    comparison = compare(Path(baseline_directory)/'suite', Path(suite_directory)/'suite')
    if comparison['only_in_reference'] or comparison['status_changed']:
        raise ValueError('QUALIFICATION_EXISTING_TEST_IDENTITY_OR_OUTCOME_REGRESSION')
    cfg = CampaignConfig(**config)
    profiles = [semantic_profile(t, cfg) for t in templates]
    # Templates must match profiles already present in the exact tested configuration.
    # A caller cannot introduce an unqualified cost/observation profile after FULL.
    names = ('hyperliquid_v2_paper_qualification_v1.json', 'hyperliquid_slow_observation_paper_qualification_v1.json',
             'hyperliquid_observation_paper_qualification_v1.json')
    tested_profiles = {digest(strict_loads((ROOT/'config'/name).read_bytes())['v2_profile']) for name in names}
    if any(digest(profile) not in tested_profiles for profile in profiles):
        raise ValueError('QUALIFICATION_PROFILE_NOT_IN_TESTED_CONFIGURATION')
    profile_set = dict(schema='STARK_HL_QUALIFIED_PROFILE_SET_V1', profiles=[dict(
        v2_profile=profile, v2_profile_sha256=digest(profile), qualification_config_sha256=digest(cfg.payload()),
        profile_sha256=canonical_sha256(dict(selector=cfg.selector, freshness_ms=cfg.freshness_ms))) for profile in profiles])
    if len({digest(profile) for profile in profiles}) != len(profiles):
        raise ValueError('QUALIFICATION_DUPLICATE_PROFILE')
    evidence_path = Path(evidence_path).resolve()
    if not evidence_path.is_relative_to(ROOT) or evidence_path.exists():
        raise ValueError('NEW_IN_REPOSITORY_RELEASE_BUNDLE_REQUIRED')
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    report_raw = (Path(suite_directory)/'suite'/'SUITE_REPORT.json').read_bytes()
    freeze = dict(source_manifest_sha256=manifest['sha256'], source_changed=run['source_changed'],
                  suite_sha256=hashlib.sha256(report_raw).hexdigest(), qualified_at_wall_ms=now_ms)
    # Byte identities of test sources are retained, not just total counts.
    tests = {p:h for p,h in before.items() if p.endswith('.py') and ('_tests/' in p or p.startswith('tools/'))}
    with zipfile.ZipFile(evidence_path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in (('SOURCE_MANIFEST.json',manifest), ('FREEZE.json',freeze), ('RUN.json',run),
                            ('QUALIFIED_PROFILES.json',profile_set),
                            ('TEST_SOURCE_SHA256.json',tests), ('REGRESSION_IDENTITIES.json',comparison)):
            archive.writestr(name, encoded(value))
        archive.writestr('SUITE_REPORT.json', report_raw)
        for path in sorted((Path(suite_directory)/'suite').glob('*')):
            if path.suffix in ('.ndjson', '.stdout'):
                archive.write(path, 'workers/'+path.name)
    ref = dict(path=evidence_path.relative_to(ROOT).as_posix(), sha256=hashlib.sha256(evidence_path.read_bytes()).hexdigest())
    receipts = []
    for profile in profiles:
        receipt = dict(schema=SCHEMA, status='OFFLINE_QUALIFIED', scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY',
            network='mainnet', policies=['U1'], source_manifest_sha256=manifest['sha256'],
            profile_sha256=canonical_sha256(dict(selector=cfg.selector, freshness_ms=cfg.freshness_ms)),
            v2_profile=profile, v2_profile_sha256=digest(profile), qualification_config=cfg.payload(),
            qualification_config_sha256=digest(cfg.payload()), qualified_at_wall_ms=now_ms, valid_until_wall_ms=None,
            release_evidence=ref, public_statistical_validation='NOT_COMPLETED', economic_edge='NOT_DEMONSTRATED', live_trading=False)
        receipt['receipt_sha256'] = digest(receipt)
        receipts.append(receipt)
    return receipts


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('suite', 'baseline', 'bundle', 'config', 'output'):
        p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--templates', type=Path, nargs='+', required=True)
    a = p.parse_args(argv)
    # Reserve output before writing evidence. No existing artifacts are overwritten.
    a.output.mkdir(parents=True, exist_ok=False)
    receipts = qualify(a.suite, a.baseline, a.bundle, [strict_loads(p.read_bytes()) for p in a.templates],
                       strict_loads(a.config.read_bytes()), now_ms=time.time_ns()//1000000)
    for path, receipt in zip(a.templates, receipts):
        (a.output/path.name).write_bytes(encoded(receipt))
    print(json.dumps(dict(receipts=len(receipts), source=code_manifest()['sha256'], scope='OFFLINE_CODE_ONLY')))


if __name__ == '__main__':
    main()
