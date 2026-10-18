"""Synthetic normalized channel stream; no network, Paper, fill or profit model."""
import asyncio
from collections import deque
import contextlib
from dataclasses import asdict
import io
from types import SimpleNamespace
import time
from unittest.mock import patch, AsyncMock

import ccxt

from market_data.market_tests.test_book_adoption import active, A, delta
from market_data.market_files.market_observer import (
    create_observation_buffer, consume_trade_events, record_market_state,
    build_markout_samples, build_post_fill_move_samples,
)
from market_data.market_files.market_state import build_market_state
from market_data.market_files.mexc_client import create_raw_state, find_pre_trade_mid
from market_data.market_files.book_integrity import BookSupervisor
from research.research_files.research_readiness import CapabilityObservation
from research.research_files.research_recording import ResearchRecording


async def native_report(checkpoints):
    """Drive the actual observer over exactly the captured atomic states."""
    from market_data.market_files import market_observer as observer
    from market_data.market_files.book_integrity import BookValidity
    from research.run_pair_selection import parser, observation_parameters, load_selector_config
    from research.temporal_observability_fixture import CONFIG
    from pair_selection.selector_files.pair_selector import select_pairs
    rows = iter(checkpoints.rows)
    raw = create_raw_state()
    stream = dict(raw_state=raw,trade_events=deque(),trade_window=deque(),tasks=[])
    current = None
    async def sleep(seconds):
        nonlocal current
        current = next(rows)
        raw.update(current['raw'])
        raw['_book_status'] = SimpleNamespace(state=BookValidity(current['book_validity']))
        stream['trade_events'].extend(current['pending_trade_events'])
    args = parser().parse_args(['--selector-config',str(CONFIG)])
    params = observation_parameters(args,len(checkpoints.rows)-1)
    params.update(sample_interval_seconds=.25)
    cfg,cfg_evidence = load_selector_config(CONFIG)
    e = SimpleNamespace(load_markets=AsyncMock(),precisionMode=ccxt.TICK_SIZE,
                        market=lambda s: dict(precision=dict(price=.01)))
    evidence = {}
    with patch.object(observer,'start_market_streams',AsyncMock(return_value={A:stream})), \
            patch.object(observer,'stop_market_streams',AsyncMock()), \
            patch.object(observer.asyncio,'sleep',side_effect=sleep), \
            patch.object(observer.time,'time',side_effect=lambda: current['wall_ms']/1000), \
            contextlib.redirect_stdout(io.StringIO()):
        profiles = await observer.observe_pair_profiles(e,[A],sample_evidence=evidence,**params)
    return dict(configuration=dict(observation=params,selector_config=cfg_evidence),
                profiles=[asdict(p) for p in profiles],selector_results=[asdict(r) for r in select_pairs(profiles,cfg)],
                targeted_research=dict(sample_evidence=evidence))


async def record_fixture(directory, *, steps=48, duplicate=False, max_bytes=64*1024*1024, verify_native=True):
    supervisor = BookSupervisor()
    supervisor.attach_transport(object())
    e, book = active(A, supervisor)
    raw = create_raw_state()
    e.book_supervisor.register(A, raw)
    stream = dict(raw_state=raw, trade_events=deque())
    checkpoints = CapabilityObservation(allow_quote_admission=False)
    recorder = ResearchRecording(directory, [A], e.book_supervisor, max_bytes=max_bytes)
    recorder.session_id = 'SYNTHETIC_OFFLINE_NORMALIZED_STREAM'
    ns = 1_000_000_000
    wall_ms = lambda: 1700000000000 + ns//1_000_000
    evidence = {A: dict(observation_buffer=create_observation_buffer(A))}
    buffer = evidence[A]['observation_buffer']
    history = deque(maxlen=1000)
    with patch.object(time, 'monotonic_ns', side_effect=lambda: ns), \
            patch.object(time, 'time_ns', side_effect=lambda: wall_ms()*1_000_000):
        await recorder.start()
        generation = recorder.start_stream(A)
        for i in range(steps):
            ns += 250_000_000
            now = wall_ms()
            mid = 100.+.001*(i%7)
            ticker = dict(timestamp=now,bid=mid-.1,ask=mid+.1,bidVolume=2.,askVolume=3.)
            recorder.record_ticker(A,generation,ticker,now,ns)
            history.append((now,mid))
            e.handle_delta(book,delta(106+3*i,108+3*i))
            book['timestamp'] = now
            recorder.record_book(A,generation,book,now,ns)
            if duplicate: recorder.record_book(A,generation,book,now,ns)
            raw.update(best_bid=ticker['bid'],best_ask=ticker['ask'],bid_quantity=2.,ask_quantity=3.,
                       ticker_timestamp_ms=now,ticker_received_ms=now,bid_depth=498.3,ask_depth=902.9,
                       depth_timestamp_ms=now,depth_received_ms=now,buy_volume_5s=1.,sell_volume_5s=1.,
                       flow_updated_ms=now)
            if i%2 == 0:
                trade = dict(timestamp=now-1,side='sell' if i%4 == 0 else 'buy',price=mid,amount=1.,id=str(i))
                recorder.record_trade(A,generation,trade,now,ns)
                raw.update(trade_timestamp_ms=now-1,trade_received_ms=now)
                if duplicate: recorder.record_trade(A,generation,trade,now,ns)
                if i:
                    entry_mid,_ = find_pre_trade_mid(history,now-1,250)
                    event = (now,now-1,trade['side'],1.,mid,entry_mid)
                    stream['trade_events'].append(event)
                    if duplicate: stream['trade_events'].append(event)
            checkpoints.capture(A,stream,now,'OBSERVATION' if i else 'WARMUP')
            if i:
                consume_trade_events(buffer,stream['trade_events'])
                record_market_state(buffer,build_market_state(A,raw,now))
            # Let the existing off-loop writer drain; this pacing is not a live benchmark.
            await asyncio.sleep(.001)
        for field, function in (('markout_samples',build_markout_samples),('post_fill_move_samples',build_post_fill_move_samples)):
            evidence[A][field] = function(buffer['fill_proxy_samples'],buffer['mid_samples'],[1.,5.],.25)
        native = await native_report(checkpoints) if checkpoints.rows and verify_native else None
        if native is not None:
            evidence = native['targeted_research']['sample_evidence']
        recorder.stop_stream(A,generation)
        summary = await recorder.finish(checkpoints.summary(), dict(status='SYNTHETIC_NOT_BOOTSTRAP_EVIDENCE'), evidence)
    await e.close()
    report = dict(metadata=dict(dataset_kind='SYNTHETIC_NOT_MEXC'),
                  configuration=native['configuration'] if native else dict(observation=dict(
                      markout_horizons=[1.,5.],markout_max_lag_seconds=.25)),
                  targeted_research=dict(sample_evidence=evidence), research_recording=summary)
    if native is not None:
        report.update(profiles=native['profiles'],selector_results=native['selector_results'])
    return report
