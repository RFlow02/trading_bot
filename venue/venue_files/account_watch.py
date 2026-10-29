"""P1 exit test (docs/LIVE_EXECUTION/PLAN.md): watch one account read-only and reconcile it every few minutes.

python -E -s -B -m venue.venue_files.account_watch --address 0xYOUR_PUBLIC_ADDRESS --hours 24 --every-minutes 10 \
    --output OUT_DIR

Only the public address is used: no key, no signing, no order. OUT_DIR/windows.ndjson gets one line per window,
OUT_DIR/summary.json the result (P1 passes with no UNEXPLAINED window over 24 h); an AMBIGUOUS window is read again.
"""
import argparse
import json
from pathlib import Path
import time

from venue.venue_files.account_reconciliation import reconcile
from venue.venue_files.hyperliquid_account import AccountReader


def jsonable(snapshot):
    return dict(first_ms=snapshot.first_ms, last_ms=snapshot.last_ms,
                balances={k: str(v) for k, v in sorted(snapshot.balances.items())},
                holds={k: str(v) for k, v in sorted(snapshot.holds.items()) if v},
                open_orders=len(snapshot.open_orders))


def watch(reader, windows, every_s, out, sleep=time.sleep, retries=3):
    out.mkdir(parents=True, exist_ok=False)
    counts, before = {'OK': 0, 'UNEXPLAINED': 0, 'AMBIGUOUS': 0}, reader.snapshot()
    (out/'start.json').write_text(json.dumps(jsonable(before), indent=1), encoding='utf-8')
    with (out/'windows.ndjson').open('w', encoding='utf-8') as log:
        for _ in range(windows):
            sleep(every_s)
            for attempt in range(retries):
                after = reader.snapshot()
                fills, perp = reader.spot_fills(before.first_ms - 2_000, after.last_ms + 2_000)
                ledger = reader.ledger_updates(before.first_ms - 2_000, after.last_ms + 2_000)
                result = reconcile(before, after, fills, ledger, reader.instruments())
                if result['status'] != 'AMBIGUOUS':
                    break
                sleep(5)
            counts[result['status']] += 1
            result['unclassified'] = [r['delta'].get('type') for r in result['unclassified']]
            log.write(json.dumps(dict(result, perp_fills=len(perp), after=jsonable(after))) + '\n')
            log.flush()
            before = after
    summary = dict(address=reader.address, windows=windows, every_s=every_s, counts=counts,
                   passed=counts['UNEXPLAINED'] == 0 and counts['AMBIGUOUS'] == 0, requests=len(reader.log))
    (out/'summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--address', required=True, help='the account public address (never a key)')
    parser.add_argument('--hours', type=float, default=24.)
    parser.add_argument('--every-minutes', type=float, default=10.)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    windows = max(1, round(args.hours*60/args.every_minutes))
    summary = watch(AccountReader(args.address), windows, args.every_minutes*60, args.output)
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
