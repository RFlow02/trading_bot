import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import AsyncMock

from market_data.market_tests.test_book_adoption import A
from research.research_files.research_recording import ResearchRecording, encoded
from research.research_files.research_evidence import build, load_recording, replay_symbol
from research.research_v2_fixture import record_fixture
from research.run_pair_selection import parser, validate_arguments


def rewrite(directory, change):
    directory = Path(directory)
    rows = [json.loads(x) for x in (directory/'events.jsonl').read_bytes().splitlines()]
    change(rows)
    raw = b''.join(encoded(row) for row in rows)
    (directory/'events.jsonl').write_bytes(raw)
    manifest = json.loads((directory/'manifest.json').read_bytes())
    manifest['event_sha256'] = hashlib.sha256(raw).hexdigest()
    manifest['event_bytes'] = len(raw)
    (directory/'manifest.json').write_bytes(encoded(manifest))


class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)/'recording'
        self.report = await record_fixture(self.root)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_same_input_replays_byte_identically_and_reconciles_native_buffers(self):
        a, b = build(self.root,acquisition=self.report), build(self.root,acquisition=self.report)
        self.assertEqual(encoded(a),encoded(b))
        self.assertEqual(a['observed_reconciliation']['status'],'EXACT_NATIVE_BUFFERS_AND_MARKOUTS')
        self.assertEqual(a['observed_reconciliation']['profile_selector_recomputation'],'EXACT_NATIVE_PROFILES_AND_SELECTOR')
        self.assertEqual(set(a['schedules']),{'OBSERVED','500MS','200MS'})
        self.assertGreater(len(a['schedules']['200MS'][0]['samples']),len(a['schedules']['500MS'][0]['samples']))
        self.assertFalse(a['operational_use'])

    async def test_future_mutations_cannot_change_earlier_reconstructed_states(self):
        _,_,events,_ = load_recording(self.root)
        start,end = 2_000_000_000,8_000_000_000
        deadline = 4_000_000_000
        a = replay_symbol(events,A,start,end,[deadline])
        prefix = [r for r in events if r.timing.local_received_monotonic_ns <= deadline]
        b = replay_symbol(prefix,A,start,end,[deadline])
        self.assertEqual(a['samples'],b['samples'])
        self.assertTrue(all(r['ticker_source_ns'] <= r['monotonic_ns'] for r in a['samples']))

    async def test_bisected_first_match_equals_native_scan_and_is_known_only_after_target(self):
        from pair_selection.selector_files.pair_metrics_updated import markout_curve
        from replay.replay_files.raw_market_models import RawRecordType as K
        manifest,checkpoints,events,_ = load_recording(self.root)
        result = build(self.root)
        start,end = result['parameters']['window_monotonic_ns']
        mids = [(r.timing.local_received_monotonic_ns/1e9,
                 r.payload.best_bid+(r.payload.best_ask-r.payload.best_bid)/2)
                for r in events if r.record_type is K.MARKET_TICKER
                and start<=r.timing.local_received_monotonic_ns<=end]
        trades = {r.timing.local_received_monotonic_ns/1e9:r for r in events if r.record_type is K.MARKET_TRADE}
        for row in result['schedules']['OBSERVED'][0]['markouts']:
            trade = trades[row['fill_time']]
            expected = markout_curve(row['fill_time'],trade.payload.price,row['side'],mids,
                                    [row['horizon_seconds']],.25).get(row['horizon_seconds'])
            self.assertEqual(row['gross_bps'],expected)
            if row['gross_bps'] is not None:
                self.assertGreaterEqual(row['known_at_monotonic_ns']/1e9,row['fill_time']+row['horizon_seconds'])

    async def test_hash_tampering_truncation_and_open_manifest_are_rejected(self):
        p = self.root/'events.jsonl'
        p.write_bytes(p.read_bytes()[:-1])
        with self.assertRaises(ValueError): build(self.root)

    async def test_relinked_nonce_backwards_or_lineage_change_is_still_invalid(self):
        rewrite(self.root,lambda rows: next(r for r in reversed(rows) if r['record_type']=='MARKET_BOOK')['payload'].update(nonce=1))
        with self.assertRaisesRegex(ValueError,'nonce'): build(self.root)

    async def test_generation_contamination_is_rejected_even_with_valid_hash(self):
        rewrite(self.root,lambda rows: next(r for r in rows if r['record_type']=='MARKET_TICKER').update(stream_generation=2))
        with self.assertRaisesRegex(ValueError,'generation'): build(self.root)

    async def test_nonmonotonic_source_clock_is_not_sorted_or_repaired(self):
        rewrite(self.root,lambda rows: next(r for r in reversed(rows) if r['record_type']=='MARKET_TICKER')['timing'].update(exchange_timestamp_ms=0))
        with self.assertRaisesRegex(ValueError,'source clock'): build(self.root)

    async def test_receipt_clock_rollback_invalidates_the_window(self):
        rewrite(self.root,lambda rows: next(r for r in reversed(rows) if r['record_type']=='MARKET_TICKER')['timing'].update(local_received_monotonic_ns=1))
        with self.assertRaises(ValueError): build(self.root)

    async def test_incomplete_end_marker_cannot_be_promoted_by_complete_manifest(self):
        rewrite(self.root,lambda rows: rows[-1]['payload'].update(complete=False))
        with self.assertRaisesRegex(ValueError,'incomplete'): build(self.root)

    async def test_missing_interval_or_invalid_lifecycle_cannot_be_filled(self):
        rewrite(self.root,lambda rows: next(r for r in rows if r['record_type']=='STREAM_EVENT')['payload'].update(book_validity='FAIL_STOP'))
        with self.assertRaises(ValueError): build(self.root)

    async def test_missing_native_report_is_explicit_unavailable_reconciliation(self):
        result = build(self.root)
        self.assertEqual(result['observed_reconciliation']['status'],'UNAVAILABLE')
        self.assertIn('UNAVAILABLE',result['schedules']['200MS'][0]['v1_grid_reconciliation'])

    async def test_native_evidence_or_checkpoint_disagreement_cannot_be_accepted(self):
        report = copy.deepcopy(self.report)
        report['targeted_research']['sample_evidence'][A]['observation_buffer']['mid_samples'][0] = [0,999]
        with self.assertRaisesRegex(ValueError,'digest'): build(self.root,acquisition=report)

    async def test_relinked_causal_entry_mid_cannot_disagree_with_recorded_tickers(self):
        path = self.root/'checkpoints.json'
        data = json.loads(path.read_bytes())
        row = next(r for r in data['checkpoints'] if r['pending_trade_events'])
        row['pending_trade_events'][0][-1] = 999.
        raw = encoded(data)
        path.write_bytes(raw)
        manifest = json.loads((self.root/'manifest.json').read_bytes())
        manifest['checkpoint_sha256'] = hashlib.sha256(raw).hexdigest()
        (self.root/'manifest.json').write_bytes(encoded(manifest))
        with self.assertRaisesRegex(ValueError,'causal entry mid'): build(self.root)

    async def test_conflicting_trade_id_is_invalid_even_if_hashes_are_relinked(self):
        rewrite(self.root,lambda rows: next(r for r in reversed(rows) if r['record_type']=='MARKET_TRADE')['payload'].update(public_trade_id='0'))
        with self.assertRaisesRegex(ValueError,'conflicting'): build(self.root)

    async def test_windows_cannot_extend_into_unrecorded_intervals(self):
        with self.assertRaisesRegex(ValueError,'outside'): build(self.root,window=(0,100_000_000_000))

    async def test_duplicate_snapshots_or_trades_do_not_inflate_information(self):
        duplicate = Path(self.temp.name)/'duplicate'
        await record_fixture(duplicate,duplicate=True)
        a, b = build(self.root),build(duplicate)
        self.assertGreater(b['duplicates']['duplicate_books'],0)
        self.assertGreater(b['duplicates']['duplicate_trades'],0)
        for name in ('500MS','200MS'):
            self.assertEqual(a['schedules'][name],b['schedules'][name])

    async def test_writer_budget_failure_is_explicit_and_never_complete(self):
        folder = Path(self.temp.name)/'tiny'
        result = await record_fixture(folder,max_bytes=4096)
        self.assertEqual(result['research_recording']['status'],'UNAVAILABLE')
        self.assertLessEqual((folder/'events.jsonl').stat().st_size,4096)
        with self.assertRaisesRegex(ValueError,'not COMPLETE'): build(folder)


class RecordingTests(unittest.TestCase):
    def test_dataset_path_must_be_external_and_fresh_and_targeted(self):
        args = parser().parse_args(['--selector-config','unused','--record-market-events','new'])
        with self.assertRaises(ValueError): validate_arguments(args)
        args.target_symbols = ['X/USDT']
        with self.assertRaisesRegex(ValueError,'outside'): validate_arguments(args)

    def test_recorder_hook_failure_is_contained_and_counted(self):
        from market_data.market_files.book_integrity import BookSupervisor
        with tempfile.TemporaryDirectory() as temp:
            recorder = ResearchRecording(Path(temp)/'events',['X/USDT'],BookSupervisor())
            with patch.object(recorder,'_record_market',side_effect=OSError('injected')):
                self.assertFalse(recorder.record_ticker('X/USDT',1,{},1,1))
            self.assertTrue(recorder.hook_errors)
            self.assertIn('hook failure',' '.join(recorder._incomplete_reasons))

    def test_lifecycle_recorder_failure_cannot_interrupt_native_supervisor(self):
        from market_data.market_files.book_integrity import BookSupervisor, BookValidity
        with tempfile.TemporaryDirectory() as temp:
            supervisor = BookSupervisor()
            recorder = ResearchRecording(Path(temp)/'events',['X/USDT'],supervisor)
            recorder._generations['X/USDT'] = 1
            recorder._active.add(('X/USDT',1))
            with patch.object(recorder,'_can_enqueue',side_effect=OSError('injected lifecycle failure')):
                supervisor.transition('X/USDT',BookValidity.VALIDATING)
            self.assertEqual(supervisor.books['X/USDT'].state,BookValidity.VALIDATING)
            self.assertTrue(recorder.hook_errors)


class RunnerRecordingTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_and_finalizer_failures_preserve_native_outcomes_and_cleanup(self):
        from research import run_pair_selection as runner
        from research.research_tests.test_targeted_research import exchange_fixture, SYMBOLS
        from research.research_tests.test_pair_selection_runner import EXAMPLE, profile
        from research.research_files import research_recording
        with tempfile.TemporaryDirectory() as folder:
            config,evidence = runner.load_selector_config(EXAMPLE)
            for kind in ('setup','finish'):
                args = runner.parser().parse_args(['--selector-config',str(EXAMPLE),'--target-symbols',*SYMBOLS,
                    '--record-market-events',str(Path(folder)/kind),'--output',str(Path(folder)/(kind+'.json'))])
                e = exchange_fixture()
                async def observe(exchange,symbols,diagnostics,**kwargs):
                    self.assertIn('research_observation',kwargs)
                    for s in symbols: diagnostics[s] = dict(status='PROFILE_BUILT')
                    return [profile(s) for s in symbols]
                fault = patch.object(research_recording,'ResearchRecording',side_effect=OSError('setup fault')) if kind == 'setup' else \
                        patch.object(research_recording.ResearchRecording,'finish',AsyncMock(side_effect=OSError('finish fault')))
                with fault,patch.object(runner,'observe_pair_profiles',AsyncMock(side_effect=observe)):
                    result = await runner.run_selection(args,config,evidence,[],exchange=e)
                self.assertEqual(result['metadata']['status'],'COMPLETE')
                self.assertEqual(result['research_recording']['status'],'UNAVAILABLE')
                self.assertEqual(e.calls[-1],'close')
                self.assertEqual(len(result['profiles']),2)
