"""Regression and boundary evidence for the offline selection remediation."""
import copy
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common.research_encoding import digest, encoded
from common.temporal_config import TemporalConfig
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from market_data.market_tests.test_hyperliquid_spot import META
from orchestration.hyperliquid_policy import CampaignConfig, ROOT, resolve_paper_trial
from orchestration.orchestration_tests.hyperliquid_fixture import header, WALL
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy, discover
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
from pair_selection.selector_files.research_selector_v2 import evaluate_campaign
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.hyperliquid_funnel import (
    DiagnosticUniversePolicy, diagnostic_universe, funnel_report, window_gates, GATE_THRESHOLDS)
from research.research_files.hyperliquid_temporal_shadow import analyze_preserved
from research.research_tests.hl_v2_fixture import record_fixture, plan_fixture


class UniverseRegressionTests(unittest.TestCase):
    def test_fast_diagnostic_uses_only_the_explicit_native_envelope(self):
        from research.run_hyperliquid_v2_diagnostics import depth_observation
        from market_data.market_tests.test_hyperliquid_spot import book
        instrument=HyperliquidSpotInstrument.from_payload(plan_fixture()['instruments'][1])
        raw=book(1,[('99','100'),('98','100')],[('101','100'),('102','100')],coin=instrument.coin)
        slow=depth_observation(raw,instrument,10.)
        fast=depth_observation(dict(raw,fast=True),instrument,10.,l2_fast=True)
        self.assertEqual(slow,fast)
        for payload,mode in ((dict(raw,fast=True),False),(raw,True),(dict(raw,fast=False),True),(dict(raw,fast=True,unknown=1),True)):
            with self.assertRaises(ValueError): depth_observation(payload,instrument,10.,l2_fast=mode)

    def metadata(self):
        return [copy.deepcopy(META), [dict(coin=p['name'],midPx='100',dayNtlVlm=v)
            for p,v in zip(META['universe'],('30000','300000','30000000'))]]

    def test_malformed_individual_pair_is_retained_and_excluded(self):
        metadata=self.metadata(); metadata[0]['universe'].append(None)
        result=discover(metadata,UniversePolicy(),known_at_ms=1)
        self.assertEqual(result['universe_count'],4)
        self.assertTrue(result['universe'][-1]['reasons'][0].startswith('IDENTITY_UNSUPPORTED:'))

    def test_optin_diversifies_volume_without_changing_native_default(self):
        metadata=self.metadata(); original=encoded(metadata)
        native=discover(metadata,UniversePolicy(max_candidates=2),known_at_ms=1)
        report=diagnostic_universe(metadata,DiagnosticUniversePolicy(max_candidates=2),known_at_ms=1)
        self.assertNotEqual(native['candidates'],report['candidates'])
        self.assertEqual(report['candidates'],['PURR/USDC','@1'])
        self.assertEqual(encoded(metadata),original)
        self.assertFalse(report['operational_use'])
        self.assertEqual(report['selection_authority'],'NONE')
        self.assertEqual(encoded(report),encoded(diagnostic_universe(metadata,DiagnosticUniversePolicy(max_candidates=2),known_at_ms=1)))

    def test_diversified_universe_still_preserves_identity_and_exclusions(self):
        metadata=self.metadata(); metadata[0]['universe'][0]['active']=False
        metadata[1][1]['dayNtlVlm']='1'
        report=diagnostic_universe(metadata,DiagnosticUniversePolicy(),known_at_ms=1)
        self.assertEqual(report['candidates'],['@107'])
        self.assertIn('VENUE_REPORTED_INACTIVE',report['universe'][0]['reasons'])
        self.assertIn('VOLUME_PREFILTER_FAILED',report['universe'][1]['reasons'])
        self.assertEqual(report['universe'][2]['instrument']['base_token_id'],META['tokens'][3]['tokenId'])

    def test_diagnostic_policy_is_typed_bounded_and_explicit(self):
        for cfg in (dict(max_candidates=0),dict(max_candidates=True),dict(max_candidates=101),dict(rule='BEST_SPREAD_AFTER_OBSERVATION')):
            with self.assertRaises(ValueError): DiagnosticUniversePolicy(**cfg)

    def test_diagnostic_sampling_is_invariant_to_metadata_row_order(self):
        metadata=self.metadata(); other=copy.deepcopy(metadata)
        other[0]['universe'].reverse(); other[1].reverse()
        self.assertEqual(diagnostic_universe(metadata,DiagnosticUniversePolicy(),known_at_ms=1)['candidates'],
                         diagnostic_universe(other,DiagnosticUniversePolicy(),known_at_ms=1)['candidates'])


class ReceiptRegressionTests(unittest.TestCase):
    def resolve(self,receipt):
        h=header(); instrument=HyperliquidSpotInstrument.from_payload(plan_fixture()['instruments'][0])
        return resolve_paper_trial(instrument,CampaignConfig(**h['config']),dict(eligible=True,rankable=True),receipt,WALL)

    def test_copied_current_hashes_do_not_qualify_incomplete_public_receipt(self):
        receipt=dict(header()['qualification_receipt'],scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY')
        self.assertEqual(self.resolve(receipt)['status'],'REFUSED')

    def test_live_claim_in_public_receipt_never_authorizes(self):
        receipt=dict(header()['qualification_receipt'],scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY',live_trading=True)
        self.assertEqual(self.resolve(receipt)['status'],'REFUSED')

    def test_non_mapping_receipts_fail_closed_without_crash(self):
        for receipt in ([], 'OFFLINE_QUALIFIED', 1, True):
            self.assertEqual(self.resolve(receipt)['status'],'REFUSED')

    def test_stale_and_scope_mismatched_receipts_are_refused(self):
        for mutation in (dict(source_manifest_sha256='0'*64),dict(scope='PRODUCTION'),dict(network='testnet'),dict(policies=[])):
            self.assertEqual(self.resolve(dict(header()['qualification_receipt'],**mutation))['status'],'REFUSED')

    def test_expired_or_forged_public_receipts_are_refused(self):
        from orchestration.hyperliquid_qualification import SCHEMA, verify_public_receipt
        cfg=CampaignConfig(**header()['config'])
        for mutation in (dict(valid_until_wall_ms=WALL-1),dict(v2_profile_sha256='0'*64),dict(release_evidence={}),dict(live_trading=True)):
            receipt=dict(schema=SCHEMA,**mutation)
            receipt['receipt_sha256']=digest(receipt)
            self.assertEqual(verify_public_receipt(receipt,cfg,WALL,root=ROOT,source_sha256=code_manifest()['sha256'])['status'],'REFUSED')

    def test_expiry_and_profile_checks_are_actually_reached(self):
        from orchestration.hyperliquid_qualification import SCHEMA, verify_public_receipt
        cfg=CampaignConfig(**header()['config']); source=code_manifest()['sha256']
        base=dict(schema=SCHEMA,status='OFFLINE_QUALIFIED',live_trading=False,economic_edge='NOT_DEMONSTRATED',
            public_statistical_validation='NOT_COMPLETED',scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY',
            network='mainnet',policies=['U1'],source_manifest_sha256=source,qualified_at_wall_ms=WALL-1000,
            valid_until_wall_ms=WALL-1)
        base['receipt_sha256']=digest(base)
        result=verify_public_receipt(base,cfg,WALL,root=ROOT,source_sha256=source)
        self.assertIn('EXPIRED',result['reasons'][0])
        base.update(valid_until_wall_ms=None,v2_profile={},v2_profile_sha256='0'*64)
        base.pop('receipt_sha256');base['receipt_sha256']=digest(base)
        result=verify_public_receipt(base,cfg,WALL,root=ROOT,source_sha256=source)
        self.assertIn('PROFILE_INTEGRITY',result['reasons'][0])

    def test_suite_qualification_refuses_incomplete_evidence(self):
        from orchestration.hyperliquid_qualification import verify_suite
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises((ValueError,OSError,KeyError)):
                verify_suite(d,code_manifest())

    def test_suite_qualification_counts_empty_optin_modules_without_skipping_execution(self):
        import hashlib
        from orchestration.hyperliquid_qualification import verify_suite
        source=code_manifest()
        before={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in source['files']}
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d);suite=directory/'suite';suite.mkdir()
            (directory/'RUN.json').write_bytes(encoded(dict(exit=0,source_changed=[])))
            (directory/'source_before.json').write_bytes(encoded(before))
            test_id='constructed.module.Unit.test_valid'
            report=dict(mode='FULL',verdict='PASS',identity_problems=[],fixture_errors=[],tests=1,test_ids=[test_id])
            (suite/'SUITE_REPORT.json').write_bytes(encoded(report))
            rows=[dict(kind='TEST',id=test_id,module='constructed.module',status='ok'),
                  dict(kind='MODULE_END',module='constructed.module'),
                  dict(kind='MODULE_END',module='empty.live.module')]
            path=suite/'worker.ndjson'
            path.write_bytes(b''.join(encoded(row) for row in rows))
            with patch('run_tests.test_module_names',return_value=['constructed.module','empty.live.module']):
                self.assertEqual(verify_suite(directory,source)[0],report)
                # An empty module must still have completed, exactly once.
                for invalid in (rows[:-1],rows+[rows[-1]]):
                    path.write_bytes(b''.join(encoded(row) for row in invalid))
                    with self.assertRaisesRegex(ValueError,'NOT_COMPLETE_AND_PASSING'):
                        verify_suite(directory,source)

    def test_receipt_cannot_substitute_an_unqualified_profile_with_the_same_bundle(self):
        import hashlib, zipfile
        from orchestration.hyperliquid_qualification import SCHEMA, verify_public_receipt
        from orchestration.contracts import canonical_sha256
        cfg=CampaignConfig(**json.loads((ROOT/'config/hyperliquid_u1_paper_pilot_v1.json').read_bytes()))
        profile=json.loads((ROOT/'config/hyperliquid_v2_paper_qualification_v1.json').read_bytes())['v2_profile']
        source=code_manifest()
        # Constructed unit boundary; no Registry call or real release is created.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); path=root/'unit_bundle.zip'
            suite=encoded(dict(mode='FULL',verdict='PASS',identity_problems=[],fixture_errors=[],tests=1,status_counts=dict(ok=1)))
            selector_sha=canonical_sha256(dict(selector=cfg.selector,freshness_ms=cfg.freshness_ms))
            approved=dict(schema='STARK_HL_QUALIFIED_PROFILE_SET_V1',profiles=[dict(v2_profile=profile,
                v2_profile_sha256=digest(profile),qualification_config_sha256=digest(cfg.payload()),profile_sha256=selector_sha)])
            with zipfile.ZipFile(path,'w') as archive:
                archive.writestr('SOURCE_MANIFEST.json',encoded(source));archive.writestr('SUITE_REPORT.json',suite)
                archive.writestr('QUALIFIED_PROFILES.json',encoded(approved))
                archive.writestr('FREEZE.json',encoded(dict(source_manifest_sha256=source['sha256'],source_changed=[],suite_sha256=hashlib.sha256(suite).hexdigest())))
            receipt=dict(schema=SCHEMA,status='OFFLINE_QUALIFIED',scope='PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY',network='mainnet',policies=['U1'],
                live_trading=False,economic_edge='NOT_DEMONSTRATED',public_statistical_validation='NOT_COMPLETED',
                qualified_at_wall_ms=1000,valid_until_wall_ms=None,source_manifest_sha256=source['sha256'],v2_profile=profile,
                v2_profile_sha256=digest(profile),qualification_config=cfg.payload(),qualification_config_sha256=digest(cfg.payload()),
                profile_sha256=selector_sha,release_evidence=dict(path=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            def verify(value):
                value=copy.deepcopy(value);value.pop('receipt_sha256',None);value['receipt_sha256']=digest(value)
                return verify_public_receipt(value,cfg,2000,root=root,source_sha256=source['sha256'])
            self.assertEqual(verify(receipt)['status'],'PASS')
            altered=copy.deepcopy(receipt);altered['v2_profile']['economic_policy']['minimum_margin_bps']=9.
            altered['v2_profile_sha256']=digest(altered['v2_profile'])
            result=verify(altered)
            self.assertEqual(result['status'],'REFUSED')
            self.assertIn('PROFILE_NOT_IN_RELEASE',result['reasons'][0])


class FunnelAndShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.root=Path(cls.tmp.name)
        cls.plan=record_fixture(cls.root/'research')
        cls.evidence,cls.selection=select_verified(cls.root/'research',cls.plan)

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def test_valid_synthetic_candidates_have_all_gates_and_no_implicit_authority(self):
        report=funnel_report(self.evidence,self.selection,self.plan)
        self.assertEqual(report['accounting']['research_candidates'],2)
        self.assertEqual(report['native_ranking'],self.selection['ranking'])
        self.assertFalse(report['operational_use']); self.assertFalse(report['v1_fallback'])
        for row in report['instruments']:
            self.assertEqual(row['exclusions'],[])
            self.assertEqual(row['risk']['status'],'NOT_EVALUATED')
            self.assertEqual(row['economic_scenario']['expected_return'],'UNIDENTIFIED')
            for window in row['native_windows']:
                self.assertEqual({g['name'] for g in window['gates']},set(GATE_THRESHOLDS))
                self.assertTrue(all(g['status']=='PASS' for g in window['gates']))

    def modified(self, *, missing=False, spread=False):
        evidence=copy.deepcopy(self.evidence)
        for coin,windows in evidence['windows'].items():
            for window in windows:
                if spread:
                    gate=window['v1_selector']['gate_results']['spread_mean_bps']
                    gate.update(status='FAIL',observed=0.,margin=-gate['threshold'])
                    window['v1_selector'].update(eligible=False,rankable=False)
                if missing:
                    for markout in window['channel']['markouts']: markout['post_fill_bps']=None
            evidence['shadow'][coin]=evaluate_campaign(windows,self.plan,
                instrument_classifier=lambda *a:dict(status='HL_SPOT_RESEARCH_CLASSIFIED'),price_tick=lambda _:1.)
        with patch('pair_selection.selector_files.hyperliquid_v2_selection.build_campaign',return_value=evidence):
            evidence,selection=select_verified('unused',self.plan)
        return funnel_report(evidence,selection,self.plan), selection

    def test_insufficient_spread_is_a_property_failure_and_all_gates_survive(self):
        report,selection=self.modified(spread=True)
        self.assertEqual(selection['ranking'],[])
        for row in report['instruments']:
            self.assertTrue(any('NATIVE_GATE_FAIL:0:spread_mean_bps'==r for r in row['exclusions']))
            self.assertEqual(len(row['native_windows'][0]['gates']),7)
            self.assertTrue(any('spread_mean_bps' in r for r in selection['selection'][0]['reasons']))

    def test_valid_depth_does_not_mask_missing_markouts_by_side_and_horizon(self):
        report,selection=self.modified(missing=True)
        self.assertEqual(selection['ranking'],[])
        for row in report['instruments']:
            gates={g['name']:g for g in row['native_windows'][0]['gates']}
            self.assertEqual(gates['two_sided_depth_persistence']['status'],'PASS')
            for side in row['statistical_sufficiency']['by_side_and_horizon'].values():
                for cell in side.values():
                    self.assertEqual(cell['valid_count'],0); self.assertEqual(cell['missing_ratio'],1.)

    def test_all_exclusions_propagate_even_with_multiple_simultaneous_failures(self):
        report,selection=self.modified(missing=True,spread=True)
        for row in report['instruments']:
            self.assertTrue(any('STATISTICAL_SUFFICIENCY' in r for r in row['exclusions']))
            self.assertTrue(any('spread_mean_bps' in r for r in row['exclusions']))

    def test_missing_capture_retains_every_instrument_window_and_seven_unavailable_gates(self):
        with tempfile.TemporaryDirectory() as d:
            e,s=select_verified(d,self.plan)
        report=funnel_report(e,s,self.plan)
        self.assertEqual(len(report['instruments']),2)
        for row in report['instruments']:
            self.assertEqual(len(row['native_windows']),3)
            self.assertTrue(all(g['status']=='UNAVAILABLE' for w in row['native_windows'] for g in w['gates']))

    def test_diagnostic_does_not_mutate_native_evidence_or_rankings(self):
        before=encoded((self.evidence,self.selection,self.plan))
        a=funnel_report(self.evidence,self.selection,self.plan)
        b=funnel_report(self.evidence,self.selection,self.plan)
        self.assertEqual(encoded(a),encoded(b)); self.assertEqual(before,encoded((self.evidence,self.selection,self.plan)))

    def test_diagnostic_output_cannot_be_used_as_a_registry_profile(self):
        report=funnel_report(self.evidence,self.selection,self.plan)
        h=header(); instrument=HyperliquidSpotInstrument.from_payload(self.plan['instruments'][0])
        result=resolve_paper_trial(instrument,CampaignConfig(**h['config']),report,h['qualification_receipt'],WALL,
                                  data_origin='SYNTHETIC_TEST_ONLY')
        self.assertEqual(result['status'],'REFUSED')

    def test_forged_diagnostic_input_provenance_is_refused(self):
        evidence=copy.deepcopy(self.evidence); evidence['plan_sha256']='0'*64
        with self.assertRaises(ValueError):funnel_report(evidence,self.selection,self.plan)

    def test_shadow_analyzes_original_capture_without_relabelling_plan_or_changing_selection(self):
        before=encoded(self.plan)
        config=TemporalConfig(estimand='ADAPTIVE_TOLERANCE').payload()
        a=analyze_preserved(self.root/'research',self.plan,config,capture_source_manifest=code_manifest())
        self.assertEqual(a['failures'],[])
        self.assertFalse(a['operational_use']); self.assertFalse(a['native_plan_modified'])
        self.assertEqual(a['capture_plan_sha256'],digest(self.plan))
        self.assertEqual(before,encoded(self.plan))
        _,selection=select_verified(self.root/'research',self.plan)
        self.assertEqual(encoded(selection),encoded(self.selection))

    def test_shadow_rejects_a_source_mismatch_and_preserves_failed_windows(self):
        manifest=dict(files={'unknown.py':'0'*64})
        from orchestration.contracts import canonical_sha256
        manifest['sha256']=canonical_sha256(manifest['files'])
        result=analyze_preserved(self.root/'research',self.plan,TemporalConfig().payload(),capture_source_manifest=manifest)
        self.assertEqual(len(result['failures']),3)
        self.assertTrue(all(len(rows)==3 for rows in result['windows'].values()))

    def test_temporal_optin_still_cannot_promote_even_a_native_candidate(self):
        plan=copy.deepcopy(self.plan); plan['temporal_config']=TemporalConfig().payload()
        evidence=copy.deepcopy(self.evidence)
        evidence['temporal_shadow']={coin:{} for coin in evidence['shadow']}
        with patch('pair_selection.selector_files.hyperliquid_v2_selection.build_campaign',return_value=evidence):
            _,selection=select_verified('unused',plan)
        self.assertEqual(selection['ranking'],[])
        self.assertTrue(all('TEMPORAL_PROFILE_REQUIRES_SEPARATE_QUALIFICATION' in r['reasons'] for r in selection['selection']))


if __name__=='__main__':unittest.main()
