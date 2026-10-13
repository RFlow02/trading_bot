"""ER04 Phase 0: source integrity, schema/semantics and L2 feed timing. No forecast errors are computed.

Usage: python -X utf8 -B -s phase0_data_qualification.py <out_json>
"""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import er04_core as core  # noqa: E402

CONFIG = HERE.parent / 'config' / 'ER04_INPUTS.json'


def quantiles(values, qs=(0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)):
    if not values:
        return None
    v = sorted(values)
    out = {f'p{int(q * 100)}': v[min(len(v) - 1, int(q * len(v)))] for q in qs}
    out['max'] = v[-1]
    out['min'] = v[0]
    out['mean'] = sum(v) / len(v)
    return out


def manifest_entry(manifest_path, name):
    for line in Path(manifest_path).read_text(encoding='utf-8').splitlines():
        digest, _, fname = line.strip().partition(' ')
        if fname.lstrip('*') == name:
            return digest
    return None


def summary_checks(summary, raw_counts, session_id, symbols):
    rh = summary.get('recorder_health') or {}
    expected = {k: v for k, v in (summary.get('record_counts') or {}).items() if v}
    checks = {
        'format': summary.get('format') == 'MEXC_VALIDATED_CAPTURE_V1' and summary.get('schema_version') == 2,
        'session_id': summary.get('session_id') == session_id,
        'complete': summary.get('status') == 'COMPLETE' and summary.get('close_reason') == 'DURATION_REACHED',
        'receive_window_ge_1800s': (summary.get('receive_window_seconds') or 0) >= 1800.0,
        'recorder_healthy': rh.get('status') == 'healthy' and rh.get('complete') is True
                            and rh.get('dropped_event_count') == 0 and rh.get('rejected_event_count') == 0
                            and rh.get('writer_failure') is None,
        'blocked_invalid_zero': summary.get('blocked_invalid_records') == 0,
        'untruncated': summary.get('record_truncated') is False,
        'fail_stop': summary.get('book_policy') == 'FAIL_STOP' and summary.get('transport_policy') == 'FAIL_STOP',
        'final_active': all((summary.get('final_states') or {}).get(s, {}).get('state') == 'ACTIVE' for s in symbols),
        'no_recovery': all(v == 0 for v in (summary.get('recovery_attempts') or {}).values()),
        'raw_counts_match_summary': expected == raw_counts,
        'symbols': summary.get('symbols') == symbols,
    }
    return checks


def symbol_feed(tl, raw_obs):
    obs = tl.obs
    reasons = {}
    for o in raw_obs:
        if not o.valid:
            reasons[o.reason] = reasons.get(o.reason, 0) + 1
    missing_recv = sum(1 for o in raw_obs if type(o.recv_ns) is not int)
    outside = sum(1 for o in obs if tl.activation_at(o.recv_ns) is None)
    opens = [e for e in tl.events if e[1]]
    closes = [e for e in tl.events if not e[1]]
    gaps = [(b.recv_ns - a.recv_ns) / core.MS for a, b in zip(obs, obs[1:])]
    ties = sum(1 for g in gaps if g == 0)
    exch_regress = sum(1 for a, b in zip(obs, obs[1:])
                       if type(a.exch_ms) is int and type(b.exch_ms) is int and b.exch_ms < a.exch_ms)
    exch_ties = sum(1 for a, b in zip(obs, obs[1:]) if a.exch_ms == b.exch_ms)
    lag = [o.wall_ms - o.exch_ms for o in obs if type(o.wall_ms) is int and type(o.exch_ms) is int]
    valid = [o for o in obs if o.valid]
    best_change = qty_only = deeper_only = 0
    mid_change_times = []
    for a, b in zip(valid, valid[1:]):
        if (a.bid, a.ask) != (b.bid, b.ask):
            best_change += 1
            if (a.bid + a.ask) != (b.bid + b.ask):
                mid_change_times.append(b.recv_ns)
        elif (a.bid_qty, a.ask_qty) != (b.bid_qty, b.ask_qty):
            qty_only += 1
        else:
            deeper_only += 1
    mid_gaps = [(b - a) / core.MS for a, b in zip(mid_change_times, mid_change_times[1:])]
    identity_nonzero = 0
    micro_outside = imb_outside = off_grid = 0
    for o in valid:
        if core.identity_residual_exact(o.bid, o.bid_qty, o.ask, o.ask_qty) != 0:
            identity_nonzero += 1
        m = core.microprice(o.bid, o.bid_qty, o.ask, o.ask_qty)
        if not (o.bid <= m <= o.ask):
            micro_outside += 1
        if not (-1 <= core.imbalance(o.bid_qty, o.ask_qty) <= 1):
            imb_outside += 1
        if ((core.exact(o.ask) - core.exact(o.bid)) / tl.tick).denominator != 1:
            off_grid += 1
    duration_s = (obs[-1].recv_ns - obs[0].recv_ns) / 1e9 if len(obs) > 1 else 0.0
    return dict(
        book_records=len(raw_obs), on_timeline=len(obs), valid=len(valid), invalid_by_reason=reasons,
        missing_receive_time=missing_recv, outside_active_interval=outside,
        validity_intervals_opened=len(opens), validity_closures=len(closes),
        first_open_ns=opens[0][0] if opens else None, first_close_ns=closes[0][0] if closes else None,
        first_book_recv_ns=obs[0].recv_ns if obs else None, last_book_recv_ns=obs[-1].recv_ns if obs else None,
        book_span_s=duration_s, records_per_s=len(obs) / duration_s if duration_s else None,
        interarrival_ms=quantiles(gaps),
        share_interarrival_gt_ms={str(t): (sum(1 for g in gaps if g > t) / len(gaps)) for t in (100, 200, 500, 1000, 2000)},
        count_interarrival_gt_1000ms=sum(1 for g in gaps if g > 1000),
        receive_ns_ties=ties, exchange_ts_regressions_in_receive_order=exch_regress, exchange_ts_ties=exch_ties,
        wall_receive_minus_exchange_ms=quantiles(lag),
        consecutive_valid_pairs=max(0, len(valid) - 1),
        best_price_changed=best_change, top_qty_only_changed=qty_only, deeper_only_or_identical_top=deeper_only,
        mid_changes=len(mid_change_times),
        mid_changes_per_minute=(len(mid_change_times) / (duration_s / 60)) if duration_s else None,
        time_between_mid_changes_ms=quantiles(mid_gaps),
        identity_exact_nonzero=identity_nonzero, microprice_outside_bid_ask=micro_outside,
        imbalance_outside_unit=imb_outside, spread_off_tick_grid=off_grid,
    )


def main(out_path):
    cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
    symbols = cfg['symbols']
    result = dict(config_sha256=core.sha256_file(CONFIG), sessions={})
    for s in cfg['sessions']:
        raw_sha = core.sha256_file(s['raw'])
        summary_sha = core.sha256_file(s['summary'])
        integrity = dict(
            raw_sha256=raw_sha, summary_sha256=summary_sha,
            raw_matches_expected=raw_sha == s['raw_sha256'],
            summary_matches_expected=summary_sha == s['summary_sha256'],
            raw_matches_original_manifest=manifest_entry(s['manifest'], 'capture.raw.jsonl') == raw_sha,
            summary_matches_original_manifest=manifest_entry(s['manifest'], 'capture.summary.json') == summary_sha,
            raw_bytes=Path(s['raw']).stat().st_size,
        )
        sess = core.load_session(s['raw'], symbols)
        summary = json.loads(Path(s['summary']).read_text(encoding='utf-8'))
        raw_counts = {k: v for k, v in sess['counts'].items() if v}
        start, end = sess['start'] or {}, sess['end'] or {}
        checks = summary_checks(summary, raw_counts, s['session_id'], symbols)
        checks.update(
            json_valid=sess['json_errors'] == 0,
            single_session_id=sess['session_ids'] == [s['session_id']],
            raw_format=start.get('format_id') == 'RAW_MARKET_RECORDER_V2' and start.get('public_market_data_only') is True,
            session_end_complete=end.get('complete') is True and end.get('dropped_event_count') == 0
                                 and end.get('rejected_event_count') == 0 and end.get('writer_failure') is None,
            band_100bps=start.get('record_band_bps') == 100.0 and start.get('record_truncated') is False,
        )
        per_symbol = {}
        for sym in symbols:
            tl = core.SymbolTimeline(sess['observations'][sym], core.active_events(sess['events'][sym]), cfg['ticks'][sym])
            per_symbol[sym] = symbol_feed(tl, sess['observations'][sym])
            per_symbol[sym]['stream_events'] = sorted([list(e) for e in sess['events'][sym]], key=lambda e: e[0])
        result['sessions'][s['label']] = dict(
            session_id=s['session_id'], raw=s['raw'], integrity=integrity, raw_counts=raw_counts,
            session_start={k: start.get(k) for k in ('format_id', 'book_source', 'book_contract', 'book_lineage_semantics',
                                                     'record_band_bps', 'record_book_policy', 'bootstrap_depth_levels',
                                                     'ccxt_version', 'python_version', 'started_wall_clock_ms')},
            session_end=end, checks=checks, all_checks_pass=all(checks.values()) and all(
                integrity[k] for k in ('raw_matches_expected', 'summary_matches_expected',
                                       'raw_matches_original_manifest', 'summary_matches_original_manifest')),
            symbols=per_symbol,
        )
    Path(out_path).write_text(core.canonical_json(result) + '\n', encoding='utf-8')
    for label, s in result['sessions'].items():
        print(label, 'ALL_CHECKS_PASS' if s['all_checks_pass'] else 'CHECK_FAILED',
              [k for k, v in s['checks'].items() if not v])
        for sym, f in s['symbols'].items():
            print(' ', sym, 'valid', f['valid'], '/', f['book_records'], 'invalid', f['invalid_by_reason'],
                  'rate/s %.2f' % f['records_per_s'], 'gap p50/p95/p99/max ms',
                  [round(f['interarrival_ms'][k], 1) for k in ('p50', 'p95', 'p99', 'max')],
                  '>1s', f['count_interarrival_gt_1000ms'], 'identity_nonzero', f['identity_exact_nonzero'])


if __name__ == '__main__':
    main(sys.argv[1])
