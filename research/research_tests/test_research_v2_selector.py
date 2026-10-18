import copy
from dataclasses import asdict
import unittest

from pair_selection.selector_files.pair_selector import SelectorConfig, select_pairs
from research.research_tests.test_pair_selection_runner import profile
from pair_selection.selector_files.research_selector_v2 import (
    evaluate_campaign, summarize_side, median_interval, classify_instrument, ranking_sensitivity,
    INDEPENDENCE, MISSINGNESS,
)


def campaign():
    config = SelectorConfig(1.,.8,1.,.5,.5,1000.,1.,3)
    native = asdict(select_pairs([profile('X/USDT')],config)[0])
    windows = []
    for i in range(3):
        start = (1+i*100)*1_000_000_000
        markouts = [dict(side=side,horizon_seconds=h,fill_time=start/1e9+t,
                         post_fill_bps=float((t//10)%3-1),gross_bps=1.,lag_ms=0.)
                    for side in ('BID','ASK') for h in (1.,5.) for t in range(1,81)]
        windows.append(dict(id=str(i),symbol='X/USDT',start_ns=start,end_ns=start+90_000_000_000,
                            regime='A' if i%2==0 else 'B',recording_sha256=str(i)*64,
                            data_status='QUALIFIED_NORMALIZED_CHANNEL_EVIDENCE',acquisition_status='COMPLETE',
                            channel=dict(markouts=markouts,simultaneous_coverage_lower_bound=.99),
                            market=dict(symbol='X/USDT',id='XUSDT',base='X',quote='USDT',spot=True,
                                        precision=dict(price=.01),info=dict(conceptPlates=['Layer 1'])),
                            admission=dict(symbol='X/USDT',status='PASS'),v1_selector=copy.deepcopy(native)))
    plan = dict(windows=[dict(id=w['id'],regime=w['regime']) for w in windows],preregistered=True,
                independent_blocks_assumption=INDEPENDENCE,missingness_assumption=MISSINGNESS,
                clock_domain_id='SYNTHETIC_SAME_CLOCK',terminal_budget=False)
    return windows,plan,config


class StatisticalTests(unittest.TestCase):
    def test_exact_median_interval_known_small_n_and_not_a_raw_mean_interval(self):
        self.assertEqual(median_interval([1,2,3,4,5])['status'],'UNAVAILABLE')
        ci = median_interval([1,2,3,4,5,6])
        self.assertEqual((ci['lower'],ci['upper']),(1,6))
        self.assertEqual(ci['confidence_at_least'],.96875)
        self.assertIn('NOT_RAW_TRADE',ci['estimand'])

    def test_interval_coverage_is_exact_under_all_six_bernoulli_sign_configurations(self):
        # Analytic binomial sign coverage, not a favorable Monte Carlo sample.
        from math import comb
        n = 20
        ci = median_interval(list(range(n)))
        k = ci['order_rank']
        coverage = sum(comb(n,j) for j in range(k,n-k+1))/(2**n)
        self.assertGreaterEqual(coverage,.95)
        self.assertEqual(coverage,ci['confidence_at_least'])

    def test_many_correlated_positive_proxies_are_not_independent_observations(self):
        windows,plan,_ = campaign()
        for w in windows:
            for row in w['channel']['markouts']:
                row.update(fill_time=w['start_ns']/1e9+1.,post_fill_bps=100.)
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'INSUFFICIENT_EVIDENCE')
        row = result['dimensions']['statistical_sufficiency']['by_side_and_horizon']['BID']['1.0']
        self.assertEqual(row['valid_count'],240)
        self.assertEqual(row['populated_blocks'],3)
        self.assertIsNone(row['effective_independent_n'])

    def test_missing_bad_windows_and_optional_extension_cannot_improve_the_design(self):
        # An incomplete or extended fixed design is invalid, not a shortfall that more time could repair.
        windows,plan,_ = campaign()
        self.assertEqual(evaluate_campaign(windows[:-1],plan)['state'],'CAMPAIGN_INVALID')
        extra = copy.deepcopy(windows[0]); extra['id'] = 'unplanned'
        self.assertEqual(evaluate_campaign(windows+[extra],plan)['state'],'CAMPAIGN_INVALID')

    def test_unknown_dependence_or_missingness_is_not_assessable_and_no_imputation(self):
        for key in ('independent_blocks_assumption','missingness_assumption'):
            windows,plan,_ = campaign()
            plan[key] = 'UNKNOWN'
            self.assertEqual(evaluate_campaign(windows,plan)['state'],'NOT_ASSESSABLE')
        windows,plan,_ = campaign()
        for w in windows:
            for row in w['channel']['markouts'][:100]: row['post_fill_bps'] = None
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'INSUFFICIENT_EVIDENCE')

    def test_overlap_reused_recording_and_mixed_symbols_cannot_pass(self):
        for kind in ('overlap','reuse','symbol'):
            windows,plan,_ = campaign()
            if kind == 'overlap': windows[1]['start_ns'] = windows[0]['start_ns']
            if kind == 'reuse': windows[1]['recording_sha256'] = windows[0]['recording_sha256']
            if kind == 'symbol': windows[1]['symbol'] = 'OTHER/USDT'
            self.assertNotEqual(evaluate_campaign(windows,plan)['state'],'RESEARCH_CANDIDATE')


class ContractTests(unittest.TestCase):
    def test_candidate_is_conditional_shadow_and_original_v1_results_are_unchanged(self):
        windows,plan,_ = campaign()
        before = copy.deepcopy(windows)
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'RESEARCH_CANDIDATE')
        self.assertEqual(windows,before)
        self.assertFalse(result['operational_use'])
        self.assertEqual(result['economic_status'],'NOT_DEMONSTRATED')
        self.assertEqual(result['v1_results'],[w['v1_selector'] for w in before])

    def test_data_invalid_and_acquisition_failures_have_distinct_precedence(self):
        windows,plan,_ = campaign()
        windows[0]['data_status'] = 'UNAVAILABLE'
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'DATA_INVALID')
        windows[0]['data_status'] = 'QUALIFIED_NORMALIZED_CHANNEL_EVIDENCE'
        windows[0]['acquisition_status'] = 'OBSERVATION_FAILED'
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'ACQUISITION_FAILURE')

    def test_only_an_observational_shortfall_at_terminal_budget_is_budget_exhausted(self):
        windows,plan,_ = campaign()
        plan['terminal_budget'] = True
        for w in windows: w['channel']['markouts'] = w['channel']['markouts'][:2]
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'BUDGET_EXHAUSTED')
        self.assertEqual((result['reason_classes']['design'],result['reason_classes']['assumption']),([],[]))
        # Waiting longer cannot qualify an assumption or repair a design: never BUDGET_EXHAUSTED.
        windows,plan,_ = campaign()
        plan.update(terminal_budget=True,independent_blocks_assumption='UNKNOWN')
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'NOT_ASSESSABLE')
        windows,plan,_ = campaign()
        plan['terminal_budget'] = True
        windows[1]['id'] = windows[0]['id']; plan['windows'][1]['id'] = plan['windows'][0]['id']
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'CAMPAIGN_INVALID')

    def test_v1_unavailable_is_preserved_and_never_passes(self):
        windows,plan,_ = campaign()
        gate = windows[0]['v1_selector']['gate_results']['spread_mean_bps']
        gate['status'] = 'UNAVAILABLE'
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'INSUFFICIENT_EVIDENCE')
        self.assertEqual(result['v1_results'][0]['gate_results']['spread_mean_bps']['status'],'UNAVAILABLE')

    def test_observed_market_property_failure_is_separate_from_low_count(self):
        windows,plan,_ = campaign()
        gate = windows[0]['v1_selector']['gate_results']['spread_mean_bps']
        gate['status'] = 'FAIL'
        windows[0]['v1_selector']['eligible'] = False
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'OBSERVED_UNSUITABLE')

    def test_negative_markouts_and_regime_heterogeneity_remain_visible_without_profit_claims(self):
        windows,plan,_ = campaign()
        for w in windows:
            for row in w['channel']['markouts']: row['post_fill_bps'] = -100. if w['regime']=='B' else 2.
        result = evaluate_campaign(windows,plan)
        stats = result['dimensions']['statistical_sufficiency']['by_side_and_horizon']['ASK']['5.0']
        self.assertEqual(stats['regimes']['B']['median_bps'],-100.)
        self.assertEqual(result['dimensions']['market_opportunity_research']['unwind_liquidity'],'UNIDENTIFIED')
        self.assertEqual(result['economic_status'],'NOT_DEMONSTRATED')

    def test_instrument_is_never_classified_by_ticker_name_and_stock_tag_has_precedence(self):
        windows,_,_ = campaign()
        market,admission = windows[0]['market'],windows[0]['admission']
        for plates in (None,[],['unknown'],['Layer 1','unknown']):
            market['info']['conceptPlates'] = plates
            self.assertEqual(classify_instrument(market,admission)['status'],'UNKNOWN')
        market['info']['conceptPlates'] = ['Layer 1','Tokenized Stocks']
        self.assertEqual(classify_instrument(market,admission)['status'],'EXCLUDED')

    def test_existing_discovery_tokenized_stock_filter_remains_fail_closed(self):
        from types import SimpleNamespace
        from research.research_files.discovery_enrichment import enrich
        w,_,_ = campaign(); market = w[0]['market']; s = market['symbol']
        args = SimpleNamespace(exclude_concept_plates=['Tokenized Stocks'],min_venue_listing_age_days=None,
                               min_spread_bps=0,max_spread_bps=100,min_quote_volume=0)
        row = dict(symbol=s,spread_bps=10.,quote_volume=100000.)
        ticker = {s:dict(bid=99.9,ask=100.1,quoteVolume=100000.)}
        market['info']['conceptPlates'] = ['Tokenized Stocks']
        self.assertEqual(enrich([row],{s:market},[ticker],args,0)[1][0]['enrichment_exclusion'],'EXCLUDED_CONCEPT_PLATE')
        market['info'].pop('conceptPlates')
        self.assertEqual(enrich([row],{s:market},[ticker],args,0)[1][0]['enrichment_exclusion'],'CONCEPT_PLATES_UNKNOWN')

    def test_ranking_sensitivity_is_reported_without_changing_native_ranks(self):
        _,_,config = campaign()
        profiles = [profile('X/USDT'),profile('Y/USDT')]
        result = ranking_sensitivity(profiles,config)
        self.assertEqual(set(result['baseline_ranks']),{'X/USDT','Y/USDT'})
        self.assertTrue(any(r['max_rank_displacement'] >= 1 for r in result['trials']))


class PlanTests(unittest.TestCase):
    def test_missing_recordings_remain_in_fixed_plan_and_fail_as_data_invalid(self):
        import hashlib
        from pathlib import Path
        import tempfile
        from research.run_pair_selection_v2 import analyze_plan
        from research.research_files.research_recording import encoded
        _,plan,_ = campaign()
        plan['schema'] = 'STARK_RESEARCH_V2_PLAN_V1'
        for row in plan['windows']:
            row.update(symbol='X/USDT',recording='missing',acquisition_report='missing.json')
        raw = encoded(plan)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'plan.json'
            path.write_bytes(raw)
            result = analyze_plan(path,hashlib.sha256(raw).hexdigest())
            self.assertEqual(result['state'],'DATA_INVALID')
            self.assertEqual(len(result['window_ids']),3)
            self.assertEqual(len(result['input_failures']),3)
            with self.assertRaisesRegex(ValueError,'SHA-256'): analyze_plan(path,'0'*64)


class AdversarialPropertyTests(unittest.TestCase):
    def native_property_result(self,spread,depth):
        from pair_selection.selector_files.pair_selector import build_pair_profile
        cfg = SelectorConfig(1.,.8,3.,0.,.8,1000.,1.,3)
        times = list(range(8))
        p = build_pair_profile(symbol='X/USDT',window_start=0.,window_end=7.,
            spread_samples=[(t,spread) for t in times],bid_depth_samples=[(t,depth) for t in times],
            ask_depth_samples=[(t,depth) for t in times],returns=[1.,-1.]*4,volatilities=[1.,1.],
            spread_threshold_bps=1.,order_notional=10.,max_depth_participation_ratio=.01,
            volatility_thresholds_bps=[.5,1.,2.],volatility_horizon_seconds=1.,volatility_window_size=5,
            max_gap_seconds=1.,post_fill_move_profile={side:{1.:dict(count=5,median_markout_bps=0.,negative_ratio=0.)}
                                                     for side in ('BID','ASK')})
        return asdict(select_pairs([p],cfg)[0])

    def test_high_spread_tiny_depth_violates_native_gate(self):
        windows,plan,_ = campaign()
        result = self.native_property_result(20.,1.)
        self.assertEqual(result['gate_results']['two_sided_depth_persistence']['status'],'FAIL')
        for w in windows: w['v1_selector'] = result
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'OBSERVED_UNSUITABLE')

    def test_liquid_competitive_spread_violates_native_gate(self):
        windows,plan,_ = campaign()
        result = self.native_property_result(.5,5000.)
        self.assertEqual(result['gate_results']['spread_mean_bps']['status'],'FAIL')
        for w in windows: w['v1_selector'] = result
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'OBSERVED_UNSUITABLE')

    def test_few_fill_proxies_are_insufficient_not_a_market_violation(self):
        windows,plan,_ = campaign()
        for w in windows: w['channel']['markouts'] = w['channel']['markouts'][:2]
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'INSUFFICIENT_EVIDENCE')

    def test_strong_adverse_selection_is_visible_without_net_profit_inference(self):
        windows,plan,_ = campaign()
        for w in windows:
            for row in w['channel']['markouts']: row['post_fill_bps'] = -100.
        result = evaluate_campaign(windows,plan)
        for sides in result['dimensions']['statistical_sufficiency']['by_side_and_horizon'].values():
            for row in sides.values():
                self.assertEqual(row['negative_ratio'],1.)
                self.assertEqual(row['block_median_bps'],-100.)
        self.assertEqual(result['economic_status'],'NOT_DEMONSTRATED')

    def test_unknown_unwind_fees_and_execution_cannot_become_profit_claim(self):
        windows,plan,_ = campaign()
        result = evaluate_campaign(windows,plan)
        research = result['dimensions']['market_opportunity_research']
        self.assertEqual(research['spread_capture'],'NOT_ESTABLISHED')
        self.assertEqual(research['execution_model'],'UNAVAILABLE')
        self.assertEqual(research['unwind_liquidity'],'UNIDENTIFIED')


class ReviewTaxonomyTests(unittest.TestCase):
    """Adversarial review of the V2 decision contract: design, assumptions and observations never mix."""

    def test_reason_classes_are_disjoint_and_map_to_distinct_states(self):
        windows,plan,_ = campaign()
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'RESEARCH_CANDIDATE')
        self.assertEqual(result['reason_classes'],dict(design=[],assumption=[],instrument=[],observation=[]))
        windows,plan,_ = campaign()
        plan.pop('clock_domain_id')
        plan['independent_blocks_assumption'] = 'UNKNOWN'
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'CAMPAIGN_INVALID')
        self.assertIn('CLOCK_DOMAIN_UNDECLARED',result['reason_classes']['design'])
        self.assertIn('BLOCK_INDEPENDENCE_UNQUALIFIED',result['reason_classes']['assumption'])

    def test_failed_or_clockless_windows_are_classified_not_crashed(self):
        windows,plan,_ = campaign()
        windows[0]['acquisition_status'] = 'OBSERVATION_FAILED'
        del windows[0]['channel']
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'ACQUISITION_FAILURE')
        windows,plan,_ = campaign()
        windows[0]['start_ns'] = None
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'CAMPAIGN_INVALID')
        self.assertIn('WINDOW_CLOCK_UNAVAILABLE',result['reason_classes']['design'])
        self.assertIsNone(result['dimensions']['statistical_sufficiency']['by_side_and_horizon'])

    def test_declared_independence_contradicted_by_positive_lag_one_is_not_a_candidate(self):
        windows,plan,_ = campaign()
        for w in windows:
            for row in w['channel']['markouts']:
                row['post_fill_bps'] = 10. if row['fill_time']-w['start_ns']/1e9 < 40 else -10.
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'NOT_ASSESSABLE')
        self.assertTrue(any(r.startswith('BLOCK_INDEPENDENCE_CONTRADICTED_BY_LAG1')
                            for r in result['reason_classes']['assumption']))
        stats = result['dimensions']['statistical_sufficiency']['by_side_and_horizon']['BID']['1.0']
        self.assertGreater(stats['independence_falsification']['statistic'],stats['independence_falsification']['bound'])

    def test_lag_one_falsification_controls_the_familywise_false_alarm_over_all_cells(self):
        # Four side x horizon cells are tested on one campaign: each bound is Bonferroni-corrected so a campaign
        # that satisfies independence is refused at most 5% of the time overall, not about 5% per cell.
        from statistics import NormalDist
        windows,plan,_ = campaign()
        cells = evaluate_campaign(windows,plan)['dimensions']['statistical_sufficiency']['by_side_and_horizon']
        rows = [row for horizons in cells.values() for row in horizons.values()]
        self.assertEqual(len(rows),4)
        for row in rows:
            test = row['independence_falsification']
            self.assertEqual((test['family_size'],test['familywise_alpha']),(len(rows),.05))
            self.assertAlmostEqual(test['bound'],NormalDist().inv_cdf(1-.05/len(rows))/test['adjacent_pairs']**.5)

    def test_lag_one_falsification_pairs_only_adjacent_blocks_of_the_same_window(self):
        # Windows at different levels (regimes) make the concatenated block series look serially dependent;
        # that is between-window heterogeneity, not dependence between adjacent blocks. A gap never pairs the
        # blocks around it.
        windows,plan,_ = campaign()
        for level,w in zip((5.,-5.,0.),windows):
            w['channel']['markouts'] = [row for row in w['channel']['markouts']
                                        if not 30 <= row['fill_time']-w['start_ns']/1e9 < 40]  # empty block 3
            for row in w['channel']['markouts']: row['post_fill_bps'] = level
        stats = evaluate_campaign(windows,plan)['dimensions']['statistical_sufficiency']['by_side_and_horizon']['BID']['1.0']
        test = stats['independence_falsification']
        self.assertEqual(stats['populated_blocks'],3*8)  # blocks 0-8 per window, block 3 empty
        self.assertEqual(test['adjacent_pairs'],3*6)  # (0,1),(1,2),(4,5),(5,6),(6,7),(7,8) per window
        self.assertGreater(stats['lag_one_block_correlation'],test['bound'])  # concatenated series: spurious
        self.assertIsNone(test['statistic'])  # no within-window variation at all
        self.assertFalse(test['contradicted'])

    def test_negative_or_absent_dependence_signal_does_not_block_the_fixed_design(self):
        windows,plan,_ = campaign()  # alternating -1/0/1 block medians: negative lag-1
        stats = evaluate_campaign(windows,plan)['dimensions']['statistical_sufficiency']['by_side_and_horizon']['BID']['1.0']
        self.assertFalse(stats['independence_falsification']['contradicted'])

    def test_windows_scored_under_different_selector_configurations_are_an_invalid_campaign(self):
        windows,plan,_ = campaign()
        windows[0]['v1_selector']['gate_results']['coverage_ratio']['threshold'] = .1
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'CAMPAIGN_INVALID')
        windows,plan,_ = campaign()
        for i,w in enumerate(windows): w['selector_config_sha256'] = str(i)*64
        result = evaluate_campaign(windows,plan)
        self.assertIn('V1_SELECTOR_CONFIGURATION_DIFFERS_ACROSS_WINDOWS',result['reason_classes']['design'])

    def test_a_candidate_cannot_rest_on_vacuous_property_gates(self):
        config = SelectorConfig(1.,.8,0.,0.,0.,1000.,1.,3)
        vacuous = asdict(select_pairs([profile('X/USDT')],config)[0])
        windows,plan,_ = campaign()
        for w in windows: w['v1_selector'] = copy.deepcopy(vacuous)
        result = evaluate_campaign(windows,plan)
        self.assertEqual(result['state'],'NOT_ASSESSABLE')
        self.assertEqual(result['dimensions']['market_opportunity_research']['v1_vacuous_property_gates'],
                         ['spread_mean_bps','spread_persistence_ratio','two_sided_depth_persistence'])
        self.assertTrue(any(r.startswith('CANDIDATE_WOULD_REST_ON_VACUOUS') for r in result['reason_classes']['assumption']))

    def test_an_observed_property_failure_is_still_unsuitable_with_other_gates_vacuous(self):
        config = SelectorConfig(1.,.8,50.,0.,0.,1000.,1.,3)
        failing = asdict(select_pairs([profile('X/USDT')],config)[0])
        self.assertEqual(failing['gate_results']['spread_mean_bps']['status'],'FAIL')
        windows,plan,_ = campaign()
        for w in windows: w['v1_selector'] = copy.deepcopy(failing)
        self.assertEqual(evaluate_campaign(windows,plan)['state'],'OBSERVED_UNSUITABLE')

    def test_window_end_censoring_is_not_missing_outcome(self):
        windows,plan,_ = campaign()
        for w in windows:
            end = w['end_ns']/1e9
            w['channel']['markouts'] += [dict(side=s,horizon_seconds=h,fill_time=end-.5,post_fill_bps=None,gross_bps=None,
                                              lag_ms=None,horizon_within_window=False)
                                         for s in ('BID','ASK') for h in (1.,5.) for _ in range(30)]
        result = evaluate_campaign(windows,plan)
        row = result['dimensions']['statistical_sufficiency']['by_side_and_horizon']['BID']['5.0']
        self.assertEqual((row['missing_ratio'],row['censored_by_window_end']),(0.,90))
        self.assertEqual(result['state'],'RESEARCH_CANDIDATE')
        windows[0]['channel']['markouts'][-1]['post_fill_bps'] = 1.  # a censored horizon cannot carry a value
        with self.assertRaisesRegex(ValueError,'future horizon crosses window'):
            evaluate_campaign(windows,plan)

    def test_v1_admission_provenance_is_reported_per_window(self):
        windows,plan,_ = campaign()
        windows[0]['v1_admission'] = 'RESEARCH_QUOTES_ONLY'
        provenance = evaluate_campaign(windows,plan)['v1_provenance']
        self.assertEqual([p['admission'] for p in provenance],['RESEARCH_QUOTES_ONLY','NATIVE_WARMUP','NATIVE_WARMUP'])


if __name__ == '__main__':
    unittest.main()
