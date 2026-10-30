"""Continuous multi-day Hyperliquid public-data Paper over the native campaign (U1, Risk, OMS, Paper, Accounting).

Differences from the finite campaign, each explicit and recorded:
- Admission: operator-chosen coins, PAPER ONLY, not Registry-qualified (no selector gates, no receipt).
- Time: every frame carries outward exchange-time bounds from the Hyperliquid multi-epoch session Clock
  (`exchange_now_ms`, `processing_exchange_now_ms`); the local wall clock is never used as exchange time.
- Public gaps: a reconnect is not quarantine. First proof: the venue's recent-trades snapshot sent on resubscribe;
  when it reaches back past the last trade observed before the gap (it overlaps a known trade, or starts earlier),
  it holds every trade of the gap, and only a gap trade at or through a resting price is ambiguous. Fallback: 1m
  candles (a bid at P fills only on a trade at <= P, so a low above P over every gap minute excludes it); a minute
  without a candle is empty only when the response has a later candle. An unprovable gap stops the run
  (STOPPED_GAP_FILL_AMBIGUOUS); nothing is backfilled or repaired. Live 2026-10-24: 3 gaps, the snapshot covered
  each with zero trades inside, yet the candle-only proof stopped the 10 h run at the third.
- Quiet candle tail (G2): Hyperliquid publishes a 5m candle only once a later trade exists, so a coin with no trade
  since its newest candle looks stale. When the newest trade seen since the latest (re)subscription (the venue's
  recent-trades snapshot holds it) is not after that candle, and the exchange-time lower bound is past each missing
  boundary by QUIET_PROOF_MARGIN_MS, the missing candles are the venue's empty ones (OHLC = previous close, volume 0)
  and are appended for the policy; a trade later seen inside them is counted (quiet_tail_contradicted). Live
  2026-10-24 (24 h run): @260 had traded last 1792861696830, before its newest candle's end, and was refused.
- Late public trades (behind Paper's time) are never simulated. One that could have touched a resting order stops
  the run, except in the recent-trades snapshot after a reconnect (up to 30 trades, some minutes old): its trades
  before the gap were streamed live, and unobserved ones inside it are judged by the gap proof. Live 2026-10-25
  (24 h run, third reconnect): already simulated trades re-sent by the snapshot stopped the run as unsimulated.
- Stale public trades (older than the freshness limit against the Clock) are admitted to the ordered Paper path
  when they are within half the trade-identity retention, so dedupe still recognises a repeat. Hyperliquid's feed
  falls seconds behind the true instant in episodes (live 2026-10-30 00:18 UTC: 6.6 s for 2 min), and the 10-30b run
  stopped on such a trade. Paper time is the events' exchange time, and the observed data lag is already added to
  every order latency, so a uniformly late stream stays causal. A trade out of order is still late and stops the
  run; an older one is unsimulated, as before.
- Trade-identity dedupe keeps a bounded exchange-time retention instead of a lifetime budget.
- Equity history: drawdowns are tracked exactly per step, but the kept curve is thinned to one point per
  CURVE_SAMPLE_MS of local time (a per-step curve grew ~14k points per 20 min of 3 pairs).
- OMS audit: the long-run bounded mode (AuditTrail.discard_before) forgets entries already written to the journal;
  orders still working stay pinned, so every index query answers as before. Only orders terminal for at least
  RETIRE_AFTER_MS, with no cancel attempt pending, leave the indexes (no response can still reach them).
- G2 (docs/GRID_V2_ECONOMICS): the start base is a simulated TAKER buy at the best ask (spread and taker fee paid,
  recorded); the report adds alpha versus the average base exposure, the metric the G2 experiment decided on.
  The buy runs before the first Risk decision, so admission applies Risk's abnormal-spread limit to the admission
  book itself: a coin whose seed Risk would veto is refused (live 2026-10-27: @245 was seeded across a 2346 bp spread).
"""
from decimal import Decimal as D

from accounting.accounting_files.accounting_models import AccountingState
from oms.oms_files.hyperliquid_order_terms import canonical_size
from oms.oms_files.order_models import OrderStatus
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from orchestration.hyperliquid_policy import paper_risk_config
from integration.integration_files.hyperliquid_campaign_session import G2_CANDLE_MS
from quote_engine.quote_files.adaptive_grid import G2Config, closed_g2_inputs, grid_spacing

GAP_PROOF = 'MINUTE_CANDLE_RANGE_V1'
MINUTE_MS = 60_000
CURVE_SAMPLE_MS = 60_000
RETIRE_AFTER_MS = 60_000
TERMINAL = (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED)


class ContinuousCampaign(HyperliquidCampaign):
    ADMITTED = ('OPERATOR_EXPLICIT_PAPER_ONLY',)
    FUTURE_TOLERANCE_MS = 0  # outward Clock bounds replace the wall-clock tolerance
    # Non-fast l2Book arrives every ~5.4 s (live 2026-10-23), beyond the 5 s Paper Risk freshness; the fast feed
    # (~0.5 s, five-level prefix) keeps depth fresh. Levels it omits stay UNKNOWN to Paper, never empty queues.
    FAST_L2_ALLOWED = True
    CURVE_SAMPLE_MS = CURVE_SAMPLE_MS
    RETIRE_AFTER_MS = RETIRE_AFTER_MS
    BOUND_EVERY_STEPS = 1000
    # Live 2026-10-24: a selected coin's candles were one 5m boundary stale at admission and the coin was refused for
    # the whole run, leaving a third of the capital idle. The wait covers a late refresh; a coin with no trade since
    # its newest candle (the 24 h run's actual cause) needs the quiet-tail proof instead.
    ADMISSION_WAIT_MS = 180_000
    QUIET_PROOF_MARGIN_MS = 5_000    # a trade before a boundary has reached the feed once exchange time is this past it

    def __init__(self, root, header, capture):
        settings = header.get('continuous')
        if (type(settings) is not dict or settings.get('gap_proof') != GAP_PROOF
                or type(settings.get('trade_id_retention_ms')) is not int or settings['trade_id_retention_ms'] < MINUTE_MS):
            raise ValueError('CONTINUOUS_SETTINGS_REQUIRED')
        g2 = settings.get('g2')
        if (header.get('config', {}).get('policy') == 'G2') != (g2 is not None):
            raise ValueError('G2_SETTINGS_REQUIRED_FOR_G2_ONLY')  # before the base class takes the session lease
        g2_config = None if g2 is None else G2Config(**g2['config'])
        super().__init__(root, header, capture)
        self.retention_ms = settings['trade_id_retention_ms']
        self.open_gap = None
        self.gaps = []
        self.clock_epochs = []
        self.last_trade_ms = {}
        self.stop_reason = None
        self._steps = 0
        self.g2_config = g2_config
        self.g2_taker_fee = None if g2 is None else D(g2['start_taker_fee'])
        self.start_allocations = {}
        self.exposure = {}                          # coin -> [sum of sampled base exposure, samples, last sample ms]
        self.pair_drawdown = {}                     # coin -> [peak, max drawdown], exact over every step
        self.retired_orders = {}                    # coin -> client order IDs retired from the audit indexes
        self.portfolio_drawdown = None              # [latest equity per coin, peak, max drawdown], exact
        self.newest_trade = {}                      # coin -> newest trade time seen since the latest (re)subscription
        self.quiet_spans = {}                       # coin -> (newest real candle end, newest appended empty candle end)
        self._quiet_cache = {}
        self._resubscribe_snapshot = None           # coin whose recent-trades snapshot the current frame carries

    # -- admission and time ------------------------------------------------------------------------
    def select(self, frame):
        if self.selection is not None:
            raise ValueError('SHORTLIST_FROZEN_WITH_CAPITAL_NO_ROTATION')
        known = self._exchange_now(frame, processing=False)[0]
        deadline = self.start_ms + self.config.observation_seconds*1000 + self.ADMISSION_WAIT_MS
        if frame['received_ms'] < deadline and not all(self._policy_inputs_ready(c, known) for c in self.instruments):
            self.counts['admission_waits_for_fresh_inputs'] += 1
            return                                      # the base campaign calls select() again on the next frame
        coins = list(self.instruments)
        self.selection = dict(mode='OPERATOR_EXPLICIT_COINS', selector='NOT_USED', ranking=coins,
                              selection=[dict(symbol=coin) for coin in coins])
        self._start_selection(frame)

    def _paper_admission(self, coin, profile, frame):
        return dict(status='OPERATOR_EXPLICIT_PAPER_ONLY', scope='PUBLIC_DATA_LOCAL_PAPER_ONLY',
                    registry='NOT_QUALIFIED', live=False)

    def _policy_inputs_ready(self, coin, known):
        if self.config.policy != 'G2':
            return super()._policy_inputs_ready(coin, known)
        return closed_g2_inputs(self._quiet_tail(coin, known), known) is not None

    def _allocated_budget_veto(self, coin, budget, frame):
        if self.config.policy != 'G2':
            return super()._allocated_budget_veto(coin, budget, frame)
        s, rule = self.observer.books[coin].snapshot, paper_risk_config(self.config, budget).abnormal_spread
        bid, ask = s.bids[0].price, s.asks[0].price
        if rule.enabled and (ask - bid)/(bid + (ask - bid)/2)*10000 > rule.limit:
            return 'G2_SEED_RISK_VETO:ABNORMAL_SPREAD'
        return super()._allocated_budget_veto(coin, budget, frame)

    def _initial_allocation(self, coin, budget, book, known):
        if self.config.policy != 'G2':
            return super()._initial_allocation(coin, budget, book, known)
        config, instrument = self.g2_config, self.instruments[coin]
        _, sigma, _, _ = closed_g2_inputs(self._quiet_tail(coin, known), known)
        spacing = grid_spacing(config, sigma)
        ask = D(str(book.snapshot.asks[0].price))
        gross = canonical_size(budget*D(repr(config.start_base))/ask, instrument.sz_decimals)
        fee = gross*self.g2_taker_fee                       # a buy pays its fee in the received base token
        base, spent = gross - fee, gross*ask
        state = AccountingState(coin, base, budget - spent, spent/base if base else None, D(0), fee*ask)
        n = config.levels
        seed = [(-j, base/n, ask*(1 + j*D(repr(spacing)))) for j in range(1, n + 1)] if base else []
        self.start_allocations[coin] = dict(mode='SIMULATED_TAKER_AT_BEST_ASK', price=str(ask), gross=str(gross),
                                            fee_base=str(fee), spent_quote=str(spent), spacing=spacing)
        return state, dict(g2=dict(config=config, lot_notional=budget/n, seed=seed))

    def _exchange_now(self, frame, *, processing):
        bounds = frame.get('processing_exchange_now_ms' if processing else 'exchange_now_ms')
        if type(bounds) is not list or len(bounds) != 2 or any(type(v) is not int for v in bounds) or bounds[0] > bounds[1]:
            raise ValueError('EXCHANGE_CLOCK_BOUNDS_REQUIRED')
        return tuple(bounds)

    # -- recorded runner channels --------------------------------------------------------------------
    def _extra_channel(self, frame):
        channel, data = frame['channel'], frame['data']
        self._resubscribe_snapshot = None
        if channel == 'clock_epoch':
            self.clock_epochs.append(dict(index=data['epoch']['index'], epoch_id=data['epoch_id'],
                                          received_ms=frame['received_ms']))
            return True
        if channel == 'gap_proof':
            self._prove_gap(frame)
            return True
        if channel == 'trades':
            self._note_trade_times(data)
        if channel == 'trades' and self.sessions and self.open_gap is not None:
            self._note_trade_snapshot(data)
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
                        self._resubscribe_snapshot = coin
                    self.last_trade_ms[coin] = max(self.last_trade_ms.get(coin, 0), raw['time'])
        return False

    # -- gaps ---------------------------------------------------------------------------------------
    def _on_gap(self, frame):
        self.newest_trade = {}                      # unknown until each coin's resubscription snapshot
        if not self.sessions:
            return super()._on_gap(frame)
        self.counts['public_gaps'] += 1
        if self.open_gap is None:
            self.open_gap = dict(received_ms=frame['received_ms'], reason=frame['data'].get('reason'), resumed={},
                start_ms={coin: self.last_trade_ms.get(coin, session.paper.current_time_ms)
                          for coin, session in self.sessions.items()},
                orders={coin: set() for coin in self.sessions}, snapshot={})
        else:
            self.open_gap['resumed'] = {}  # a second disconnect before the proof extends the same gap
            self.open_gap['snapshot'] = {}
        self._note_resting_orders()

    def _note_trade_snapshot(self, data):
        """Record the first trades message of each coin after a reconnect (the venue's recent-trades snapshot):
        whether it reaches back past the last observed trade, and its unobserved trades since then."""
        trades = [t for t in data if type(t) is dict and type(t.get('time')) is int and type(t.get('tid')) is int]
        coin = trades[0].get('coin') if trades else None
        if coin not in self.sessions or coin in self.open_gap['resumed']:
            return
        known, start = self.trade_ids.get(coin, {}), self.open_gap['start_ms'][coin]
        seen = [f"{t['time']}:{coin}:{t['tid']}" in known for t in trades]
        covers = any(seen) or min(t['time'] for t in trades) < start
        inside = [(t.get('side'), t.get('px'), t['time']) for t, old in zip(trades, seen) if not old and t['time'] >= start]
        self.open_gap['snapshot'][coin] = dict(covers=covers, trades=inside)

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
            verdicts[coin] = self._gap_verdict(coin, start, end, gap['orders'][coin], data, gap['snapshot'].get(coin))
        record = dict(received_ms=gap['received_ms'], reason=gap['reason'], verdicts=verdicts,
                      error=data.get('error'))
        self.gaps.append(record)
        self.open_gap = None
        if data.get('error') or any(v['status'] != 'PROVEN_FILL_FREE' for v in verdicts.values()):
            self._stop('GAP_FILL_AMBIGUOUS')

    @staticmethod
    def _gap_verdict(coin, start, end, orders, data, snapshot=None):
        minutes = range(start // MINUTE_MS * MINUTE_MS, end // MINUTE_MS * MINUTE_MS + 1, MINUTE_MS)
        candles = {c['t']: c for c in (data.get('candles') or {}).get(coin, []) if type(c) is dict and type(c.get('t')) is int}
        bids = [p for side, p in orders if side == 'BID']
        asks = [p for side, p in orders if side == 'ASK']
        verdict = dict(start_ms=start, end_ms=end, minutes=len(minutes), resting_bids=len(bids), resting_asks=len(asks))
        if not bids and not asks:
            return dict(verdict, status='PROVEN_FILL_FREE', basis='NO_RESTING_ORDERS')
        if snapshot is not None and snapshot['covers']:
            touching = [t for t in snapshot['trades'] if (t[0] == 'A' and bids and D(t[1]) <= max(bids))
                        or (t[0] == 'B' and asks and D(t[1]) >= min(asks))]
            verdict.update(gap_trades=len(snapshot['trades']))
            if touching:
                return dict(verdict, status='AMBIGUOUS', basis='GAP_TRADE_REACHES_RESTING_ORDER', touching=len(touching))
            return dict(verdict, status='PROVEN_FILL_FREE', basis='TRADE_SNAPSHOT_COVERS_GAP')
        latest = max(candles, default=None)
        # Candles are published in time order: a minute without one, before a later published minute, had no trade.
        missing = [m for m in minutes if m not in candles and (latest is None or latest <= m)]
        if missing:
            return dict(verdict, status='AMBIGUOUS', basis='MINUTE_CANDLES_MISSING', missing=len(missing))
        traded = [m for m in minutes if m in candles]
        verdict.update(empty_minutes=len(minutes) - len(traded))
        if not traded:
            return dict(verdict, status='PROVEN_FILL_FREE', basis='NO_TRADE_IN_GAP_MINUTES')
        low = min(D(candles[m]['l']) for m in traded)
        high = max(D(candles[m]['h']) for m in traded)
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
        """True admits the trade to the ordered Paper path (module docstring: Hyperliquid lag episodes)."""
        if not self.sessions:
            return super()._stale_trade(coin, raw, frame)
        if self.open_gap is not None and coin == self._resubscribe_snapshot:
            self.counts['gap_snapshot_trades_left_to_proof'] += 1
            return False
        if self._exchange_now(frame, processing=False)[1] - raw['time'] <= self.retention_ms // 2:
            self.counts['stale_trades_admitted'] += 1
            return True
        self._unsimulated_trade(coin, raw, 'stale_trades_not_simulated')
        return False

    def _late_event(self, coin, channel, raw):
        if channel == 'trades':
            self._unsimulated_trade(coin, raw, 'late_trades_not_simulated')
        else:
            self.counts['late_book_events_not_simulated'] += 1

    # -- quiet candle tail ---------------------------------------------------------------------------
    def _note_trade_times(self, data):
        for raw in data if type(data) is list else ():
            if type(raw) is dict and raw.get('coin') in self.instruments and type(raw.get('time')) is int:
                coin, time = raw['coin'], raw['time']
                span = self.quiet_spans.get(coin)
                if span is not None and span[0] < time <= span[1]:
                    self.counts['quiet_tail_contradicted'] += 1
                self.newest_trade[coin] = max(self.newest_trade.get(coin, 0), time)

    def _quiet_tail(self, coin, known):
        """The coin's closed candles, plus the empty 5m candles the venue has not published because nothing traded
        since the newest one (module docstring). The same list object is returned until its inputs change."""
        rows = self.candles.get(coin) or []
        if self.config.policy != 'G2' or not rows:
            return rows
        step, newest = G2_CANDLE_MS, self.newest_trade.get(coin)
        proven = (known - self.QUIET_PROOF_MARGIN_MS)//step*step    # boundaries passed by more than the margin
        key = (len(rows), known//step, proven, newest, self.open_gap is None)
        cached = self._quiet_cache.get(coin)
        if cached is not None and cached[0] is rows and cached[1] == key:
            return cached[2]
        last, due, out = max(rows, key=lambda r: r['T']), known//step*step, rows
        if last['T'] < due - 1 and proven >= due and newest is not None and newest <= last['T'] and self.open_gap is None:
            close = last['c']
            out = rows + [dict(t=t, T=t + step - 1, o=close, h=close, l=close, c=close, v='0.0', n=0, quiet=True)
                          for t in range(last['T'] + 1, due, step)]
            self.quiet_spans[coin] = (last['T'], due - 1)
            self.counts['quiet_tail_extensions'] += 1
        self._quiet_cache[coin] = (rows, key, out)
        return out

    # -- bounded memory -----------------------------------------------------------------------------
    def _step(self, coin, exchange_ms, frame, kill=False):
        if self.config.policy == 'G2':
            session = self.sessions[coin]
            candles = self._quiet_tail(coin, self._exchange_now(frame, processing=True)[0])
            if session.candles is not candles:
                session.candles = candles
        curve = self.curves.get(coin)
        before = None if curve is None else len(curve)
        super()._step(coin, exchange_ms, frame, kill)
        if curve is not None and len(curve) > before:
            self._track_equity(coin, curve)
        self._sample_exposure(coin, exchange_ms)
        if self.open_gap is not None:
            self._note_resting_orders()
        self._steps += 1
        if self._steps % self.BOUND_EVERY_STEPS == 0:
            self._prune_trade_ids()
            self._bound_audit()

    def _track_equity(self, coin, curve):
        """The base report's drawdown arithmetic, updated per step; the curve keeps one point per sample period."""
        at, _, value = curve[-1]
        value = D(value)
        pair = self.pair_drawdown.setdefault(coin, [D(self.budgets['allocations'][coin]), D(0)])
        pair[0] = max(pair[0], value)
        pair[1] = max(pair[1], (pair[0] - value)/pair[0])
        if self.portfolio_drawdown is None:
            self.portfolio_drawdown = [{c: D(self.budgets['allocations'][c]) for c in self.sessions},
                                       D(self.config.virtual_quote), D(0)]
        latest, peak, drawdown = self.portfolio_drawdown
        latest[coin] = value
        total = sum(latest.values(), D(self.budgets['idle_quote']))
        peak = max(peak, total)
        self.portfolio_drawdown[1:] = [peak, max(drawdown, (peak - total)/peak)]
        if len(curve) > 1 and at < curve[-2][0] + self.CURVE_SAMPLE_MS:
            del curve[-1]                           # drawdown already counted; keep the sampled history only

    def _sample_exposure(self, coin, exchange_ms):
        """Base value / equity, at most once per exchange minute (deterministic in replay)."""
        session = self.sessions[coin]
        row = self.exposure.setdefault(coin, [0., 0, None])
        if row[2] is not None and exchange_ms < row[2] + MINUTE_MS:
            return
        book = session.book.snapshot
        if book is None:
            return
        mid = (book.bids[0].price + book.asks[0].price)/2
        state = session.accounting
        equity = state.quote_quantity + state.base_quantity*mid
        if equity > 0:
            row[0] += float(state.base_quantity*mid/equity)
            row[1] += 1
            row[2] = exchange_ms

    def _bound_audit(self):
        for coin, session in self.sessions.items():
            audit = session.audit
            if not (audit.index_usable and audit.append_only_intact):
                continue                                # never bound an audit the native checks would refuse
            now, retired = session.guard.last_local_ms or 0, self.retired_orders.setdefault(coin, set())
            leaving = [cid for cid, order in session.store.orders_by_client_id.items()
                       if cid not in retired and order.status in TERMINAL and not order.cancel_pending
                       and order.updated_at_ms <= now - self.RETIRE_AFTER_MS and not session._cancel_attempts.get(cid)]
            audit.discard_before(audit.entry_count(), leaving)
            retired.update(leaving)

    def _prune_trade_ids(self):
        for coin, session in self.sessions.items():
            horizon = self.frontier[coin] - self.retention_ms
            for ids in (self.trade_ids[coin], session._public_trade_ids):
                for key in [k for k, terms in ids.items() if terms[3] < horizon]:
                    del ids[key]

    # -- report -------------------------------------------------------------------------------------
    def report(self):
        report = super().report()
        for coin, (_, drawdown) in self.pair_drawdown.items():
            report['pairs'][coin]['drawdown'] = str(drawdown)        # exact; the kept curve is sampled
        if self.portfolio_drawdown is not None:
            report['portfolio']['drawdown'] = str(self.portfolio_drawdown[2])
        report['portfolio']['curve_sample_ms'] = self.CURVE_SAMPLE_MS
        weighted, budgets = D(0), D(0)
        for coin, row in report['pairs'].items():
            orders = tuple(self.sessions[coin].store.orders_by_client_id.values())
            row['filled_orders_by_side'] = {side: sum(o.side == side and o.filled_quantity > 0 for o in orders)
                                            for side in ('BID', 'ASK')}
            total, samples, _ = self.exposure.get(coin, (0., 0, None))
            exposure = total/samples if samples else None
            row['average_exposure'] = exposure
            alpha = None
            if exposure is not None and row['net_return'] is not None and row['buy_hold_return'] is not None:
                alpha = D(row['net_return']) - D(repr(exposure))*D(row['buy_hold_return'])
                weighted += alpha*D(row['initial_quote'])
                budgets += D(row['initial_quote'])
            row['alpha_vs_average_exposure'] = None if alpha is None else str(alpha)
            row['start_allocation'] = self.start_allocations.get(coin)
            if self.config.policy == 'G2':
                row['g2_open_lots'] = len(self.sessions[coin].g2_lots)
        report['portfolio']['alpha_vs_average_exposure'] = str(weighted/budgets) if budgets else None
        report.update(schema='STARK_HL_CONTINUOUS_REPORT_V1', admission='OPERATOR_EXPLICIT_PAPER_ONLY; NOT_REGISTRY_QUALIFIED',
                      campaign_stop_reason=self.stop_reason, gaps=self.gaps, open_gap=self.open_gap is not None,
                      clock_epochs=self.clock_epochs, time_source='HYPERLIQUID_MULTI_EPOCH_EXCHANGE_STATUS_CLOCK')
        return report
