"""Venue-neutral deterministic contracts, exact boundaries and causal adaptation."""
import copy,json,random,unittest
from dataclasses import replace,FrozenInstanceError
from common.temporal_config import TemporalConfig,CadenceConfig,StatisticsConfig,ConfigurationBinding,MAX_NS
from common.temporal_engine import ObservationEvent as Event,TemporalObservationEngine as Engine
from common.temporal_cadence import CadenceEstimator
from common.research_encoding import digest


def quote(ns,*,source=None,bid=99.,ask=101.,identity=None,processing=None,channel='TOP',venue='VENUE',instrument='TOKEN'):
    return Event(venue,instrument,channel,identity or 'q'+str(ns),'QUOTE',ns,'CLOCK',
        1000000000000+ns if source is None else source,1000000000000+ns,processing,bid,ask)


def reference(ns,*,source=None,identity=None,processing=None,channel='TOP',venue='VENUE',instrument='TOKEN'):
    return Event(venue,instrument,channel,identity or 'r'+str(ns),'REFERENCE',ns,'CLOCK',
        1000000000000+ns if source is None else source,1000000000000+ns,processing,price=100.,side='BID')


def health(ns,kind='GAP'):
    return Event('VENUE','TOKEN','TOP','health'+str(ns),kind,ns,'CLOCK')


def config(**kwargs):
    return replace(TemporalConfig(),horizons_ns=(100,),entry_max_age_ns=1000,future_max_lag_ns=50,**kwargs)


class ConfigurationTests(unittest.TestCase):
    def test_payload_roundtrip_hash_and_immutable_nested_fields(self):
        c=TemporalConfig();p=c.payload();self.assertEqual(TemporalConfig.from_payload(p),c)
        self.assertEqual(TemporalConfig.from_payload(p).sha256,c.sha256)
        p['cadence']['window']=1;p['horizons_ns'].append(999)
        self.assertEqual(c.cadence.window,64);self.assertEqual(len(c.horizons_ns),2)
        with self.assertRaises(FrozenInstanceError):c.entry_max_age_ns=1

    def test_unknown_schema_unknown_fields_bool_durations_and_unordered_horizons_rejected(self):
        for change in ({'schema':'NEXT'},{'surprise':1},{'horizons_ns':[True]},{'horizons_ns':[2,1]},
                       {'horizons_ns':[1,1]},{'horizons_ns':[0]},{'entry_max_age_ns':True},{'max_results':-1}):
            payload=TemporalConfig().payload();payload.update(change)
            with self.assertRaises(ValueError):TemporalConfig.from_payload(payload)

    def test_overrides_are_explicit_hashed_and_cannot_override_risk(self):
        old=TemporalConfig();new=TemporalConfig.from_payload(old.payload(),overrides={'future_max_lag_ns':500000000})
        self.assertNotEqual(old.sha256,new.sha256);self.assertTrue(new.declared_overrides)
        with self.assertRaises(ValueError):TemporalConfig.from_payload(old.payload(),overrides={'risk':{'stale':100000}})

    def test_domain_hashes_bind_venue_instrument_and_cannot_mutate_operational_config(self):
        b=ConfigurationBinding(TemporalConfig(),'VENUE',('TOKEN',),*(['a'*64]*4))
        self.assertNotEqual(b.sha256,replace(b,venue='OTHER').sha256)
        self.assertNotEqual(b.sha256,replace(b,risk_sha256='b'*64).sha256)
        p=b.payload();p['research']['entry_max_age_ns']=0
        self.assertEqual(b.research.entry_max_age_ns,250000000)

    def test_invalid_adaptive_limits_warmup_and_statistics_rejected(self):
        for changes in ({'warmup':1},{'window':4,'warmup':4},{'max_lag_ns':1},{'quantile_den':0},{'regime_samples':1}):
            with self.assertRaises(ValueError):CadenceConfig(**changes)
        with self.assertRaises(ValueError):StatisticsConfig(lag_bands_ns=(2,1))


class FixedEngineTests(unittest.TestCase):
    def run_events(self,events,**kwargs):return Engine(config()).run(events,start_ns=0,end_ns=kwargs.get('end',1000))

    def test_exact_target_and_lag_boundary_in_integer_nanoseconds(self):
        events=[quote(0),reference(100),quote(250,bid=100,ask=102)]
        result=self.run_events(events)['results'][0]
        self.assertEqual(result['status'],'VALID');self.assertEqual(result['lag_ns'],50)
        self.assertEqual(result['actual_horizon_ns'],150);self.assertEqual(result['post_fill_bps'],100.)
        result=self.run_events([quote(0),reference(100),quote(251)])['results'][0]
        self.assertEqual(result['status'],'MISSING');self.assertEqual(result['lag_ns'],51)

    def test_no_future_observation_is_missing_not_censored(self):
        result=self.run_events([quote(0),reference(100)])['results'][0]
        self.assertEqual((result['status'],result['reason']),('MISSING','NO_FUTURE_OBSERVATION'))

    def test_target_after_window_is_censored_even_if_a_suffix_quote_exists(self):
        result=self.run_events([quote(0),reference(950),quote(1100)])['results'][0]
        self.assertEqual(result['status'],'CENSORED');self.assertIsNone(result['observation'])

    def test_target_exactly_at_window_end_can_be_observed(self):
        result=self.run_events([quote(0),reference(900),quote(1000)])['results'][0]
        self.assertEqual(result['status'],'VALID')

    def test_horizons_are_arbitrary_subsecond_and_multiminute(self):
        c=replace(TemporalConfig(),horizons_ns=(250000001,300000000001),entry_max_age_ns=100)
        r=Engine(c).run([quote(0),reference(1),quote(250000002),quote(300000000002)],start_ns=0,end_ns=400000000000)
        self.assertEqual([x['lag_ns'] for x in r['results']],[0,0]);self.assertTrue(all(x['status']=='VALID' for x in r['results']))

    def test_same_source_or_future_source_cannot_be_entry(self):
        for source in (1000000000100,1000000000200):
            result=self.run_events([quote(0,source=source),reference(100),quote(200)])['results'][0]
            self.assertEqual(result['reason'],'NO_CAUSAL_ENTRY_WITHIN_DECLARED_AGE')

    def test_entry_received_after_reference_is_never_used(self):
        result=self.run_events([reference(100),quote(110),quote(200)])['results'][0]
        self.assertIsNone(result['entry']);self.assertIsNone(result['post_fill_bps'])

    def test_processing_after_reference_receipt_cannot_repair_entry(self):
        result=self.run_events([quote(0,processing=150),reference(100,processing=160),quote(200,processing=210)])['results'][0]
        self.assertIsNone(result['entry'])

    def test_older_causally_available_quote_is_selected_before_delayed_processing_quote(self):
        events=[quote(0),quote(50,processing=150),reference(100,processing=160),quote(200,processing=210)]
        result=self.run_events(events)['results'][0]
        self.assertEqual(result['entry']['received_ns'],0)

    def test_gap_prevents_future_join_and_requires_new_entry(self):
        r=self.run_events([quote(0),reference(100),health(150),quote(200)])
        self.assertEqual(r['results'][0]['reason'],'GAP_INVALIDATED_JOIN')

    def test_disconnection_is_not_silence_and_reference_is_preserved(self):
        r=self.run_events([quote(0),health(50,'DISCONNECTED'),reference(100),quote(200),health(300,'CONNECTED'),quote(400)])
        self.assertEqual(r['results'][0]['reason'],'STREAM_DISCONNECTED')
        self.assertEqual(r['counts']['REFERENCES'],1)

    def test_duplicate_quote_does_not_refresh_entry_or_cadence(self):
        c=replace(config(),entry_max_age_ns=100)
        old=quote(0);duplicate=replace(old,received_ns=150,received_wall_ns=1000000000150)
        r=Engine(c).run([old,duplicate,reference(200),quote(300)],start_ns=0,end_ns=1000)
        self.assertIsNone(r['results'][0]['entry']);self.assertEqual(r['counts']['DUPLICATE'],1)

    def test_same_source_conflict_and_duplicate_identity_conflict_rejected(self):
        for row in (quote(50,source=1000000000000,bid=98),quote(50,bid=98,identity='q0')):
            with self.assertRaises(ValueError):self.run_events([quote(0),row])

    def test_source_rollback_is_counted_without_sorting(self):
        r=self.run_events([quote(0),quote(50,source=999999999999),reference(100),quote(200)])
        self.assertEqual(r['counts']['SOURCE_QUOTE_ROLLBACK'],1);self.assertEqual(r['results'][0]['entry']['received_ns'],0)

    def test_receive_processing_or_domain_rollback_rejected(self):
        for events in ([quote(50),quote(0)],[quote(0,processing=100),quote(50,processing=60)],
                       [quote(0),replace(reference(100),clock_domain='OTHER')]):
            with self.assertRaises(ValueError):self.run_events(events)

    def test_source_freshness_does_not_hide_reference(self):
        event=replace(reference(100),received_wall_ns=1000000000100+9000000000)
        result=self.run_events([quote(0),event,quote(200)])['results'][0]
        self.assertEqual(result['reason'],'SOURCE_NOT_FRESH')

    def test_first_observed_is_separate_from_fixed_estimand(self):
        events=[quote(0),reference(100),quote(500)]
        fixed=self.run_events(events)['results'][0]
        first=Engine(replace(config(),estimand='FIRST_OBSERVED_AFTER_HORIZON',first_observed_max_wait_ns=500)).run(events,start_ns=0,end_ns=1000)['results'][0]
        self.assertEqual(fixed['status'],'MISSING');self.assertEqual(first['status'],'VALID')
        self.assertEqual(first['lag_ns'],300);self.assertEqual(first['actual_horizon_ns'],400)

    def test_equal_endpoint_quotes_do_not_create_intermediate_observation(self):
        result=self.run_events([quote(0),reference(100),quote(500)])['results'][0]
        self.assertEqual(result['status'],'MISSING')

    def test_both_sides_and_multiple_instruments_remain_separate(self):
        events=[quote(0),quote(0,instrument='OTHER'),reference(100),replace(reference(100,instrument='OTHER'),side='ASK'),
            quote(200,bid=100,ask=102),quote(200,bid=98,ask=100,instrument='OTHER')]
        rows=self.run_events(events)['results'];self.assertEqual([x['gross_bps'] for x in rows],[100.,100.])

    def test_event_reference_result_stream_and_byte_budgets_are_enforced(self):
        events=[quote(0),reference(100),quote(200)]
        for changes in ({'max_events':2},{'max_results':1,'horizons_ns':(1,2)},{'max_output_bytes':10}):
            c=replace(config(),**changes)
            with self.assertRaises(ValueError):Engine(c).run(events,start_ns=0,end_ns=1000)

    def test_input_hash_accounts_for_receipt_timing_and_replay_is_deterministic(self):
        events=[quote(0),reference(100),quote(200)];one=self.run_events(events);two=self.run_events(events)
        self.assertEqual(digest(one),digest(two))
        changed=self.run_events([quote(0),reference(100),quote(201)])
        self.assertNotEqual(one['normalized_input_sha256'],changed['normalized_input_sha256'])

    def test_timestamp_overflow_is_explicit(self):
        c=replace(config(),source_freshness_ns=MAX_NS)
        event=replace(reference(1),received_ns=MAX_NS-10,source_ns=1,received_wall_ns=1)
        with self.assertRaisesRegex(ValueError,'OVERFLOW'):Engine(c).run([event],start_ns=0,end_ns=MAX_NS)


class AdaptiveTests(unittest.TestCase):
    def cadence(self):return CadenceConfig(window=16,warmup=2,stabilization=1,regime_samples=2,burst_ns=0,
        min_lag_ns=1,max_lag_ns=1000,min_entry_ns=1,max_entry_ns=1000,max_silence_ns=2000)

    def test_warmup_bounds_and_exact_cadence_parameters(self):
        e=CadenceEstimator(self.cadence());e.observe(0)
        self.assertEqual(e.snapshot(0)['status'],'INSUFFICIENT_CADENCE_HISTORY')
        for ns in (100,200,300):e.observe(ns)
        s=e.snapshot(350);self.assertEqual(s['future_max_lag_ns'],100);self.assertEqual(s['known_at_ns'],300)

    def test_large_integer_median_does_not_round_to_float(self):
        e=CadenceEstimator(replace(self.cadence(),max_lag_ns=10**17,max_entry_ns=10**17,max_silence_ns=10**18))
        e.observe(0)
        for ns in (2**54,2**55+1,3*2**54+1):e.observe(ns)
        self.assertTrue(e.snapshot(3*2**54+1)['median_ns'])

    def test_silence_never_implies_disconnected_or_widens_tolerance(self):
        e=CadenceEstimator(self.cadence())
        for ns in (0,100,200,300):e.observe(ns)
        self.assertEqual(e.snapshot(3000)['status'],'CADENCE_STALE_OBSERVATION_SILENCE')
        e.observe(3000);self.assertEqual(e.snapshot(3000)['status'],'INSUFFICIENT_CADENCE_HISTORY')

    def test_gap_reset_and_regime_change_are_fail_closed_until_stable(self):
        e=CadenceEstimator(self.cadence())
        for ns in range(0,1001,100):e.observe(ns)
        e.observe(1500);e.observe(2000)
        self.assertGreaterEqual(e.regimes,1);self.assertEqual(e.snapshot(2000)['status'],'INSUFFICIENT_CADENCE_HISTORY')
        e.reset();self.assertEqual(e.snapshot(2100)['observations'],0)

    def test_adaptive_policy_is_frozen_before_future_suffix(self):
        c=replace(config(),estimand='ADAPTIVE_TOLERANCE',cadence=self.cadence())
        prefix=[quote(0),quote(100),quote(200),quote(300),reference(350)]
        a=Engine(c).run(prefix+[quote(450)],start_ns=0,end_ns=1000)
        b=Engine(c).run(prefix+[quote(700),quote(800),quote(900)],start_ns=0,end_ns=1000)
        x,y=a['results'][0],b['results'][0]
        self.assertEqual(x['policy_id'],y['policy_id']);self.assertEqual(x['effective_max_lag_ns'],100)
        self.assertEqual(a['policies'][x['policy_id']]['known_at_ns'],300)

    def test_delayed_processing_does_not_enter_adaptive_history_before_reference(self):
        c=replace(config(),estimand='ADAPTIVE_TOLERANCE',cadence=self.cadence())
        events=[quote(0),quote(100),quote(200),quote(300,processing=500),reference(350,processing=600),quote(700,processing=800)]
        r=Engine(c).run(events,start_ns=0,end_ns=1000);policy=r['policies'][r['results'][0]['policy_id']]
        self.assertEqual(policy['observations'],2);self.assertLessEqual(policy['known_at_ns'],350)
        self.assertEqual(r['results'][0]['status'],'UNAVAILABLE')

    def test_random_future_changes_never_modify_past_policy(self):
        rng=random.Random(772);c=replace(config(),estimand='ADAPTIVE_TOLERANCE',cadence=self.cadence())
        prefix=[quote(0),quote(100),quote(200),quote(300),reference(350)]
        ids=set()
        for _ in range(40):
            suffix=[quote(t) for t in sorted(rng.sample(range(400,990),6))]
            result=Engine(c).run(prefix+suffix,start_ns=0,end_ns=1000)['results'][0]
            ids.add((result['policy_id'],result['effective_max_lag_ns'],result['effective_entry_max_age_ns']))
        self.assertEqual(len(ids),1)


if __name__=='__main__':unittest.main()
