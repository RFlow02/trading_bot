"""Read-only Hyperliquid account state (docs/LIVE_EXECUTION/PLAN.md, phase P1).

Only the public info endpoint and the account's 0x address: no key, no signing, no exchange endpoint, no order.
The queries are the documented info types for a user's spot balances, open orders, fills and non-funding ledger
updates. Field names of the account responses are checked strictly; anything unexpected is refused, never guessed.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

from accounting.accounting_files.hyperliquid_fills import parse_spot_fill
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta
from research.research_files.hyperliquid_public_data import HttpTransport, Pacer, PublicInfoClient

ACCOUNT_QUERIES = frozenset({'spotMeta', 'exchangeStatus', 'spotClearinghouseState', 'openOrders', 'userFillsByTime',
                             'userNonFundingLedgerUpdates'})
FILLS_PAGE = 2000                     # userFillsByTime returns at most this many fills per response
_ADDRESS = re.compile(r'0x[0-9a-fA-F]{40}\Z')


class AccountDataError(ValueError):
    pass


def checked_address(address):
    if type(address) is not str or not _ADDRESS.fullmatch(address):
        raise AccountDataError('a 0x address of 40 hex digits is required (the public address, never a key)')
    return address.lower()


def _decimal(text, name):
    try:
        value = Decimal(text) if type(text) is str else None
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite():
        raise AccountDataError(name + ' must be finite decimal text')
    return value


@dataclass(frozen=True)
class OpenOrder:
    coin: str
    oid: int
    side: str
    price: Decimal
    size: Decimal
    timestamp_ms: int
    cloid: str | None


@dataclass(frozen=True)
class AccountSnapshot:
    """Balances and open orders read between two exchange times: an event in [first_ms, last_ms] may or may not be
    in them (the reads are not atomic)."""
    address: str
    first_ms: int
    last_ms: int
    balances: dict          # token -> total (Decimal)
    holds: dict             # token -> amount held by open orders (Decimal)
    open_orders: tuple


def parse_balances(state):
    if type(state) is not dict or type(state.get('balances')) is not list:
        raise AccountDataError('spotClearinghouseState must hold a balances list')
    totals, holds = {}, {}
    for row in state['balances']:
        if type(row) is not dict or type(row.get('coin')) is not str or row['coin'] in totals:
            raise AccountDataError('each balance needs a unique coin')
        totals[row['coin']] = _decimal(row.get('total'), 'total')
        holds[row['coin']] = _decimal(row.get('hold'), 'hold')
    return totals, holds


def parse_open_orders(rows):
    if type(rows) is not list:
        raise AccountDataError('openOrders must be a list')
    out = []
    for r in rows:
        if type(r) is not dict or r.get('side') not in ('B', 'A') or type(r.get('oid')) is not int \
                or type(r.get('coin')) is not str or type(r.get('timestamp')) is not int:
            raise AccountDataError('open order fields differ from the documented openOrders')
        out.append(OpenOrder(r['coin'], r['oid'], 'BUY' if r['side'] == 'B' else 'SELL', _decimal(r.get('limitPx'), 'limitPx'),
                             _decimal(r.get('sz'), 'sz'), r['timestamp'], r.get('cloid')))
    return tuple(sorted(out, key=lambda o: o.oid))


class AccountReader:
    """The account's public state through the info endpoint, with the project's pacing and request log."""

    def __init__(self, address, *, network='mainnet', transport=None, log=None):
        if network != 'mainnet':
            raise AccountDataError('only mainnet is read here; testnet comes with the executor (P2)')
        self.address, self.network = checked_address(address), network
        self.log = [] if log is None else log
        self.client = PublicInfoClient(transport or HttpTransport(), Pacer(), self.log, allowed=ACCOUNT_QUERIES)
        self._instruments = None

    def instruments(self):
        if self._instruments is None:
            self._instruments = instruments_from_spot_meta(self.client.query(dict(type='spotMeta')), self.network)
        return self._instruments

    def exchange_ms(self):
        status = self.client.query(dict(type='exchangeStatus'))
        if type(status) is not dict or type(status.get('time')) is not int:
            raise AccountDataError('exchangeStatus time required')
        return status['time']

    def snapshot(self):
        first = self.exchange_ms()
        totals, holds = parse_balances(self.client.query(dict(type='spotClearinghouseState', user=self.address)))
        orders = parse_open_orders(self.client.query(dict(type='openOrders', user=self.address)))
        return AccountSnapshot(self.address, first, self.exchange_ms(), totals, holds, orders)

    def spot_fills(self, start_ms, end_ms):
        """Every spot fill of the account with start_ms <= time <= end_ms, parsed by the project's fill parser;
        perp fills (coins that are not spot pairs) are returned apart, untouched."""
        instruments, spot, perp, seen = self.instruments(), [], [], set()
        cursor = start_ms
        while True:
            page = self.client.query(dict(type='userFillsByTime', user=self.address, startTime=cursor, endTime=end_ms,
                                          aggregateByTime=False), FILLS_PAGE)
            if type(page) is not list:
                raise AccountDataError('userFillsByTime must be a list')
            for raw in page:
                key = (raw.get('coin'), raw.get('oid'), raw.get('tid'))
                if key in seen:
                    continue
                seen.add(key)
                if raw.get('coin') in instruments:
                    spot.append(parse_spot_fill(raw, account=self.address, instrument=instruments[raw['coin']]))
                else:
                    perp.append(raw)
            if len(page) < FILLS_PAGE:
                break
            last = max(r['time'] for r in page)          # the same millisecond is re-read; duplicates are skipped
            if last <= cursor:
                raise AccountDataError('a full page of fills in one millisecond cannot be paged')
            cursor = last
        return sorted(spot, key=lambda f: (f.time_ms, f.tid)), perp

    def ledger_updates(self, start_ms, end_ms):
        rows = self.client.query(dict(type='userNonFundingLedgerUpdates', user=self.address, startTime=start_ms,
                                      endTime=end_ms))
        if type(rows) is not list or any(type(r) is not dict or type(r.get('delta')) is not dict for r in rows):
            raise AccountDataError('userNonFundingLedgerUpdates must be a list of rows with a delta')
        return rows
