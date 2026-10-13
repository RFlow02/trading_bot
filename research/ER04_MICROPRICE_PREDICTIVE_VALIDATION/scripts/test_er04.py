"""ER04 deterministic tests. Synthetic data only; no network, no capture, no production imports.

Run: python -X utf8 -B -s test_er04.py
"""
import csv
import hashlib
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import er04_core as core  # noqa: E402
import run_er04 as run  # noqa: E402

MS = core.MS
PARAMS = dict(max_feature_age_ms=1000, max_target_age_ms=1000, vol_window_ms=5000, sensitivity_target_age_ms=2000,
              sensitivity_target_label='1s_age2000', primary_horizon='1s', warmup_ms=5000, grid_ms=200,
              horizons=[{'label': '100ms', 'ms': 100}, {'label': '1s', 'ms': 1000}, {'label': '5s', 'ms': 5000}],
              falsification_every=7, bootstrap_draws=200, bootstrap_seed=9, block_ms=60000, alpha=0.05,
              primary_family_size=3)
CFG = run.make_config(PARAMS)


def ob(line, t_ms, bid=100.0, bq=1.0, ask=100.02, aq=1.0, reason=None):
    return core.BookObs(line, int(t_ms * MS), None, None, line, bid, bq, ask, aq, reason)


def timeline(observations, open_ms=0, close_ms=None, tick='0.01'):
    events = [(open_ms * MS, True)] + ([(close_ms * MS, False)] if close_ms is not None else [])
    return core.SymbolTimeline(observations, events, tick)


def synthetic_session(seed=1, seconds=180):
    """Random-walk book with irregular ~100-400 ms updates and some quiet gaps."""
    rng = random.Random(seed)
    t, line, mid_ticks, out = 0.0, 1, 10000, []
    while t < seconds * 1000:
        t += rng.choice([100, 100, 100, 200, 300, 400, 1500 if rng.random() < 0.03 else 100])
        mid_ticks += rng.choice([-1, 0, 0, 0, 1])
        spread = rng.choice([1, 1, 1, 2, 3])
        bid = round(mid_ticks * 0.01, 2)
        ask = round(bid + spread * 0.01, 2)
        out.append(ob(line, t, bid, round(rng.uniform(0.1, 9.9), 3), ask, round(rng.uniform(0.1, 9.9), 3)))
        line += 1
    return timeline(out)


class MicropriceSpecification(unittest.TestCase):
    def test_01_balanced_book_equals_mid(self):
        self.assertEqual(core.microprice(100.0, 5.0, 100.02, 5.0), core.mid_price(100.0, 100.02))
        self.assertEqual(core.imbalance(5.0, 5.0), 0.0)

    def test_02_bid_heavy_shifts_toward_ask(self):
        m, mid = core.microprice(100.0, 9.0, 100.02, 1.0), core.mid_price(100.0, 100.02)
        self.assertGreater(m, mid)
        self.assertLess(abs(m - 100.02), abs(mid - 100.02))
        self.assertGreater(core.imbalance(9.0, 1.0), 0)

    def test_03_ask_heavy_shifts_toward_bid(self):
        m, mid = core.microprice(100.0, 1.0, 100.02, 9.0), core.mid_price(100.0, 100.02)
        self.assertLess(m, mid)
        self.assertLess(core.imbalance(1.0, 9.0), 0)

    def test_04_within_interval_and_exact_identity(self):
        rng = random.Random(4)
        for _ in range(2000):
            bid = round(rng.uniform(0.0001, 1000), 4)
            ask = round(bid + rng.randint(1, 50) * 0.0001, 4)
            if ask <= bid:
                continue
            bq, aq = round(rng.uniform(1e-4, 1e4), 4), round(rng.uniform(1e-4, 1e4), 4)
            m = core.microprice(bid, bq, ask, aq)
            self.assertTrue(bid <= m <= ask)
            self.assertEqual(core.identity_residual_exact(bid, bq, ask, aq), 0)
            self.assertTrue(-1 <= core.imbalance(bq, aq) <= 1)
        # Extreme imbalance stays inside the interval.
        self.assertTrue(100.0 <= core.microprice(100.0, 1e-9, 100.02, 1e9) <= 100.02)

    def test_05_zero_or_invalid_depth_rejected(self):
        for bq, aq in ((0.0, 1.0), (1.0, 0.0), (0.0, 0.0), (-1.0, 2.0), (math.nan, 1.0), (math.inf, 1.0), (True, 1.0)):
            with self.assertRaises(ValueError):
                core.microprice(100.0, bq, 100.02, aq)
            with self.assertRaises(ValueError):
                core.imbalance(bq, aq)
        with self.assertRaises(ValueError):
            core.microprice(100.02, 1.0, 100.0, 1.0)  # crossed
        base = dict(book_validity='ACTIVE', continuity_status=core.CONTINUITY, book_contract=core.BOOK_CONTRACT,
                    record_truncated=False, bids=[[100.0, 1.0]], asks=[[100.02, 1.0]],
                    recorded_bid_touch=100.0, recorded_ask_touch=100.02)
        rec = lambda **kw: dict(payload=dict(base, **kw), timing=dict(local_received_monotonic_ns=1))
        self.assertIsNone(core.static_reason(rec()))
        self.assertEqual(core.static_reason(rec(bids=[[100.0, 0.0]])), 'INVALID_LEVEL')
        self.assertEqual(core.static_reason(rec(asks=[])), 'EMPTY_SIDE')
        self.assertEqual(core.static_reason(rec(bids=[[100.02, 1.0]], recorded_bid_touch=100.02)), 'CROSSED_OR_LOCKED')
        self.assertEqual(core.static_reason(rec(recorded_bid_touch=99.0)), 'TOUCH_MISMATCH')
        self.assertEqual(core.static_reason(rec(book_validity='INVALID')), 'NOT_ACTIVE')
        self.assertEqual(core.static_reason(rec(bids=[[99.0, 1.0], [99.5, 1.0]], recorded_bid_touch=99.0)), 'UNSORTED_SIDE')
        self.assertEqual(core.static_reason(dict(payload=base, timing={})), 'MISSING_RECEIVE_TIME')

    def test_05b_sequence_checks(self):
        base = dict(book_validity='ACTIVE', continuity_status=core.CONTINUITY, book_contract=core.BOOK_CONTRACT,
                    record_truncated=False, bids=[[100.0, 1.0]], asks=[[100.02, 1.0]], recorded_bid_touch=100.0,
                    recorded_ask_touch=100.02, book_lineage_id=1, transport_generation=1)
        rec = lambda nonce, t, lineage=1: dict(payload=dict(base, nonce=nonce, book_lineage_id=lineage), stream_generation=1,
                                               timing=dict(local_received_monotonic_ns=t))
        obs = core.build_observations([(1, rec(10, 100)), (2, rec(10, 200)), (3, rec(11, 150)), (4, rec(12, 300, 2))])
        self.assertEqual([o.reason for o in obs], [None, 'NONCE_NONINCREASING', 'RECEIVE_REGRESSION', 'LINEAGE_CHANGE'])


class CausalFeatures(unittest.TestCase):
    def test_06_stale_and_invalid_states_rejected(self):
        tl = timeline([ob(1, 1000), ob(2, 3000, reason='CROSSED_OR_LOCKED'), ob(3, 5000)], open_ms=500, close_ms=9000)
        self.assertEqual(core.features_at(tl, 2000 * MS, CFG)[0], 'OK')  # age exactly 1000 ms: inclusive
        self.assertEqual(core.features_at(tl, 2000 * MS + 1, CFG)[0], 'STALE_FEATURE')
        self.assertEqual(core.features_at(tl, 3500 * MS, CFG)[0], 'INVALID_BOOK:CROSSED_OR_LOCKED')
        self.assertEqual(core.features_at(tl, 900 * MS, CFG)[0], 'NO_BOOK_IN_INTERVAL')
        self.assertEqual(core.features_at(tl, 400 * MS, CFG)[0], 'OUTSIDE_ACTIVE')
        self.assertEqual(core.features_at(tl, 9000 * MS, CFG)[0], 'OUTSIDE_ACTIVE')
        self.assertEqual(core.features_at(tl, 5500 * MS, CFG)[0], 'OK')

    def test_07_future_mutation_cannot_alter_predictors(self):
        tl = synthetic_session(7)
        rng = random.Random(70)
        for D in sorted(rng.sample(range(6000, 170000), 60)):
            D *= MS
            st, f = core.features_at(tl, D, CFG)
            mutated = [o if o.recv_ns <= D else core.BookObs(o.line, o.recv_ns, None, None, o.nonce, o.bid * 2, o.bid_qty * 7,
                                                              o.ask * 2, o.ask_qty / 3, 'CROSSED_OR_LOCKED' if o.line % 3 else None)
                       for o in tl.obs if o.recv_ns <= D or o.line % 5]
            mutated.append(ob(10 ** 6, D / MS + 0.001, 1.0, 1.0, 2.0, 1.0))
            mt = core.SymbolTimeline(mutated, list(tl.events) + [(D + 1, False)], '0.01')
            self.assertEqual(core.features_at(mt, D, CFG), (st, f))

    def test_08_feature_timestamps_never_exceed_D(self):
        tl = synthetic_session(8)
        rows = run.analyse_timeline(tl, PARAMS)
        self.assertGreater(sum(1 for r in rows if r['f']), 500)
        for r in rows:
            if r['f'] is not None:
                self.assertLessEqual(r['f']['recv_ns'], r['D'])
                self.assertLessEqual(r['f']['age_ns'], PARAMS['max_feature_age_ms'] * MS)
                self.assertLessEqual(tl.obs[r['f']['index']].recv_ns, r['D'])
        audit = run.causality_audit(tl, rows, PARAMS)
        self.assertTrue(audit['pass'], audit)
        self.assertGreater(audit['falsification_samples'], 50)


class Targets(unittest.TestCase):
    def test_09_target_asof_rule(self):
        tl = synthetic_session(9)
        rows = run.analyse_timeline(tl, PARAMS)
        horizons = {'100ms': 100, '1s': 1000, '5s': 5000, '1s_age2000': 1000}
        ages = {'100ms': 1000, '1s': 1000, '5s': 1000, '1s_age2000': 2000}
        n = 0
        for r in rows:
            for label, (st, t) in r['t'].items():
                T = r['D'] + horizons[label] * MS
                i = tl.asof_index(T)
                if t is None:
                    continue
                n += 1
                self.assertEqual(t['index'], i)  # latest observation received at or before D+h
                self.assertLessEqual(t['recv_ns'], T)
                self.assertLessEqual(T - t['recv_ns'], ages[label] * MS)
                self.assertTrue(i + 1 >= len(tl.obs) or tl.obs[i + 1].recv_ns > T)
        self.assertGreater(n, 1000)
        # Explicit stale case: last observation older than the target age at D+h.
        tl2 = timeline([ob(1, 1000), ob(2, 1100), ob(3, 4000)])
        st, f = core.features_at(tl2, 1150 * MS, CFG)
        self.assertEqual(core.target_at(tl2, 1150 * MS, 1000 * MS, f, CFG)[0], 'TARGET_STALE')
        self.assertEqual(core.target_at(tl2, 1150 * MS, 100 * MS, f, CFG)[1]['cls'], 'NO_NEW_UPDATE')

    def test_10_missing_labels_not_imputed(self):
        tl = timeline([ob(1, 1000), ob(2, 1100, bid=100.01), ob(3, 4000, bid=100.01)])
        st, f = core.features_at(tl, 1150 * MS, CFG)
        status, t = core.target_at(tl, 1150 * MS, 1000 * MS, f, CFG)
        self.assertEqual((status, t), ('TARGET_STALE', None))
        rows = [dict(D=1150 * MS, status='OK', f=f, t={'1s': (status, t)})]
        self.assertEqual(run.eval_rows(rows, '1s'), [])
        sm, _ = run.summarize(rows, '1s', PARAMS, 60000, {'nominal95': (0.025, 0.975)})
        self.assertEqual(sm['n'], 0)
        self.assertIsNone(sm['point'])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'r.csv'
            run.write_rows(path, [dict(rows[0], t={lab: (status, t) for lab in ('1s',)})], ['1s'])
            with path.open(encoding='utf-8') as fh:
                line = list(csv.DictReader(fh))[0]
            self.assertEqual(line['1s_status'], 'TARGET_STALE')
            self.assertEqual((line['1s_mid'], line['1s_e_mid_bps'], line['1s_e_micro_bps']), ('', '', ''))
        # Continuity break inside the horizon -> unavailable, never unchanged.
        tl3 = timeline([ob(1, 1000), ob(2, 1500)], close_ms=1800)
        st, f = core.features_at(tl3, 1600 * MS, CFG)
        self.assertEqual(core.target_at(tl3, 1600 * MS, 1000 * MS, f, CFG), ('TARGET_CONTINUITY_BREAK', None))
        tl4 = timeline([ob(1, 1000), ob(2, 1300, reason='CROSSED_OR_LOCKED'), ob(3, 1500)])
        st, f = core.features_at(tl4, 1100 * MS, CFG)
        self.assertEqual(core.target_at(tl4, 1100 * MS, 1000 * MS, f, CFG), ('TARGET_INVALID_IN_HORIZON', None))

    def test_10b_target_classes(self):
        tl = timeline([ob(1, 1000), ob(2, 1300, bq=5.0), ob(3, 1600, bid=100.01)])
        st, f = core.features_at(tl, 1000 * MS, CFG)
        self.assertEqual(core.target_at(tl, 1000 * MS, 100 * MS, f, CFG)[1]['cls'], 'NO_NEW_UPDATE')
        self.assertEqual(core.target_at(tl, 1000 * MS, 400 * MS, f, CFG)[1]['cls'], 'NEW_UNCHANGED_BEST')
        self.assertEqual(core.target_at(tl, 1000 * MS, 700 * MS, f, CFG)[1]['cls'], 'NEW_BEST_CHANGED')


class PairedStatistics(unittest.TestCase):
    def test_11_predictors_share_evaluation_rows(self):
        tl = synthetic_session(11)
        rows = run.analyse_timeline(tl, PARAMS)
        sel = run.eval_rows(rows, '1s')
        sm, blocks = run.summarize(rows, '1s', PARAMS, 60000, {'nominal95': (0.025, 0.975)})
        self.assertEqual(sm['n'], len(sel))
        abs_mid = sum(abs(run.eval_vector(r, '1s')[1]) for r in sel)
        abs_mic = sum(abs(run.eval_vector(r, '1s')[2]) for r in sel)
        self.assertAlmostEqual(sm['point']['mae_mid'], abs_mid / len(sel), places=12)
        self.assertAlmostEqual(sm['point']['mae_micro'], abs_mic / len(sel), places=12)
        self.assertEqual(sum(v[0] for v in blocks.values()), len(sel))
        # The excluded rows are excluded for BOTH predictors: there is no per-predictor filter.
        self.assertEqual(len([r for r in rows if r['f'] is not None and r['t']['1s'][1] is not None]), len(sel))

    def test_12_bootstrap_pairs_same_observations(self):
        rng = random.Random(12)
        rows = []
        for i in range(3000):
            e_mid = rng.uniform(0.1, 50.0)
            rows.append((i // 100, core.row_vector(e_mid, e_mid + 1.0, True, 1, 1)))
        blocks = core.block_sums(rows)
        b = core.bootstrap(blocks, 500, 9, {'nominal95': (0.025, 0.975)})
        lo, hi = b['ci']['delta_mae']['nominal95']
        self.assertAlmostEqual(lo, 1.0, places=9)
        self.assertAlmostEqual(hi, 1.0, places=9)
        mlo, mhi = b['ci']['mae_mid']['nominal95']
        self.assertGreater(mhi - mlo, 0.5)  # marginal MAE varies; the paired difference does not
        self.assertEqual(b['valid']['delta_mae'], 500)

    def test_12b_bootstrap_matches_historical_convention(self):
        blocks = {k: core.row_vector(float(k), float(k) + 0.5 * (k % 3), True, 1, 1) for k in range(30)}
        keys = sorted(blocks)
        rng, vals = random.Random(9), []
        for _ in range(300):
            total = core.ZERO
            for k in rng.choices(keys, k=len(keys)):
                total = core.add(total, blocks[k])
            vals.append(core.stats(total)['delta_mae'])
        vals.sort()
        expect = [vals[int(0.025 * 300)], vals[min(299, int(0.975 * 300) - 1)]]
        got = core.bootstrap(blocks, 300, 9, {'n': (0.025, 0.975)})['ci']['delta_mae']['n']
        self.assertEqual(got, expect)
        self.assertEqual(sorted(core.draw_values(blocks, 300, 9, 'delta_mae')), vals)

    def test_13_reproducible_outputs(self):
        def once():
            tl = synthetic_session(13)
            rows = run.analyse_timeline(tl, PARAMS)
            sm, _ = run.summarize(rows, '1s', PARAMS, 60000, run.levels_of(PARAMS))
            return hashlib.sha256(core.canonical_json(sm).encode()).hexdigest()
        self.assertEqual(once(), once())


class Classification(unittest.TestCase):
    G = dict(min_rows=300, min_blocks=10, min_valid_draw_share=0.95, min_coverage=0.5)

    def summary(self, ci, rci, rel=-0.1, n=5000, blocks=30, coverage=0.9):
        return dict(n=n, blocks=blocks, coverage=coverage, point=dict(rel_delta_mae=rel),
                    bootstrap=dict(draws=2000, valid=dict(delta_mae=2000),
                                   ci=dict(delta_mae=dict(bonferroni=ci), rel_delta_mae=dict(bonferroni=rci))))

    def test_rules(self):
        c = lambda *s: run.classify_symbol(list(s), self.G, 0.05)
        better, worse = self.summary([-0.3, -0.1], [-0.2, -0.08]), self.summary([0.1, 0.3], [0.04, 0.2], rel=0.1)
        null_tight, null_wide = self.summary([-0.01, 0.01], [-0.01, 0.01], rel=0.0), self.summary([-0.5, 0.5], [-0.3, 0.3], rel=0.0)
        self.assertEqual(c(better, better)['label'], 'PREDICTIVE_ADVANTAGE_SUPPORTED')
        self.assertEqual(c(better, better)['flags'], ['MATERIAL'])
        self.assertEqual(c(self.summary([-0.3, -0.1], [-0.03, -0.01], rel=-0.02), better)['flags'], ['DETECTABLE_NOT_MATERIAL'])
        self.assertEqual(c(better, worse)['label'], 'MIXED_OR_REGIME_DEPENDENT')
        self.assertEqual(c(better, null_tight)['label'], 'NO_DEMONSTRATED_ADVANTAGE')
        self.assertEqual(c(better, null_wide)['label'], 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(c(worse, worse)['flags'], ['SYSTEMATIC_DEGRADATION'])
        self.assertEqual(c(null_tight, null_tight)['label'], 'NO_DEMONSTRATED_ADVANTAGE')
        self.assertEqual(c(null_wide, null_tight)['label'], 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(c(self.summary([-0.3, -0.1], [-0.2, -0.1], blocks=8), better)['label'], 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(c(self.summary([-0.3, -0.1], [-0.2, -0.1], coverage=0.4), better)['label'], 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(run.classify_overall({'A': 'X', 'B': 'X'}, []), 'X')
        self.assertEqual(run.classify_overall({'A': 'X', 'B': 'Y'}, []), 'MIXED_OR_REGIME_DEPENDENT')
        self.assertEqual(run.classify_overall({'A': 'X'}, ['bad']), 'METHODOLOGICAL_BLOCKER')


class Preservation(unittest.TestCase):
    def test_14_production_files_unchanged(self):
        sys.path.insert(0, str(HERE))
        import preservation
        before = HERE.parent / 'manifests' / 'PRESERVATION_BEFORE.json'
        self.assertTrue(before.exists(), 'preservation baseline missing')
        snap = json.loads(before.read_text(encoding='utf-8'))
        now = preservation.snapshot()
        self.assertEqual(now['files'], snap['files'])
        self.assertEqual(now['git_head'], snap['git_head'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
