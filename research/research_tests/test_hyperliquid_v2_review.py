"""Structural review regressions. Synthetic inputs, plus separate archived public evidence."""
from pathlib import Path
from decimal import Decimal as D
import tempfile,unittest,copy,hashlib,json
from unittest.mock import patch
from research.research_tests.hl_v2_fixture import plan_fixture
from orchestration.orchestration_tests.hyperliquid_fixture import header,WALL
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import build_window,code_manifest
from research.research_files.hyperliquid_v2_plan import validate_plan,ResearchLimits
from research.research_files.hyperliquid_v2_resources import bounded_json_size,check_rss
from research.research_files.research_recording import digest
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from pair_selection.selector_files.hyperliquid_v2_selection import _economics
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile


class StructuralReviewTests(unittest.TestCase):
    def test_unqualified_research_cost_profile_never_enters_registry(self):
        campaign=object.__new__(HyperliquidV2Campaign);campaign.selection=None
        campaign.v2_plan=plan_fixture();campaign.header=header()
        campaign.header['qualification_receipt']['v2_profile_sha256']='UNQUALIFIED_OTHER_PROFILE'
        campaign.v2_decision=dict(ranking=['@1'],known_at_wall_ms=WALL,maximum_age_ms=100)
        campaign._start_selection=lambda frame:None
        campaign.select(dict(received_wall_ms=WALL+1))
        self.assertEqual(campaign.selection['ranking'],[])

    def test_research_freshness_depth_and_cost_changes_invalidate_semantic_profile(self):
        plan=plan_fixture();base=digest(qualification_profile(plan))
        for kind in ('freshness','depth','cost','fee'):
            altered=copy.deepcopy(plan)
            if kind=='freshness':altered['research_limits']['ticker_ms']=9000
            elif kind=='depth':altered['research_limits']['depth_band_bps']=1.
            elif kind=='fee':altered['paper_config']['maker_fee_rate']='0.0005'
            else:altered['economic_policy']['latency_budget_bps']=0.
            self.assertNotEqual(digest(qualification_profile(altered)),base)
    def test_pre_window_trade_snapshot_is_not_a_current_fill_proxy(self):
        plan=plan_fixture();coin=plan['instruments'][0]['coin'];state=ResearchChannels(plan,window_start_wall_ms=WALL)
        raw=dict(coin=coin,time=WALL-100000,tid=1,side='A',px='100',sz='1')
        frame=dict(channel='trades',data=[raw],received_ms=1000000,received_wall_ms=WALL)
        state.frame(frame)
        self.assertEqual(state.events,[]);self.assertEqual(state.pre_window_trades,1)
        state.frame(frame);self.assertEqual(state.duplicates,1)
        with self.assertRaisesRegex(ValueError,'CONFLICTING_TRADE'):state.frame(dict(frame,data=[dict(raw,sz='2')]))

    def test_delayed_trade_within_window_is_still_invalid_not_silently_removed(self):
        plan=plan_fixture();coin=plan['instruments'][0]['coin'];state=ResearchChannels(plan,window_start_wall_ms=WALL)
        with self.assertRaisesRegex(ValueError,'SOURCE_CLOCK_INVALID'):
            state.frame(dict(channel='trades',data=[dict(coin=coin,time=WALL+1,tid=1,side='A',px='100',sz='1')],
                received_ms=1009000,received_wall_ms=WALL+9000))

    def test_source_age_is_not_reset_to_zero_at_local_receipt(self):
        plan=plan_fixture();w=plan['windows'][0];start=1000000000000;end=start+90000000000
        anchor=dict(clock_domain_id=plan['clock_domain_id'],mono_ns=start,wall_ms=WALL)
        h=dict(schema='STARK_HL_RESEARCH_WINDOW_V1',plan_sha256=digest(plan),window=w,code_manifest=code_manifest(),
            start_ns=start,end_ns=end,clock_anchor=anchor,candles=header()['candles'],data_origin=plan['purpose'],
            candles_known_at_wall_ms={i['coin']:WALL for i in plan['instruments']})
        with tempfile.TemporaryDirectory() as d:
            cap=HyperliquidRecording(Path(d)/'capture',header=h);state=ResearchChannels(plan)
            try:
                for i in plan['instruments']:
                    coin=i['coin'];source=WALL-5000
                    frames=[dict(channel='l2Book',data=dict(coin=coin,time=source,levels=[
                        [dict(px='99',sz='100',n=1),dict(px='98',sz='100',n=1)],
                        [dict(px='101',sz='100',n=1),dict(px='102',sz='100',n=1)]])),
                        dict(channel='bbo',data=dict(coin=coin,time=source,bbo=[dict(px='99',sz='100'),dict(px='101',sz='100')]))]
                    for f in frames:
                        f.update(received_ms=start//1000000,received_wall_ms=WALL);cap.append('frame',f);state.frame(f)
                for dt in range(0,90001,500):
                    ns=start+dt*1000000;rows=state.checkpoint(ns,WALL+dt)
                    cap.append('checkpoint',dict(monotonic_ns=ns,wall_ms=WALL+dt,rows=rows))
                cap.append('seal',dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
                    events=len(state.events),checkpoint_sha256=digest(state.checkpoints.summary())))
            finally:cap.close()
            output=build_window(Path(d)/'capture',plan,w)
            self.assertAlmostEqual(output['@1']['channel']['simultaneous_coverage_lower_bound'],3/90)
            self.assertEqual(output['@1']['channel']['samples'][8]['label'],'CHANNEL_PARTIAL_OR_UNAVAILABLE')

    def test_economic_and_admission_checks_use_actual_allocated_capital(self):
        plan=plan_fixture();i=plan['instruments'][0];coin=i['coin']
        rows=[dict(candles=header()['candles'][coin],known_at_wall_ms=WALL)]
        cell=dict(block_median_interval=dict(lower=0.),regimes=dict(A=dict(median_bps=0.)),kish_block_occupancy=20,populated_blocks=20)
        shadow=dict(dimensions=dict(statistical_sufficiency=dict(by_side_and_horizon=dict(BID={'1.0':cell}))))
        with self.assertRaisesRegex(ValueError,'NOT_FUNDED'):_economics(rows,shadow,plan,i,allocated_budget=D('100'))
        campaign=object.__new__(HyperliquidV2Campaign);campaign.v2_evidence=dict(shadow={coin:shadow});campaign.v2_plan=plan
        campaign.instruments={coin:HyperliquidSpotInstrument.from_payload(i)};campaign.candles={coin:rows[0]['candles']}
        self.assertIn('NOT_FUNDED',campaign._allocated_budget_veto(coin,D('100'),dict(received_wall_ms=WALL)))
        self.assertIsNone(campaign._allocated_budget_veto(coin,D('1000'),dict(received_wall_ms=WALL)))

    def test_processing_time_cannot_admit_evidence_that_expired_in_queue(self):
        campaign=object.__new__(HyperliquidV2Campaign);campaign.selection=None
        campaign.v2_decision=dict(ranking=['@1'],known_at_wall_ms=WALL,maximum_age_ms=100)
        campaign._start_selection=lambda frame:None
        campaign.select(dict(received_wall_ms=WALL+90,processing_wall_ms=WALL+101))
        self.assertEqual(campaign.selection['ranking'],[])

    def test_offline_resource_guards_aggregate_events_bytes_and_rss(self):
        plan=plan_fixture();plan['research_limits']['max_campaign_events']=100000
        with self.assertRaisesRegex(ValueError,'aggregate campaign event'):validate_plan(plan)
        with self.assertRaisesRegex(ValueError,'EVIDENCE_BYTE_BUDGET'):bounded_json_size(['x'*500],100)
        with patch('research.research_files.hyperliquid_v2_resources.rss_bytes',return_value=1024**3):
            with self.assertRaisesRegex(ValueError,'RSS_SOFT_BUDGET'):check_rss(ResearchLimits())

    def test_primary_cli_refuses_conflicting_legacy_config_before_paper(self):
        from research.run_hyperliquid_paper import main
        plan=plan_fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);path=root/'plan.json';path.write_text(json.dumps(plan))
            config=root/'config.json';cfg=copy.deepcopy(plan['paper_config']);cfg['virtual_quote']='1000'
            config.write_text(json.dumps(cfg));sha=hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError,'EXPLICIT_CONFIG_DIFFERS'):
                main(['run','--plan',str(path),'--plan-sha256',sha,'--research',str(root/'missing'),
                    '--output',str(root/'unused'),'--config',str(config)])
            self.assertFalse((root/'unused').exists())
