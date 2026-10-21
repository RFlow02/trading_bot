"""Bounded streaming semantics, exact batch differential, and incomplete files."""
import json,tempfile,unittest,random
from pathlib import Path
from dataclasses import replace,asdict
from common.temporal_config import TemporalConfig
from common.temporal_engine import TemporalObservationEngine
from common.temporal_stream import process_observations
from common.research_encoding import digest,encoded
from research.research_files.temporal_disk_index import TemporalDiskIndex
from research.research_files.temporal_stream_io import stream_evidence,verify_stream,StreamResources
from research.research_tests.test_temporal_engine import quote,reference,health,config
from research.research_tests import test_temporal_engine as fixtures


class StreamTests(unittest.TestCase):
    def compare(self,events,c=None,end=1000):
        c=c or config();batch=TemporalObservationEngine(c).run(events,start_ns=0,end_ns=end)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'evidence.jsonl';footer=stream_evidence(iter(events),path,config=c,start_ns=0,end_ns=end)
            verified=verify_stream(path);self.assertEqual(verified['observations'],len(batch['results']))
            records=[json.loads(line) for line in path.read_text().splitlines()]
        rows=[r['value'] for r in records if r['type']=='OBSERVATION']
        key=lambda r:(r['venue'],r['instrument'],r['channel'],r['reference_id'],r['horizon_ns'])
        self.assertEqual(sorted(rows,key=key),sorted(batch['results'],key=key))
        self.assertEqual({r['id']:r['value'] for r in records if r['type']=='POLICY'},batch['policies'])
        for name in ('clock_domain','input_event_count','normalized_input_sha256','counts'):self.assertEqual(footer['summary'][name],batch[name])

    def test_exact_target_boundary_and_missing_after_lag_budget(self):
        for future in (200,250,251,500):self.compare([quote(0),reference(100),quote(future)])
        self.compare([quote(0),reference(100)])

    def test_gaps_disconnect_reconnect_and_window_censor(self):
        self.compare([quote(0),reference(100),health(150),quote(200),reference(250),quote(350),reference(950),quote(1100)])
        self.compare([quote(0),health(50,'DISCONNECTED'),reference(100),quote(200),health(300,'CONNECTED'),quote(400),reference(450),quote(550)])

    def test_delayed_availability_and_duplicates(self):
        q=quote(0)
        self.compare([q,replace(q,received_ns=20),quote(50,processing=150),reference(100,processing=160),quote(200,processing=210)])

    def test_three_estimands_and_causal_policy_table_are_identical(self):
        for mode in ('FIXED_HORIZON','FIRST_OBSERVED_AFTER_HORIZON','ADAPTIVE_TOLERANCE'):
            c=replace(config(),estimand=mode,cadence=fixtures.AdaptiveTests().cadence(),horizons_ns=(1,100,500))
            self.compare([quote(0),quote(100),quote(200),quote(300),reference(350),quote(450),quote(700),quote(900)],c)

    def test_exact_prefix_availability_with_out_of_order_trade_source(self):
        c=replace(config(),clock_tolerance_ns=1000)
        self.compare([quote(0),quote(50),reference(100,source=1000000000020),quote(200)],c)
        self.compare([quote(0),quote(50,processing=150),reference(100,processing=160),quote(200,processing=210)],c)

    def test_multiple_streams_and_no_events(self):
        self.compare([])
        self.compare([quote(0),quote(0,instrument='OTHER'),reference(100),reference(100,instrument='OTHER'),quote(200),quote(200,instrument='OTHER')])

    def test_randomized_differential_40_streams_multihorizon(self):
        rng=random.Random(99103)
        for _ in range(40):
            events=[quote(0)]
            for t in sorted(rng.sample(range(1,2000),60)):
                events.append(quote(t,bid=99+t/1000,ask=101+t/1000) if rng.random()<.6 else reference(t))
            self.compare(events,replace(config(),horizons_ns=(1,37,101,999)),end=2000)

    def test_partial_or_changed_stream_refused_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'out.jsonl'
            stream_evidence([quote(0),reference(100),quote(200)],path,config=config(),start_ns=0,end_ns=1000)
            with self.assertRaises(FileExistsError):stream_evidence([],path,config=config(),start_ns=0,end_ns=1000)
            raw=path.read_bytes();path.write_bytes(raw.rsplit(b'\n',2)[0]+b'\n')
            with self.assertRaises(ValueError):verify_stream(path)
            path.write_bytes(raw.replace(b'OBSERVATION',b'OBSERVATIoN',1))
            with self.assertRaises(ValueError):verify_stream(path)

    def test_budget_failure_leaves_no_valid_completion_and_cleans_ephemeral_index(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);path=root/'out.jsonl'
            with self.assertRaisesRegex(ValueError,'BYTE_BUDGET'):
                stream_evidence([quote(0),reference(100),quote(200)],path,config=replace(config(),max_output_bytes=1000),start_ns=0,end_ns=1000,temporary_parent=root)
            with self.assertRaises(ValueError):verify_stream(path)
            self.assertEqual(list(root.glob('stark_temporal_index_*')),[])

    def test_existing_disk_index_never_overwritten_and_resource_schema_strict(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'index';p.write_bytes(b'USER_DATA')
            with self.assertRaises(FileExistsError):TemporalDiskIndex(p)
            self.assertEqual(p.read_bytes(),b'USER_DATA')
        for kwargs in ({'query_batch':0},{'sqlite_cache_kib':True},{'schema':'UNKNOWN'}):
            with self.assertRaises(ValueError):StreamResources(**kwargs)

    def test_unknown_completion_schema_is_not_a_completed_report(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'out.jsonl';stream_evidence([],path,config=config(),start_ns=0,end_ns=1000)
            rows=[json.loads(line) for line in path.read_text().splitlines()]
            rows[-1]['schema']='UNKNOWN_COMPLETION'
            path.write_bytes(b''.join(encoded(row) for row in rows))
            with self.assertRaises(ValueError):verify_stream(path)


if __name__=='__main__':unittest.main()
