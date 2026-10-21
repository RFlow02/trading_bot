import copy,json,tempfile,unittest
from pathlib import Path
from functools import partial
from unittest.mock import patch
from research.research_tests.hl_v2_fixture import plan_fixture,record_fixture
from research.research_files.hyperliquid_v2_plan import validate_plan,classify_hl
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import build_campaign
from research.research_files.research_recording import digest,encoded
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified,_economics,qualification_profile
from pair_selection.selector_files.hyperliquid_observer import HyperliquidObserver
from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
from orchestration.orchestration_tests.hyperliquid_fixture import header,frames,WALL
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
from orchestration.contracts import canonical_sha256


class PlanAndChannelsTests(unittest.TestCase):
    def test_real_process_resource_probe_and_nested_failure_diagnostics(self):
        from research.run_hyperliquid_v2 import rss_bytes,failure_detail
        self.assertGreater(rss_bytes(),0)
        self.assertIn('OSError:leaf',failure_detail(ExceptionGroup('group',[OSError('leaf')])))
    def test_resource_preflight_and_validation_design(self):
        plan=plan_fixture();self.assertGreater(validate_plan(plan)['physical_disk_upper_bound'],0)
        for change in ('overlap','regimes','capacity'):
            p=copy.deepcopy(plan)
            if change=='overlap':p['windows'][1]['start_wall_ms']=p['windows'][0]['end_wall_ms']
            elif change=='regimes':p['purpose']='VALIDATION'
            else:p['research_limits']['max_events']=200001
            with self.assertRaises(ValueError):validate_plan(p)

    def test_unknown_and_tokenized_instruments_are_not_crypto_by_name(self):
        plan=plan_fixture();i=plan['instruments'][0];market=dict(instrument=i);admission=dict(status='PASS',symbol=i['coin'])
        self.assertEqual(classify_hl(market,admission,{})['status'],'UNKNOWN')
        self.assertEqual(classify_hl(market,admission,{i['base_token_id']:dict(nature='TOKENIZED_ASSET')})['status'],'EXCLUDED')

    def test_gap_crossed_book_future_clocks_and_wire_tampering_fail(self):
        plan=plan_fixture();coin=plan['instruments'][0]['coin']
        for frame in (dict(channel='gap',data={}),dict(channel='bbo',data=dict(coin=coin,time=WALL,
                bbo=[dict(px='101',sz='1'),dict(px='99',sz='1')])),
                dict(channel='bbo',data=dict(coin=coin,time=WALL+3000,bbo=[dict(px='99',sz='1'),dict(px='101',sz='1')])),
                dict(channel='bbo',data={},wire_text='{}',wire_sha256='0'*64)):
            frame.update(received_ms=1000000,received_wall_ms=WALL)
            with self.assertRaises(ValueError):ResearchChannels(plan).frame(frame)

    def test_local_deadlines_do_not_invent_trade_or_refresh_channels(self):
        state=ResearchChannels(plan_fixture());rows=state.checkpoint(1000000000,WALL)
        self.assertTrue(all(not any(r['capabilities'].values()) for r in rows))
        self.assertEqual(state.events,[])

    def test_trade_identity_duplicate_conflict_and_no_freshness_refresh(self):
        state=ResearchChannels(plan_fixture());coin=next(iter(state.instruments))
        raw=dict(coin=coin,time=WALL,tid=1,side='A',px='100',sz='1')
        frame=dict(channel='trades',data=[raw],received_ms=1000000,received_wall_ms=WALL)
        state.frame(frame);state.frame(dict(frame,received_ms=1000001,received_wall_ms=WALL+1))
        self.assertEqual((len(state.events),state.duplicates),(1,1))
        with self.assertRaisesRegex(ValueError,'CONFLICTING_TRADE'):
            state.frame(dict(frame,data=[dict(raw,sz='2')],received_ms=1000002,received_wall_ms=WALL+2))

    def test_frame_budget_and_regressing_receipt_fail_closed(self):
        plan=plan_fixture();plan['research_limits']['max_frames']=1
        state=ResearchChannels(plan);coin=next(iter(state.instruments))
        frame=dict(channel='bbo',data=dict(coin=coin,time=WALL,bbo=[dict(px='99',sz='1'),dict(px='101',sz='1')]),
            received_ms=1000000,received_wall_ms=WALL)
        state.frame(frame)
        with self.assertRaisesRegex(ValueError,'FRAME_BUDGET'):state.frame(frame)
        state=ResearchChannels(plan_fixture());state.frame(frame)
        with self.assertRaisesRegex(ValueError,'CLOCK_ROLLBACK'):state.frame(dict(frame,received_ms=999999))

    def test_plan_rejects_path_escape_quote_token_and_fee_understatement(self):
        for kind in ('path','quote','fee','classification'):
            plan=plan_fixture()
            if kind=='path':plan['windows'][0]['id']='../escape'
            elif kind=='quote':plan['instruments'][0]['quote_token_id']='0x'+'1'*32
            elif kind=='fee':plan['paper_config']['maker_fee_rate']='0'
            else:next(iter(plan['classification_registry'].values()))['checked_wall_ms']=WALL
            with self.assertRaises(ValueError):validate_plan(plan)


class FullV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name);cls.plan=record_fixture(cls.root/'research')
        cls.evidence,cls.selection=select_verified(cls.root/'research',cls.plan)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_full_native_protocol_positive_fixture_and_shadow_not_renamed(self):
        self.assertEqual(set(self.selection['ranking']),{'@1','@107'})
        for coin,shadow in self.evidence['shadow'].items():
            self.assertEqual(shadow['state'],'RESEARCH_CANDIDATE',shadow['reason_classes'])
            self.assertFalse(shadow['operational_use'])
            for horizons in shadow['dimensions']['statistical_sufficiency']['by_side_and_horizon'].values():
                for row in horizons.values():
                    self.assertGreaterEqual(row['populated_blocks'],20);self.assertLessEqual(row['missing_ratio'],.2)
                    self.assertIn('CONDITIONAL',row['block_median_interval']['status'])

    def test_deterministic_rebuild_all_schedules_and_causal_known_at(self):
        evidence,selection=select_verified(self.root/'research',self.plan)
        self.assertEqual(encoded(selection),encoded(self.selection));self.assertEqual(encoded(evidence),encoded(self.evidence))
        for rows in evidence['windows'].values():
            for window in rows:
                self.assertEqual(set(window['schedules']),{'OBSERVED','500MS','200MS'})
                for row in window['channel']['markouts']:
                    if row['post_fill_bps'] is not None:
                        self.assertGreaterEqual(row['known_at_monotonic_ns'],round((row['fill_time']+row['horizon_seconds'])*1e9))

    def test_forged_shadow_plan_changes_missing_window_never_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            _,selection=select_verified(d,self.plan);self.assertEqual(selection['ranking'],[])
        changed=copy.deepcopy(self.plan);changed['classification_registry']={}
        _,selection=select_verified(self.root/'research',changed)
        self.assertEqual(selection['ranking'],[]);self.assertFalse(selection['v1_fallback'])

    def test_economic_scenario_refuses_fee_extremes_and_unfunded_lots(self):
        coin='@1';rows=self.evidence['windows'][coin];shadow=self.evidence['shadow'][coin]
        instrument=next(i for i in self.plan['instruments'] if i['coin']==coin)
        for kind in ('fees','budget','regime'):
            plan=copy.deepcopy(self.plan)
            if kind=='fees':plan['economic_policy']['roundtrip_fee_bps']=10000.
            elif kind=='budget':plan['paper_config']['per_pair_quote']='50'
            else:plan['economic_policy']['minimum_regime_median_bps']=1.
            with self.assertRaises(ValueError):_economics(rows,shadow,plan,instrument)

    def test_checkpoint_payload_cannot_be_relinked_as_valid(self):
        from research.research_files import hyperliquid_v2_evidence as builder
        original=builder.iter_recording
        def mutated(path,manifest):
            changed=False
            for kind,payload in original(path,manifest):
                if kind=='checkpoint' and not changed:
                    payload['rows'][0]['capabilities']['BOOK_READY']=not payload['rows'][0]['capabilities']['BOOK_READY'];changed=True
                yield kind,payload
        with patch.object(builder,'iter_recording',side_effect=mutated):
            e,s=select_verified(self.root/'research',self.plan)
        self.assertEqual(s['ranking'],[]);self.assertTrue(all('CHECKPOINT_DIFFERS' in r['error'] for r in e['failures']))

    def test_multicoin_u1_paper_and_exact_selection_execution_replay_without_v1_authority(self):
        h=header();h['config']=self.plan['paper_config'];h.update(research_plan_sha256=digest(self.plan),v2_selection_sha256=digest(self.selection))
        h['qualification_receipt']['profile_sha256']=canonical_sha256(dict(selector=h['config']['selector'],freshness_ms=h['config']['freshness_ms']))
        h['qualification_receipt']['v2_profile_sha256']=digest(qualification_profile(self.plan))
        # Start Paper after the final research window, with genuine later synthetic input.
        offset=300000;h['metadata_known_at_ms']+=offset
        factory=partial(HyperliquidV2Campaign,research_root=self.root/'research',plan=self.plan)
        with tempfile.TemporaryDirectory() as d,patch.object(HyperliquidObserver,'evaluate',side_effect=AssertionError('V1_SELECTION_FORBIDDEN')):
            root=Path(d);cap=HyperliquidRecording(root/'capture',header=h);campaign=factory(root/'runtime',h,cap)
            try:
                for frame in frames():
                    frame['received_ms']+=offset;frame['processing_ms']+=offset
                    frame['received_wall_ms']+=offset;frame['processing_wall_ms']+=offset
                    values=frame['data'] if frame['channel']=='trades' else [frame['data']]
                    for row in values:
                        row['time']+=offset
                        if frame['channel']=='trades':row['sz']='500'  # declared synthetic queue-clearing flow
                    campaign.process(frame)
                report=campaign.finish();cap.close()
            finally:campaign.close_resources()
            self.assertEqual(set(report['pairs']),{'@1','@107'})
            self.assertTrue(all(p['orders_created']>0 and p['orders_with_fill']>0 for p in report['pairs'].values()))
            self.assertTrue(all(p['reconciliation']['status']=='RECONCILED' for p in report['pairs'].values()))
            self.assertLessEqual(sum(float(v) for v in report['portfolio']['budgets']['allocations'].values()),2000.)
            replay=replay_campaign(root/'capture',root/'replay',campaign_factory=factory)
            self.assertEqual(replay['status'],'EXACT_REPLAY')

    def test_code_or_checkpoint_tampering_is_invalid(self):
        path=self.root/'research/0/header.json';original=path.read_bytes()
        try:
            path.write_bytes(original+b' ')
            evidence,selection=select_verified(self.root/'research',self.plan)
            self.assertTrue(evidence['failures']);self.assertEqual(selection['ranking'],[])
        finally:path.write_bytes(original)
