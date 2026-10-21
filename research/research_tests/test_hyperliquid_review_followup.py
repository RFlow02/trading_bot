"""Review regressions: full runtime binding and side-effect-free admission diagnosis."""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import fields, replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from common.research_encoding import digest, encoded
from common.temporal_config import TemporalConfig
from orchestration.contracts import canonical_sha256
from orchestration.hyperliquid_policy import CampaignConfig, ROOT, resolve_paper_trial
from orchestration.hyperliquid_qualification import (
    SCHEMA, verify_public_receipt, qualification_config_differences, plan_profile_status, receipt_path_for_plan)
from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile, select_verified
from research.research_files.hyperliquid_preflight import release_preflight, preflight_from_path
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_funnel import funnel_report
from research.research_tests.hl_v2_fixture import plan_fixture, WALL

KNOWN = 1_000_000_000_000


def validation_plan():
    plan = plan_fixture()
    plan['paper_config'] = json.loads((ROOT/'config/hyperliquid_u1_paper_pilot_v1.json').read_bytes())
    plan['purpose'] = 'VALIDATION'
    for index, window in enumerate(plan['windows']):
        start = WALL + 1000 + index*28_800_000
        window.update(start_wall_ms=start, end_wall_ms=start+120_000, regime='UTC_'+str((start//3600000 % 24)//8))
    return plan


def unit_release(root, plan):
    """Constructed unit boundary, never a real release or Registry authorization."""
    cfg = CampaignConfig(**plan['paper_config']); profile = qualification_profile(plan); source = code_manifest()
    selector_sha = canonical_sha256(dict(selector=cfg.selector, freshness_ms=cfg.freshness_ms))
    suite = encoded(dict(mode='FULL', verdict='PASS', identity_problems=[], fixture_errors=[], tests=1, status_counts=dict(ok=1)))
    approved = dict(schema='STARK_HL_QUALIFIED_PROFILE_SET_V1', profiles=[dict(v2_profile=profile,
        v2_profile_sha256=digest(profile), qualification_config_sha256=digest(cfg.payload()), profile_sha256=selector_sha)])
    bundle = root/'unit_boundary.zip'
    with zipfile.ZipFile(bundle, 'w') as archive:
        for name, value in (('SOURCE_MANIFEST.json', source), ('QUALIFIED_PROFILES.json', approved),
                ('FREEZE.json', dict(source_manifest_sha256=source['sha256'], source_changed=[], suite_sha256=hashlib.sha256(suite).hexdigest()))):
            archive.writestr(name, encoded(value))
        archive.writestr('SUITE_REPORT.json', suite)
    receipt = dict(schema=SCHEMA, status='OFFLINE_QUALIFIED', scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY', network='mainnet',
        policies=['U1'], live_trading=False, economic_edge='NOT_DEMONSTRATED', public_statistical_validation='NOT_COMPLETED',
        qualified_at_wall_ms=1000, valid_until_wall_ms=None, source_manifest_sha256=source['sha256'],
        v2_profile=profile, v2_profile_sha256=digest(profile), qualification_config=cfg.payload(),
        qualification_config_sha256=digest(cfg.payload()), profile_sha256=selector_sha,
        release_evidence=dict(path=bundle.name, sha256=hashlib.sha256(bundle.read_bytes()).hexdigest()))
    receipt['receipt_sha256'] = digest(receipt)
    path = root/'unit_receipt.json'; path.write_bytes(encoded(receipt))
    return cfg, receipt, path


class RuntimeConfigurationBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.plan = validation_plan(); self.cfg, self.receipt, _ = unit_release(self.root, self.plan)

    def tearDown(self):
        self.tmp.cleanup()

    def verify(self, cfg):
        return verify_public_receipt(self.receipt, cfg, KNOWN, root=self.root, source_sha256=code_manifest()['sha256'])

    def reject(self, key, value):
        result = self.verify(replace(self.cfg, **{key:value}))
        self.assertEqual(result['status'], 'REFUSED')
        self.assertIn(key, qualification_config_differences(self.receipt['qualification_config'], replace(self.cfg, **{key:value})))

    def test_exact_qualified_runtime_still_passes(self):
        self.assertEqual(self.verify(self.cfg)['status'], 'PASS')

    def test_drawdown_change_is_refused(self): self.reject('max_drawdown_fraction', '0.90')
    def test_per_pair_capital_change_is_refused(self): self.reject('per_pair_quote', '5000')
    def test_decision_delay_change_is_refused(self): self.reject('decision_delay_ms', 800)
    def test_queue_model_change_is_refused(self): self.reject('queue_multiplier', 5)

    def test_every_runtime_field_is_bound_including_resource_and_authorization_fields(self):
        mutations = dict(observation_seconds=121, max_pairs=2, virtual_quote='4000', per_pair_quote='5000',
            maker_fee_rate='0.0005', freshness_ms=6000, decision_delay_ms=800, reorder_ms=500, queue_multiplier=5,
            policy='H1', paper_trial_authorized=False, selector=dict(self.cfg.selector, min_coverage_ratio=.9),
            max_session_records=200001, max_capture_mib=128, max_drawdown_fraction='0.90')
        self.assertEqual(set(mutations), {f.name for f in fields(CampaignConfig)})
        before = encoded(self.receipt)
        for key, value in mutations.items():
            with self.subTest(parameter=key): self.reject(key, value)
        self.assertEqual(encoded(self.receipt), before)

    def test_configuration_comparison_detects_unknown_missing_and_typed_values(self):
        for key, value in (('unknown_release_parameter', 1), ('queue_multiplier', 1.0)):
            qualified = dict(self.cfg.payload(), **{key:value})
            self.assertIn(key, qualification_config_differences(qualified, self.cfg))
        qualified = self.cfg.payload(); qualified.pop('queue_multiplier')
        self.assertEqual(qualification_config_differences(qualified, self.cfg), ['queue_multiplier'])


class ReadOnlyAdmissionPreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.plan = validation_plan(); self.cfg, self.receipt, self.receipt_path = unit_release(self.root, self.plan)

    def tearDown(self): self.tmp.cleanup()

    def preflight(self, plan=None, receipt=None):
        return release_preflight(self.plan if plan is None else plan, self.receipt if receipt is None else receipt,
                                 KNOWN, root=self.root)

    def test_compatible_release_does_not_start_trial_registry_network_or_paper(self):
        before = {p.name:p.read_bytes() for p in self.root.iterdir()}
        with ExitStack() as stack:
            for target in ('orchestration.hyperliquid_policy.resolve_paper_trial',
                    'orchestration.instrument_registry.InstrumentRegistry.__init__',
                    'orchestration.hyperliquid_campaign.HyperliquidCampaign.__init__',
                    'research.run_hyperliquid_v2.PublicMarketClient.__init__'):
                stack.enter_context(patch(target, side_effect=AssertionError('PREFLIGHT_EFFECT_FORBIDDEN')))
            result = self.preflight()
        self.assertEqual(result['receipt_verification']['status'], 'PASS')
        self.assertTrue(all(r['conditional_release_status']=='COMPATIBLE_IF_RESEARCH_QUALIFIED' for r in result['instruments']))
        self.assertFalse(result['operational_use']); self.assertFalse(result['trial_consumed'])
        self.assertFalse(result['registry_admission_invoked']); self.assertFalse(result['paper_session_started'])
        self.assertEqual({p.name:p.read_bytes() for p in self.root.iterdir()}, before)
        self.assertTrue(all(row['risk']['status']=='NOT_EVALUATED' for row in result['instruments']))

    def test_same_receipt_and_native_profile_helpers_are_used(self):
        self.assertEqual(self.preflight()['research_profile'], plan_profile_status(self.plan, self.receipt))
        changed = deepcopy(self.plan); changed['economic_policy']['minimum_margin_bps'] = 9.
        result = self.preflight(changed)
        self.assertEqual(result['receipt_verification']['status'], 'PASS')
        self.assertEqual(result['research_profile']['status'], 'REFUSED')
        self.assertIn('V2_RESEARCH_OR_COST_PROFILE_NOT_QUALIFIED', result['reasons'])

    def test_runtime_configuration_mismatch_names_the_exact_field(self):
        changed = deepcopy(self.plan); changed['paper_config']['per_pair_quote'] = '5000'
        result = self.preflight(changed)
        self.assertEqual(result['configuration_binding']['mismatched_fields'], ['per_pair_quote'])
        self.assertEqual(result['receipt_verification']['status'], 'REFUSED')

    def test_missing_receipt_is_reported_and_never_defaults_to_pass(self):
        result = preflight_from_path(self.plan, KNOWN, qualification=self.root/'missing.json', root=self.root)
        self.assertEqual(result['receipt_verification']['status'], 'REFUSED')
        self.assertTrue(all(r['conditional_release_status']=='REFUSED' for r in result['instruments']))

    def test_exploratory_unknown_and_temporal_constraints_survive(self):
        for kind in ('exploratory', 'classification', 'temporal'):
            plan = deepcopy(self.plan)
            if kind=='exploratory': plan['purpose']='EXPLORATORY'
            elif kind=='classification': plan['classification_registry']={}
            else: plan['temporal_config']=TemporalConfig().payload()
            result = self.preflight(plan)
            self.assertTrue(all(row['conditional_release_status']=='REFUSED' for row in result['instruments']))
            self.assertFalse(result['operational_use'])

    def test_funnel_reports_release_check_even_when_no_research_pair_qualifies(self):
        evidence, selection = select_verified(self.root/'missing_capture', self.plan)
        result = funnel_report(evidence, selection, self.plan, admission_preflight=self.preflight())
        self.assertEqual(result['native_ranking'], [])
        self.assertTrue(all(row['qualification_receipt']['status']=='PASS' and not row['scenario_qualified'] for row in result['instruments']))
        forged = deepcopy(self.preflight()); forged['plan_sha256']='0'*64
        with self.assertRaises(ValueError): funnel_report(evidence, selection, self.plan, admission_preflight=forged)

    def test_diagnostic_preflight_cannot_be_used_as_selector_authority(self):
        from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
        instrument = HyperliquidSpotInstrument.from_payload(self.plan['instruments'][0])
        result = resolve_paper_trial(instrument, self.cfg, self.preflight(), self.receipt, KNOWN)
        self.assertEqual(result['status'], 'REFUSED')
        self.assertIn('SELECTOR_NOT_QUALIFIED', result['reasons'])

    def test_default_receipt_path_matches_all_three_native_modes(self):
        from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE
        for profile, fast, expected in ((None, False, 'hyperliquid_v2_paper_qualification_v1.json'),
                (OBSERVATION_PROFILE, False, 'hyperliquid_slow_observation_paper_qualification_v1.json'),
                (OBSERVATION_PROFILE, True, 'hyperliquid_observation_paper_qualification_v1.json')):
            plan = deepcopy(self.plan)
            if profile is not None: plan['data_profile']=profile
            plan['l2_fast']=fast
            self.assertEqual(receipt_path_for_plan(plan, self.root).name, expected)

    def test_cli_preflight_and_evaluate_do_real_checks_without_capture_or_effects(self):
        from research.run_hyperliquid_funnel import main
        plan_path = self.root/'plan.json'; plan_path.write_bytes(encoded(self.plan))
        sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
        common = ['--plan',str(plan_path),'--plan-sha256',sha,'--known-at-ms',str(KNOWN),
                  '--qualification',str(self.root/'missing.json')]
        with patch('pair_selection.selector_files.hyperliquid_v2_selection.select_verified', side_effect=AssertionError('PREFLIGHT_CANNOT_REPLAY')):
            main(['preflight',*common,'--output',str(self.root/'preflight.json')])
        main(['evaluate',*common,'--research',str(self.root/'no_capture'),'--output',str(self.root/'funnel.json')])
        main(['evaluate',*common,'--research',str(self.root/'no_capture'),'--output',str(self.root/'funnel_repeat.json')])
        preflight = json.loads((self.root/'preflight.json').read_bytes())
        funnel = json.loads((self.root/'funnel.json').read_bytes())
        self.assertEqual(preflight['receipt_verification']['status'], 'REFUSED')
        self.assertTrue(all(row['qualification_receipt']['status']=='REFUSED' for row in funnel['instruments']))
        self.assertEqual((self.root/'funnel.json').read_bytes(), (self.root/'funnel_repeat.json').read_bytes())


if __name__=='__main__': unittest.main()
