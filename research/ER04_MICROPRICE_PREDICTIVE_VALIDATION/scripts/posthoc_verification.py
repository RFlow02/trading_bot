"""ER04 POST-FREEZE verification and exploratory diagnostics. Written AFTER the confirmatory results were seen.

Nothing here changes the preregistered classification. It does NOT import er04_core: the raw parsing and the as-of
reconstruction are reimplemented independently to audit the confirmatory pipeline.

(a) Independent recomputation of the primary 1 s metrics from the row files.
(b) Raw-line spot check: for a deterministic sample of rows, rebuild the feature and target states directly from the
    raw capture (independent JSON parse and as-of search) and compare every value.
(c) Accounting decomposition of delta MAE into rows whose observed mid did not change vs rows where it changed.
    Conditioning on the realised label is NOT a valid forecast evaluation; it only explains the aggregate.
(d) Descriptive projection slope of (target - mid) on (micro - mid). Not a model, never evaluated as a forecast,
    must not be used to tune anything on these sessions.

Usage: python -X utf8 -B -s posthoc_verification.py <frozen_config.json> <rows_dir> <out_json>
"""
import bisect
import csv
import json
import math
import sys
from pathlib import Path

NS = 1_000_000


def raw_books(raw_path, symbol):
    """Independent parse: (recv_ns, line, bid, bid_qty, ask, ask_qty) for every MARKET_BOOK of the symbol."""
    out = []
    with open(raw_path, 'rb') as f:
        for line_no, raw in enumerate(f, 1):
            if b'"MARKET_BOOK"' not in raw:
                continue
            r = json.loads(raw)
            if r['record_type'] != 'MARKET_BOOK' or r['symbol'] != symbol:
                continue
            p = r['payload']
            out.append((r['timing']['local_received_monotonic_ns'], line_no, p['bids'][0][0], p['bids'][0][1],
                        p['asks'][0][0], p['asks'][0][1]))
    out.sort()
    return out


def read_rows(path):
    with open(path, encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


def main(config_path, rows_dir, out_path):
    config_path = Path(config_path)
    frozen = json.loads(config_path.read_text(encoding='utf-8'))
    inputs = json.loads((config_path.parent / frozen['inputs_file']).read_text(encoding='utf-8'))
    result = {}
    for s in inputs['sessions']:
        for sym in inputs['symbols']:
            tag = '%s_%s' % (s['label'], sym.replace('/', ''))
            rows = read_rows(Path(rows_dir) / (tag + '.rows.csv'))
            valid = [r for r in rows if r['1s_status'] in ('NEW_BEST_CHANGED', 'NEW_UNCHANGED_BEST', 'NO_NEW_UPDATE')]
            n = len(valid)
            # (a) independent recomputation
            e_mid = [float(r['1s_e_mid_bps']) for r in valid]
            e_mic = [float(r['1s_e_micro_bps']) for r in valid]
            mae_mid = sum(map(abs, e_mid)) / n
            mae_mic = sum(map(abs, e_mic)) / n
            # recompute errors from stored prices, not from stored errors
            rec_mid = rec_mic = 0.0
            for r in valid:
                mid, micro, tgt = float(r['mid']), float(r['micro']), float(r['1s_mid'])
                b, bq, a, aq = float(r['bid']), float(r['bid_qty']), float(r['ask']), float(r['ask_qty'])
                assert abs(mid - (a + b) / 2) <= 1e-12 * mid
                assert abs(micro - (a * bq + b * aq) / (bq + aq)) <= 1e-12 * mid
                rec_mid += abs(1e4 * (mid - tgt) / mid)
                rec_mic += abs(1e4 * (micro - tgt) / mid)
            # (c) decomposition by realised mid change
            unchanged = [(em, ec) for r, em, ec in zip(valid, e_mid, e_mic) if float(r['1s_mid']) == float(r['mid'])]
            moved = [(em, ec) for r, em, ec in zip(valid, e_mid, e_mic) if float(r['1s_mid']) != float(r['mid'])]
            contrib = lambda xs: sum(abs(ec) - abs(em) for em, ec in xs) / n
            mae_on = lambda xs, i: (sum(abs(x[i]) for x in xs) / len(xs)) if xs else None
            # (d) projection slope, bps
            xs = [1e4 * (float(r['micro']) - float(r['mid'])) / float(r['mid']) for r in valid]
            ys = [1e4 * (float(r['1s_mid']) - float(r['mid'])) / float(r['mid']) for r in valid]
            sxx, sxy, syy = sum(x * x for x in xs), sum(x * y for x, y in zip(xs, ys)), sum(y * y for y in ys)
            # (b) raw spot check with an independent as-of reconstruction
            books = raw_books(s['raw'], sym)
            recv = [b[0] for b in books]
            sample = valid[::max(1, n // 40)]
            mismatches = []
            for r in sample:
                D = int(r['D_ns'])
                i = bisect.bisect_right(recv, D) - 1
                T = D + 1000 * NS
                j = bisect.bisect_right(recv, T) - 1
                fb, tb = books[i], books[j]
                checks = {
                    'feature_line': fb[1] == int(r['f_line']),
                    'feature_recv_le_D': fb[0] <= D and fb[0] == int(r['f_recv_ns']),
                    'feature_top': (fb[2], fb[3], fb[4], fb[5]) == tuple(float(r[k]) for k in ('bid', 'bid_qty', 'ask', 'ask_qty')),
                    'target_line': tb[1] == int(r['1s_line']),
                    'target_age': T - tb[0] <= 1000 * NS,
                    'target_mid': (tb[2] + tb[4]) / 2 == float(r['1s_mid']),
                    'errors': (1e4 * ((fb[2] + fb[4]) / 2 - (tb[2] + tb[4]) / 2) / ((fb[2] + fb[4]) / 2) == float(r['1s_e_mid_bps'])),
                }
                if not all(checks.values()):
                    mismatches.append(dict(D=D, failed=[k for k, v in checks.items() if not v]))
            result[tag] = dict(
                n=n, mae_mid_from_errors=mae_mid, mae_micro_from_errors=mae_mic,
                mae_mid_from_prices=rec_mid / n, mae_micro_from_prices=rec_mic / n,
                delta_mae=mae_mic - mae_mid,
                raw_spot_check=dict(sampled=len(sample), mismatches=mismatches),
                decomposition=dict(
                    n_unchanged=len(unchanged), n_moved=len(moved),
                    contribution_unchanged=contrib(unchanged), contribution_moved=contrib(moved),
                    mae_mid_moved=mae_on(moved, 0), mae_micro_moved=mae_on(moved, 1),
                    mae_micro_unchanged=mae_on(unchanged, 1)),
                projection=dict(slope_target_change_on_micro_offset=sxy / sxx if sxx else None,
                                correlation=sxy / math.sqrt(sxx * syy) if sxx and syy else None,
                                mean_abs_micro_offset_bps=sum(map(abs, xs)) / n,
                                mean_abs_mid_change_bps=sum(map(abs, ys)) / n),
            )
            d = result[tag]
            print(tag, 'n', n, 'dMAE %+.5f' % d['delta_mae'], 'spot', len(sample), 'mismatch', len(mismatches),
                  'contrib unch/moved %+.4f/%+.4f' % (d['decomposition']['contribution_unchanged'], d['decomposition']['contribution_moved']),
                  'moved MAE mid/mic %.3f/%.3f' % (d['decomposition']['mae_mid_moved'], d['decomposition']['mae_micro_moved']),
                  'slope %.3f corr %.3f' % (d['projection']['slope_target_change_on_micro_offset'], d['projection']['correlation']),
                  '|offset| %.3f |dmid| %.3f' % (d['projection']['mean_abs_micro_offset_bps'], d['projection']['mean_abs_mid_change_bps']))
    Path(out_path).write_text(json.dumps(result, sort_keys=True, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main(*sys.argv[1:4])
