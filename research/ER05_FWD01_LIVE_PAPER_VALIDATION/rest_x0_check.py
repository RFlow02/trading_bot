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


def check_sampler(run_dir, sampler_dir):
    """Overlap is compared per original response; never invent IDs or deduplicate
    equal economics into one trade. More than one match inside any response is
    ambiguous. A match across repeated snapshots is still only an economic-key
    match, never independent evidence of maker execution semantics.
    """
    from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import verify_bundle, sha256_file
    from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import ndjson
    run_dir, sampler_dir = Path(run_dir), Path(sampler_dir)
    verify_bundle(sampler_dir)
    windows=[]
    def rest_side(row):
        if row['tradeType'] not in ('BID','ASK'):
            raise ValueError('unknown REST trade side')
        return 1 if row['tradeType']=='BID' else 2
    for _,request in ndjson(sampler_dir/'rest_trades.ndjson'):
        if request['status']!='RECEIVED':
            continue
        raw=sampler_dir/request['raw_file']
        if raw.parent.resolve()!=sampler_dir.resolve() or sha256_file(raw)!=request['sha256']:
            raise ValueError('sampler raw response binding differs')
        rows=json.loads(raw.read_bytes())
        if not rows:
            continue
        index=defaultdict(list)
        for row in rows:
            index[(row['time'],Decimal(row['price']),Decimal(row['qty']),rest_side(row))].append(row)
        windows.append((min(r['time'] for r in rows),max(r['time'] for r in rows),index))
    counts=Counter()
    def trades():
        first=next(ndjson(run_dir/'frames.ndjson'),None)
        if first is None:return
        if 'accepted_trade_indices' in first[1]:
            from recovery.recovery_files.execution_evidence import captured_events
            captured_events(path=run_dir/'frames.ndjson')
            for _,frame in ndjson(run_dir/'frames.ndjson'):
                for i in frame['accepted_trade_indices']:
                    t=frame['envelope']['trades'][i]
                    yield t['trade_id'],(t['exchange_timestamp_ms'],Decimal(t['price']['text']),Decimal(t['quantity']['text']),t['trade_type'])
        else:
            from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource
            for frame in NativeSource(run_dir):
                if frame.symbol!='ETH/USDT':continue
                for t in frame.envelope.trades:
                    yield t.trade_id,(t.exchange_timestamp_ms,t.price.value,t.quantity.value,t.trade_type)
    for identity,key in trades():
        matches=[index.get(key,[]) for lo,hi,index in windows if lo<=key[0]<=hi]
        status=('OUTSIDE_WINDOW' if not matches else 'AMBIGUOUS' if any(len(m)>1 for m in matches)
                else 'MATCH' if any(matches) else 'NO_MATCH_IN_WINDOW')
        kind='X0' if is_consecutive_x0(identity) else 'STANDARD'
        counts[f'{kind}:{status}']+=1
    return dict(symbol='ETH/USDT',comparison=dict(sorted(counts.items())),responses=len(windows),
                identity='ECONOMIC_KEY_WITH_SIDE_NATIVE_REST_IDS_MAY_BE_ABSENT',
                completeness='NOT_EVALUABLE',maker_execution_semantics='NOT_EVALUABLE',
                sampler_manifest_sha256=sha256_file(sampler_dir/'manifest.json'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--sampler')
    args = parser.parse_args(argv)
    run = Path(args.run)
    out = dict(source=str(run.name), source_sha256={n: hashlib.sha256((run / n).read_bytes()).hexdigest()
                                                     for n in ('frames.ndjson', 'public_rest.ndjson')},
               **(check(run) if args.sampler is None else check_sampler(run,args.sampler)))
    Path(args.output).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(out['comparison']))


if __name__ == '__main__':
    main()
