"""Bounded, receive-causal Hyperliquid observation feeding the native V1 math.

Public trade-conditioned moves are proxies, never own fills. Truncated depth is
UNAVAILABLE for the requested full band, never padded. V2 has no promotion path.
"""
from bisect import bisect_left
from dataclasses import asdict, dataclass
import math
from decimal import Decimal

from market_data.market_files.hyperliquid_spot import L2SnapshotBook
from market_data.market_files.hyperliquid_events import trade_identity, bbo_fields
from pair_selection.selector_files import pair_metrics_updated as metrics
from pair_selection.selector_files.pair_selector import build_pair_profile, select_pairs
from pair_selection.selector_files.research_selector_v2 import evaluate_campaign


@dataclass(frozen=True)
class ObservationPolicy:
    freshness_ms: int = 5000
    depth_band_bps: float = 10.
    max_rows_per_coin: int = 20000
    max_trades_per_coin: int = 100000
    volatility_horizon_seconds: float = 1.
    volatility_window: int = 5
    max_markout_lag_seconds: float = .25

    def __post_init__(self):
        for n in ('freshness_ms', 'max_rows_per_coin', 'max_trades_per_coin', 'volatility_window'):
            if type(getattr(self, n)) is not int or getattr(self, n) < 1:
                raise ValueError('positive resource/time limits required')
        if not 0 < self.depth_band_bps <= 1000 or not math.isfinite(self.volatility_horizon_seconds) or not 0 < self.volatility_horizon_seconds:
            raise ValueError('invalid observation geometry/horizon')
        if not math.isfinite(self.max_markout_lag_seconds) or self.max_markout_lag_seconds<0:raise ValueError('invalid markout lag')


class HyperliquidObserver:
    def __init__(self, instruments, policy):
        self.instruments, self.policy = dict(instruments), policy
        self.books = {c: L2SnapshotBook(i, policy.depth_band_bps/100) for c,i in instruments.items()}
        self.rows = {c: [] for c in instruments};self.mids = {c: [] for c in instruments}
        self.trades = {c: [] for c in instruments};self.trade_ids = {c: {} for c in instruments}
        self.channel_receipts = {c: {k: [] for k in ('l2Book','bbo','trades')} for c in instruments}
        self.generation = 0;self.last_receive = -1;self.duplicates = 0
        self.epochs={c:0 for c in instruments}
        self._bbo_last={}

    def _invalidate(self,coin,received_ms):
        if len(self.rows[coin])>=self.policy.max_rows_per_coin:raise ValueError('OBSERVATION_ROW_BUDGET_EXHAUSTED')
        self.generation+=1;self.epochs[coin]=self.generation
        self.books[coin].invalidate()
        self.rows[coin].append((received_ms/1000,None,None,None,self.epochs[coin]))

    def event(self, channel, raw, received_ms):
        if type(received_ms) is not int or received_ms < self.last_receive:
            raise ValueError('receive clock regression')
        self.last_receive = received_ms
        if channel == 'clock':return  # observed local deadline, never a market heartbeat
        if channel == 'gap':
            for coin in self.books:self._invalidate(coin,received_ms)
            return
        coin = raw.get('coin')
        if coin not in self.books:raise ValueError('unsubscribed instrument')
        if len(self.rows[coin]) >= self.policy.max_rows_per_coin or len(self.mids[coin]) >= self.policy.max_rows_per_coin*2:
            raise ValueError('OBSERVATION_ROW_BUDGET_EXHAUSTED')
        receipts = self.channel_receipts[coin][channel]
        if len(receipts) >= self.policy.max_trades_per_coin:
            raise ValueError('OBSERVATION_CHANNEL_BUDGET_EXHAUSTED')
        receipts.append(received_ms)
        if channel == 'l2Book':
            try:accepted = self.books[coin].apply(raw, received_ms)
            except (ValueError, ArithmeticError):
                self._invalidate(coin,received_ms)
                return
            if not accepted:return
            fields = self.books[coin].raw_state_fields()
            bid, ask = fields['best_bid'], fields['best_ask']
            self.rows[coin].append((received_ms/1000,metrics.spread_bps(bid,ask),
                fields['bid_depth'] if fields['bid_depth_band_covered'] else None,
                fields['ask_depth'] if fields['ask_depth_band_covered'] else None,self.epochs[coin]))
            self.mids[coin].append((received_ms/1000,(bid+ask)/2,self.epochs[coin]))
        elif channel == 'bbo':
            bid,ask = bbo_fields(raw,coin)
            terms=(bid,ask,*(Decimal(x['sz']) for x in raw['bbo']))
            prior=self._bbo_last.get(coin)
            if prior and raw['time']<=prior[0]:
                if raw['time']==prior[0] and terms!=prior[1]:raise ValueError('CONFLICTING_PUBLIC_BBO')
                return
            self._bbo_last[coin]=(raw['time'],terms)
            self.mids[coin].append((received_ms/1000,(bid+ask)/2,self.epochs[coin]))
        elif channel == 'trades':
            key,terms = trade_identity(raw,coin);prior = self.trade_ids[coin].get(key)
            if prior is not None:
                if prior != terms:raise ValueError('CONFLICTING_PUBLIC_TRADE_ID')
                self.duplicates += 1;return
            if len(self.trade_ids[coin]) >= self.policy.max_trades_per_coin:
                raise ValueError('OBSERVATION_TRADE_BUDGET_EXHAUSTED')
            self.trade_ids[coin][key] = terms
            prior_mid = self.mids[coin][-1] if self.mids[coin] else None
            self.trades[coin].append(dict(at=received_ms/1000,price=float(raw['px']),size=float(raw['sz']),
                side='BID' if raw['side']=='A' else 'ASK',generation=self.epochs[coin],
                entry_mid=prior_mid[1] if prior_mid and prior_mid[2]==self.epochs[coin] and received_ms/1000-prior_mid[0]<=self.policy.freshness_ms/1000 else None))
        else:raise ValueError('unsupported public channel')

    def evaluate(self, start_ms, end_ms, selector_config, *, order_notional, participation=.1):
        if not 0 <= start_ms < end_ms or end_ms > self.last_receive:
            raise ValueError('window must be known at evaluation time')
        start,end = start_ms/1000,end_ms/1000
        profiles=[];details={}
        for coin in sorted(self.books):
            rows=[r for r in self.rows[coin] if start<=r[0]<=end]
            spreads=[(r[0],r[1]) for r in rows];bids=[(r[0],r[2]) for r in rows];asks=[(r[0],r[3]) for r in rows]
            mids=[m for m in self.mids[coin] if start<=m[0]<=end]
            returns=[];vols=[]
            for gen in sorted({m[2] for m in mids}):
                epoch_returns=metrics.fixed_horizon_returns([(t,m) for t,m,g in mids if g==gen],
                    self.policy.volatility_horizon_seconds,self.policy.max_markout_lag_seconds)
                returns+=epoch_returns
                vols+=metrics.rolling_volatility(epoch_returns,self.policy.volatility_window)
            markouts={s:{1.:[],5.:[]} for s in ('BID','ASK')};moves={s:{1.:[],5.:[]} for s in ('BID','ASK')}
            times=[m[0] for m in mids]
            for trade in self.trades[coin]:
                if not start<=trade['at']<=end or trade['entry_mid'] is None:continue
                for h in (1.,5.):
                    j=bisect_left(times,trade['at']+h)
                    if j==len(mids) or times[j]>trade['at']+h+self.policy.max_markout_lag_seconds:continue
                    if mids[j][2]!=trade['generation']:continue
                    mo=metrics.markout_bps(trade['price'],mids[j][1],trade['side'])
                    move=metrics.post_fill_move_bps(trade['price'],trade['entry_mid'],mids[j][1],trade['side'])
                    if mo is not None:markouts[trade['side']][h].append(mo)
                    if move is not None:moves[trade['side']][h].append(move)
            profile=build_pair_profile(coin,start,end,spreads,bids,asks,returns,vols,
                selector_config.min_spread_mean_bps,order_notional,participation,[10.,100.],
                self.policy.volatility_horizon_seconds,self.policy.volatility_window,
                self.policy.freshness_ms/1000,metrics.markout_profile(markouts['BID'],markouts['ASK']),
                metrics.markout_profile(moves['BID'],moves['ASK']))
            profiles.append(profile)
            details[coin]=dict(profile=asdict(profile),capabilities={k:len([t for t in v if start_ms<=t<=end_ms])
                 for k,v in self.channel_receipts[coin].items()},
                 depth_semantics='FULL_BAND_OR_UNAVAILABLE',post_fill_semantics='PUBLIC_TRADE_PROXY_NOT_OWN_FILL',
                 simultaneous_coverage_lower_bound=profile.coverage_ratio,
                 source_policy=asdict(self.policy),known_at_ms=end_ms)
        selected=select_pairs(profiles,selector_config)
        return dict(profiles=details,selection=[asdict(r) for r in selected],
                    ranking=[r.symbol for r in selected if r.eligible and r.rankable],
                    v2_shadow=dict(status='NOT_ASSESSABLE',promotion_allowed=False,
                        native_design_check=evaluate_campaign([],{}),
                        reason='HL_FIXED_WINDOWS_CATEGORY_AND_STATISTICAL_ASSUMPTIONS_NOT_QUALIFIED'))
