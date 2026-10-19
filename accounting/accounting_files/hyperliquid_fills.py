"""Hyperliquid Spot own-fill ledger: exact token cash flows from the authoritative fill payload.

Fill fields (official WsFill / userFills): px, sz, side 'B'|'A', time, oid, tid, hash, crossed (taker), fee (negative
means rebate), feeToken (token the fee is paid in), builderFee (optional, already *included* in fee). CCXT 4.5.78
loses feeToken/crossed on WebSocket and adds builderFee to fee again on REST; this parser reads the raw fields only.

Identity is (network, account, coin, oid, tid): a fill of our own order on our own account. Re-delivery of the same
fill (snapshot on reconnect, REST/WS overlap) applies once; the same identity with different content is a fault, not
last-write-wins. Cash flows are per token and exact (Decimal): a buy credits base and debits px*sz quote, a sell the
reverse, and the fee is debited (or a rebate credited) in its own token. Nothing is converted between tokens.
"""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument

_FIELDS = {'coin', 'px', 'sz', 'side', 'time', 'oid', 'tid', 'hash', 'crossed', 'fee', 'feeToken'}
_OPTIONAL = {'builderFee', 'startPosition', 'dir', 'closedPnl', 'liquidation', 'cloid', 'twapId'}


class FillError(ValueError):
    pass


def _decimal(text, name, *, positive):
    if type(text) is not str:
        raise FillError(name + ' must be decimal text')
    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise FillError(name + ' is not a decimal') from error
    if not value.is_finite() or (positive and value <= 0):
        raise FillError(name + (' must be finite and positive' if positive else ' must be finite'))
    return value


@dataclass(frozen=True)
class SpotFill:
    network: str
    account: str
    coin: str
    oid: int
    tid: int
    time_ms: int
    side: str
    price: Decimal
    size: Decimal
    fee: Decimal
    fee_token: str
    builder_fee: Decimal | None
    maker: bool
    hash: str

    @property
    def key(self):
        return (self.network, self.account, self.coin, self.oid, self.tid)


def parse_spot_fill(raw, *, account, instrument):
    if not isinstance(instrument, HyperliquidSpotInstrument):
        raise FillError('a HyperliquidSpotInstrument is required')
    if type(raw) is not dict or not _FIELDS <= set(raw) or set(raw) - _FIELDS - _OPTIONAL:
        raise FillError('fill fields differ from the documented WsFill')
    if raw['coin'] != instrument.coin:
        raise FillError('fill coin differs from the instrument')
    if type(account) is not str or not account.startswith('0x') or len(account) != 42:
        raise FillError('account must be a 0x address')
    for name in ('oid', 'tid', 'time'):
        if type(raw[name]) is not int or raw[name] < 0:
            raise FillError(name + ' must be a nonnegative integer')
    if raw['side'] not in ('B', 'A'):
        raise FillError('side must be B or A')
    if type(raw['crossed']) is not bool:
        raise FillError('crossed must be a boolean')
    if type(raw['feeToken']) is not str or not raw['feeToken']:
        raise FillError('feeToken required: the fee currency is never assumed')
    if type(raw['hash']) is not str or not raw['hash'].startswith('0x'):
        raise FillError('hash must be 0x text')
    fee = _decimal(raw['fee'], 'fee', positive=False)
    builder = _decimal(raw['builderFee'], 'builderFee', positive=False) if 'builderFee' in raw else None
    if builder is not None and (builder < 0 or (fee >= 0 and builder > fee)):
        raise FillError('builderFee must be nonnegative and already included in fee')
    return SpotFill(instrument.network, account.lower(), raw['coin'], raw['oid'], raw['tid'], raw['time'],
                    'BUY' if raw['side'] == 'B' else 'SELL', _decimal(raw['px'], 'px', positive=True),
                    _decimal(raw['sz'], 'sz', positive=True), fee, raw['feeToken'], builder, not raw['crossed'],
                    raw['hash'])


class SpotFillLedger:
    """Idempotent per-token cash-flow ledger for one account and instrument."""

    def __init__(self, instrument, account):
        self.instrument, self.account = instrument, account.lower()
        self.fills, self.balances = {}, Counter()
        self.duplicates = 0

    def apply(self, fill):
        if not isinstance(fill, SpotFill):
            raise FillError('SpotFill required')
        if (fill.network, fill.account, fill.coin) != (self.instrument.network, self.account, self.instrument.coin):
            raise FillError('fill belongs to another network, account or instrument')
        previous = self.fills.get(fill.key)
        if previous is not None:
            if previous != fill:
                raise FillError('conflicting fill content for the same identity')
            self.duplicates += 1
            return False
        self.fills[fill.key] = fill
        notional = fill.price*fill.size
        sign = 1 if fill.side == 'BUY' else -1
        self.balances[self.instrument.base] += sign*fill.size
        self.balances[self.instrument.quote] -= sign*notional
        self.balances[fill.fee_token] -= fill.fee
        return True

    def summary(self):
        fills = list(self.fills.values())
        fees = Counter()
        for fill in fills:
            fees[fill.fee_token] += fill.fee
        return dict(fills=len(fills), duplicates=self.duplicates, maker_fills=sum(f.maker for f in fills),
                    balances={k: str(v) for k, v in sorted(self.balances.items())},
                    fees_by_token={k: str(v) for k, v in sorted(fees.items())})
