"""Conservative full-precision observations; no private data or execution."""
import copy
import unittest
import random
from fractions import Fraction
from dataclasses import asdict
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

    def proof(self,lo,hi,threshold=.8,*,end=1000000000,expiry=1000000000):
        from research.research_files.hyperliquid_observation_profile import depth_persistence_proof
        row=dict(monotonic_ns=0,label='LIVE_VALID',ticker_expiry_ns=expiry,depth_expiry_ns=expiry,
            depth_bounds={s:dict(lower_quote=str(lo),upper_quote=None if hi is None else str(hi)) for s in ('BID','ASK')})
        return depth_persistence_proof([row,dict(monotonic_ns=end)],'1000',threshold)

    def test_insufficient_visible_floor_with_unknown_tail_is_unavailable(self):
        self.assertEqual(self.proof('999.99',None)['status'],'UNAVAILABLE')

    def test_complete_insufficient_depth_is_confirmed_fail(self):
        self.assertEqual(self.proof('999.99','999.99')['status'],'FAIL')

    def test_exact_equality_passes_and_subfloat_boundary_does_not(self):
        self.assertEqual(self.proof('1000',None)['status'],'PASS')
        self.assertEqual(self.proof('999.999999999999999999999',None)['status'],'UNAVAILABLE')

    def test_no_synthetic_tail_or_expired_interval(self):
        p=self.proof(1000,None,expiry=300000000)
        self.assertEqual(p['observed_interval_ns'],300000000)
        self.assertEqual(self.proof(1000,None,expiry=0)['status'],'UNAVAILABLE')

    def test_oversized_checkpoint_gap_cannot_support_depth(self):
        self.assertEqual(self.proof(1000,None,end=3000000000,expiry=3000000000)['status'],'UNAVAILABLE')

    def test_malformed_bounds_and_rollback_are_rejected(self):
        from research.research_files.hyperliquid_observation_profile import depth_persistence_proof
        with self.assertRaises(ValueError):self.proof(1000,999)
        with self.assertRaises(ValueError):depth_persistence_proof([dict(monotonic_ns=1),dict(monotonic_ns=0)],1000,.8)

    def test_persistence_eighty_percent_boundary_and_unknown_portion(self):
        from research.research_files.hyperliquid_observation_profile import depth_persistence_proof
        def run(proven):
            rows=[]
            for i in range(11):
                rows.append(dict(monotonic_ns=i*100000000,label='LIVE_VALID',ticker_expiry_ns=2000000000,depth_expiry_ns=2000000000,
                    depth_bounds={s:dict(lower_quote='1000' if i<proven else '1',upper_quote=None) for s in ('BID','ASK')}))
            return depth_persistence_proof(rows,1000,.8)
        self.assertEqual(run(8)['status'],'PASS')
        self.assertEqual(run(7)['status'],'UNAVAILABLE')
        self.assertEqual(run(7)['upper_fraction'],1.)

    def test_lower_bound_oracle_random_hidden_suffixes_never_false_pass(self):
        from market_data.market_files.hyperliquid_experimental_depth import visible_depth
        from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
        plan=profile_plan();ins=HyperliquidSpotInstrument.from_payload(plan['instruments'][0]);rng=random.Random(5293)
        for _ in range(300):
            raw=snapshot(ins.coin,1000,str(rng.randint(1,10)/100))
            out=visible_depth(raw,ins,request=dict(type='l2Book',coin=ins.coin))
            for side,levels in zip(('BID','ASK'),raw['levels']):
                exact_visible=sum(Fraction(x['px'])*Fraction(x['sz']) for x in levels)
                hidden=Fraction(rng.randint(0,100000),100)
                lower=Fraction(out['sides'][side]['visible_lower_bound_quote'])
                self.assertEqual(lower,exact_visible)
                self.assertLessEqual(lower,exact_visible+hidden)
                if lower>=1000:self.assertGreaterEqual(exact_visible+hidden,1000)

    def test_profile_version_is_bound_to_qualification_and_unknown_profile_rejected(self):
        from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
        from research.research_files.hyperliquid_v2_plan import validate_plan
        from common.research_encoding import digest
        old=plan_fixture();new=profile_plan()
        self.assertNotEqual(digest(qualification_profile(old)),digest(qualification_profile(new)))
        new['data_profile']='UNREVIEWED'
        with self.assertRaises(ValueError):validate_plan(new)
        new=profile_plan();new['research_limits']['depth_band_bps']=1.
        with self.assertRaises(ValueError):validate_plan(new)

    def test_temporal_interval_oracle_never_excludes_actual_hidden_depth(self):
        from research.research_files.hyperliquid_observation_profile import depth_persistence_proof
        rng=random.Random(1247)
        for _ in range(300):
            rows=[];actual={s:[] for s in ('BID','ASK')}
            for i in range(11):
                bounds={}
                for side in actual:
                    lo=rng.randint(0,2000);hidden=rng.randint(0,2000);full=rng.choice((False,True))
                    true=lo if full else lo+hidden
                    bounds[side]=dict(lower_quote=str(lo),upper_quote=str(lo) if full else None)
                    if i<10:actual[side].append(true>=1000)
                rows.append(dict(monotonic_ns=i*100000000,label='LIVE_VALID',ticker_expiry_ns=2000000000,
                    depth_expiry_ns=2000000000,depth_bounds=bounds))
            proof=depth_persistence_proof(rows,'1000','.8')
            truth=min(Fraction(sum(a),10) for a in actual.values())
            self.assertLessEqual(Fraction(proof['exact_fraction_bounds']['lower']),truth)
            self.assertGreaterEqual(Fraction(proof['exact_fraction_bounds']['upper']),truth)
            if proof['status']=='PASS':self.assertGreaterEqual(truth,Fraction(4,5))
            if proof['status']=='FAIL':self.assertLess(truth,Fraction(4,5))

    def test_two_sided_statistic_preserves_native_minimum_not_joint_time(self):
        from research.research_files.hyperliquid_observation_profile import depth_persistence_proof
        rows=[]
        for i in range(11):
            bounds={s:dict(lower_quote='1000' if (i<8 if s=='BID' else i>=2) else '0',
                upper_quote='1000' if (i<8 if s=='BID' else i>=2) else '0') for s in ('BID','ASK')}
            rows.append(dict(monotonic_ns=i*100000000,label='LIVE_VALID',ticker_expiry_ns=2000000000,
                depth_expiry_ns=2000000000,depth_bounds=bounds))
        proof=depth_persistence_proof(rows,'1000','.8')
        self.assertEqual(proof['exact_fraction_bounds'],dict(lower='4/5',upper='4/5'))
        self.assertEqual(proof['status'],'PASS')

    def test_hl_risk_profile_is_five_seconds_without_relaxation(self):
        from orchestration.hyperliquid_policy import CampaignConfig,paper_risk_config
        from decimal import Decimal
        cfg=CampaignConfig(**plan_fixture()['paper_config'])
        self.assertEqual(cfg.freshness_ms,5000)
        risk=paper_risk_config(cfg,Decimal('1000'))
        self.assertEqual(risk.stale_ticker.veto_after_ms,5000)
        self.assertEqual(risk.stale_depth.veto_after_ms,5000)


if __name__=='__main__':unittest.main()
