"""Continuous multi-day Hyperliquid public-data Paper over the native campaign (U1, Risk, OMS, Paper, Accounting).

Differences from the finite campaign, each explicit and recorded:
- Admission: operator-chosen coins, PAPER ONLY, not Registry-qualified (no selector gates, no receipt).
- Time: every frame carries outward exchange-time bounds from the Hyperliquid multi-epoch session Clock
  (`exchange_now_ms`, `processing_exchange_now_ms`); the local wall clock is never used as exchange time.
- Public gaps: a reconnect is not quarantine. The gap is proven fill-free from 1m candles (a resting bid at P can
  only fill on a trade at <= P, so a candle low above P over every gap minute excludes it; symmetric for asks).
  An unprovable gap stops the run (STOPPED_GAP_FILL_AMBIGUOUS); nothing is backfilled or repaired.
- Late or stale public trades are never simulated; one that could have touched a resting order stops the run.
- Trade-identity dedupe keeps a bounded exchange-time retention instead of a lifetime budget.
"""
from decimal import Decimal as D

from orchestration.hyperliquid_campaign import HyperliquidCampaign

GAP_PROOF = 'MINUTE_CANDLE_RANGE_V1'
MINUTE_MS = 60_000


class ContinuousCampaign(HyperliquidCampaign):
    ADMITTED = ('OPERATOR_EXPLICIT_PAPER_ONLY',)
    FUTURE_TOLERANCE_MS = 0  # outward Clock bounds replace the wall-clock tolerance
    # Non-fast l2Book arrives every ~5.4 s (live 2026-10-23), beyond the 5 s Paper Risk freshness; the fast feed
    # (~0.5 s, five-level prefix) keeps depth fresh. Levels it omits stay UNKNOWN to Paper, never empty queues.
    FAST_L2_ALLOWED = True

    def __init__(self, root, header, capture):
        settings = header.get('continuous')
        if (type(settings) is not dict or settings.get('gap_proof') != GAP_PROOF
                or type(settings.get('trade_id_retention_ms')) is not int or settings['trade_id_retention_ms'] < MINUTE_MS):
            raise ValueError('CONTINUOUS_SETTINGS_REQUIRED')
        super().__init__(root, header, capture)
        self.retention_ms = settings['trade_id_retention_ms']
        self.open_gap = None
        self.gaps = []
        self.clock_epochs = []
        self.last_trade_ms = {}
        self.stop_reason = None
        self._steps = 0

    # -- admission and time ------------------------------------------------------------------------
    def select(self, frame):
        if self.selection is not None:
            raise ValueError('SHORTLIST_FROZEN_WITH_CAPITAL_NO_ROTATION')
        coins = list(self.instruments)
        self.selection = dict(mode='OPERATOR_EXPLICIT_COINS', selector='NOT_USED', ranking=coins,
                              selection=[dict(symbol=coin) for coin in coins])
        self._start_selection(frame)

    def _paper_admission(self, coin, profile, frame):
        return dict(status='OPERATOR_EXPLICIT_PAPER_ONLY', scope='PUBLIC_DATA_LOCAL_PAPER_ONLY',
                    registry='NOT_QUALIFIED', live=False)

    def _exchange_now(self, frame, *, processing):
        bounds = frame.get('processing_exchange_now_ms' if processing else 'exchange_now_ms')
        if type(bounds) is not list or len(bounds) != 2 or any(type(v) is not int for v in bounds) or bounds[0] > bounds[1]:
            raise ValueError('EXCHANGE_CLOCK_BOUNDS_REQUIRED')
        return tuple(bounds)

    # -- recorded runner channels --------------------------------------------------------------------
    def _extra_channel(self, frame):
        channel, data = frame['channel'], frame['data']
        if channel == 'clock_epoch':
            self.clock_epochs.append(dict(index=data['epoch']['index'], epoch_id=data['epoch_id'],
                                          received_ms=frame['received_ms']))
            return True
        if channel == 'gap_proof':
            self._prove_gap(frame)
            return True
        if channel in ('l2Book', 'bbo', 'trades') and self.sessions:
            for raw in (data if channel == 'trades' else [data]):
                coin = raw.get('coin') if type(raw) is dict else None
                if coin not in self.sessions or type(raw.get('time')) is not int:
                    continue
                if channel == 'trades':
                    if self.open_gap is not None and coin not in self.open_gap['resumed']:
                        # First trades message after a reconnect is the venue's recent-trades snapshot; every
                        # trade after its receipt is streamed, so the unobserved interval ends at this bound.
                        self.open_gap['resumed'][coin] = self._exchange_now(frame, processing=False)[1]
                    self.last_trade_ms[coin] = max(self.last_trade_ms.get(coin, 0), raw['time'])
        return False

    # -- gaps ---------------------------------------------------------------------------------------
    def _on_gap(self, frame):
        if not self.sessions:
            return super()._on_gap(frame)
        self.counts['public_gaps'] += 1
        if self.open_gap is None:
            self.open_gap = dict(received_ms=frame['received_ms'], reason=frame['data'].get('reason'), resumed={},
                start_ms={coin: self.last_trade_ms.get(coin, session.paper.current_time_ms)
                          for coin, session in self.sessions.items()},
                orders={coin: set() for coin in self.sessions})
        else:
            self.open_gap['resumed'] = {}  # a second disconnect before the proof extends the same gap
        self._note_resting_orders()

    def _note_resting_orders(self):
        for coin, session in self.sessions.items():
            self.open_gap['orders'][coin].update((o.side, D(str(o.price))) for o in session.store.active_orders(coin))

    def _prove_gap(self, frame):
        gap, data = self.open_gap, frame['data']
        if gap is None or self.status != 'PAPER_TRIAL':
            self.counts['gap_proofs_ignored'] += 1
            return
        self._note_resting_orders()
        verdicts = {}
        for coin in self.sessions:
            start = gap['start_ms'][coin]
            end = gap['resumed'].get(coin, self._exchange_now(frame, processing=False)[1])
            verdicts[coin] = self._gap_verdict(coin, start, end, gap['orders'][coin], data)
        record = dict(received_ms=gap['received_ms'], reason=gap['reason'], verdicts=verdicts,
                      error=data.get('error'))
        self.gaps.append(record)
        self.open_gap = None
        if data.get('error') or any(v['status'] != 'PROVEN_FILL_FREE' for v in verdicts.values()):
            self._stop('GAP_FILL_AMBIGUOUS')

    @staticmethod
    def _gap_verdict(coin, start, end, orders, data):
        minutes = range(start // MINUTE_MS * MINUTE_MS, end // MINUTE_MS * MINUTE_MS + 1, MINUTE_MS)
        candles = {c['t']: c for c in (data.get('candles') or {}).get(coin, []) if type(c) is dict and type(c.get('t')) is int}
        missing = [m for m in minutes if m not in candles]
        bids = [p for side, p in orders if side == 'BID']
        asks = [p for side, p in orders if side == 'ASK']
        verdict = dict(start_ms=start, end_ms=end, minutes=len(minutes), resting_bids=len(bids), resting_asks=len(asks))
        if not bids and not asks:
            return dict(verdict, status='PROVEN_FILL_FREE', basis='NO_RESTING_ORDERS')
        if missing:
            return dict(verdict, status='AMBIGUOUS', basis='MINUTE_CANDLES_MISSING', missing=len(missing))
        low = min(D(candles[m]['l']) for m in minutes)
        high = max(D(candles[m]['h']) for m in minutes)
        verdict.update(low=str(low), high=str(high))
        if (bids and low <= max(bids)) or (asks and high >= min(asks)):
            return dict(verdict, status='AMBIGUOUS', basis='GAP_RANGE_REACHES_RESTING_ORDER')
        return dict(verdict, status='PROVEN_FILL_FREE', basis='GAP_RANGE_EXCLUDES_RESTING_ORDERS')

    def _stop(self, reason):
        self.stop_reason = reason
        self.status = 'STOPPED_' + reason
        self.errors.append(reason)
        for session in self.sessions.values():
            session.paper.invalidate_run()
        self._persist()

    # -- unsimulated trades -------------------------------------------------------------------------
    def _could_touch(self, coin, raw):
        price = D(raw['px'])
        for order in self.sessions[coin].store.active_orders(coin):
            if order.side == 'BID' and raw['side'] == 'A' and price <= D(str(order.price)):
                return True
            if order.side == 'ASK' and raw['side'] == 'B' and price >= D(str(order.price)):
                return True
        return False

    def _unsimulated_trade(self, coin, raw, counter):
        self.counts[counter] += 1
        if coin in self.sessions and self.status == 'PAPER_TRIAL' and self._could_touch(coin, raw):
            self._stop('UNSIMULATED_TRADE_COULD_FILL')

    def _stale_trade(self, coin, raw, frame):
        if not self.sessions:
            return super()._stale_trade(coin, raw, frame)
        self._unsimulated_trade(coin, raw, 'stale_trades_not_simulated')

    def _late_event(self, coin, channel, raw):
        if channel == 'trades':
            self._unsimulated_trade(coin, raw, 'late_trades_not_simulated')
        else:
            self.counts['late_book_events_not_simulated'] += 1

    # -- bounded memory -----------------------------------------------------------------------------
    def _step(self, coin, exchange_ms, frame, kill=False):
        super()._step(coin, exchange_ms, frame, kill)
        if self.open_gap is not None:
            self._note_resting_orders()
        self._steps += 1
        if self._steps % 1000 == 0:
            self._prune_trade_ids()

    def _prune_trade_ids(self):
        for coin, session in self.sessions.items():
            horizon = self.frontier[coin] - self.retention_ms
            for ids in (self.trade_ids[coin], session._public_trade_ids):
                for key in [k for k, terms in ids.items() if terms[3] < horizon]:
                    del ids[key]

    # -- report -------------------------------------------------------------------------------------
    def report(self):
        report = super().report()
        for coin, row in report['pairs'].items():
            orders = tuple(self.sessions[coin].store.orders_by_client_id.values())
            row['filled_orders_by_side'] = {side: sum(o.side == side and o.filled_quantity > 0 for o in orders)
                                            for side in ('BID', 'ASK')}
        report.update(schema='STARK_HL_CONTINUOUS_REPORT_V1', admission='OPERATOR_EXPLICIT_PAPER_ONLY; NOT_REGISTRY_QUALIFIED',
                      campaign_stop_reason=self.stop_reason, gaps=self.gaps, open_gap=self.open_gap is not None,
                      clock_epochs=self.clock_epochs, time_source='HYPERLIQUID_MULTI_EPOCH_EXCHANGE_STATUS_CLOCK')
        return report
