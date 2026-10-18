"""Explicit synthetic watch-return availability experiment, NOT a market capture.

Compare both derivations on identical normalized events. After 16 virtual steps
the simulated depth consumer stops returning states; ticker/trades continue.
This models channel availability, not a hidden recorder drop or unchanged-book proof.
"""
import asyncio
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,os.getcwd())
from research import research_v2_fixture as fixture
from research.research_files.research_recording import ResearchRecording, encoded
from research.research_files.research_readiness import CapabilityObservation
from research.research_files.research_evidence import build


async def main(output):
    last_depth = None
    calls = 0
    class SparseDepthConsumer(ResearchRecording):
        def record_book(self,symbol,generation,book,wall,mono):
            nonlocal last_depth,calls
            calls += 1
            if calls>16:
                return True  # Harness: no watch-return at this simulated boundary.
            last_depth = wall
            return super().record_book(symbol,generation,book,wall,mono)
    class ConsumerCheckpoint(CapabilityObservation):
        def capture(self,symbol,stream,now,phase):
            raw = stream['raw_state']
            raw.update(depth_received_ms=last_depth,depth_timestamp_ms=last_depth)
            return super().capture(symbol,stream,now,phase)
    output.mkdir(parents=True,exist_ok=False)
    with patch.object(fixture,'ResearchRecording',SparseDepthConsumer), \
            patch.object(fixture,'CapabilityObservation',ConsumerCheckpoint), \
            patch('socket.socket.connect',side_effect=AssertionError('offline only')), \
            patch('socket.getaddrinfo',side_effect=AssertionError('offline only')):
        report = await fixture.record_fixture(output/'recording')
    evidence = build(output/'recording',acquisition=report)
    (output/'acquisition.json').write_bytes(encoded(report))
    (output/'builder.json').write_bytes(encoded(evidence))
    source = next(iter(report['targeted_research']['sample_evidence'].values()))
    result = dict(dataset_kind='SYNTHETIC_WATCH_RETURN_AVAILABILITY_NOT_MEXC',
        native_reconciliation=evidence['observed_reconciliation'],
        simultaneous_coverage_lower_bound=evidence['schedules']['OBSERVED'][0]['simultaneous_coverage_lower_bound'],
        native_sample_count=len(source['observation_buffer']['mid_samples']),
        ticker_event_samples=evidence['schedules']['OBSERVED'][0]['distinct_quote_states'],
        native_post_fill={side:{str(h):len(values) for h,values in horizons.items()}
                          for side,horizons in source['post_fill_move_samples'].items()},
        event_post_fill=evidence['schedules']['OBSERVED'][0]['event_markout_summary'],
        forbidden_claims=['BOOK_FRESHNESS_EXTENSION','REAL_FILL','ECONOMIC_PASS','LIVE_IMPROVEMENT'])
    assert result['native_reconciliation']['profile_selector_recomputation']=='EXACT_NATIVE_PROFILES_AND_SELECTOR'
    assert result['simultaneous_coverage_lower_bound']<.8
    assert sum(result['event_post_fill'][s]['1.0']['valid_post_fill'] for s in ('BID','ASK')) > \
           sum(result['native_post_fill'][s]['1.0'] for s in ('BID','ASK'))
    (output/'comparison.json').write_bytes(encoded(result))
    print(json.dumps(result,indent=1))


asyncio.run(main(Path(sys.argv[1]).resolve()))
