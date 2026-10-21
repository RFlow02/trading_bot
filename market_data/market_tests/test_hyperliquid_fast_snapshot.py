"""Exact observed fast envelope, explicit mode and five-level prefix bounds."""
import copy,unittest
from market_data.market_files.hyperliquid_snapshot_feed import snapshot_core
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from research.research_tests.test_hyperliquid_observation_contract import profile_plan,snapshot
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
from common.research_encoding import digest


class FastSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.plan=profile_plan();self.plan['l2_fast']=True
        self.ins=HyperliquidSpotInstrument.from_payload(self.plan['instruments'][0])
        self.raw=snapshot(self.ins.coin,self.plan['windows'][0]['start_wall_ms'],'3')
        self.raw['levels']=[s[:5] for s in self.raw['levels']];self.raw['fast']=True

    def test_exact_fast_envelope_is_unwrapped_without_changing_levels(self):
        before=copy.deepcopy(self.raw);core=snapshot_core(self.raw,self.ins,fast=True)
        self.assertEqual(core,{k:v for k,v in before.items() if k!='fast'})
        self.assertEqual(self.raw,before)

    def test_fast_metadata_cannot_enter_legacy_or_unrequested_mode(self):
        with self.assertRaises(ValueError):snapshot_core(self.raw,self.ins)
        missing=copy.deepcopy(self.raw);missing.pop('fast')
        with self.assertRaises(ValueError):snapshot_core(missing,self.ins,fast=True)

    def test_unknown_fields_aggregation_flags_and_nonboolean_marker_are_rejected(self):
        for mutation in ({'spread':'0.1'},{'nSigFigs':5},{'extra':1},{'fast':False},{'fast':1},{'coin':'@WRONG'}):
            raw=dict(self.raw);raw.update(mutation)
            with self.assertRaises(ValueError):snapshot_core(raw,self.ins,fast=True)

    def test_sixth_level_cannot_claim_fast_prefix(self):
        raw=copy.deepcopy(self.raw);raw['levels'][0].append(dict(px='99.9995',sz='1',n=1))
        with self.assertRaises(ValueError):snapshot_core(raw,self.ins,fast=True)

    def test_existing_crossed_sort_size_and_source_validation_stays_strict(self):
        for kind in ('crossed','size','sorted','time'):
            raw=copy.deepcopy(self.raw)
            if kind=='crossed':raw['levels'][1][0]['px']='99'
            elif kind=='size':raw['levels'][0][0]['sz']='NaN'
            elif kind=='sorted':raw['levels'][0].reverse()
            else:raw['time']=0
            with self.assertRaises(ValueError):snapshot_core(raw,self.ins,fast=True)

    def test_fast_source_preserves_bounds_but_not_exact_full_band(self):
        state=ResearchChannels(self.plan)
        frame=dict(channel='l2Book',data=self.raw,received_ms=1000,received_wall_ms=self.raw['time'])
        state.frame(frame);payload=state.events[0].payload
        self.assertIsNone(payload.depth)
        self.assertGreater(float(payload.bounds['BID']['lower_quote']),1000)
        self.assertIsNone(payload.bounds['BID']['upper_quote'])
        state.frame(frame);self.assertEqual(len(state.events),1)

    def test_fast_profile_has_distinct_qualification_and_legacy_refuses_it(self):
        from research.research_files.hyperliquid_v2_plan import validate_plan
        slow=profile_plan()
        self.assertNotEqual(digest(qualification_profile(slow)),digest(qualification_profile(self.plan)))
        validate_plan(self.plan)
        legacy=copy.deepcopy(self.plan);legacy.pop('data_profile')
        with self.assertRaises(ValueError):validate_plan(legacy)

    def test_nonboolean_feed_parameter_is_rejected(self):
        from research.research_files.hyperliquid_v2_plan import validate_plan
        from research.run_hyperliquid_v2 import prepare
        for value in (1,None,'fast'):
            plan=copy.deepcopy(self.plan);plan['l2_fast']=value
            with self.assertRaises(ValueError):validate_plan(plan)
            with self.assertRaises(ValueError):prepare('UNUSED',config=None,windows=[],purpose='EXPLORATORY',l2_fast=value)

    def test_fast_paper_requires_verified_v2_and_matching_research_feed(self):
        from orchestration.hyperliquid_campaign import HyperliquidCampaign
        from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
        from unittest.mock import patch
        with self.assertRaisesRegex(ValueError,'VERIFIED_V2_PLAN'):
            HyperliquidCampaign('UNUSED',dict(l2_fast=True),object())
        with patch('orchestration.hyperliquid_v2_campaign.select_verified',return_value=({},{})):
            with self.assertRaisesRegex(ValueError,'FEED_DIFFERS'):
                HyperliquidV2Campaign('UNUSED',{},object(),research_root='UNUSED',plan=self.plan)

    def test_fast_plan_reaches_paper_transport_header_and_matching_receipt(self):
        import asyncio
        from unittest.mock import patch,AsyncMock
        from research import run_hyperliquid_v2 as runner
        plan=copy.deepcopy(self.plan);plan['purpose']='VALIDATION'
        with patch.object(runner,'load_plan',return_value=plan),patch.object(runner,'select_verified',return_value=({},dict(ranking=['@1']))),patch('research.run_hyperliquid_paper.run_public',new_callable=AsyncMock) as run:
            asyncio.run(runner.run_paper('UNUSED','UNUSED','UNUSED','UNUSED',20))
        self.assertIs(run.call_args.kwargs['header_extra']['l2_fast'],True)
        self.assertEqual(run.call_args.args[4].name,'hyperliquid_observation_paper_qualification_v1.json')


if __name__=='__main__':unittest.main()
