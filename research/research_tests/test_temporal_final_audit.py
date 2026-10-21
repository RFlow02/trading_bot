"""Adversarial audit independent from the implementation's indexed matching."""
import copy,random,unittest
from dataclasses import replace
from common.temporal_config import CadenceConfig,TemporalConfig
from common.temporal_cadence import CadenceEstimator
from common.temporal_engine import TemporalObservationEngine as Engine
from research.research_tests.test_temporal_engine import quote,reference,config


class FinalAuditTests(unittest.TestCase):
    def test_cadence_availability_rollback_rejected(self):
        e=CadenceEstimator();e.observe(0,known_at_ns=100)
        with self.assertRaisesRegex(ValueError,'AVAILABILITY'):e.observe(1,known_at_ns=50)

    def test_silence_resets_latency_history_as_well_as_intervals(self):
        c=CadenceConfig();e=CadenceEstimator(c)
        e.observe(0,source_delay_ns=123)
        e.observe(c.max_silence_ns+1,source_delay_ns=456)
        self.assertEqual(e.snapshot(c.max_silence_ns+1)['source_delay_samples_ns'],[456])

    def test_huge_integer_price_is_typed_rejection(self):
        with self.assertRaises(ValueError):quote(0,bid=10**1000,ask=10**1001)

    def test_reference_duplicate_is_not_a_second_sample(self):
        r=reference(100)
        report=Engine(config()).run([quote(0),r,replace(r,received_ns=101,received_wall_ns=1000000000101),quote(200)],start_ns=0,end_ns=1000)
        self.assertEqual(len(report['results']),1);self.assertEqual(report['counts']['DUPLICATE'],1)

    def test_later_processing_than_window_end_cannot_supply_outcome(self):
        report=Engine(config()).run([quote(0),reference(100),quote(200,processing=1001)],start_ns=0,end_ns=1000)
        self.assertEqual(report['results'][0]['reason'],'NO_FUTURE_OBSERVATION')

    def test_subnormal_price_cannot_emit_nan_or_infinite_statistic(self):
        row=replace(reference(100),price=5e-324)
        report=Engine(config()).run([quote(0),row,quote(200)],start_ns=0,end_ns=1000)
        self.assertEqual(report['results'][0]['reason'],'NUMERIC_RANGE_NOT_REPRESENTABLE')

    def test_receive_age_mode_and_non_strict_source_are_explicit(self):
        c=replace(config(),entry_age_clock='RECEIVE',strict_source_before=False)
        q=replace(quote(0,source=1000000000100),received_wall_ns=1000000000100)
        report=Engine(c).run([q,reference(100),quote(200)],start_ns=0,end_ns=1000)
        self.assertEqual(report['results'][0]['entry_age_ns'],100)

    def test_stream_budget_crossed_book_and_clock_divergence(self):
        with self.assertRaises(ValueError):quote(0,bid=102,ask=101)
        with self.assertRaisesRegex(ValueError,'STREAM_BUDGET'):
            Engine(replace(config(),max_streams=1)).run([quote(0),quote(0,instrument='OTHER')],start_ns=0,end_ns=1000)
        future=replace(quote(200),source_ns=2000000000200)
        report=Engine(config()).run([quote(0),reference(100),future],start_ns=0,end_ns=1000)
        self.assertEqual(report['counts']['SOURCE_NOT_FRESH'],1)

    def test_fixed_index_matches_independent_linear_oracle_on_250_irregular_streams(self):
        rng=random.Random(27271)
        for _ in range(250):
            times=sorted(rng.sample(range(1,5000),50));events=[]
            for i,t in enumerate(times):
                events.append(quote(t,bid=99+i/10,ask=101+i/10) if rng.random()<.65 else reference(t))
            c=replace(config(),horizons_ns=(1,101,1001),entry_max_age_ns=300,future_max_lag_ns=200)
            result=Engine(c).run(events,start_ns=0,end_ns=5000)['results'];expected=[]
            for i,r in enumerate(events):
                if r.kind!='REFERENCE':continue
                prior=[q for q in events[:i] if q.kind=='QUOTE' and q.source_ns<r.source_ns and r.source_ns-q.source_ns<=300]
                for horizon in c.horizons_ns:
                    target=r.received_ns+horizon
                    future=next((q for q in events if q.kind=='QUOTE' and q.received_ns>=target),None)
                    state=('CENSORED' if target>5000 else 'MISSING' if future is None or future.received_ns-target>200 or not prior else 'VALID')
                    expected.append((state,None if future is None or target>5000 else future.received_ns-target,
                        None if not prior else prior[-1].received_ns))
            actual=[(r['status'],r['lag_ns'],None if r['entry'] is None else r['entry']['received_ns']) for r in result]
            self.assertEqual(actual,expected)


if __name__=='__main__':unittest.main()
