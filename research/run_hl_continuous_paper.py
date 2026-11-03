"""Continuous multi-day Hyperliquid Spot Paper on public data: the G2 adaptive grid (docs/GRID_V2_ECONOMICS).
Never orders, signs or uses credentials.

run:      python -E -s -B -m research.run_hl_continuous_paper run --config config/hyperliquid_continuous_paper_g2_v1.json --output DIR --hours 72
          (--minutes N instead of --hours for a short smoke run; its verdict is INCONCLUSIVE_SHORT_RUN)
replay:   python -E -s -B -m research.run_hl_continuous_paper replay --capture DIR/capture --output DIR2 [--queue-multiplier 2]
          [--g2 '{"hysteresis": 0}']   (counterfactual G2 policy on the same recorded market)
evaluate: python -E -s -B -m research.run_hl_continuous_paper evaluate --config CONFIG --report DIR/report.json
          [--archive HL_PUBLIC_DATASET]   (the audit also compares the trades with the candles of that dataset)
stop early: create the empty file DIR/STOP; within ~1 s the run stops cleanly and writes its report (Ctrl+C does not)

The verdict criteria are read from the config, i.e. declared before the run; evaluate never changes them. Next to the
verdict it prints the read-only audit of the run's journals, which does not alter the verdict.
"""
import argparse
import asyncio
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
import time

from integration.integration_files.hyperliquid_session_clock import (
    HyperliquidClockProfile, HyperliquidSessionClock, exchange_anchor_offset_ns, exchange_anchored_sampler,
)
from market_data.market_files.hyperliquid_public import PublicMarketClient, SerialWorker, public_frames
from orchestration.contracts import source_manifest
from orchestration.hyperliquid_continuous import GAP_PROOF, ContinuousCampaign
from orchestration.hyperliquid_policy import QUALIFICATION_SOURCES, ROOT, CampaignConfig
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy, discover, frozen_observation_coins
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from quote_engine.quote_files.adaptive_grid import G2Config
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_lab import selection_score, trailing_notional
from research.research_files.hl_paper_audit import audit_run

SCHEMA = 'STARK_HL_CONTINUOUS_PAPER_V1'
MAX_SECONDS = 168 * 3600
PROOF_WINDOW_MS = 119 * 60_000  # minute_candles serves at most 120 minutes
INTERVAL_MS = {'5m': 300_000, '15m': 900_000}
START_LAG_LIMIT_MS = 2500       # Hyperliquid lag episodes reach 3-12 s; this OS clock stays within ~1 s of NTP
START_WAIT_SECONDS = 1800
CAPTURE_STOP_FRACTION = 0.97    # stop cleanly here: the queued frames and the final report fit in the rest
STOP_FILE = 'STOP'
FRAME_QUEUE_SIZE = 4096


class FrameQueue:
    """The bounded queue from the sources to the consumer. When the consumer falls behind and a frame does not fit,
    the run stops cleanly (CONSUMER_BEHIND) instead of failing without a report: that frame and every later one are
    dropped, so the processed stream ends just before the first lost frame and never has a hole in it."""

    def __init__(self, halt, size=FRAME_QUEUE_SIZE):
        self.queue, self.halt, self.dropped = asyncio.Queue(size), halt, 0

    def put(self, frame):
        if not self.dropped:
            try:
                self.queue.put_nowait(frame)
                return
            except asyncio.QueueFull:
                self.halt('CONSUMER_BEHIND')
        self.dropped += 1


def capture_nearly_full(capture):
    """A capture past the budget refuses every write and the run ends without a report; stop before that."""
    return capture.bytes >= CAPTURE_STOP_FRACTION * capture.max_bytes


def stop_requested(root):
    """The operator's early stop: a STOP file in the run folder. Ctrl+C quarantines the run and writes no report."""
    return (Path(root)/STOP_FILE).exists()


def load_config(path):
    config = json.loads(Path(path).read_bytes())
    if config.get('schema') != SCHEMA:
        raise ValueError('continuous Paper config schema required')
    CampaignConfig(**config['campaign'])
    HyperliquidClockProfile.from_payload(config['clock'])
    if type(config.get('l2_fast')) is not bool:
        raise ValueError('explicit l2_fast feed mode required')
    rule = config['coins']
    if not (rule.get('rule') == 'G2_TRAILING_CYCLE_PROFIT' and type(rule.get('count')) is int and 1 <= rule['count'] <= 10
            or rule.get('rule') == 'EXPLICIT' and type(rule.get('coins')) is list):
        raise ValueError('coin rule must be G2_TRAILING_CYCLE_PROFIT or EXPLICIT')
    if 'max_spread_bps' in rule and not (
            rule['rule'] == 'G2_TRAILING_CYCLE_PROFIT'
            and type(rule['max_spread_bps']) in (int, float) and 0 < rule['max_spread_bps'] <= 1000
            and type(rule.get('spread_samples')) is int and 1 <= rule['spread_samples'] <= 20
            and type(rule.get('spread_interval_seconds')) in (int, float) and 0 <= rule['spread_interval_seconds'] <= 10):
        raise ValueError('spread filter: max_spread_bps in (0, 1000], spread_samples 1..20, '
                         'spread_interval_seconds 0..10 required on the cycle-profit rule')
    candles = config['candles']
    if candles.get('interval') != '5m' or type(candles.get('bars')) is not int:
        raise ValueError('G2 decides on closed 5m candles: explicit 5m interval and history required')
    if config['campaign']['policy'] != 'G2' or 'g2' not in config:
        raise ValueError('the continuous runner runs the G2 policy (U1 replaced, docs/GRID_V2_ECONOMICS)')
    G2Config(**config['g2']['config'])
    return config


def explicit_coins(metadata, rule, known_ms):
    """Operator override: exactly the listed coins, if the current universe admits them."""
    policy = UniversePolicy(max_candidates=100)
    universe = discover(metadata, policy, known_at_ms=known_ms)
    return policy, frozen_observation_coins(universe, rule['coins'])


def quoted_spread_bps(book):
    """Top-of-book spread over the mid in bp; None when a side is empty."""
    bids, asks = book['levels']
    if not bids or not asks:
        return None
    bid, ask = D(bids[0]['px']), D(asks[0]['px'])
    return float((ask - bid)/((ask + bid)/2)*10_000)


def median_spread_bps(coin, book, samples, interval_seconds, sleep=time.sleep):
    """Median quoted spread over `samples` public l2Book snapshots; None (rejected) if any snapshot is one-sided."""
    values = []
    for k in range(samples):
        if k:
            sleep(interval_seconds)
        values.append(quoted_spread_bps(book(coin)))
    if None in values:
        return None
    values.sort()
    return values[len(values)//2] if samples % 2 else (values[samples//2 - 1] + values[samples//2])/2


def score_coins(metadata, rule, known_ms, fetch, config, spread=None):
    """G2_TRAILING_CYCLE_PROFIT (docs/GRID_V2_ECONOMICS rule 2): among the top `candidates` pairs by day volume,
    those with >= min_notional_24h over the last closed 24 h, ranked by the G2 policy's realized round-trip profit
    per day over the last 3 days of closed candles. Returns the universe policy, the coins and the score table.

    With `max_spread_bps` (operator decision D3) the ranking is walked in order and a pair is admitted only if
    `spread(coin)` (the median quoted spread, bp) is known and <= max_spread_bps: candle "noise" that is only
    trades bouncing across a wide spread is not tradable by a maker grid."""
    if 'max_spread_bps' in rule and spread is None:
        raise ValueError('max_spread_bps requires a spread measurement')
    policy = UniversePolicy(max_candidates=rule['candidates'])
    universe = discover(metadata, policy, known_at_ms=known_ms)
    minutes = INTERVAL_MS['5m']//60_000
    table, history = [], {}
    for coin in universe['candidates']:
        rows = sorted(fetch(coin), key=lambda c: c['t'])
        bars = [Bar(r['t'], float(r['o']), float(r['h']), float(r['l']), float(r['c']), float(r['v'])) for r in rows]
        notional = trailing_notional(bars, minutes, len(bars))
        score = selection_score(bars, minutes, config, len(bars)) if notional >= rule['min_notional_24h'] else None
        table.append(dict(coin=coin, notional_24h=notional, score_per_day=score))
        history[coin] = rows
    ranked = sorted((r for r in table if r['score_per_day'] is not None), key=lambda r: -r['score_per_day'])
    if 'max_spread_bps' not in rule:
        coins = [r['coin'] for r in ranked[:rule['count']]]
        return policy, coins, table, {coin: history[coin] for coin in coins}
    coins = []
    for row in ranked:
        if len(coins) == rule['count']:
            break
        row['spread_bps'] = spread(row['coin'])
        if row['spread_bps'] is not None and row['spread_bps'] <= rule['max_spread_bps']:
            coins.append(row['coin'])
    return policy, coins, table, {coin: history[coin] for coin in coins}


async def run(config, output, seconds):
    if type(seconds) is not int or not 60 <= seconds <= MAX_SECONDS:
        raise ValueError(f'60..{MAX_SECONDS} seconds required')
    root = Path(output)
    root.mkdir(parents=True, exist_ok=False)
    campaign_config = CampaignConfig(**config['campaign'])
    profile = HyperliquidClockProfile.from_payload(config['clock'])
    # Separate public clients: each owns its pacer/log and is used from one thread at a time.
    # One public client (own pacer) per job: the startup scoring spends most of its weight budget and must not
    # throttle the candle refresh, the Clock or the gap proofs.
    client, clock_client, proof_client, refresh_client = (PublicMarketClient(), PublicMarketClient(),
                                                          PublicMarketClient(), PublicMarketClient())
    fetch_time = lambda: asyncio.to_thread(clock_client.exchange_time)
    # Session local time = monotonic anchored to exchangeStatus; the OS wall clock is recorded, never trusted.
    # Except here: epoch 0 anchored inside a Hyperliquid lag episode would carry the lag for the whole run, so the
    # start waits until exchangeStatus is back within START_LAG_LIMIT_MS of the OS clock (within ~1 s of NTP).
    waited = time.monotonic()
    while True:
        offset = await exchange_anchor_offset_ns(fetch_time)
        os_wall_minus_exchange_ms = (time.time_ns() - (time.monotonic_ns() + offset))//1_000_000
        if abs(os_wall_minus_exchange_ms) <= START_LAG_LIMIT_MS:
            break
        if time.monotonic() - waited > START_WAIT_SECONDS:
            raise RuntimeError(f'EXCHANGE_TIME_LAGGING_AT_START: exchangeStatus {os_wall_minus_exchange_ms} ms from '
                               f'the OS clock for {START_WAIT_SECONDS} s (limit +/-{START_LAG_LIMIT_MS} ms)')
        print(f'exchangeStatus is {os_wall_minus_exchange_ms} ms from the OS clock: waiting for the lag to clear',
              flush=True)
        await asyncio.sleep(30)
    clock = HyperliquidSessionClock(profile, fetch_time=fetch_time, session_id=root.name, evidence_dir=root,
                                    sampler=exchange_anchored_sampler(offset))
    await clock.start(seconds + 3600)  # horizon: run + startup + shutdown
    try:
        await clock.tick()  # fail before the slow startup if the local clock is already outside the declared margin
    except Exception as error:
        now = time.time_ns()//1_000_000
        low, high = clock.interval(time.monotonic_ns())
        raise RuntimeError(f'CLOCK_NOT_USABLE_AT_START: {type(error).__name__}: {error}; exchange interval is '
                           f'{low - now}..{high - now} ms from the OS wall clock (declared limit '
                           f'+/-{profile.exchange_width_limit_ms//2} ms)') from error

    def bounds():
        return list(clock.interval(time.monotonic_ns()))

    metadata = await asyncio.to_thread(client.metadata)
    known = bounds()[0]
    interval, history = config['candles']['interval'], config['candles']['bars']

    def fetch(coin):
        return client.closed_candles(coin, known, bars=history, interval=interval)
    selection_table = None
    if config['coins']['rule'] == 'G2_TRAILING_CYCLE_PROFIT':
        g2_config = G2Config(**config['g2']['config'])
        rule = config['coins']
        spread = (None if 'max_spread_bps' not in rule else
                  lambda coin: median_spread_bps(coin, client.l2_book, rule['spread_samples'],
                                                 rule['spread_interval_seconds']))
        policy, coins, selection_table, candles = await asyncio.to_thread(
            score_coins, metadata, rule, known, fetch, g2_config, spread)
    else:
        policy, coins = explicit_coins(metadata, config['coins'], known)
        candles = {coin: await asyncio.to_thread(fetch, coin) for coin in coins}
    header = dict(schema='STARK_HL_CAMPAIGN_HEADER_V1', data_origin='HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA',
        code_manifest=source_manifest(ROOT, QUALIFICATION_SOURCES), config=campaign_config.payload(),
        metadata=metadata, metadata_known_at_ms=known, universe_policy=policy.__dict__, observation_coins=coins,
        candles=candles, qualification_receipt=None, l2_fast=config['l2_fast'], rest_requests=list(client.client.log),
        clock_semantics='HYPERLIQUID_MULTI_EPOCH_SESSION_CLOCK; frames carry outward exchange-time bounds',
        continuous=dict(gap_proof=GAP_PROOF, trade_id_retention_ms=config['trade_id_retention_ms'],
                        coin_rule=config['coins'], seconds=seconds, clock_root=clock.root,
                        clock_profile=profile.payload(), evaluation=config['evaluation'], candles=config['candles'],
                        local_time='MONOTONIC_ANCHORED_TO_EXCHANGE_STATUS',
                        os_wall_minus_exchange_ms=os_wall_minus_exchange_ms,
                        selection_table=selection_table,
                        **({'g2': config['g2']} if 'g2' in config else {})))
    worker = SerialWorker()
    capture = campaign = None
    stop, reasons, errors = asyncio.Event(), [], Counter()
    frames = FrameQueue(lambda reason: halt(reason))
    end = time.monotonic() + seconds
    started = time.monotonic()

    def stamp(frame):
        monotonic = time.monotonic_ns()
        frame = dict(frame)
        if 'received_ms' in frame:
            frame['source_received_ms'] = frame['received_ms']
        frame.update(received_ms=monotonic // 1_000_000, received_wall_ms=time.time_ns() // 1_000_000,
                     exchange_now_ms=list(clock.interval(monotonic)))
        frames.put(frame)

    def initialize():
        cap = HyperliquidRecording(root/'capture', header=header, max_bytes=campaign_config.max_capture_mib*1024*1024)
        try:
            runtime = ContinuousCampaign(root/'runtime', header, cap)
        except BaseException:
            cap.close(False, 'INITIALIZATION_FAILED')
            raise
        return cap, runtime

    def process(frame):
        monotonic = time.monotonic_ns()
        frame.update(processing_ms=monotonic // 1_000_000, processing_wall_ms=time.time_ns() // 1_000_000,
                     processing_exchange_now_ms=list(clock.interval(monotonic)))
        campaign.process(frame)
        return campaign.status, campaign.selection is not None

    def halt(reason):
        if not stop.is_set():
            reasons.append(reason)
            stop.set()

    gap = dict(open=False, task=None)

    async def prove_gap():
        # Wait until the minute of the resumed stream closes, so every gap trade is inside a published candle.
        upper = bounds()[1]
        await asyncio.sleep((upper // 60_000 * 60_000 + 60_000 - upper) / 1000 + 5)
        upper = bounds()[1]
        data = dict(requested=[upper - PROOF_WINDOW_MS, upper], candles={})
        try:
            for coin in coins:
                data['candles'][coin] = await asyncio.to_thread(proof_client.minute_candles, coin,
                                                                upper - PROOF_WINDOW_MS, upper)
        except Exception as error:
            data['error'] = f'{type(error).__name__}: {error}'
        gap.update(open=False, task=None)
        stamp(dict(channel='gap_proof', data=data))

    async def market_source():
        async for frame in public_frames(coins, seconds, queue_size=4096, max_reconnects=config['max_reconnects'],
                                         l2_fast=config['l2_fast'], stop_event=stop):
            if frame['channel'] == 'gap':
                errors['public_gaps'] += 1
                if gap['task'] is not None:
                    gap['task'].cancel()  # a new disconnect before the proof: prove the whole extended gap later
                gap.update(open=True, task=None)
            elif gap['open'] and gap['task'] is None:
                gap['task'] = asyncio.create_task(prove_gap())
            stamp(frame)
        halt('DURATION_COMPLETED')

    async def clock_source():
        while not stop.is_set():
            try:
                record = await clock.tick()
            except Exception as error:
                halt(f'CLOCK_FAILED: {type(error).__name__}: {error}')
                return
            if clock.rejections:
                errors['clock_renewals_rejected'] = len(clock.rejections)  # each one is in clock_epochs.ndjson
            if record is not None:
                stamp(dict(channel='clock_epoch', data=record))
            stamp(dict(channel='clock', data=dict(request_stop=time.monotonic() >= end - 2)))
            if stop_requested(root):
                halt('STOP_FILE')  # the same clean path as CAPTURE_BUDGET_NEARLY_FULL
            await asyncio.sleep(.25 if clock.collecting else 1)

    async def candle_source():
        latest = {coin: max((c['T'] for c in candles[coin]), default=0) for coin in coins}
        while not stop.is_set():
            await asyncio.sleep(5)
            lower = bounds()[0]
            step = INTERVAL_MS[interval]
            due = lower // step * step - 1
            for coin in coins:
                if latest[coin] >= due:
                    continue
                try:
                    closed = await asyncio.to_thread(refresh_client.closed_candles, coin, lower, history, interval)
                except Exception:
                    errors['candle_refresh_errors'] += 1  # anchor goes stale: U1 keeps funded orders, places none
                    continue
                newest = max((c['T'] for c in closed), default=0)
                if newest > latest[coin]:
                    latest[coin] = newest
                    stamp(dict(channel='candles', data=dict(coin=coin, candles=sorted(closed, key=lambda c: c['t']))))

    async def consumer():
        while True:
            frame = await frames.queue.get()
            if frame is None:
                return
            status, selected = await worker.call(process, frame)
            if selected and status != 'PAPER_TRIAL':
                halt('CAMPAIGN_' + status)
            if capture_nearly_full(capture):
                halt('CAPTURE_BUDGET_NEARLY_FULL')

    async def sources():
        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(market_source())
                group.create_task(clock_source())
                group.create_task(candle_source())
        finally:
            if gap['task'] is not None:
                gap['task'].cancel()
            await clock.close()
            await frames.queue.put(None)

    primary_failure = False
    try:
        capture, campaign = await worker.call(initialize)
        async with asyncio.TaskGroup() as group:
            group.create_task(sources())
            group.create_task(consumer())
        # finish() exactly as replay_campaign calls it, so the capture replays EXACTLY (its final report is a
        # recorded output); why the runner stopped is run metadata below, not a campaign input.
        report = await worker.call(campaign.finish)
        if frames.dropped:
            errors['frames_dropped_consumer_behind'] = frames.dropped
        report['run'] = dict(seconds_requested=seconds, seconds_elapsed=time.monotonic() - started, stop_reasons=reasons,
                             runner_counts=dict(errors), coins=coins)
        (root/'report.json').write_text(json.dumps(report, sort_keys=True, indent=2), encoding='utf-8')
        await worker.call(capture.close)
        return report
    except BaseException as error:
        primary_failure = True
        if campaign is not None:
            try:
                await worker.call(campaign.quarantine, 'CLI_FAILURE:' + type(error).__name__)
            except BaseException:
                pass
        if capture is not None:
            try:
                await worker.call(capture.close, False, type(error).__name__)
            except BaseException:
                pass  # preserve the original failure; an OPEN manifest is never COMPLETE
        raise
    finally:
        try:
            if campaign is not None:
                await worker.call(campaign.close_resources)
        except BaseException:
            if not primary_failure:
                raise
        finally:
            worker.close()


def evaluate(report, criteria):
    """Pre-registered verdict: INVALID_RUN, INCONCLUSIVE_*, PASS or FAIL. Never tunes anything."""
    run = report.get('run', {})
    status = report.get('status')
    if status != 'STOPPED_WITH_HELD_CAPITAL' or report.get('campaign_stop_reason'):
        return dict(verdict='INVALID_RUN', reason=report.get('campaign_stop_reason') or status)
    hours = run.get('seconds_elapsed', 0) / 3600
    if hours < criteria['min_hours']:
        return dict(verdict='INCONCLUSIVE_SHORT_RUN', hours=hours)
    sells = sum(pair.get('filled_orders_by_side', {}).get('ASK', 0) for pair in report['pairs'].values())
    if sells < criteria['min_sell_fills']:
        return dict(verdict='INCONCLUSIVE_FEW_ROUND_TRIPS', sell_fills=sells)
    portfolio, metric = report['portfolio'], criteria['alpha_metric']
    if portfolio['net_return'] is None or portfolio.get(metric) is None:
        return dict(verdict='INVALID_RUN', reason='MARKS_UNAVAILABLE')
    net, alpha = D(str(portfolio['net_return'])), D(str(portfolio[metric]))
    passed = net > 0 and alpha > 0
    return dict(verdict='PASS' if passed else 'FAIL', hours=hours, sell_fills=sells, net_return=str(net),
                **{metric: str(alpha)}, note='PASS also requires the same verdict on the queue-stress replay '
                f"(--queue-multiplier {criteria['robustness_replay_queue_multiplier']})")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    live = sub.add_parser('run')
    live.add_argument('--config', type=Path, required=True)
    live.add_argument('--output', type=Path, required=True)
    duration = live.add_mutually_exclusive_group(required=True)
    duration.add_argument('--hours', type=int)
    duration.add_argument('--minutes', type=int)
    again = sub.add_parser('replay')
    again.add_argument('--capture', type=Path, required=True)
    again.add_argument('--output', type=Path, required=True)
    again.add_argument('--queue-multiplier', type=int)
    again.add_argument('--allow-incomplete', action='store_true')
    again.add_argument('--g2', type=json.loads, help='JSON object of G2Config fields to replace (counterfactual)')
    judge = sub.add_parser('evaluate')
    judge.add_argument('--config', type=Path, required=True)
    judge.add_argument('--report', type=Path, required=True)
    judge.add_argument('--archive', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'run':
        config = load_config(args.config)
        seconds = args.hours * 3600 if args.hours is not None else args.minutes * 60
        report = asyncio.run(run(config, args.output, seconds))
        verdict = evaluate(report, config['evaluation'])
        (args.output/'verdict.json').write_text(json.dumps(verdict, indent=2), encoding='utf-8')
        print(json.dumps(dict(status=report['status'], verdict=verdict, portfolio=report['portfolio']), default=str))
    elif args.command == 'replay':
        result = replay_campaign(args.capture, args.output, allow_incomplete=args.allow_incomplete,
                                 queue_multiplier=args.queue_multiplier, campaign_factory=ContinuousCampaign,
                                 g2_changes=args.g2)
        original = args.capture.parent/'report.json'
        if original.is_file():  # the replayed report keeps the live run's duration for evaluate
            result['report']['run'] = json.loads(original.read_bytes()).get('run')
            (args.output/'report.json').write_text(json.dumps(result['report'], sort_keys=True, indent=2), encoding='utf-8')
        print(json.dumps(dict(status=result['status'], events_checked=result['events_checked'],
                              portfolio=result['report']['portfolio']), default=str))
    else:
        config = load_config(args.config)
        verdict = evaluate(json.loads(args.report.read_bytes()), config['evaluation'])
        audit = audit_run(args.report.parent, config['campaign']['maker_fee_rate'], args.archive)
        print(json.dumps(dict(verdict, audit=audit), indent=2))


if __name__ == '__main__':
    main()
