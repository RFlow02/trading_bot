"""Hyperliquid Spot fills: fee token and sign from the payload, builder fee counted once, idempotent re-delivery."""
from decimal import Decimal
import unittest

from accounting.accounting_files.hyperliquid_fills import FillError, SpotFillLedger, parse_spot_fill
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument

D = Decimal
HYPE = HyperliquidSpotInstrument('mainnet', '@107', 107, 'HYPE', 'USDC', '0x0d01dc56dcaaca66ad901c959b4011ec',
                                 '0x6d1e7cde53ba9467b783cb7c530ce054', 2)
ACCOUNT = '0x' + 'ab'*20


def fill(**changes):
    raw = dict(coin='@107', px='78.5', sz='2.00', side='B', time=1792438918000, oid=101, tid=555, hash='0x' + '1'*64,
               crossed=False, fee='0.0008', feeToken='HYPE', startPosition='0', dir='Buy', closedPnl='0')
    raw.update(changes)
    return parse_spot_fill(raw, account=ACCOUNT, instrument=HYPE)


class FillTests(unittest.TestCase):
    def test_buy_credits_base_debits_quote_and_fee_is_in_its_own_token(self):
        ledger = SpotFillLedger(HYPE, ACCOUNT)
        ledger.apply(fill())
        self.assertEqual(ledger.balances, {'HYPE': D('2.00') - D('0.0008'), 'USDC': -D('157.000')})

    def test_sell_with_rebate_and_builder_fee_counted_once(self):
        ledger = SpotFillLedger(HYPE, ACCOUNT)
        ledger.apply(fill(side='A', oid=102, tid=556, fee='-0.00157', feeToken='USDC'))  # maker rebate
        self.assertEqual(ledger.balances, {'HYPE': -D('2.00'), 'USDC': D('157.000') + D('0.00157')})
        ledger.apply(fill(side='A', oid=103, tid=557, fee='0.012', builderFee='0.002', feeToken='USDC', crossed=True))
        self.assertEqual(ledger.balances['USDC'], D('314.000') + D('0.00157') - D('0.012'))  # not 0.014
        self.assertEqual(ledger.summary()['maker_fills'], 1)

    def test_redelivery_is_a_no_op_and_conflicts_are_faults(self):
        ledger = SpotFillLedger(HYPE, ACCOUNT)
        self.assertTrue(ledger.apply(fill()))
        self.assertFalse(ledger.apply(fill()))           # reconnect snapshot / REST-WS overlap
        self.assertEqual(ledger.balances['USDC'], -D('157.000'))
        with self.assertRaisesRegex(FillError, 'conflicting'):
            ledger.apply(fill(sz='3.00'))

    def test_unknown_or_ambiguous_payloads_are_refused(self):
        bad = (dict(feeToken=''), dict(coin='@1'), dict(side='buy'), dict(px='0'), dict(sz='-1'), dict(fee='x'),
               dict(crossed=None), dict(oid='101'), dict(builderFee='0.01', fee='0.002'), dict(extra=1))
        for changes in bad:
            with self.assertRaises(FillError):
                fill(**changes)
        other = HyperliquidSpotInstrument('testnet', '@107', 107, 'HYPE', 'USDC', HYPE.base_token_id,
                                          HYPE.quote_token_id, 2)
        with self.assertRaisesRegex(FillError, 'another network'):
            SpotFillLedger(other, ACCOUNT).apply(fill())


if __name__ == '__main__':
    unittest.main()
