"""Retrospective descriptive metrics; no economic scores, fills or ranking."""
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import log_return_bps, percentile, standard_deviation
from research.research_files.discovery_input_export import canonical_candles
from .protocol import canonical, digest, file_hash, new_directory, plan_requests, save, seal, validate_config, verify, window


def distribution(values):
    if not values:
        return None
    return dict(count=len(values), min=min(values), max=max(values), mean=math.fsum(values) / len(values),
                **{f'p{p}': percentile(values, p / 100) for p in (25, 50, 75, 90, 95)})


def instrument_structure(market, provenance):
    reliable = (provenance.get('exchange') == 'mexc' and provenance.get('market_type') == 'spot'
                and provenance.get('public_only') is True and '/api/v3/exchangeInfo' in provenance.get('endpoints', []))
    tags = (market or {}).get('info', {}).get('conceptPlates', [])
    matches = [s for s in tags if type(s) is str and s.casefold() in ('tokenized stocks', 'tokenized assets')] if type(tags) is list else []
    return dict(status='POTENTIALLY_TOKENIZED' if reliable and matches else 'UNKNOWN',
                evidence_field='info.conceptPlates' if reliable and matches else None,
                reported_tags=matches if reliable else [], source='MEXC_PUBLIC_EXCHANGE_INFO' if reliable and matches else None)


def raw_candle(row):
    """Project the original six OHLCV columns, retaining exact duplicate identity."""
    if type(row) not in (list, tuple) or len(row) < 6:
        raise ValueError('six OHLCV columns required')
    t = row[0]
    if type(t) not in (int, float) or not math.isfinite(t) or int(t) != t or t <= 0:
        raise ValueError('millisecond open timestamp required without guessing units')
    try:
        if any(type(v) not in (str, int, float) for v in row[1:6]):
            raise ValueError('numeric price and volume required')
        exact = tuple(Decimal(str(v)) for v in row[1:6])
        if any(not v.is_finite() for v in exact):
            raise ValueError('nonfinite price or volume')
        projected = canonical_candles([[int(t)] + [float(v) for v in exact]])[0]
    except (InvalidOperation, OverflowError) as error:
        raise ValueError('invalid numeric OHLCV') from error
    o, h, l, close, volume = exact
    if min(o, h, l, close) <= 0 or volume < 0 or l > min(o, close) or h < max(o, close) or l > h:
        raise ValueError('invalid price/volume geometry')
    return projected, (int(t), exact)


def contiguous_segments(candles, interval):
    segments = []
    for candle in candles:
        if not segments or candle[0] != segments[-1][-1][0] + interval:
            segments.append([])
        segments[-1].append(candle)
    return segments


def oscillations(segments, interval):
    """Close direction changes; flat steps don't create turns; gaps reset runs."""
    turns, observed_transitions, legs = 0, 0, []
    for segment in segments:
        if len(segment) < 2:
            continue
        observed_transitions += len(segment) - 1
        start = segment[0][4]
        direction = 0
        first_leg = True
        for previous, current in zip(segment, segment[1:]):
            change = current[4] - previous[4]
            sign = 1 if change > 0 else -1 if change < 0 else 0
            if sign == 0:
                continue
            if direction and sign != direction:
                turns += 1
                legs.append(dict(amplitude_pct=100 * abs(previous[4] / start - 1),
                                 left_censored=first_leg, right_censored=False))
                start, first_leg = previous[4], False
            direction = sign
        if direction:
            legs.append(dict(amplitude_pct=100 * abs(segment[-1][4] / start - 1),
                             left_censored=first_leg, right_censored=True))
    hours = observed_transitions * interval / 3600000
    return dict(close_direction_reversals=turns, observed_adjacent_transition_hours=hours,
                reversals_per_observed_hour=turns / hours if hours else None,
                uncensored_leg_amplitudes_pct=distribution([l['amplitude_pct'] for l in legs if not l['left_censored'] and not l['right_censored']]),
                all_observed_leg_amplitudes_pct=distribution([l['amplitude_pct'] for l in legs]),
                left_or_right_censored_legs=sum(l['left_censored'] or l['right_censored'] for l in legs),
                definition='Threshold-free changes of close direction within contiguous segments; not band crossings.')


def metrics(candles, interval, full_window):
    if not candles:
        return None
    segments = contiguous_segments(candles, interval)
    returns = [log_return_bps(a[4], b[4]) for segment in segments for a, b in zip(segment, segment[1:])]
    if any(v is None or not math.isfinite(v) for v in returns):
        raise ValueError('unrepresentable close return')
    volumes = [c[5] for c in candles]
    result = dict(realized_volatility_pct=math.sqrt(math.fsum(v * v for v in returns)) / 100 if returns else None,
        return_count=len(returns), return_population_sigma_bps=standard_deviation(returns),
        realized_volatility_scope='OBSERVED_ADJACENT_RETURNS_ONLY_NO_ANNUALIZATION',
        volume_base=distribution(volumes), total_observed_base_volume=math.fsum(volumes),
        zero_volume_candles_pct=100 * sum(v == 0 for v in volumes) / len(volumes),
        intrabar_high_low_range_pct=distribution([100 * (c[2] / c[3] - 1) for c in candles]),
        oscillations=oscillations(segments, interval),
        efficiency_ratio=None, net_close_move_pct=None, max_close_drawdown_pct=None,
        max_up_excursion_from_first_open_pct=None, max_down_excursion_from_first_open_pct=None,
        full_window_high_low_range_pct=None,
        full_path_metrics_available=full_window and len(candles) >= 2)
    if result['full_path_metrics_available']:
        closes = [c[4] for c in candles]
        travelled = math.fsum(abs(b - a) for a, b in zip(closes, closes[1:]))
        peak, drawdown = closes[0], 0
        for close in closes:
            peak = max(peak, close)
            drawdown = max(drawdown, 100 * (1 - close / peak))
        high, low, initial_open = max(c[2] for c in candles), min(c[3] for c in candles), candles[0][1]
        result.update(efficiency_ratio=abs(closes[-1] - closes[0]) / travelled if travelled else None,
                      net_close_move_pct=100 * (closes[-1] / closes[0] - 1), max_close_drawdown_pct=drawdown,
                      max_up_excursion_from_first_open_pct=100 * (high / initial_open - 1),
                      max_down_excursion_from_first_open_pct=100 * (1 - low / initial_open),
                      full_window_high_low_range_pct=100 * (high / low - 1))
    canonical(result)  # Reject Infinity/NaN rather than publishing plausible numbers.
    return result


def qualify(pages, span):
    interval = span['interval_ms']
    selected, identities = {}, {}
    exclusions = dict(outside_window=0, incomplete_or_after_cutoff=0, outside_request_page=0)
    duplicate_identical = duplicate_conflict = invalid = unordered = raw_missing = failed = 0
    problems = []
    for page in pages:
        if page['outcome'] != 'RECEIVED':
            failed += 1
            continue
        raw = page.get('original_candles')
        if raw is None:
            raw_missing += 1
            raw = page.get('candles')
        if type(raw) not in (list, tuple):
            invalid += 1
            continue
        previous = None
        for index, original in enumerate(raw):
            try:
                if type(original) not in (list, tuple) or len(original) < 6:
                    raise ValueError('malformed candle')
                t = original[0]
                if type(t) not in (int, float) or not math.isfinite(t) or int(t) != t or t <= 0:
                    raise ValueError('invalid open timestamp')
                t = int(t)
                if (t + interval) * 1000 > span['cutoff_us']:
                    exclusions['incomplete_or_after_cutoff'] += 1
                    continue
                if t * 1000 < span['requested_start_us']:
                    exclusions['outside_window'] += 1
                    continue
                if not page['plan']['request_since_ms'] <= t < page['plan']['request_end_time_ms']:
                    exclusions['outside_request_page'] += 1
                    continue
                if t % interval:
                    raise ValueError('open timestamp is off the declared UTC grid')
                if previous is not None and t < previous:
                    unordered += 1
                previous = t
                candle, identity = raw_candle(original)
                if len(original) > 6 and original[6] not in (t + interval - 1, t + interval):
                    raise ValueError('reported close time differs from declared candle interval')
                if t in identities:
                    if identities[t] == identity:
                        duplicate_identical += 1
                    else:
                        duplicate_conflict += 1
                    continue
                identities[t], selected[t] = identity, candle
            except (ValueError, TypeError, OverflowError) as error:
                invalid += 1
                problems.append(dict(request_id=page['plan']['request_id'], row_index=index, error=str(error)))
    candles = [selected[t] for t in sorted(selected)]
    missing = [t for t in range(span['first_open_ms'], span['closed_boundary_ms'], interval) if t not in selected]
    gaps = []
    for t in missing:
        if gaps and t == gaps[-1]['end_exclusive_ms']:
            gaps[-1]['end_exclusive_ms'] += interval
            gaps[-1]['missing_candles'] += 1
        else:
            gaps.append(dict(start_ms=t, end_exclusive_ms=t + interval, missing_candles=1))
    expected = span['expected_candles']
    quality = 'INVALID_DATA' if invalid or duplicate_conflict or unordered else 'NO_DATA' if not candles else (
        'RAW_ORDER_UNVERIFIED' if raw_missing else 'PARTIAL_COVERAGE' if missing or failed else 'FULL_WINDOW_VALID')
    result = dict(quality=quality, expected_candles=expected, accepted_unique_candles=len(candles),
        coverage_ratio=len(candles) / expected if expected else None,
        observed_candle_seconds=len(candles) * interval / 1000,
        requested_time_coverage_ratio=len(candles) * interval * 1000 / (span['cutoff_us'] - span['requested_start_us']),
        requested_window_seconds=(span['cutoff_us'] - span['requested_start_us']) / 1000000,
        duplicates_identical_removed_explicitly=duplicate_identical, duplicates_conflicting=duplicate_conflict,
        invalid_rows=invalid, original_order_regressions=unordered, raw_order_missing_pages=raw_missing,
        failed_or_unattempted_pages=failed, missing_candles=len(missing), gap_ranges=gaps,
        exclusions=exclusions, problems=problems, metrics=None,
        point_in_time_availability='NOT_PROVEN', accepted_candles_temporally_closed=True)
    if quality not in ('INVALID_DATA', 'RAW_ORDER_UNVERIFIED'):
        try:
            result['metrics'] = metrics(candles, interval, quality == 'FULL_WINDOW_VALID')
        except (ValueError, OverflowError, ZeroDivisionError) as error:
            result['quality'] = 'NUMERIC_UNAVAILABLE'
            result['problems'].append(dict(error=str(error)))
    m = result['metrics']
    result['descriptive_conditions'] = []
    if missing: result['descriptive_conditions'].append('MISSING_GRID_CANDLES')
    if duplicate_conflict: result['descriptive_conditions'].append('CONFLICTING_DUPLICATES')
    if unordered: result['descriptive_conditions'].append('ORIGINAL_ORDER_REGRESSION')
    if m:
        if m['zero_volume_candles_pct'] == 100: result['descriptive_conditions'].append('ALL_OBSERVED_VOLUME_ZERO')
        if m['full_path_metrics_available'] and m['efficiency_ratio'] is None: result['descriptive_conditions'].append('NO_OBSERVED_CLOSE_VARIATION')
        if m['efficiency_ratio'] == 1: result['descriptive_conditions'].append('MONOTONE_COMPLETE_CLOSE_PATH')
    return result


def analyze_bundle(source, output):
    source = Path(source).resolve()
    verify(source)
    config = json.loads((source / 'config.json').read_text(encoding='utf-8'))
    validate_config(config)
    universe = json.loads((source / 'universe.json').read_text(encoding='utf-8'))
    planned = json.loads((source / 'request_plan.json').read_text(encoding='utf-8'))
    if digest(universe['screened_symbols']) != config['cohort_sha256'] or planned != plan_requests(universe, config):
        raise ValueError('saved cohort/request plan differs from configuration')
    metadata = json.loads((source / 'market_metadata.json').read_text(encoding='utf-8'))
    acquisition = json.loads((source / 'SUMMARY.json').read_text(encoding='utf-8'))
    acquired = {}
    for page in (json.loads(line) for line in (source / 'pages.ndjson').read_text(encoding='utf-8').splitlines()):
        key = page['plan']['request_id']
        if type(key) is not int or not 1 <= key <= len(planned) or key in acquired or page['plan'] != planned[key - 1]:
            raise ValueError('duplicate or unbound page identity')
        acquired[key] = page
    rows = []
    for symbol in universe['symbols']:
        for timeframe in config['timeframes']:
            pages = [acquired.get(p['request_id'], dict(plan=p, outcome='NOT_ATTEMPTED')) for p in planned if p['symbol'] == symbol and p['timeframe'] == timeframe]
            row = qualify(pages, window(config, timeframe))
            row.update(symbol=symbol, timeframe=timeframe,
                screening_rank=universe['screened_symbols'].index(symbol) + 1 if symbol in universe['screened_symbols'] else None,
                benchmark=symbol == universe['benchmark'],
                instrument_structure=instrument_structure((metadata.get('markets') or {}).get(symbol), metadata['provenance']),
                metadata_time_semantics=metadata['source'])
            rows.append(row)
    result = dict(format='ER05_E2B_DESCRIPTIVE_V1', source_manifest_sha256=file_hash(source / 'manifest.json'),
        cutoff_utc=config['cutoff_utc'], screened_symbols=universe['screened_symbols'], benchmark=universe['benchmark'],
        point_in_time_availability='NOT_PROVEN', exploratory_first_sample=True, ranking_unchanged=True,
        source_acquisition_status=acquisition['status'], synthetic_fixture=acquisition.get('synthetic_fixture', False),
        score=None, winner=None, rows=rows)
    verify(source)
    output = new_directory(output)
    save(output / 'METRICS.json', result)
    save(output / 'INPUTS.json', dict(source=str(source), manifest_sha256=file_hash(source / 'manifest.json'),
        analyzer_sha256=file_hash(Path(__file__)), metrics_helper_sha256=file_hash(Path(__file__).parents[2] / 'pair_selection/selector_files/pair_metrics_updated.py')))
    with (output / 'REPORT.md').open('x', encoding='utf-8', newline='\n') as document:
        document.write(render(result))
    seal(output)
    return result


def render(result):
    def show(value): return 'NA' if value is None else f'{value:.6g}'
    lines = ['# ER05-E2B — Confronto OHLCV descrittivo', '', f"Cutoff: {result['cutoff_utc']}. Primo campione esplorativo.",
        'SYNTHETIC_FIXTURE: prezzi inventati, nessun dato OHLCV live.' if result.get('synthetic_fixture') else 'Acquisizione storica retrospettiva; non prova point-in-time.',
        'Ordine ER05-E1 preservato; ETH benchmark aggiuntivo. Nessuno score o vincitore.',
        'Chiusura delle candele verificata; disponibilità originale point-in-time NOT_PROVEN.',
        'OHLCV non identifica crossing delle bande, aggressor trades, fill o P&L.',
        'Servono finestre indipendenti per una futura validazione economica.', '',
        '| Rank E1 | Coppia | TF | Qualità | Copertura | RV % | ER close | Net % | DD close % | Volume zero % | Inversioni/h | Struttura |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for row in result['rows']:
        m = row['metrics'] or {}
        lines.append(f"| {row['screening_rank'] or 'benchmark'} | {row['symbol']} | {row['timeframe']} | {row['quality']} | {show(row['coverage_ratio'])} | {show(m.get('realized_volatility_pct'))} | {show(m.get('efficiency_ratio'))} | {show(m.get('net_close_move_pct'))} | {show(m.get('max_close_drawdown_pct'))} | {show(m.get('zero_volume_candles_pct'))} | {show(m.get('oscillations', {}).get('reversals_per_observed_hour'))} | {row['instrument_structure']['status']} |")
    lines += ['', 'Volume = quantità base, non USDT; non confrontare i totali fra token come liquidità equivalente.',
        'RV usa solo ritorni adiacenti osservati, senza annualizzazione. I gap non vengono attraversati.',
        'Metriche di percorso completo NA se la finestra ha gap; dati invalidi o ordine raw ignoto non danno metriche.',
        'Le inversioni close sono senza soglia e sensibili a micro-movimenti; nessuna relazione con la ladder è qualificata.',
        'Distribuzioni dei volumi, escursioni, ampiezze/censura e gap dettagliati sono in METRICS.json.', '']
    return '\n'.join(lines)
