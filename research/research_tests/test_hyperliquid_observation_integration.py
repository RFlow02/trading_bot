"""New observation contract -> genuine native V2 -> native local Paper/replay."""
import copy,tempfile,unittest
from pathlib import Path
from functools import partial
from unittest.mock import patch
from common.research_encoding import digest,encoded
from orchestration.contracts import canonical_sha256
from research.research_tests.hl_observation_fixture import record_observations
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified,qualification_profile
from pair_selection.selector_files.research_selector_v2 import evaluate_campaign


class ObservationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        cls.plan=record_observations(cls.root/'research',omit_bbo=True)
        cls.evidence,cls.selection=select_verified(cls.root/'research',cls.plan)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_truncated_book_qualifies_with_exact_metrics_still_unknown(self):
        self.assertEqual(set(self.selection['ranking']),{'@1','@107'})
        self.assertEqual(self.evidence['failures'],[])
        for rows in self.evidence['windows'].values():
            for row in rows:
                self.assertFalse(row['v1_selector']['rankable'])
                self.assertIsNone(row['profile']['two_sided_replenishment_ratio'])
                self.assertIsNone(row['profile']['bid_depth_p25'])
                self.assertEqual(len(row['v2_gate_evidence']['gate_results']),7)
                self.assertTrue(all(g['status']=='PASS' for g in row['v2_gate_evidence']['gate_results'].values()))
                self.assertEqual(row['provenance']['quotes']['actual_bbo'],0)
                self.assertGreater(row['provenance']['quotes']['actual_l2_touch'],0)

    def test_rebuild_is_byte_identical_and_source_profile_changes_fail(self):
        e,s=select_verified(self.root/'research',self.plan)
        self.assertEqual(encoded(e),encoded(self.evidence));self.assertEqual(encoded(s),encoded(self.selection))
        plan=copy.deepcopy(self.plan);plan.pop('data_profile')
        e,s=select_verified(self.root/'research',plan)
        self.assertEqual(s['ranking'],[]);self.assertEqual(len(e['failures']),3)

    def test_new_evidence_cannot_drop_a_gate_or_change_any_frozen_threshold(self):
        rows=self.evidence['windows']['@1'];plan=self.plan
        classify=lambda *args:dict(status='HL_SPOT_RESEARCH_CLASSIFIED')
        for kind in ('threshold','missing','renamed'):
            altered=copy.deepcopy(rows)
            for w in altered:
                gates=w['v2_gate_evidence']['gate_results']
                if kind=='threshold':gates['coverage_ratio']['threshold']=0.
                elif kind=='missing':gates.pop('coverage_ratio')
                else:gates['other']=gates.pop('coverage_ratio')
            shadow=evaluate_campaign(altered,plan,instrument_classifier=classify,price_tick=lambda _:1.,
                native_gate_evidence=lambda w:w['v2_gate_evidence'])
            self.assertEqual(shadow['state'],'CAMPAIGN_INVALID')

    def test_unknown_depth_and_missing_outcomes_still_block_selection(self):
        rows=copy.deepcopy(self.evidence['windows']['@1'])
        for w in rows:
            w['v2_gate_evidence']['eligible']=False
            w['v2_gate_evidence']['gate_results']['two_sided_depth_persistence']['status']='UNAVAILABLE'
            for outcome in w['channel']['markouts']:outcome['post_fill_bps']=None
        shadow=evaluate_campaign(rows,self.plan,instrument_classifier=lambda *a:dict(status='HL_SPOT_RESEARCH_CLASSIFIED'),
            price_tick=lambda _:1.,native_gate_evidence=lambda w:w['v2_gate_evidence'])
        self.assertNotEqual(shadow['state'],'RESEARCH_CANDIDATE')

    def test_explicit_fast_profile_crosses_same_native_seven_gates_without_v1_features(self):
        with tempfile.TemporaryDirectory() as d:
            plan=record_observations(Path(d),size='3',omit_bbo=True,l2_fast=True)
            evidence,selection=select_verified(d,plan)
            self.assertEqual(set(selection['ranking']),{'@1','@107'})
            for rows in evidence['windows'].values():
                for w in rows:
                    self.assertTrue(all(g['status']=='PASS' for g in w['v2_gate_evidence']['gate_results'].values()))
                    self.assertFalse(w['v1_selector']['rankable'])
                    self.assertIsNone(w['profile']['two_sided_replenishment_ratio'])
            self._paper_replay(plan,selection,Path(d),fast=True)

    def test_new_profile_preserves_native_paper_risk_oms_accounting_and_exact_replay(self):
        self._paper_replay(self.plan,self.selection,self.root)

    def _paper_replay(self,plan,selection,research_root,*,fast=False):
        from orchestration.orchestration_tests.hyperliquid_fixture import header,frames
        from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
        from pair_selection.selector_files.hyperliquid_observer import HyperliquidObserver
        from replay.replay_files.hyperliquid_recording import HyperliquidRecording
        from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
        h=header();h['config']=plan['paper_config']
        h.update(research_plan_sha256=digest(plan),v2_selection_sha256=digest(selection))
        if fast:h['l2_fast']=True
        h['qualification_receipt']['profile_sha256']=canonical_sha256(dict(selector=h['config']['selector'],freshness_ms=h['config']['freshness_ms']))
        h['qualification_receipt']['v2_profile_sha256']=digest(qualification_profile(plan))
        offset=300000;h['metadata_known_at_ms']+=offset
        path=research_root if fast else research_root/'research'
        factory=partial(HyperliquidV2Campaign,research_root=path,plan=plan)
        with tempfile.TemporaryDirectory() as d,patch.object(HyperliquidObserver,'evaluate',side_effect=AssertionError('V1_FALLBACK_FORBIDDEN')):
            root=Path(d);cap=HyperliquidRecording(root/'capture',header=h);campaign=factory(root/'runtime',h,cap)
            try:
                for frame in frames():
                    if fast and frame['channel']=='l2Book':frame['data']['fast']=True
                    for key in ('received_ms','processing_ms','received_wall_ms','processing_wall_ms'):frame[key]+=offset
                    for row in frame['data'] if frame['channel']=='trades' else [frame['data']]:
                        row['time']+=offset
                        if frame['channel']=='trades':row['sz']='500'
                    campaign.process(frame)
                report=campaign.finish();cap.close()
            finally:campaign.close_resources()
            self.assertEqual(set(report['pairs']),{'@1','@107'})
            self.assertTrue(all(p['orders_created']>0 for p in report['pairs'].values()))
            self.assertTrue(all(p['reconciliation']['status']=='RECONCILED' for p in report['pairs'].values()))
            self.assertEqual(replay_campaign(root/'capture',root/'replay',campaign_factory=factory)['status'],'EXACT_REPLAY')


if __name__=='__main__':unittest.main()
