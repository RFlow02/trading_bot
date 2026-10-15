"""ER05-FWD-01 offline check of the public REST trades endpoint as a second trade source for the
consecutive-X0 question, on ARCHIVED evidence only (no network): D1.4B-4 public shadow run,
where one GET /api/v3/trades (ETHUSDT, limit 1000) overlaps the recorded native stream.

REST rows carry no id (id = null), so matching uses (execution ms, price, quantity) exactly;
an ambiguous key (several REST rows) is reported, never resolved by guessing.

    python -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.rest_x0_check --run DIR --output OUT.json
"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from research.ER05_SIM02_BOOK_ALIGNMENT.align import is_consecutive_x0


def check(run_dir):
    run_dir = Path(run_dir)
    rest = []
    for line in (run_dir / 'public_rest.ndjson').read_text(encoding='utf-8').splitlines():
        row = json.loads(line)
        if row['path'] == 'trades' and row.get('status') == 'RECEIVED':
            rest.extend(row['response'])
    stream = []
    with open(run_dir / 'frames.ndjson', encoding='utf-8') as f:
        for line in f:
            frame = json.loads(line)
            for i in frame['accepted_trade_indices']:
                stream.append(frame['envelope']['trades'][i])
    fields = Counter(tuple(sorted(r)) for r in rest)
    lo, hi = (min(r['time'] for r in rest), max(r['time'] for r in rest)) if rest else (None, None)
    index = defaultdict(list)
    for r in rest:
        index[(r['time'], Decimal(r['price']), Decimal(r['qty']))].append(r)
    result = Counter()
    for s in stream:
        if lo is None or not lo <= s['exchange_timestamp_ms'] <= hi:
            continue
        kind = 'X0' if is_consecutive_x0(s['trade_id']) else 'STANDARD'
        side = 'BUY' if s['trade_type'] == 1 else 'SELL'
        matches = index.get((s['exchange_timestamp_ms'], Decimal(s['price']['text']), Decimal(s['quantity']['text'])), [])
        if not matches:
            result[f'{kind}:NO_EXACT_MATCH'] += 1
        elif len(matches) > 1:
            result[f'{kind}:AMBIGUOUS'] += 1
        else:
            r = matches[0]
            rest_side = 'BUY' if r['tradeType'] == 'BID' else 'SELL'
            result[f"{kind}:MATCH:side_{'SAME' if rest_side == side else 'OPPOSITE'}:rpi_{r['isRpi']}:best_{r['isBestMatch']}"] += 1
    return dict(rest_rows=len(rest), rest_fields=[list(k) for k in fields], rest_ids=dict(Counter(type(r.get('id')).__name__ for r in rest)),
                rest_window_ms=[lo, hi], rest_window_seconds=None if lo is None else (hi - lo) / 1000,
                stream_trades=len(stream), comparison=dict(sorted(result.items())))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    run = Path(args.run)
    out = dict(source=str(run.name), source_sha256={n: hashlib.sha256((run / n).read_bytes()).hexdigest()
                                                     for n in ('frames.ndjson', 'public_rest.ndjson')}, **check(run))
    Path(args.output).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(out['comparison']))


if __name__ == '__main__':
    main()
