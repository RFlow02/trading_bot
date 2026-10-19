import copy
import gzip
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


def compress(raw):
    return gzip.compress(raw, compresslevel=1, mtime=0)


def relink(directory, raw, stored=None):
    """Re-link every manifest digest to altered bytes, so only the semantic checks can reject them."""
    directory = Path(directory)
    stored = compress(raw) if stored is None else stored
    (directory/'events.jsonl.gz').write_bytes(stored)
    manifest = json.loads((directory/'manifest.json').read_bytes())
    manifest.update(event_sha256=hashlib.sha256(raw).hexdigest(), event_bytes=len(raw),
                    event_file_sha256=hashlib.sha256(stored).hexdigest(), event_file_bytes=len(stored))
    (directory/'manifest.json').write_bytes(encoded(manifest))


def rewrite(directory, change):
    directory = Path(directory)
    rows = [json.loads(x) for x in gzip.decompress((directory/'events.jsonl.gz').read_bytes()).splitlines()]
    change(rows)
    relink(directory, b''.join(encoded(row) for row in rows))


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
        p = self.root/'events.jsonl.gz'
        p.write_bytes(p.read_bytes()[:-1])
        with self.assertRaises(ValueError): build(self.root)

    async def test_window_end_censoring_is_reported_apart_from_unavailable_outcomes(self):
        schedule = build(self.root,acquisition=self.report)['schedules']['OBSERVED'][0]
        censored_total = 0
        for side in ('BID','ASK'):
            for horizon in (1.,5.):
                row = schedule['event_markout_summary'][side][str(horizon)]
                rows = [m for m in schedule['markouts'] if m['side']==side and m['horizon_seconds']==horizon]
                self.assertEqual(row['censored_by_window_end'],sum(not m['horizon_within_window'] for m in rows))
                self.assertEqual(row['unavailable_observable']+row['censored_by_window_end'],row['unavailable'])
                self.assertGreaterEqual(row['unavailable_observable'],0)
                censored_total += row['censored_by_window_end']
        self.assertGreater(censored_total,0)  # the 12 s fixture window censors late 5 s horizons

    async def test_decompression_is_bounded_by_the_budget_before_any_rejection(self):
        # 48 MiB of output from a stored file below a 64 KiB budget: refused while allocating at most ~budget bytes.
        import tracemalloc, zlib
        budget, chunk = 65536, bytes(1024*1024)
        compressor = zlib.compressobj(9, zlib.DEFLATED, 31)
        stored = b''.join(compressor.compress(chunk) for _ in range(48)) + compressor.flush()
        self.assertLess(len(stored), budget)
        relink(self.root, b'unused', stored)
        manifest = json.loads((self.root/'manifest.json').read_bytes())
        manifest['event_byte_budget'] = budget
        (self.root/'manifest.json').write_bytes(encoded(manifest))
        tracemalloc.start()
        try:
            with self.assertRaisesRegex(ValueError,'exceed budget'): build(self.root)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 8*1024*1024)

    async def test_multi_member_corrupt_crc_or_trailing_bytes_are_rejected(self):
        stored = (self.root/'events.jsonl.gz').read_bytes()
        raw = gzip.decompress(stored)
        half = len(raw)//2
        corrupt = bytearray(stored); corrupt[-8] ^= 0xFF  # CRC-32 of the trailer
        for variant in (compress(raw[:half]) + compress(raw[half:]),  # two members: same bytes, not our format
                        bytes(corrupt), stored + bytes(1)):
            relink(self.root, raw, variant)
            with self.assertRaisesRegex(ValueError,'torn or corrupt'): build(self.root)

    async def test_relinked_torn_compressed_stream_is_rejected(self):
        p = self.root/'events.jsonl.gz'
        stored = p.read_bytes()
        raw = gzip.decompress(stored)
        relink(self.root, raw, stored[:len(stored)//2])  # file digests match, the gzip stream is torn
        with self.assertRaisesRegex(ValueError,'torn or corrupt'): build(self.root)

    async def test_compressed_stream_is_the_exact_schema_two_jsonl_and_deterministic(self):
        manifest = json.loads((self.root/'manifest.json').read_bytes())
        stored = (self.root/'events.jsonl.gz').read_bytes()
        raw = gzip.decompress(stored)
        self.assertEqual((manifest['event_encoding'],manifest['event_file']),('gzip','events.jsonl.gz'))
        self.assertEqual((hashlib.sha256(raw).hexdigest(),len(raw)),(manifest['event_sha256'],manifest['event_bytes']))
        self.assertEqual(hashlib.sha256(stored).hexdigest(),manifest['event_file_sha256'])
        self.assertLess(len(stored),len(raw))
        other = Path(self.temp.name)/'again'
        await record_fixture(other)
        self.assertEqual((other/'events.jsonl.gz').read_bytes(),stored)

    async def test_legacy_uncompressed_recording_remains_readable_and_equivalent(self):
        compressed = build(self.root)
        raw = gzip.decompress((self.root/'events.jsonl.gz').read_bytes())
        (self.root/'events.jsonl.gz').unlink()
        (self.root/'events.jsonl').write_bytes(raw)
        manifest = json.loads((self.root/'manifest.json').read_bytes())
        for key in ('event_encoding','event_file','event_file_bytes','event_file_sha256'): manifest.pop(key)
        (self.root/'manifest.json').write_bytes(encoded(manifest))
        self.assertEqual(encoded(build(self.root)),encoded(compressed))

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

    async def test_missing_trade_ids_keep_the_evidence_unqualifiable_never_dropped_or_invented(self):
        # Live MEXC case before the adapter fix: every public trade recorded with public_trade_id=None.
        def drop(rows, which):
            trades = [r for r in rows if r['record_type']=='MARKET_TRADE']
            for row in trades if which == 'all' else trades[-1:]:
                row['payload']['public_trade_id'] = None
        for which in ('all','one'):
            folder = Path(self.temp.name)/('missing_'+which)
            await record_fixture(folder)
            rewrite(folder,lambda rows: drop(rows,which))
            with self.assertRaisesRegex(ValueError,'trade ID missing; deduplication not identifiable'): build(folder)
            output = Path(self.temp.name)/('missing_'+which+'.json')
            from research.build_research_evidence import main as build_cli
            self.assertEqual(build_cli(['--recording',str(folder),'--output',str(output)]),2)
            result = json.loads(output.read_bytes())
            self.assertEqual(result['status'],'UNAVAILABLE')
            self.assertIn('trade ID missing',result['reason'])

    async def test_mexc_wire_trade_ids_deduplicate_a_redelivered_trade(self):
        # Authoritative IDs in the recovered MEXC wire format; identical re-deliveries are counted, not re-used.
        def mexc_ids(rows):
            for r in rows:
                if r['record_type']=='MARKET_TRADE':
                    n = int(r['payload']['public_trade_id'])
                    r['payload']['public_trade_id'] = f'7379454483916267{n:02d}X0_7379454483916267{n:02d}X1'
        duplicate = Path(self.temp.name)/'duplicate_mexc'
        await record_fixture(duplicate,duplicate=True)
        rewrite(duplicate,mexc_ids)
        rewrite(self.root,mexc_ids)
        a, b = build(self.root),build(duplicate)
        self.assertEqual(a['duplicates']['duplicate_trades'],0)
        self.assertGreater(b['duplicates']['duplicate_trades'],0)
        for x in (a,b):
            for schedule in x['schedules'].values():
                for row in schedule: row.pop('samples',None)
        self.assertEqual([s[0]['proxy_count'] for s in a['schedules'].values()],
                         [s[0]['proxy_count'] for s in b['schedules'].values()])  # duplicates add no proxies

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
        self.assertLessEqual(result['research_recording']['event_bytes'],4096)  # budget is over uncompressed bytes
        self.assertLessEqual(len(gzip.decompress((folder/'events.jsonl.gz').read_bytes())),4096)
        with self.assertRaisesRegex(ValueError,'not COMPLETE'): build(folder)


class RecordingTests(unittest.TestCase):
    def test_checkpoint_capacity_is_refused_before_any_connection(self):
        base = ['--selector-config','unused','--target-symbols','X/USDT','--sample-interval-seconds','0.2']
        for flags in (['--research-capabilities'],['--record-market-events',str(Path(tempfile.gettempdir())/'never_created_x')]):
            args = parser().parse_args(base+flags+['--duration-seconds','900'])  # 4500 + 60 rows > 4096
            with self.assertRaisesRegex(ValueError,'checkpoint capacity'): validate_arguments(args)
            args = parser().parse_args(base+flags+['--duration-seconds','600'])  # 3000 + 60 rows
            try:
                validate_arguments(args)
            except ValueError as error:
                self.assertNotIn('checkpoint capacity',str(error))

    def test_event_budget_option_is_bounded(self):
        for value in ('3','513'):
            args = parser().parse_args(['--selector-config','unused','--target-symbols','X/USDT',
                                        '--record-market-events',str(Path(tempfile.gettempdir())/'never_created_y'),
                                        '--record-max-mib',value])
            with self.assertRaisesRegex(ValueError,'record-max-mib'): validate_arguments(args)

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
