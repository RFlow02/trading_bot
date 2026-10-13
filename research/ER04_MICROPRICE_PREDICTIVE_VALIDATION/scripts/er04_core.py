"""ER04 core: causal top-of-book state, simple microprice, as-of targets, paired errors, block bootstrap.

Offline research only. Pure standard library. No production imports, no network, no orders.
All ordering uses the receive-monotonic clock of the capturing process; exchange timestamps are
carried for diagnostics only and never decide what was observable at a decision time D.
"""
import bisect
import hashlib
import json
import math
import random
from dataclasses import dataclass
from fractions import Fraction

MS = 1_000_000  # nanoseconds per millisecond
BOOK_CONTRACT = 'BAND_LIMITED_VALIDATED_MEXC_STATE'
CONTINUITY = 'VALIDATED_CONTIGUOUS_LINEAGE'


# ---------------------------------------------------------------------------
# Book observations and validity
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BookObs:
    line: int
    recv_ns: int
    exch_ms: object
    wall_ms: object
    nonce: object
    bid: float
    bid_qty: float
    ask: float
    ask_qty: float
    reason: object = None  # None = valid observation; otherwise the rejection reason

    @property
    def valid(self):
        return self.reason is None


def _positive_number(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def level_reason(payload):
    """Structural validity of the recorded L2 levels; None when valid."""
    bids, asks = payload.get('bids'), payload.get('asks')
    if not isinstance(bids, list) or not isinstance(asks, list) or not bids or not asks:
        return 'EMPTY_SIDE'
    for side in (bids, asks):
        for level in side:
            if not isinstance(level, (list, tuple)) or len(level) < 2:
                return 'INVALID_LEVEL'
            if not _positive_number(level[0]) or not _positive_number(level[1]):
                return 'INVALID_LEVEL'
    if any(bids[i][0] <= bids[i + 1][0] for i in range(len(bids) - 1)):
        return 'UNSORTED_SIDE'
    if any(asks[i][0] >= asks[i + 1][0] for i in range(len(asks) - 1)):
        return 'UNSORTED_SIDE'
    if bids[0][0] >= asks[0][0]:
        return 'CROSSED_OR_LOCKED'
    if payload.get('recorded_bid_touch') != bids[0][0] or payload.get('recorded_ask_touch') != asks[0][0]:
        return 'TOUCH_MISMATCH'
    return None


def static_reason(record):
    timing = record.get('timing') or {}
    if type(timing.get('local_received_monotonic_ns')) is not int:
        return 'MISSING_RECEIVE_TIME'
    p = record.get('payload') or {}
    if p.get('book_validity') != 'ACTIVE':
        return 'NOT_ACTIVE'
    if p.get('continuity_status') != CONTINUITY:
        return 'CONTINUITY_STATUS'
    if p.get('book_contract') != BOOK_CONTRACT:
        return 'BOOK_CONTRACT'
    if p.get('record_truncated') is not False:
        return 'TRUNCATED'
    return level_reason(p)


class ObservationBuilder:
    """Streaming validator for ONE symbol's MARKET_BOOK records, pushed in file (writer) order.

    Sequence checks use only earlier records: lineage/generation identity versus the first valid
    record, strictly increasing nonce, non-decreasing receive time. Invalid records stay on the
    timeline (they invalidate the as-of state) unless they carry no receive time at all.
    """

    def __init__(self):
        self.out, self.ref, self.last_nonce, self.last_recv = [], None, None, None

    def push(self, line, r):
        p, t = r.get('payload') or {}, r.get('timing') or {}
        reason = static_reason(r)
        ident = (p.get('book_lineage_id'), p.get('transport_generation'), r.get('stream_generation'))
        if reason is None:
            if self.ref is None:
                self.ref = ident
            elif ident != self.ref:
                reason = 'LINEAGE_CHANGE'
        nonce = p.get('nonce')
        if reason is None:
            if type(nonce) is not int:
                reason = 'MISSING_NONCE'
            elif self.last_nonce is not None and nonce <= self.last_nonce:
                reason = 'NONCE_NONINCREASING'
        recv = t.get('local_received_monotonic_ns')
        if reason is None and self.last_recv is not None and recv < self.last_recv:
            reason = 'RECEIVE_REGRESSION'
        if reason is None:
            self.last_nonce = nonce
        if type(recv) is int:
            self.last_recv = recv if self.last_recv is None else max(self.last_recv, recv)
        top = (math.nan,) * 4
        if reason is None or reason in ('LINEAGE_CHANGE', 'NONCE_NONINCREASING', 'RECEIVE_REGRESSION', 'TOUCH_MISMATCH'):
            try:
                top = (p['bids'][0][0], p['bids'][0][1], p['asks'][0][0], p['asks'][0][1])
            except (KeyError, IndexError, TypeError):
                pass
        self.out.append(BookObs(line, recv, t.get('exchange_timestamp_ms'), t.get('local_received_wall_clock_ms'),
                                nonce, top[0], top[1], top[2], top[3], reason))


def build_observations(book_records):
    """book_records: iterable of (line, record) for ONE symbol, in file order."""
    b = ObservationBuilder()
    for line, r in book_records:
        b.push(line, r)
    return b.out


def active_events(stream_events):
    """stream_events: iterable of (observed_monotonic_ns, event, book_validity) for ONE symbol.

    Returns a time-sorted list of (ns, is_open). DATA_VALID+ACTIVE opens a validity interval;
    STREAM_START and BOOK_STATE before activation are neutral; every other event closes it.
    """
    out = []
    for ns, event, validity in sorted(stream_events, key=lambda e: e[0]):
        if event == 'DATA_VALID' and validity == 'ACTIVE':
            out.append((ns, True))
        elif event in ('STREAM_START', 'BOOK_STATE') and validity != 'ACTIVE':
            continue
        else:
            out.append((ns, False))
    return out


class SymbolTimeline:
    """Receive-ordered book observations plus causal validity intervals for one symbol."""

    def __init__(self, observations, events, tick):
        self.obs = sorted((o for o in observations if type(o.recv_ns) is int), key=lambda o: (o.recv_ns, o.line))
        self.recv = [o.recv_ns for o in self.obs]
        self.events = list(events)
        self.event_ns = [e[0] for e in self.events]
        self.tick = Fraction(str(tick))
        bad = [0]
        for o in self.obs:
            bad.append(bad[-1] + (0 if o.valid else 1))
        self._bad_prefix = bad  # bad_prefix[i] = invalid observations among obs[:i]

    def activation_at(self, t):
        """Opening time of the validity interval containing t, from events observed at or before t."""
        i = bisect.bisect_right(self.event_ns, t) - 1
        if i < 0 or not self.events[i][1]:
            return None
        return self.events[i][0]

    def asof_index(self, t):
        return bisect.bisect_right(self.recv, t) - 1

    def invalid_between(self, i, j):
        """Number of invalid observations with index in (i, j]."""
        return self._bad_prefix[j + 1] - self._bad_prefix[i + 1]


# ---------------------------------------------------------------------------
# Microprice specification
# ---------------------------------------------------------------------------

def mid_price(bid, ask):
    return (bid + ask) / 2


def microprice(bid, bid_qty, ask, ask_qty):
    total = bid_qty + ask_qty
    if not (_positive_number(bid_qty) and _positive_number(ask_qty)) or not total > 0:
        raise ValueError('nonpositive or invalid best-level depth')
    if not (_positive_number(bid) and _positive_number(ask)) or bid >= ask:
        raise ValueError('invalid or crossed best prices')
    return (ask * bid_qty + bid * ask_qty) / total


def imbalance(bid_qty, ask_qty):
    total = bid_qty + ask_qty
    if not (_positive_number(bid_qty) and _positive_number(ask_qty)) or not total > 0:
        raise ValueError('nonpositive or invalid best-level depth')
    return (bid_qty - ask_qty) / total


def exact(x):
    """Exact rational value of the decimal literal stored in the JSON (Python shortest repr)."""
    return Fraction(repr(x)) if type(x) is float else Fraction(x)


def identity_residual_exact(bid, bid_qty, ask, ask_qty):
    """(microprice - mid) - (spread/2)*imbalance in exact rationals; must be exactly 0."""
    b, bq, a, aq = exact(bid), exact(bid_qty), exact(ask), exact(ask_qty)
    micro = (a * bq + b * aq) / (bq + aq)
    return (micro - (a + b) / 2) - ((a - b) / 2) * ((bq - aq) / (bq + aq))


# ---------------------------------------------------------------------------
# Features at D and targets at D+h
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Config:
    max_feature_age_ns: int
    max_target_age_ns: int
    vol_window_ns: int


def features_at(tl, D, cfg):
    """Predictors at D from observations received no later than D. Returns (status, features)."""
    opened = tl.activation_at(D)
    if opened is None:
        return 'OUTSIDE_ACTIVE', None
    i = tl.asof_index(D)
    if i < 0 or tl.obs[i].recv_ns < opened:
        return 'NO_BOOK_IN_INTERVAL', None
    o = tl.obs[i]
    if not o.valid:
        return 'INVALID_BOOK:' + o.reason, None
    age = D - o.recv_ns
    if age > cfg.max_feature_age_ns:
        return 'STALE_FEATURE', None
    mid = mid_price(o.bid, o.ask)
    spread_exact = exact(o.ask) - exact(o.bid)
    ticks = spread_exact / tl.tick
    f = dict(
        index=i, line=o.line, recv_ns=o.recv_ns, age_ns=age, exch_ms=o.exch_ms,
        bid=o.bid, ask=o.ask, bid_qty=o.bid_qty, ask_qty=o.ask_qty,
        mid=mid, micro=microprice(o.bid, o.bid_qty, o.ask, o.ask_qty), imb=imbalance(o.bid_qty, o.ask_qty),
        spread_bps=1e4 * (o.ask - o.bid) / mid,
        spread_ticks=int(ticks) if ticks.denominator == 1 else None,
        depth_notional=o.bid * o.bid_qty + o.ask * o.ask_qty,
        vol_bps=past_volatility(tl, D, i, opened, cfg.vol_window_ns),
    )
    return 'OK', f


def past_volatility(tl, D, i, opened, window_ns):
    """Realized mid volatility (bps) over (D-window, D], using only observations received <= D.

    Path = as-of state at D-window (if inside the same validity interval) then every observation
    received in (D-window, D]. Any invalid observation on the path -> None (diagnostic only).
    """
    start = D - window_ns
    j = tl.asof_index(start)
    path = [o for o in tl.obs[max(j, 0):i + 1] if o.recv_ns >= opened]
    if not path or any(not o.valid for o in path):
        return None
    total = 0.0
    prev = mid_price(path[0].bid, path[0].ask)
    for o in path[1:]:
        m = mid_price(o.bid, o.ask)
        total += math.log(m / prev) ** 2
        prev = m
    return 1e4 * math.sqrt(total)


def target_at(tl, D, h_ns, feat, cfg):
    """As-of observed future mid at D+h. Returns (status, target). Labels only; never inputs."""
    T = D + h_ns
    opened = tl.activation_at(D)
    if opened is None or tl.activation_at(T) != opened:
        return 'TARGET_CONTINUITY_BREAK', None
    i = tl.asof_index(T)
    fi = feat['index']
    if tl.invalid_between(fi, i):
        return 'TARGET_INVALID_IN_HORIZON', None
    o = tl.obs[i]
    age = T - o.recv_ns
    if age > cfg.max_target_age_ns:
        return 'TARGET_STALE', None
    if i == fi:
        cls = 'NO_NEW_UPDATE'
    elif o.bid == feat['bid'] and o.ask == feat['ask']:
        cls = 'NEW_UNCHANGED_BEST'
    else:
        cls = 'NEW_BEST_CHANGED'
    return 'OK', dict(index=i, line=o.line, recv_ns=o.recv_ns, age_ns=age, mid=mid_price(o.bid, o.ask), cls=cls)


def decision_grid(tl, warmup_ns, step_ns, max_h_ns):
    """D0 = first valid observation in the first validity interval + warm-up; last D + max_h <= last observation."""
    valid = [o for o in tl.obs if o.valid and tl.activation_at(o.recv_ns) is not None]
    if not valid:
        return []
    d, last = valid[0].recv_ns + warmup_ns, tl.obs[-1].recv_ns
    out = []
    while d + max_h_ns <= last:
        out.append(d)
        d += step_ns
    return out


def errors_bps(feat, target_mid):
    mid = feat['mid']
    return 1e4 * (mid - target_mid) / mid, 1e4 * (feat['micro'] - target_mid) / mid


# ---------------------------------------------------------------------------
# Paired aggregation and block bootstrap
# ---------------------------------------------------------------------------

FIELDS = ('n', 'abs_mid', 'abs_mic', 'sq_mid', 'sq_mic', 'e_mid', 'e_mic', 'moved', 'moved_dir', 'hit')


def row_vector(e_mid, e_mic, moved, imb_sign, real_sign):
    """One evaluation row -> additive vector. Both predictors share the SAME row by construction."""
    directional = 1 if (moved and imb_sign != 0) else 0
    return (1, abs(e_mid), abs(e_mic), e_mid * e_mid, e_mic * e_mic, e_mid, e_mic,
            1 if moved else 0, directional, 1 if (directional and imb_sign == real_sign) else 0)


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


ZERO = (0,) * len(FIELDS)


def block_sums(rows):
    """rows: iterable of (block_key, vector). Returns {block_key: summed vector}."""
    out = {}
    for k, v in rows:
        out[k] = add(out.get(k, ZERO), v)
    return out


def stats(v):
    s = dict(zip(FIELDS, v))
    n = s['n']
    if n == 0:
        return None
    mae_mid, mae_mic = s['abs_mid'] / n, s['abs_mic'] / n
    mse_mid, mse_mic = s['sq_mid'] / n, s['sq_mic'] / n
    out = dict(
        n=n, mae_mid=mae_mid, mae_micro=mae_mic, delta_mae=mae_mic - mae_mid,
        rel_delta_mae=(mae_mic - mae_mid) / mae_mid if mae_mid > 0 else None,
        rmse_mid=math.sqrt(mse_mid), rmse_micro=math.sqrt(mse_mic), delta_mse=mse_mic - mse_mid,
        delta_rmse=math.sqrt(mse_mic) - math.sqrt(mse_mid),
        bias_mid=s['e_mid'] / n, bias_micro=s['e_mic'] / n,
        share_moved=s['moved'] / n, n_moved=s['moved'], n_directional=s['moved_dir'],
        hit_rate=s['hit'] / s['moved_dir'] if s['moved_dir'] else None,
    )
    return out


BOOT_KEYS = ('delta_mae', 'rel_delta_mae', 'delta_mse', 'delta_rmse', 'mae_mid', 'mae_micro', 'bias_mid', 'bias_micro', 'hit_rate')


def quantile_ci(vals, lo_q, hi_q):
    n = len(vals)
    return [vals[int(lo_q * n)], vals[min(n - 1, int(hi_q * n) - 1)]]


def bootstrap(blocks, draws, seed, levels):
    """Paired moving-free block bootstrap, historical convention: keys sorted, Random(seed),
    rng.choices(keys, k=B) per draw, statistic recomputed on the summed vectors of the drawn blocks.

    levels: {name: (lo_q, hi_q)}. Every statistic of a draw comes from the SAME drawn blocks, so
    mid and microprice errors stay paired row by row.
    """
    keys = sorted(blocks)
    if len(keys) < 2:
        return dict(blocks=len(keys), draws=0, valid={}, ci={})
    rng = random.Random(seed)
    vals = {k: [] for k in BOOT_KEYS}
    for _ in range(draws):
        total = ZERO
        for key in rng.choices(keys, k=len(keys)):
            total = add(total, blocks[key])
        st = stats(total)
        if st is None:
            continue
        for k in BOOT_KEYS:
            if st[k] is not None:
                vals[k].append(st[k])
    ci = {}
    for k, vs in vals.items():
        vs.sort()
        ci[k] = {name: (quantile_ci(vs, lo, hi) if vs else None) for name, (lo, hi) in levels.items()}
    return dict(blocks=len(keys), draws=draws, valid={k: len(v) for k, v in vals.items()}, ci=ci)


def draw_values(blocks, draws, seed, key):
    """Per-draw statistic values in draw order (None for an invalid draw); same resampling as bootstrap()."""
    keys = sorted(blocks)
    rng = random.Random(seed)
    out = []
    for _ in range(draws):
        total = ZERO
        for k in rng.choices(keys, k=len(keys)):
            total = add(total, blocks[k])
        st = stats(total)
        out.append(None if st is None else st[key])
    return out


# ---------------------------------------------------------------------------
# Raw capture loading (schema 2, RAW_MARKET_RECORDER_V2)
# ---------------------------------------------------------------------------

def load_session(raw_path, symbols):
    """Single pass over a raw capture. Returns session metadata and, per symbol, book observations
    and stream events. L2 levels beyond the touch are validated and then discarded."""
    counts, session_ids, start, end = {}, set(), None, None
    books = {s: ObservationBuilder() for s in symbols}
    events = {s: [] for s in symbols}
    json_errors = 0
    with open(raw_path, 'rb') as f:
        for line_no, raw in enumerate(f, 1):
            try:
                r = json.loads(raw)
            except ValueError:
                json_errors += 1
                continue
            kind = r.get('record_type')
            counts[kind] = counts.get(kind, 0) + 1
            session_ids.add(r.get('session_id'))
            sym = r.get('symbol')
            if kind == 'SESSION_START':
                start = r.get('payload')
            elif kind == 'SESSION_END':
                end = r.get('payload')
            elif kind == 'MARKET_BOOK' and sym in books:
                books[sym].push(line_no, r)
            elif kind == 'STREAM_EVENT' and sym in events:
                p = r.get('payload') or {}
                events[sym].append((p.get('observed_monotonic_ns'), p.get('event'), p.get('book_validity')))
    observations = {s: books[s].out for s in symbols}
    return dict(counts=counts, session_ids=sorted(map(str, session_ids)), start=start, end=end,
                json_errors=json_errors, observations=observations, events=events)


# ---------------------------------------------------------------------------
# Hash helpers
# ---------------------------------------------------------------------------

def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=1, allow_nan=False)
