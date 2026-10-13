"""ER04 runner: causal decision rows, paired forecast errors, block bootstrap, preregistered classification.

Usage:
  python -X utf8 -B -s run_er04.py <frozen_config.json> <results_json> <rows_dir> [--dry-run]

--dry-run stops after feature/target AVAILABILITY and causality audits; it computes no forecast error.
"""
import csv
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import er04_core as core  # noqa: E402

MS = core.MS


# ---------------------------------------------------------------------------
# Decision rows
# ---------------------------------------------------------------------------

def make_config(p, target_age_ms=None):
    return core.Config(max_feature_age_ns=p['max_feature_age_ms'] * MS,
                       max_target_age_ns=(target_age_ms if target_age_ms is not None else p['max_target_age_ms']) * MS,
                       vol_window_ns=p['vol_window_ms'] * MS)


def analyse_timeline(tl, p):
    """Return decision rows for one symbol-session. Each row: D, block keys, feature status/values and,
    per horizon label, target status/values. No forecast error is computed here."""
    cfg = make_config(p)
    sens_cfg = make_config(p, p['sensitivity_target_age_ms'])
    horizons = {h['label']: h['ms'] * MS for h in p['horizons']}
    grid = core.decision_grid(tl, p['warmup_ms'] * MS, p['grid_ms'] * MS, max(horizons.values()))
    rows = []
    for D in grid:
        status, f = core.features_at(tl, D, cfg)
        row = dict(D=D, status=status, f=f, t={})
        if f is not None:
            for label, h in horizons.items():
                row['t'][label] = core.target_at(tl, D, h, f, cfg)
            row['t'][p['sensitivity_target_label']] = core.target_at(tl, D, horizons[p['primary_horizon']], f, sens_cfg)
        rows.append(row)
    return rows


def causality_audit(tl, rows, p):
    """Mechanical checks on every row plus future-mutation falsification on a deterministic subsample."""
    horizons = {h['label']: h['ms'] * MS for h in p['horizons']}
    horizons[p['sensitivity_target_label']] = horizons[p['primary_horizon']]
    ages = {h['label']: p['max_target_age_ms'] * MS for h in p['horizons']}
    ages[p['sensitivity_target_label']] = p['sensitivity_target_age_ms'] * MS
    v = dict(feature_after_D=0, feature_age_violation=0, target_after_T=0, target_age_violation=0,
             target_not_latest_asof=0, target_before_feature=0, identity_nonzero=0, micro_outside=0, checked_rows=0,
             checked_targets=0)
    for r in rows:
        f = r['f']
        if f is None:
            continue
        v['checked_rows'] += 1
        if f['recv_ns'] > r['D']:
            v['feature_after_D'] += 1
        if f['age_ns'] > p['max_feature_age_ms'] * MS or f['age_ns'] != r['D'] - f['recv_ns']:
            v['feature_age_violation'] += 1
        if core.identity_residual_exact(f['bid'], f['bid_qty'], f['ask'], f['ask_qty']) != 0:
            v['identity_nonzero'] += 1
        if not (f['bid'] <= f['micro'] <= f['ask']):
            v['micro_outside'] += 1
        for label, (st, t) in r['t'].items():
            if t is None:
                continue
            v['checked_targets'] += 1
            T = r['D'] + horizons[label]
            if t['recv_ns'] > T:
                v['target_after_T'] += 1
            if T - t['recv_ns'] > ages[label]:
                v['target_age_violation'] += 1
            nxt = t['index'] + 1
            if nxt < len(tl.obs) and tl.obs[nxt].recv_ns <= T:
                v['target_not_latest_asof'] += 1
            if t['index'] < f['index']:
                v['target_before_feature'] += 1
    # Falsification: perturb / delete / insert everything received after D; predictors at D must not move.
    cfg = make_config(p)
    sample = [r for i, r in enumerate(rows) if i % p['falsification_every'] == 0]
    mismatches = 0
    for r in sample:
        D = r['D']
        mutated = []
        for o in tl.obs:
            if o.recv_ns <= D:
                mutated.append(o)
            elif o.line % 2 == 0:
                mutated.append(core.BookObs(o.line, o.recv_ns, o.exch_ms, o.wall_ms, o.nonce, o.bid * 1.01,
                                            o.bid_qty * 0.5, o.ask * 0.99, o.ask_qty * 3.0, o.reason))
        mutated.append(core.BookObs(10 ** 9, D + 1, None, None, None, 2.0, 1.0, 1.0, 1.0, 'CROSSED_OR_LOCKED'))
        events = list(tl.events) + [(D + 1, False)]
        mt = core.SymbolTimeline(mutated, sorted(events), str(tl.tick))
        st2, f2 = core.features_at(mt, D, cfg)
        if (st2, f2) != (r['status'], r['f']):
            mismatches += 1
    v['falsification_samples'] = len(sample)
    v['falsification_mismatches'] = mismatches
    v['pass'] = all(val == 0 for key, val in v.items() if key not in ('checked_rows', 'checked_targets', 'falsification_samples'))
    return v


def availability(rows, labels):
    feat = {}
    for r in rows:
        feat[r['status']] = feat.get(r['status'], 0) + 1
    tgt = {}
    for label in labels:
        c = {}
        for r in rows:
            if r['f'] is None:
                continue
            st, t = r['t'][label]
            key = t['cls'] if t is not None else st
            c[key] = c.get(key, 0) + 1
        tgt[label] = c
    return dict(decisions=len(rows), feature_status=feat, target_status=tgt)


# ---------------------------------------------------------------------------
# Errors and statistics
# ---------------------------------------------------------------------------

def sign(x):
    return (x > 0) - (x < 0)


def eval_vector(r, label):
    f, (st, t) = r['f'], r['t'][label]
    e_mid, e_mic = core.errors_bps(f, t['mid'])
    moved = t['mid'] != f['mid']
    return core.row_vector(e_mid, e_mic, moved, sign(f['imb']), sign(t['mid'] - f['mid'])), e_mid, e_mic


def eval_rows(rows, label, subset='ALL_VALID', predicate=None):
    out = []
    for r in rows:
        if r['f'] is None:
            continue
        st, t = r['t'][label]
        if t is None:
            continue
        if subset == 'NEW_OBSERVATION' and t['cls'] == 'NO_NEW_UPDATE':
            continue
        if predicate is not None and not predicate(r):
            continue
        out.append(r)
    return out


def summarize(rows, label, p, block_ms, levels, subset='ALL_VALID', predicate=None, seed=None):
    sel = eval_rows(rows, label, subset, predicate)
    vecs = [(r['D'] // (block_ms * MS), eval_vector(r, label)[0]) for r in sel]
    blocks = core.block_sums(vecs)
    total = core.ZERO
    for b in blocks.values():
        total = core.add(total, b)
    point = core.stats(total)
    boot = core.bootstrap(blocks, p['bootstrap_draws'], p['bootstrap_seed'] if seed is None else seed, levels)
    return dict(n=len(sel), blocks=len(blocks), block_ms=block_ms, point=point, bootstrap=boot), blocks


def levels_of(p):
    a = p['alpha']
    k = p['primary_family_size']
    return {'nominal95': (0.025, 0.975), 'bonferroni': (a / (2 * k), 1 - a / (2 * k))}


def tercile_edges(values):
    v = sorted(x for x in values if x is not None)
    if len(v) < 3:
        return None
    return [v[int(len(v) / 3)], v[int(2 * len(v) / 3)]]


def tercile(x, edges):
    if x is None or edges is None:
        return 'UNAVAILABLE'
    return 'LOW' if x < edges[0] else ('MID' if x < edges[1] else 'HIGH')


def bins_definition(rows):
    feats = [r['f'] for r in rows if r['f'] is not None]
    return dict(depth_edges=tercile_edges([f['depth_notional'] for f in feats]),
                vol_edges=tercile_edges([f['vol_bps'] for f in feats]))


def bin_predicates(edges):
    def spread_bin(f):
        s = f['spread_ticks']
        return 'UNAVAILABLE' if s is None else ('1' if s == 1 else '2' if s == 2 else '>=3')

    def abs_imb(f):
        a = abs(f['imb'])
        return '[0,1/3)' if a < 1 / 3 else '[1/3,2/3)' if a < 2 / 3 else '[2/3,1]'

    def signed_imb(f):
        i = f['imb']
        return ('ASK_HEAVY_STRONG' if i < -0.6 else 'ASK_HEAVY' if i < -0.2 else 'BALANCED' if i <= 0.2
                else 'BID_HEAVY' if i <= 0.6 else 'BID_HEAVY_STRONG')

    return {
        'spread_ticks': (spread_bin, ['1', '2', '>=3', 'UNAVAILABLE']),
        'abs_imbalance': (abs_imb, ['[0,1/3)', '[1/3,2/3)', '[2/3,1]']),
        'signed_imbalance': (signed_imb, ['ASK_HEAVY_STRONG', 'ASK_HEAVY', 'BALANCED', 'BID_HEAVY', 'BID_HEAVY_STRONG']),
        'top_depth_tercile': (lambda f: tercile(f['depth_notional'], edges['depth_edges']), ['LOW', 'MID', 'HIGH']),
        'past_vol_tercile': (lambda f: tercile(f['vol_bps'], edges['vol_edges']), ['LOW', 'MID', 'HIGH', 'UNAVAILABLE']),
    }


def quantiles(values, qs=(0.05, 0.25, 0.5, 0.75, 0.95)):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    out = {f'p{int(q * 100)}': v[min(len(v) - 1, int(q * len(v)))] for q in qs}
    out.update(mean=sum(v) / len(v), n=len(v))
    return out


def feature_distribution(rows):
    feats = [r['f'] for r in rows if r['f'] is not None]
    spread_counts = {}
    for f in feats:
        k = str(f['spread_ticks']) if f['spread_ticks'] is not None and f['spread_ticks'] < 5 else ('>=5' if f['spread_ticks'] is not None else 'OFF_GRID')
        spread_counts[k] = spread_counts.get(k, 0) + 1
    return dict(
        n=len(feats), spread_ticks_counts=spread_counts,
        spread_bps=quantiles([f['spread_bps'] for f in feats]),
        imbalance=quantiles([f['imb'] for f in feats]),
        abs_imbalance=quantiles([abs(f['imb']) for f in feats]),
        half_spread_times_abs_imbalance_bps=quantiles([abs(f['micro'] - f['mid']) / f['mid'] * 1e4 for f in feats]),
        top_depth_notional=quantiles([f['depth_notional'] for f in feats]),
        past_vol_bps=quantiles([f['vol_bps'] for f in feats]),
        feature_age_ms=quantiles([f['age_ns'] / MS for f in feats]),
    )


# ---------------------------------------------------------------------------
# Preregistered classification
# ---------------------------------------------------------------------------

def session_gate(s, g):
    reasons = []
    if s['n'] < g['min_rows']:
        reasons.append('ROWS<%d' % g['min_rows'])
    if s['blocks'] < g['min_blocks']:
        reasons.append('BLOCKS<%d' % g['min_blocks'])
    draws = s['bootstrap']['draws']
    if not draws or s['bootstrap']['valid']['delta_mae'] / draws < g['min_valid_draw_share']:
        reasons.append('VALID_DRAWS<%.2f' % g['min_valid_draw_share'])
    if s['coverage'] is None or s['coverage'] < g['min_coverage']:
        reasons.append('COVERAGE<%.2f' % g['min_coverage'])
    return reasons


def classify_symbol(per_session, g, materiality):
    """per_session: list of primary summaries (one per eligible session) with 'coverage' attached."""
    detail = []
    for s in per_session:
        reasons = session_gate(s, g)
        ci = s['bootstrap']['ci']['delta_mae']['bonferroni'] if not reasons else None
        rci = s['bootstrap']['ci']['rel_delta_mae']['bonferroni'] if not reasons else None
        detail.append(dict(
            gate_failures=reasons,
            better=bool(ci and ci[1] < 0), worse=bool(ci and ci[0] > 0),
            excludes_material_gain=bool(rci and rci[0] > -materiality),
            material_point=bool(s['point'] and s['point']['rel_delta_mae'] is not None and s['point']['rel_delta_mae'] <= -materiality),
        ))
    flags = []
    if any(d['gate_failures'] for d in detail):
        label = 'INSUFFICIENT_EVIDENCE'
    elif all(d['better'] for d in detail):
        label = 'PREDICTIVE_ADVANTAGE_SUPPORTED'
        flags.append('MATERIAL' if all(d['material_point'] for d in detail) else 'DETECTABLE_NOT_MATERIAL')
    elif any(d['better'] for d in detail) and any(d['worse'] for d in detail):
        label = 'MIXED_OR_REGIME_DEPENDENT'
    elif any(d['better'] for d in detail):
        others = [d for d in detail if not d['better']]
        if all(d['worse'] or d['excludes_material_gain'] for d in others):
            label, flags = 'NO_DEMONSTRATED_ADVANTAGE', ['NOT_REPLICATED']
        else:
            label, flags = 'INSUFFICIENT_EVIDENCE', ['NOT_REPLICATED_IMPRECISE']
    elif all(d['worse'] or d['excludes_material_gain'] for d in detail):
        label = 'NO_DEMONSTRATED_ADVANTAGE'
        if all(d['worse'] for d in detail):
            flags.append('SYSTEMATIC_DEGRADATION')
        elif any(d['worse'] for d in detail):
            flags.append('DEGRADATION_IN_SOME_SESSION')
    else:
        label = 'INSUFFICIENT_EVIDENCE'
        flags.append('IMPRECISE')
    return dict(label=label, flags=flags, sessions=detail)


def classify_overall(symbol_labels, blocker_reasons):
    if blocker_reasons:
        return 'METHODOLOGICAL_BLOCKER'
    labels = set(symbol_labels.values())
    return labels.pop() if len(labels) == 1 else 'MIXED_OR_REGIME_DEPENDENT'


# ---------------------------------------------------------------------------
# Row export
# ---------------------------------------------------------------------------

def write_rows(path, rows, labels):
    cols = ['D_ns', 'block60', 'feature_status', 'f_line', 'f_recv_ns', 'f_age_ns', 'bid', 'bid_qty', 'ask', 'ask_qty',
            'mid', 'micro', 'imb', 'spread_ticks', 'depth_notional', 'vol_bps']
    for label in labels:
        cols += [label + '_status', label + '_line', label + '_recv_ns', label + '_mid', label + '_e_mid_bps', label + '_e_micro_bps']
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh, lineterminator='\n')
        w.writerow(cols)
        for r in rows:
            f = r['f']
            out = [r['D'], r['D'] // (60000 * MS), r['status']]
            if f is None:
                out += [''] * 13
            else:
                out += [f['line'], f['recv_ns'], f['age_ns'], repr(f['bid']), repr(f['bid_qty']), repr(f['ask']),
                        repr(f['ask_qty']), repr(f['mid']), repr(f['micro']), repr(f['imb']), f['spread_ticks'],
                        repr(f['depth_notional']), '' if f['vol_bps'] is None else repr(f['vol_bps'])]
            for label in labels:
                if f is None:
                    out += [''] * 6
                    continue
                st, t = r['t'][label]
                if t is None:
                    out += [st, '', '', '', '', '']
                else:
                    e_mid, e_mic = core.errors_bps(f, t['mid'])
                    out += [t['cls'], t['line'], t['recv_ns'], repr(t['mid']), repr(e_mid), repr(e_mic)]
            w.writerow(out)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(config_path, results_path, rows_dir, dry_run=False):
    config_path = Path(config_path)
    frozen = json.loads(config_path.read_text(encoding='utf-8'))
    p = frozen['parameters']
    inputs = json.loads((config_path.parent / frozen['inputs_file']).read_text(encoding='utf-8'))
    symbols = inputs['symbols']
    labels = [h['label'] for h in p['horizons']] + [p['sensitivity_target_label']]
    levels = levels_of(p)
    blockers, out = [], dict(protocol_version=frozen['protocol_version'], dry_run=dry_run, sessions={})
    rows_dir = Path(rows_dir)
    rows_dir.mkdir(parents=True, exist_ok=True)
    primary = {sym: [] for sym in symbols}
    primary_blocks = {sym: [] for sym in symbols}
    for s in inputs['sessions']:
        raw_sha = core.sha256_file(s['raw'])
        if raw_sha != s['raw_sha256']:
            blockers.append('INPUT_HASH_MISMATCH:' + s['label'])
            continue
        sess = core.load_session(s['raw'], symbols)
        sres = dict(session_id=s['session_id'], raw_sha256=raw_sha, symbols={})
        for sym in symbols:
            tl = core.SymbolTimeline(sess['observations'][sym], core.active_events(sess['events'][sym]), inputs['ticks'][sym])
            rows = analyse_timeline(tl, p)
            audit = causality_audit(tl, rows, p)
            if not audit['pass']:
                blockers.append('CAUSALITY_AUDIT_FAILED:%s:%s' % (s['label'], sym))
            res = dict(availability=availability(rows, labels), causality_audit=audit)
            out['sessions'].setdefault(s['label'], sres)['symbols'][sym] = res
            if dry_run:
                continue
            tag = '%s_%s' % (s['label'], sym.replace('/', ''))
            write_rows(rows_dir / (tag + '.rows.csv'), rows, labels)
            feat_ok = sum(1 for r in rows if r['f'] is not None)
            res['feature_distribution'] = feature_distribution(rows)
            res['horizons'] = {}
            for h in p['horizons']:
                hl = h['label']
                res['horizons'][hl] = {}
                for subset in ('ALL_VALID', 'NEW_OBSERVATION'):
                    sm, blk = summarize(rows, hl, p, p['block_ms'], levels, subset)
                    if hl == p['primary_horizon'] and subset == 'ALL_VALID':
                        primary_blocks[sym].append(blk)
                    sm['coverage'] = sm['n'] / feat_ok if feat_ok else None
                    res['horizons'][hl][subset] = sm
            prim = res['horizons'][p['primary_horizon']]['ALL_VALID']
            primary[sym].append(dict(prim, session=s['label']))
            sens = {}
            for bms in p['sensitivity_block_ms']:
                sens['block_%dms' % bms] = summarize(rows, p['primary_horizon'], p, bms, levels)[0]
            st = summarize(rows, p['sensitivity_target_label'], p, p['block_ms'], levels)[0]
            st['coverage'] = st['n'] / feat_ok if feat_ok else None
            sens['target_age_%dms' % p['sensitivity_target_age_ms']] = st
            res['sensitivity'] = sens
            edges = bins_definition(rows)
            res['bin_edges'] = edges
            cond = {}
            for dim, (fn, names) in bin_predicates(edges).items():
                cond[dim] = {}
                for name in names:
                    sm = summarize(rows, p['primary_horizon'], p, p['block_ms'], {'nominal95': (0.025, 0.975)},
                                   predicate=lambda r, fn=fn, name=name: fn(r['f']) == name)[0]
                    if sm['n']:
                        cond[dim][name] = sm
            res['conditional_primary'] = cond
    out['blocker_reasons'] = blockers
    if not dry_run and not blockers:
        g = p['gates']
        cls = {sym: classify_symbol(primary[sym], g, p['materiality_rel_mae']) for sym in symbols}
        out['classification'] = dict(symbols=cls, overall=classify_overall({k: v['label'] for k, v in cls.items()}, blockers))
        # Between-session difference of the relative MAE change (independent resampling, seeds 9/10).
        between = {}
        for sym in symbols:
            a, b = primary[sym][0], primary[sym][1]
            between[sym] = between_sessions(a, b, primary_blocks[sym][0], primary_blocks[sym][1], p)
        out['between_sessions_primary'] = between
    elif blockers:
        out['classification'] = dict(overall='METHODOLOGICAL_BLOCKER')
    Path(results_path).write_text(core.canonical_json(out) + '\n', encoding='utf-8')
    print('blockers', blockers)
    return out


def between_sessions(a, b, blocks_a, blocks_b, p):
    """Independent resampling of each session's primary blocks (seeds 9 and 10); statistic = second - first
    within each draw pair. Absolute-time pairing across sessions is never used."""
    out = dict(sessions=[a['session'], b['session']])
    for key in ('rel_delta_mae', 'delta_mae'):
        va = core.draw_values(blocks_a, p['bootstrap_draws'], p['between_session_seeds'][0], key)
        vb = core.draw_values(blocks_b, p['bootstrap_draws'], p['between_session_seeds'][1], key)
        diffs = sorted(y - x for x, y in zip(va, vb) if x is not None and y is not None)
        pa, pb = a['point'][key], b['point'][key]
        out[key] = dict(point_first=pa, point_second=pb,
                        point_difference=None if pa is None or pb is None else pb - pa,
                        valid_draw_pairs=len(diffs),
                        ci95=core.quantile_ci(diffs, 0.025, 0.975) if diffs else None)
    return out


if __name__ == '__main__':
    args = [x for x in sys.argv[1:] if not x.startswith('--')]
    main(args[0], args[1], args[2], dry_run='--dry-run' in sys.argv)
