"""Continuous Hyperliquid Paper campaign on declared synthetic frames carrying exchange-time bounds."""
from decimal import Decimal as D
import heapq
from pathlib import Path
import tempfile
import unittest

from orchestration.hyperliquid_continuous import GAP_PROOF, ContinuousCampaign
from orchestration.orchestration_tests.hyperliquid_fixture import WALL, frames, header
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from research.run_hl_continuous_paper import evaluate

HALF_WIDTH_MS = 1000


def continuous_header():
    h = header()
    h['continuous'] = dict(gap_proof=GAP_PROOF, trade_id_retention_ms=60_000)
    return h


def bounded(frame):
    frame = dict(frame)
    frame['exchange_now_ms'] = [frame['received_wall_ms'] - HALF_WIDTH_MS, frame['received_wall_ms'] + HALF_WIDTH_MS]
    frame['processing_exchange_now_ms'] = [frame['processing_wall_ms'] - HALF_WIDTH_MS,
                                           frame['processing_wall_ms'] + HALF_WIDTH_MS]
    return frame


def at(dt, channel, data):
    return bounded(dict(channel=channel, data=data, received_ms=1000000 + dt, received_wall_ms=WALL + dt,
                        processing_ms=1000000 + dt, processing_wall_ms=WALL + dt))


def minute_candles(low, high):
    return [dict(t=t, T=t + 59999, o='100', c='100', l=str(low), h=str(high))
            for t in range(WALL - 600_000, WALL + 600_000, 60_000)]


def stream(seconds=40, gap_at=None):
    """Fixture frames; a public gap is inserted before the first frame received at or after gap_at (ms)."""
    for frame in frames(seconds):
        if gap_at is not None and frame['received_ms'] - 1000000 >= gap_at:
            yield at(frame['received_ms'] - 1000000 - 1, 'gap', dict(reason='ConnectionError', generation=1))
            gap_at = None
        yield bounded(frame)


def run(root, items, *, capture=None):
    h = continuous_header()
    capture = capture or HyperliquidRecording(Path(root)/'capture', header=h)
    campaign = ContinuousCampaign(Path(root)/'runtime', h, capture)
    for frame in items:
        campaign.process(frame)
    report = campaign.finish()
    capture.close()
    return campaign, report


class ContinuousCampaignTests(unittest.TestCase):
    def test_operator_coins_trade_u1_without_selector_or_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, stream())
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            self.assertEqual(report['schema'], 'STARK_HL_CONTINUOUS_REPORT_V1')
            self.assertEqual({a['status'] for a in report['admissions'].values()}, {'OPERATOR_EXPLICIT_PAPER_ONLY'})
            self.assertEqual(report['selection']['selector'], 'NOT_USED')
            self.assertGreater(report['counts'].get('simulated_fill_events', 0), 0)
            self.assertTrue(all(p['reconciliation']['status'] == 'RECONCILED' for p in report['pairs'].values()))
            self.assertTrue(all(p['filled_orders_by_side']['BID'] > 0 for p in report['pairs'].values()))
            self.assertIsNone(report['campaign_stop_reason'])

    def test_frames_without_exchange_clock_bounds_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            h = continuous_header()
            capture = HyperliquidRecording(Path(d)/'capture', header=h)
            campaign = ContinuousCampaign(Path(d)/'runtime', h, capture)
            unbounded = next(iter(frames(1)))
            with self.assertRaises(ValueError):
                campaign.process(unbounded)
            self.assertEqual(campaign.status, 'QUARANTINED_ERROR')
            campaign.close_resources()
            capture.close(False, 'TEST')

    def test_gap_proven_fill_free_keeps_trading(self):
        with tempfile.TemporaryDirectory() as d:
            items = list(stream(gap_at=25_000)) + [at(41_000, 'gap_proof', dict(candles={
                coin: minute_candles('99.5', '100.5') for coin in ('@1', '@107')}))]
            campaign, report = run(d, items)
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            self.assertEqual(len(report['gaps']), 1)
            verdicts = report['gaps'][0]['verdicts']
            self.assertEqual({v['status'] for v in verdicts.values()}, {'PROVEN_FILL_FREE'})
            self.assertTrue(all(v['resting_bids'] > 0 for v in verdicts.values()))
            self.assertFalse(report['open_gap'])
            self.assertEqual(report['counts']['public_gaps'], 1)

    def test_gap_reaching_a_resting_bid_stops_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            items = list(stream(gap_at=25_000)) + [at(41_000, 'gap_proof', dict(candles={
                coin: minute_candles('97', '100.5') for coin in ('@1', '@107')}))]
            _, report = run(d, items)
            self.assertEqual(report['status'], 'STOPPED_GAP_FILL_AMBIGUOUS')
            self.assertEqual(report['campaign_stop_reason'], 'GAP_FILL_AMBIGUOUS')
            self.assertIn('AMBIGUOUS', {v['status'] for v in report['gaps'][0]['verdicts'].values()})
            self.assertTrue(all(p['paper_failed'] for p in report['pairs'].values()))
            self.assertEqual(evaluate(dict(report, run=dict(seconds_elapsed=10**6)),
                                      dict(min_hours=1, min_sell_fills=0))['verdict'], 'INVALID_RUN')

    def test_gap_with_missing_minutes_or_proof_error_is_ambiguous(self):
        for proof in (dict(candles={'@1': [], '@107': []}), dict(error='RuntimeError: refused', candles={})):
            with self.subTest(proof=proof), tempfile.TemporaryDirectory() as d:
                _, report = run(d, list(stream(gap_at=25_000)) + [at(41_000, 'gap_proof', proof)])
                self.assertEqual(report['status'], 'STOPPED_GAP_FILL_AMBIGUOUS')

    def snapshot_items(self, extra=()):
        """A gap, then each coin's first trades message repeating the last trades observed before it (the venue's
        recent-trades snapshot), optional unobserved trades, and a candle proof whose range reaches the bids."""
        before = [f for f in stream() if f['received_ms'] - 1000000 < 25_000]
        after = [f for f in stream() if f['received_ms'] - 1000000 >= 25_000]
        gap = at(24_999, 'gap', dict(reason='ConnectionError', generation=1))
        snapshots = [at(25_000, 'trades', [dict(coin=coin, time=WALL + 24_600, tid=98, side='A', px='98.9', sz='0.5'),
                                           dict(coin=coin, time=WALL + 24_600, tid=99, side='B', px='101.1', sz='0.5')]
                        + [dict(t, coin=coin) for t in extra]) for coin in ('@1', '@107')]
        proof = at(41_000, 'gap_proof', dict(candles={coin: minute_candles('97', '100.5') for coin in ('@1', '@107')}))
        return before + [gap] + snapshots + after + [proof]

    def test_trade_snapshot_covering_the_gap_proves_it_even_when_candles_reach_orders(self):
        """Live 10 h run, third gap: zero trades inside the gap, but the 1m candle range reached a resting order."""
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, self.snapshot_items())
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            verdicts = report['gaps'][0]['verdicts']
            self.assertEqual({v['basis'] for v in verdicts.values()}, {'TRADE_SNAPSHOT_COVERS_GAP'})
            self.assertEqual({v['gap_trades'] for v in verdicts.values()}, {0})

    def test_unobserved_gap_trade_through_a_resting_bid_is_ambiguous(self):
        hit = dict(time=WALL + 24_800, tid=10**6, side='A', px='1', sz='0.5')
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, self.snapshot_items([hit]))
            self.assertEqual(report['status'], 'STOPPED_GAP_FILL_AMBIGUOUS')
            self.assertIn('GAP_TRADE_REACHES_RESTING_ORDER', {v['basis'] for v in report['gaps'][0]['verdicts'].values()})

    def test_stale_trades_of_the_reconnect_snapshot_are_left_to_the_gap_proof(self):
        """Live 2026-10-25 (24 h run, third reconnect): the snapshot re-sent trades already simulated, older than the
        freshness limit and at prices through resting orders; the run stopped as UNSIMULATED_TRADE_COULD_FILL."""
        through = dict(time=WALL + 15_150, tid=10**5, side='A', px='1', sz='0.5')   # streamed live, through the bids
        live = [at(15_150, 'trades', [dict(through, coin=coin)]) for coin in ('@1', '@107')]

        def items(snapshot_at, trades):
            before = sorted([f for f in stream() if f['received_ms'] - 1000000 < 25_000] + live,
                            key=lambda f: f['received_ms'])
            after = [f for f in stream() if f['received_ms'] - 1000000 >= snapshot_at]
            gap = at(24_999, 'gap', dict(reason='ConnectionError', generation=1))
            snapshots = [at(snapshot_at, 'trades', [dict(t, coin=coin) for t in trades]) for coin in ('@1', '@107')]
            proof = at(41_000, 'gap_proof', dict(candles={c: minute_candles('97', '100.5') for c in ('@1', '@107')}))
            return before + [gap] + snapshots + after + [proof]

        streamed = [dict(time=WALL + dt + 100, tid=dt//500*2 + k, side=side, px=px, sz='0.5')
                    for dt in (5_000, 15_000) for k, side, px in ((0, 'A', '98.9'), (1, 'B', '101.1'))] + [through]
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, items(25_000, streamed))
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            self.assertEqual(report['counts']['gap_snapshot_trades_left_to_proof'], 2*len(streamed))
            self.assertNotIn('stale_trades_not_simulated', report['counts'])
            verdicts = report['gaps'][0]['verdicts']
            self.assertEqual({(v['basis'], v['gap_trades']) for v in verdicts.values()}, {('TRADE_SNAPSHOT_COVERS_GAP', 0)})
        hit = dict(time=WALL + 25_500, tid=10**6, side='A', px='1', sz='0.5')   # unobserved, inside the gap, stale
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, items(32_000, streamed + [hit]))
            self.assertEqual(report['status'], 'STOPPED_GAP_FILL_AMBIGUOUS')
            self.assertEqual({v['basis'] for v in report['gaps'][0]['verdicts'].values()},
                             {'GAP_TRADE_REACHES_RESTING_ORDER'})

    def test_minutes_without_candles_before_a_later_candle_had_no_trade(self):
        from orchestration.hyperliquid_continuous import ContinuousCampaign as C
        orders = {('BID', D('99'))}
        later = [dict(t=WALL + 120_000, T=WALL + 179_999, l='99.5', h='100.5')]
        verdict = C._gap_verdict('@1', WALL + 1_000, WALL + 61_000, orders, dict(candles={'@1': later}))
        self.assertEqual((verdict['status'], verdict['basis']), ('PROVEN_FILL_FREE', 'NO_TRADE_IN_GAP_MINUTES'))
        verdict = C._gap_verdict('@1', WALL + 1_000, WALL + 61_000, orders, dict(candles={'@1': []}))
        self.assertEqual((verdict['status'], verdict['basis']), ('AMBIGUOUS', 'MINUTE_CANDLES_MISSING'))

    def test_unsimulated_trades_stop_only_when_they_could_touch_a_resting_order(self):
        """One old trade inside a live stream: 1.5 s and 9 s old it is out of order (late, even when the 9 s one is
        admitted past the freshness limit); 45 s is beyond half the 60 s identity retention and stays unsimulated."""
        cases = ((dict(px='1000'), 'STOPPED_WITH_HELD_CAPITAL'), (dict(px='1'), 'STOPPED_UNSIMULATED_TRADE_COULD_FILL'))
        for terms, status in cases:
            for age, counter in ((1_500, 'late_trades_not_simulated'), (9_000, 'late_trades_not_simulated'),
                                 (45_000, 'stale_trades_not_simulated')):
                with self.subTest(terms=terms, age=age), tempfile.TemporaryDirectory() as d:
                    old = at(30_150, 'trades', [dict(coin='@107', time=WALL + 30_150 - age, tid=10**6 + age,
                                                     side='A', sz='0.5', **terms)])
                    items = list(stream())
                    index = next(i for i, f in enumerate(items) if f['received_ms'] - 1000000 > 30_150)
                    _, report = run(d, items[:index] + [old] + items[index:])
                    self.assertEqual(report['status'], status)
                    self.assertEqual(report['counts'][counter], 1)

    def test_a_uniformly_late_stream_is_simulated_in_order(self):
        """Hyperliquid lag episode (live 2026-10-30 00:18 UTC, 6.6 s): from 20 s every frame arrives 7 s late, with
        its exchange times unchanged. Its trades are past the 5 s freshness limit but in order: they are simulated,
        including fills, and the run continues. Before the fix, the first one through a resting order stopped it."""
        lag = 7_000

        def late(frame):
            frame = dict(frame)
            for key in ('received_ms', 'received_wall_ms', 'processing_ms', 'processing_wall_ms'):
                frame[key] += lag
            return bounded(frame)

        items = [late(f) if f['received_ms'] - 1000000 >= 20_000 else bounded(f) for f in frames(40)]
        through = late(at(30_150, 'trades', [dict(coin='@107', time=WALL + 30_150, tid=10**6, side='A', px='1',
                                                  sz='0.5')]))                           # through the resting bids
        index = next(i for i, f in enumerate(items) if f['received_ms'] > through['received_ms'])
        items = items[:index] + [through] + items[index:]
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, items)
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            self.assertGreater(report['counts']['stale_trades_admitted'], 0)
            self.assertNotIn('stale_trades_not_simulated', report['counts'])
            self.assertNotIn('late_trades_not_simulated', report['counts'])
            self.assertTrue(all(p['reconciliation']['status'] == 'RECONCILED' for p in report['pairs'].values()))
            result = replay_campaign(Path(d)/'capture', Path(d)/'replay', campaign_factory=ContinuousCampaign)
            self.assertEqual(result['status'], 'EXACT_REPLAY')

    def test_exact_replay_of_a_continuous_capture_with_gap(self):
        with tempfile.TemporaryDirectory() as d:
            items = list(stream(gap_at=25_000)) + [at(41_000, 'gap_proof', dict(candles={
                coin: minute_candles('99.5', '100.5') for coin in ('@1', '@107')}))]
            _, report = run(d, items)
            result = replay_campaign(Path(d)/'capture', Path(d)/'replay', campaign_factory=ContinuousCampaign)
            self.assertEqual(result['status'], 'EXACT_REPLAY')
            self.assertEqual(result['report']['portfolio'], report['portfolio'])
            self.assertEqual(result['report']['gaps'], report['gaps'])

    def test_trade_identity_retention_prunes_only_old_identities(self):
        with tempfile.TemporaryDirectory() as d:
            campaign, _ = run(d, stream())
            ids = campaign.trade_ids['@107']
            recent = len(ids)
            ids['1:@107:7'] = (None, None, 'A', 1)
            campaign._prune_trade_ids()
            self.assertNotIn('1:@107:7', ids)
            self.assertEqual(len(ids), recent)

    def test_events_of_one_exchange_ms_are_all_queued_before_one_step(self):
        """Regression (live smoke 2026-10-23): one block stamps book, bbo and trades with the same ms; stepping
        after the first of them let an order event at that ms precede the rest (Paper causality fail-stop)."""
        with tempfile.TemporaryDirectory() as d:
            h = continuous_header()
            capture = HyperliquidRecording(Path(d)/'capture', header=h)
            campaign = ContinuousCampaign(Path(d)/'runtime', h, capture)
            try:
                for frame in stream(15):
                    campaign.process(frame)
                self.assertEqual(campaign.status, 'PAPER_TRIAL')
                session = campaign.sessions['@107']
                t = max(campaign.frontier['@107'], session.paper.current_time_ms) + 10
                levels = [[dict(px='99', sz='100', n=1)], [dict(px='101', sz='100', n=1)]]
                queued, steps = [], []
                original_on_trade, original_step = session.on_trade, campaign._step
                session.on_trade = lambda raw, received: (queued.append(raw['time']), original_on_trade(raw, received))[1]
                campaign._step = lambda coin, at, frame, kill=False: (
                    steps.append((at, sum(q >= t for q in queued))) if at >= t else None,
                    original_step(coin, at, frame, kill))[1]
                for k, (channel, raw) in enumerate((
                        ('l2Book', dict(coin='@107', time=t, levels=levels)),
                        ('trades', dict(coin='@107', time=t, tid=900001, side='A', px='99', sz='0.5')),
                        ('trades', dict(coin='@107', time=t, tid=900002, side='B', px='101', sz='0.5')),
                        ('trades', dict(coin='@107', time=t + 1, tid=900003, side='B', px='101', sz='0.5')))):
                    heapq.heappush(campaign.pending['@107'], (raw['time'], 10**6 + k, channel, raw, 2_000_000))
                campaign._drain('@107', t + 1, at(15_100, 'clock', {}))
                self.assertEqual(steps, [(t, 2), (t + 1, 3)])
            finally:
                campaign.close_resources()
                capture.close(False, 'TEST')

    def test_fast_l2_feed_is_explicit_to_the_continuous_campaign(self):
        from orchestration.hyperliquid_campaign import HyperliquidCampaign
        with tempfile.TemporaryDirectory() as d:
            h = dict(continuous_header(), l2_fast=True)
            capture = HyperliquidRecording(Path(d)/'capture', header=h)
            try:
                with self.assertRaisesRegex(ValueError, 'FAST_PAPER_FEED_REQUIRES_VERIFIED_V2_PLAN'):
                    HyperliquidCampaign(Path(d)/'finite', h, capture)
            finally:
                capture.close(False, 'TEST')
        with tempfile.TemporaryDirectory() as d:
            h = dict(continuous_header(), l2_fast=True)
            fast = [dict(f, data=dict(f['data'], fast=True)) if f['channel'] == 'l2Book' else f for f in stream()]
            capture = HyperliquidRecording(Path(d)/'capture', header=h)
            campaign = ContinuousCampaign(Path(d)/'runtime', h, capture)
            for frame in fast:
                campaign.process(frame)
            report = campaign.finish()
            capture.close()
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            self.assertGreater(report['counts'].get('simulated_fill_events', 0), 0)

    def test_settings_are_required(self):
        with tempfile.TemporaryDirectory() as d:
            h = header()
            capture = HyperliquidRecording(Path(d)/'capture', header=h)
            try:
                with self.assertRaises(ValueError):
                    ContinuousCampaign(Path(d)/'runtime', h, capture)
            finally:
                capture.close(False, 'TEST')


class EvaluateTests(unittest.TestCase):
    CRITERIA = dict(min_hours=72, min_sell_fills=20, robustness_replay_queue_multiplier=2, alpha_metric='alpha_vs_buy_hold')

    def report(self, net, alpha, sells=25, hours=80):
        return dict(status='STOPPED_WITH_HELD_CAPITAL', campaign_stop_reason=None, run=dict(seconds_elapsed=hours*3600),
                    pairs={'@107': dict(filled_orders_by_side=dict(BID=40, ASK=sells))},
                    portfolio=dict(net_return=net, alpha_vs_buy_hold=alpha))

    def test_declared_verdicts(self):
        self.assertEqual(evaluate(self.report('0.01', '0.002'), self.CRITERIA)['verdict'], 'PASS')
        self.assertEqual(evaluate(self.report('0.01', '-0.002'), self.CRITERIA)['verdict'], 'FAIL')
        self.assertEqual(evaluate(self.report('0.01', '0.002', sells=3), self.CRITERIA)['verdict'],
                         'INCONCLUSIVE_FEW_ROUND_TRIPS')
        self.assertEqual(evaluate(self.report('0.01', '0.002', hours=10), self.CRITERIA)['verdict'],
                         'INCONCLUSIVE_SHORT_RUN')


if __name__ == '__main__':
    unittest.main()
