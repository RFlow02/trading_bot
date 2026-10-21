"""Conservative full-precision observations; no private data or execution."""
import copy
import unittest
from research.research_tests.hl_v2_fixture import plan_fixture
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import profile_from_channels
from research.research_files.research_evidence import replay_symbol
from research.research_files.hyperliquid_v2_channels import snapshot_identity,snapshot_depth,channel_expiry
from pair_selection.selector_files.pair_selector import SelectorConfig

PROFILE='HL_FULL_PRECISION_MINIMUM_DEPTH_OBSERVED_QUOTES_V1'


def profile_plan():
    plan=plan_fixture();plan['data_profile']=PROFILE
    return plan


def snapshot(coin,source,size='1',*,complete=False):
    bids=[dict(px=str(100-i/10000),sz=size,n=1) for i in range(20)]
    asks=[dict(px=str(101+i/10000),sz=size,n=1) for i in range(20)]
    if complete:bids[-1]['px']='99';asks[-1]['px']='102'
    return dict(coin=coin,time=source,levels=[bids,asks])


def observed_state(plan=None,size='1',complete=False):
    plan=plan or profile_plan();state=ResearchChannels(plan)
    coin=plan['instruments'][0]['coin'];source=plan['windows'][0]['start_wall_ms']
    for dt in (0,500,1000):
        data=snapshot(coin,source+dt,size,complete=complete)
        state.frame(dict(channel='l2Book',data=data,received_ms=1000+dt,received_wall_ms=source+dt))
        state.frame(dict(channel='bbo',data=dict(coin=coin,time=source+dt,
            bbo=[dict(px='100',sz='1',n=1),dict(px='101',sz='1',n=1)]),
            received_ms=1000+dt,received_wall_ms=source+dt))
    return state,plan,coin


class ObservationContractTests(unittest.TestCase):
    def test_truncated_prefix_preserves_unknown_exact_depth_and_usable_bounds(self):
        state,plan,coin=observed_state()
        rows=state.checkpoint(2000000000,plan['windows'][0]['start_wall_ms']+1000)
        row=next(r for r in rows if r['symbol']==coin)
        self.assertIsNone(row['raw']['book']['payload']['depth'])
        self.assertTrue(row['capabilities']['BOOK_READY'])
        self.assertIn('bounds',row['raw']['book']['payload'])

    def test_minimum_depth_gate_uses_proof_instead_of_full_band_requirement(self):
        from research.research_files.hyperliquid_observation_profile import snapshot_bounds,gate_evidence
        state,plan,coin=observed_state()
        channel=replay_symbol(state.events,coin,1000000000,2000000000,[1000000000,1500000000,2000000000],
            state.limits.freshness,book_identity=snapshot_identity,book_depth=snapshot_depth,
            book_bounds=snapshot_bounds,channel_expiry=channel_expiry,markout_clock_ns=True)
        cfg=SelectorConfig(**plan['paper_config']['selector'])
        p=profile_from_channels(state.events,channel,1000000000,2000000000,cfg,100.)
        evidence=gate_evidence(p,channel,cfg)
        self.assertEqual(evidence['gate_results']['two_sided_depth_persistence']['status'],'PASS')
        self.assertIsNone(p.two_sided_replenishment_ratio)
        self.assertIsNone(p.bid_depth_p25)
        self.assertEqual(evidence['depth_proof']['required_depth_quote'],'1000')

    def test_legacy_profile_retains_exact_full_band_requirement(self):
        state,plan,coin=observed_state(plan_fixture())
        row=next(r for r in state.checkpoint(2000000000,plan['windows'][0]['start_wall_ms']+1000) if r['symbol']==coin)
        self.assertFalse(row['capabilities']['BOOK_READY'])
        self.assertNotIn('bounds',row['raw']['book']['payload'])


if __name__=='__main__':unittest.main()
