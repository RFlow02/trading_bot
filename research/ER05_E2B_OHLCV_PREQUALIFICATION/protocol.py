"""Explicit universe, UTC windows and file integrity. No network or ranking."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

REPO = Path(__file__).resolve().parents[2]
TIMEFRAMES = {'1m': 60000, '5m': 300000}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')) + '\n'


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_hash(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def save(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as output:
        output.write(canonical(value))


def utc_us(value):
    if type(value) is not str or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)', value):
        raise ValueError('explicit UTC ISO timestamp required')
    date = datetime.fromisoformat(value.replace('Z', '+00:00'))
    delta = date - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def utc_ms(value):
    seconds, ms = divmod(value, 1000)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=ms * 1000).isoformat(timespec='milliseconds')


def validate_config(config):
    expected = {'format', 'venue', 'market_type', 'quote', 'cutoff_utc', 'lookback_hours', 'timeframes',
                'benchmark', 'cohort_sha256', 'page_limit', 'max_requests', 'request_timeout_ms',
                'total_timeout_seconds', 'min_request_interval_ms'}
    if (type(config) is not dict or set(config) != expected or config['format'] != 'ER05_E2B_CONFIG_V1'
            or (config['venue'], config['market_type'], config['quote']) != ('mexc', 'spot', 'USDT')
            or config['timeframes'] != ['1m', '5m'] or config['benchmark'] != 'ETH/USDT'):
        raise ValueError('complete explicit MEXC Spot USDT / 1m,5m configuration required')
    if utc_us(config['cutoff_utc']) <= 0:
        raise ValueError('positive cutoff required')
    ranges = {'lookback_hours': (1, 168), 'page_limit': (1, 500), 'max_requests': (1, 5000),
              'request_timeout_ms': (1000, 20000), 'total_timeout_seconds': (1, 7200),
              'min_request_interval_ms': (1000, 60000)}
    for key, (low, high) in ranges.items():
        if type(config[key]) is not int or not low <= config[key] <= high:
            raise ValueError('invalid operational limit: ' + key)
    if utc_us(config['cutoff_utc']) <= config['lookback_hours'] * 3600000000:
        raise ValueError('lookback starts before positive Unix time')
    if type(config['cohort_sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', config['cohort_sha256']):
        raise ValueError('frozen ordered cohort hash required')
    return config


def load_universe(path, config, *, explicit=False, metadata_path=None):
    validate_config(config)
    path = Path(path)
    raw = path.read_bytes()
    document = json.loads(raw)
    if explicit:
        if document.get('format') != 'ER05_E2B_EXPLICIT_UNIVERSE_V1' or not document.get('provenance', {}).get('declaration'):
            raise ValueError('explicit universe requires declared provenance')
        symbols = document.get('symbols')
        metadata = document.get('markets', {})
        metadata_provenance = document.get('metadata_provenance', {})
    else:
        if (document.get('schema') != 'ER05_E1_SCREENING_V1' or document.get('status') != 'COMPLETE'
                or document.get('processing_mode') != 'manual_public_once'):
            raise ValueError('complete real ER05-E1 screening required')
        symbols = [row['symbol'] for row in document['shortlist']]
        metadata, metadata_provenance = {}, {}
    if (type(symbols) is not list or len(symbols) != 20
            or any(type(s) is not str or re.fullmatch(r'[A-Z0-9]+/USDT', s) is None for s in symbols)
            or len(set(symbols)) != 20
            or digest(symbols) != config['cohort_sha256']):
        raise ValueError('ordered 20-pair cohort differs from the frozen ER05-E1 shortlist')
    frozen = json.loads(Path(__file__).with_name('INPUT_FREEZE.json').read_text(encoding='utf-8'))
    if config['cohort_sha256'] != frozen['cohort_sha256'] or utc_us(document['observed_at_utc']) != utc_us('2026-10-13T19:45:14.877770Z'):
        raise ValueError('initial screening identity/cutoff differs')
    sources = [dict(path=str(path.resolve()), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())]
    if metadata_path:
        path = Path(metadata_path)
        packet = json.loads(path.read_text(encoding='utf-8'))
        if utc_us(packet['observed_at_utc']) != utc_us(document['observed_at_utc']):
            raise ValueError('saved metadata snapshot differs from the screening observation')
        metadata, metadata_provenance = packet['markets'], packet['provenance']
        sources.append(dict(path=str(path.resolve()), bytes=path.stat().st_size, sha256=file_hash(path)))
    acquisition_symbols = symbols + ([] if config['benchmark'] in symbols else [config['benchmark']])
    selected = {s: metadata[s] for s in acquisition_symbols if s in metadata}
    for symbol, market in selected.items():
        if (market.get('symbol') != symbol or market.get('spot') is not True or market.get('quote') != 'USDT'
                or market.get('id') != symbol.replace('/', '')):
            raise ValueError('saved spot identity differs: ' + symbol)
    return dict(format='ER05_E2B_UNIVERSE_V1', symbols=acquisition_symbols, screened_symbols=symbols,
                benchmark=config['benchmark'], observed_at_utc=document['observed_at_utc'],
                source_files=sources, declared_provenance=document.get('provenance'),
                markets=selected, metadata_provenance=metadata_provenance)


def window(config, timeframe):
    cutoff = utc_us(config['cutoff_utc'])
    start = cutoff - config['lookback_hours'] * 3600 * 1000000
    interval = TIMEFRAMES[timeframe]
    first = -(-start // (interval * 1000)) * interval
    end = cutoff // (interval * 1000) * interval
    return dict(requested_start_utc=utc_ms(start // 1000), cutoff_utc=config['cutoff_utc'],
                requested_start_us=start, cutoff_us=cutoff, first_open_ms=first,
                closed_boundary_ms=end, interval_ms=interval, expected_candles=max(0, (end - first) // interval))


def validate_universe(universe, config):
    frozen = json.loads(Path(__file__).with_name('INPUT_FREEZE.json').read_text(encoding='utf-8'))
    screened = universe.get('screened_symbols')
    if (type(screened) is not list or len(screened) != 20 or digest(screened) != config['cohort_sha256']
            or config['cohort_sha256'] != frozen['cohort_sha256']):
        raise ValueError('universe differs from frozen ordered cohort')
    expected = screened + ([] if config['benchmark'] in screened else [config['benchmark']])
    if universe.get('symbols') != expected or universe.get('benchmark') != config['benchmark']:
        raise ValueError('acquisition order/benchmark differs from frozen cohort')


def plan_requests(universe, config):
    validate_universe(universe, config)
    plan = []
    for symbol in universe['symbols']:
        for timeframe in config['timeframes']:
            span = window(config, timeframe)
            for start in range(span['first_open_ms'], span['closed_boundary_ms'], config['page_limit'] * span['interval_ms']):
                end = min(span['closed_boundary_ms'], start + config['page_limit'] * span['interval_ms'])
                plan.append(dict(request_id=len(plan) + 1, symbol=symbol, timeframe=timeframe,
                                 request_timeframe=timeframe, request_since_ms=start,
                                 request_end_time_ms=end, request_limit=(end - start) // span['interval_ms']))
    return plan


def new_directory(path):
    path = Path(path).resolve()
    if path == REPO or path.is_relative_to(REPO):
        raise ValueError('output must be a new directory outside trading_bot')
    path.mkdir(parents=True, exist_ok=False)
    return path


def seal(path):
    names = sorted(p.name for p in path.iterdir() if p.is_file() and p.name not in ('manifest.json', 'manifest.sha256'))
    save(path / 'manifest.json', dict(format='ER05_E2B_MANIFEST_V1', files={n: dict(bytes=(path / n).stat().st_size, sha256=file_hash(path / n)) for n in names}))
    with (path / 'manifest.sha256').open('x', encoding='ascii') as output:
        output.write(file_hash(path / 'manifest.json') + '\n')


def verify(path):
    path = Path(path).resolve()
    if file_hash(path / 'manifest.json') != (path / 'manifest.sha256').read_text(encoding='ascii').strip():
        raise ValueError('manifest hash mismatch')
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 'ER05_E2B_MANIFEST_V1' or not manifest.get('files'):
        raise ValueError('invalid OHLCV manifest')
    actual = {p.name for p in path.iterdir() if p.is_file()} - {'manifest.json', 'manifest.sha256'}
    if actual != set(manifest['files']):
        raise ValueError('bundle file set differs')
    for name, expected in manifest['files'].items():
        item = path / name
        if Path(name).name != name or not item.resolve().is_relative_to(path):
            raise ValueError('unsafe manifest path')
        if expected != dict(bytes=item.stat().st_size, sha256=file_hash(item)):
            raise ValueError('evidence hash mismatch: ' + name)
    return manifest
