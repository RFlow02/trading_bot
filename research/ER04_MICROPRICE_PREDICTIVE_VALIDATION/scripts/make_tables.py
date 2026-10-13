"""Render markdown tables from PREDICTIVE_RESULTS.json and POSTHOC_VERIFICATION.json (presentation only).

Usage: python -X utf8 -B -s make_tables.py <results_json> <posthoc_json> <out_md>
"""
import json
import sys
from pathlib import Path

SYMBOLS = ('ENA/USDT', 'BNB/USDT', 'INJ/USDT')
SESSIONS = ('ER02E', 'ER03')


def f(x, d=3, sign=False):
    if x is None:
        return 'n/a'
    return ('%+.' + str(d) + 'f' if sign else '%.' + str(d) + 'f') % x


def ci(c, d=3):
    return 'n/a' if not c else '[%s; %s]' % (f(c[0], d, True), f(c[1], d, True))


def pct_ci(c):
    return 'n/a' if not c else '[%s%%; %s%%]' % (f(100 * c[0], 1, True), f(100 * c[1], 1, True))


def primary(d, L):
    L.append('### Primary: 1 s, ALL_VALID, Bonferroni 98.33% (3 symbols) and nominal 95%\n')
    L.append('| Symbol | Session | Decisions | Feature-valid | n rows (coverage) | 60 s blocks | MAE mid bps | MAE micro bps '
             '| ΔMAE bps | ΔMAE CI98.33 | ΔMAE CI95 | rel ΔMAE | rel CI98.33 | Valid draws |')
    L.append('|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---|---:|')
    for sym in SYMBOLS:
        for sess in SESSIONS:
            r = d['sessions'][sess]['symbols'][sym]
            a, m = r['availability'], r['horizons']['1s']['ALL_VALID']
            p, c = m['point'], m['bootstrap']['ci']
            L.append('| %s | %s | %d | %d | %d (%.1f%%) | %d | %s | %s | %s | %s | %s | %s%% | %s | %d/%d |' % (
                sym, sess, a['decisions'], a['feature_status'].get('OK', 0), m['n'], 100 * m['coverage'], m['blocks'],
                f(p['mae_mid']), f(p['mae_micro']), f(p['delta_mae'], 3, True), ci(c['delta_mae']['bonferroni']),
                ci(c['delta_mae']['nominal95']), f(100 * p['rel_delta_mae'], 1, True), pct_ci(c['rel_delta_mae']['bonferroni']),
                m['bootstrap']['valid']['delta_mae'], m['bootstrap']['draws']))
    L.append('\n### Classification (preregistered rules)\n')
    L.append('| Symbol | Label | Flags | ER02E better / worse / excludes 5% gain | ER03 better / worse / excludes 5% gain |')
    L.append('|---|---|---|---|---|')
    for sym, c in d['classification']['symbols'].items():
        s0, s1 = c['sessions']
        L.append('| %s | `%s` | %s | %s / %s / %s | %s / %s / %s |' % (
            sym, c['label'], ', '.join(c['flags']), s0['better'], s0['worse'], s0['excludes_material_gain'],
            s1['better'], s1['worse'], s1['excludes_material_gain']))
    L.append('\n**Overall: `%s`**\n' % d['classification']['overall'])


def horizons(d, L):
    L.append('### All horizons (nominal 95% paired block bootstrap, 60 s blocks)\n')
    L.append('At 1 s and 5 s, `NEW_OBSERVATION` equals `ALL_VALID` by construction: the 1000 ms target-age rule leaves no '
             '`NO_NEW_UPDATE` row. It is therefore shown only at 100 ms.\n')
    L.append('| Symbol | Session | Horizon | Subset | n | Coverage | MAE mid | MAE micro | ΔMAE [CI95] | RMSE mid | RMSE micro '
             '| ΔMSE [CI95] | Bias mid | Bias micro | Mid moved | Hit rate sign(I) [CI95] (n directional) |')
    L.append('|---|---|---|---|---:|---:|---:|---:|---|---:|---:|---|---:|---:|---:|---|')
    for sym in SYMBOLS:
        for sess in SESSIONS:
            for h in ('100ms', '1s', '5s'):
                for sub in ('ALL_VALID', 'NEW_OBSERVATION'):
                    if h != '100ms' and sub == 'NEW_OBSERVATION':
                        continue
                    m = d['sessions'][sess]['symbols'][sym]['horizons'][h][sub]
                    p, c = m['point'], m['bootstrap']['ci']
                    hit = 'n/a' if p['hit_rate'] is None else '%s %s' % (f(p['hit_rate']), ci(c['hit_rate']['nominal95']))
                    L.append('| %s | %s | %s | %s | %d | %.1f%% | %s | %s | %s %s | %s | %s | %s %s | %s | %s | %.1f%% | %s (%d) |' % (
                        sym, sess, h, sub, m['n'], 100 * m['coverage'], f(p['mae_mid']), f(p['mae_micro']),
                        f(p['delta_mae'], 3, True), ci(c['delta_mae']['nominal95']), f(p['rmse_mid']), f(p['rmse_micro']),
                        f(p['delta_mse'], 3, True), ci(c['delta_mse']['nominal95']), f(p['bias_mid'], 3, True),
                        f(p['bias_micro'], 3, True), 100 * p['share_moved'], hit, p['n_directional']))


def availability(d, L):
    L.append('\n### Feature and target availability (counts)\n')
    L.append('| Symbol | Session | Decisions | Feature OK | STALE_FEATURE | Horizon | NEW_BEST_CHANGED | NEW_UNCHANGED_BEST '
             '| NO_NEW_UPDATE | TARGET_STALE | Other unavailable |')
    L.append('|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|')
    for sym in SYMBOLS:
        for sess in SESSIONS:
            a = d['sessions'][sess]['symbols'][sym]['availability']
            for h in ('100ms', '1s', '5s', '1s_age2000'):
                t = a['target_status'][h]
                other = sum(v for k, v in t.items()
                            if k not in ('NEW_BEST_CHANGED', 'NEW_UNCHANGED_BEST', 'NO_NEW_UPDATE', 'TARGET_STALE'))
                L.append('| %s | %s | %d | %d | %d | %s | %d | %d | %d | %d | %d |' % (
                    sym, sess, a['decisions'], a['feature_status'].get('OK', 0), a['feature_status'].get('STALE_FEATURE', 0), h,
                    t.get('NEW_BEST_CHANGED', 0), t.get('NEW_UNCHANGED_BEST', 0), t.get('NO_NEW_UPDATE', 0),
                    t.get('TARGET_STALE', 0), other))


def distributions(d, L):
    L.append('\n### Feature distributions (feature-valid decisions)\n')
    L.append('| Symbol | Session | Spread ticks 1 / 2 / 3 / 4 / ≥5 | Spread bps p50 (mean) | Imbalance p5 / p50 / p95 (mean) '
             '| Mean abs(I) | abs(micro − mid) bps p50 / mean / p95 | Top depth notional p50 | Past 5 s vol bps p50 | Feature age ms p50 / p95 |')
    L.append('|---|---|---|---|---|---:|---|---:|---:|---|')
    for sym in SYMBOLS:
        for sess in SESSIONS:
            fd = d['sessions'][sess]['symbols'][sym]['feature_distribution']
            sc, ab = fd['spread_ticks_counts'], fd['half_spread_times_abs_imbalance_bps']
            L.append('| %s | %s | %s | %s (%s) | %s / %s / %s (%s) | %s | %s / %s / %s | %s | %s | %s / %s |' % (
                sym, sess, ' / '.join(str(sc.get(k, 0)) for k in ('1', '2', '3', '4', '>=5')),
                f(fd['spread_bps']['p50']), f(fd['spread_bps']['mean']),
                f(fd['imbalance']['p5'], 2, True), f(fd['imbalance']['p50'], 2, True), f(fd['imbalance']['p95'], 2, True),
                f(fd['imbalance']['mean'], 2, True), f(fd['abs_imbalance']['mean'], 2), f(ab['p50']), f(ab['mean']), f(ab['p95']),
                f(fd['top_depth_notional']['p50'], 0), f(fd['past_vol_bps']['p50']),
                f(fd['feature_age_ms']['p50'], 1), f(fd['feature_age_ms']['p95'], 1)))


def bins(d, L):
    L.append('\n### Preregistered conditional bins at 1 s (descriptive; nominal 95%)\n')
    L.append('| Symbol | Session | Dimension | Bin | n | Blocks | MAE mid | MAE micro | ΔMAE [CI95] | rel ΔMAE | Mid moved | Hit rate |')
    L.append('|---|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|')
    for sym in SYMBOLS:
        for sess in SESSIONS:
            cond = d['sessions'][sess]['symbols'][sym]['conditional_primary']
            for dim in ('spread_ticks', 'abs_imbalance', 'signed_imbalance', 'top_depth_tercile', 'past_vol_tercile'):
                for name, m in cond[dim].items():
                    p = m['point']
                    rel = 'n/a' if p['rel_delta_mae'] is None else f(100 * p['rel_delta_mae'], 1, True) + '%'
                    L.append('| %s | %s | %s | %s | %d | %d | %s | %s | %s %s | %s | %.1f%% | %s |' % (
                        sym, sess, dim, name, m['n'], m['blocks'], f(p['mae_mid']), f(p['mae_micro']),
                        f(p['delta_mae'], 3, True), ci(m['bootstrap']['ci']['delta_mae']['nominal95']), rel,
                        100 * p['share_moved'], f(p['hit_rate'])))


def sensitivity(d, L):
    L.append('\n### Sensitivities at 1 s\n')
    L.append('| Symbol | Session | Variant | n | Blocks | ΔMAE bps | CI95 | CI98.33 | rel ΔMAE |')
    L.append('|---|---|---|---:|---:|---:|---|---|---:|')
    for sym in SYMBOLS:
        for sess in SESSIONS:
            r = d['sessions'][sess]['symbols'][sym]
            variants = [('primary (60 s blocks, age 1000 ms)', r['horizons']['1s']['ALL_VALID'])] + sorted(r['sensitivity'].items())
            for name, m in variants:
                p, c = m['point'], m['bootstrap']['ci']['delta_mae']
                L.append('| %s | %s | %s | %d | %d | %s | %s | %s | %s%% |' % (
                    sym, sess, name, m['n'], m['blocks'], f(p['delta_mae'], 3, True), ci(c['nominal95']), ci(c['bonferroni']),
                    f(100 * p['rel_delta_mae'], 1, True)))
    L.append('\n### Between-session contrast (ER03 − ER02E), independent resampling with seeds 9 and 10, nominal 95%\n')
    L.append('| Symbol | ΔMAE ER02E | ΔMAE ER03 | Difference [CI95] | rel ΔMAE ER02E | rel ΔMAE ER03 | Difference [CI95] |')
    L.append('|---|---:|---:|---|---:|---:|---|')
    for sym, b in d['between_sessions_primary'].items():
        a, r = b['delta_mae'], b['rel_delta_mae']
        L.append('| %s | %s | %s | %s %s | %s | %s | %s %s |' % (
            sym, f(a['point_first'], 3, True), f(a['point_second'], 3, True), f(a['point_difference'], 3, True), ci(a['ci95']),
            f(r['point_first'], 3, True), f(r['point_second'], 3, True), f(r['point_difference'], 3, True), ci(r['ci95'])))


def posthoc(ph, L):
    L.append('\n### POST-FREEZE exploratory diagnostics at 1 s (not preregistered; they change no label)\n')
    L.append('| Symbol-session | n | Unchanged-mid rows / moved rows | ΔMAE contribution unchanged / moved | MAE mid / micro on moved rows '
             '| MAE micro on unchanged rows | Projection slope | Correlation | In-sample linear MSE-reduction bound | Mean abs offset / mean abs 1 s change bps | Raw spot checks (mismatches) |')
    L.append('|---|---:|---|---|---|---:|---:|---:|---:|---|---|')
    for tag, v in sorted(ph.items()):
        dc, pj = v['decomposition'], v['projection']
        L.append('| %s | %d | %d / %d | %s / %s | %s / %s | %s | %s | %s | %.2f%% | %s / %s | %d (%d) |' % (
            tag, v['n'], dc['n_unchanged'], dc['n_moved'], f(dc['contribution_unchanged'], 3, True), f(dc['contribution_moved'], 3, True),
            f(dc['mae_mid_moved']), f(dc['mae_micro_moved']), f(dc['mae_micro_unchanged']),
            f(pj['slope_target_change_on_micro_offset'], 3, True), f(pj['correlation'], 3, True), 100 * pj['correlation'] ** 2,
            f(pj['mean_abs_micro_offset_bps']), f(pj['mean_abs_mid_change_bps']),
            v['raw_spot_check']['sampled'], len(v['raw_spot_check']['mismatches'])))


def main(res_path, ph_path, out):
    d = json.loads(Path(res_path).read_text(encoding='utf-8'))
    ph = json.loads(Path(ph_path).read_text(encoding='utf-8'))
    L = []
    primary(d, L)
    horizons(d, L)
    availability(d, L)
    distributions(d, L)
    bins(d, L)
    sensitivity(d, L)
    posthoc(ph, L)
    Path(out).write_text('\n'.join(L) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main(*sys.argv[1:4])
