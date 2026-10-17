"""Instrument injection through the causal path: ETH unchanged, another instrument end to end, no cross-symbol."""
import json
import unittest

from common.instrument import ETH_USDT, Instrument, InstrumentError, venue_instrument
from integration.integration_files.venue_preflight import check_candidate
from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, MexcDecodeError, _CHANNELS
from market_data.market_tests.test_mexc_d1_decoder import deal, depth, wrapper
from recovery.recovery_files.execution_evidence import genesis_instrument
from recovery.recovery_files.trial_contract import TrialContractError
from recovery.recovery_files.trial_contract import LastTradeTracker, VenueContract

AAA = Instrument("AAA/USDT", "AAAUSDT", "AAA", "USDT")


def market(instrument=ETH_USDT, **changes):
    row = dict(id=instrument.market_id, symbol=instrument.symbol, base=instrument.base, quote=instrument.quote,
               spot=True, type="spot", active=True, precision=dict(price=.01, amount=.1),
               limits=dict(amount=dict(min=.1), cost=dict(min=1., max=4000000)),
               info=dict(tradeSideType=1, isSpotTradingAllowed=True, orderTypes=["LIMIT"],
                         filters=[dict(filterType="PERCENT_PRICE_BY_SIDE", bidMultiplierUp="5", askMultiplierDown="0.2")]))
    row.update(changes)
    return row


class InstrumentTests(unittest.TestCase):
    def test_identity_is_checked_not_derived(self):
        self.assertEqual(Instrument.from_market(market(AAA)), AAA)
        for bad in (dict(id="AAAUSDC"), dict(quote="USDC", symbol="AAA/USDC", id="AAAUSDC"), dict(symbol="aaa/USDT"),
                    dict(spot=False), dict(type="swap")):
            with self.subTest(bad), self.assertRaises(InstrumentError):
                Instrument.from_market(market(AAA, **bad))
        self.assertEqual(ETH_USDT.channels(), _CHANNELS)
        self.assertEqual(venue_instrument(dict(symbol="ETH/USDT")), ETH_USDT)  # legacy rows without identity

    def test_decoder_accepts_only_its_instrument(self):
        eth, aaa = MexcD1Decoder(), MexcD1Decoder(instrument=AAA)
        raw_eth = wrapper(deal(), "deals")
        raw_aaa = wrapper(deal(), "deals", symbol="AAAUSDT", channel=AAA.channels()["publicAggreDeals"])
        self.assertEqual(eth.decode(raw_eth, receive_wall_ms=2100, receive_monotonic_ns=1).symbol, "ETHUSDT")
        self.assertEqual(aaa.decode(raw_aaa, receive_wall_ms=2100, receive_monotonic_ns=1).symbol, "AAAUSDT")
        cross = (
            (eth, raw_aaa), (aaa, raw_eth),
            (aaa, wrapper(deal(), "deals", symbol="ETHUSDT", channel=AAA.channels()["publicAggreDeals"])),
            (aaa, wrapper(deal(), "deals", symbol="AAAUSDT")),  # ETH channel, AAA symbol
            (aaa, wrapper(depth(), "depth", symbol="AAAUSDT", channel=AAA.channels()["publicAggreDeals"])),
        )
        for decoder, raw in cross:
            with self.subTest(raw=raw[:40]), self.assertRaises(MexcDecodeError):
                decoder.decode(raw, receive_wall_ms=2100, receive_monotonic_ns=1)
        with self.assertRaises(MexcDecodeError):
            MexcD1Decoder(instrument="AAAUSDT")

    def test_venue_checks_follow_the_instrument(self):
        allowed = check_candidate("AAA/USDT", "BID", "1.00", "1.0", market(AAA), last_price="1.00", instrument=AAA)
        self.assertTrue(allowed["allowed"], allowed)
        self.assertFalse(check_candidate("AAA/USDT", "BID", "1.00", "1.0", market(AAA), last_price="1.00")["allowed"])
        self.assertIn("VENUE_SYMBOL_NOT_ACTIVE_SPOT", check_candidate(
            "AAA/USDT", "BID", "1.00", "1.0", market(AAA, id="BBBUSDT"), last_price="1.00", instrument=AAA)["reasons"])
        legacy = check_candidate("ETH/USDT", "BID", "100.00", "1.0", market(), last_price="100.00")
        self.assertTrue(legacy["allowed"], legacy)
        VenueContract(json.dumps(market(AAA)), 2000, LastTradeTracker(), AAA)
        for row, instrument in ((market(AAA), ETH_USDT), (market(), AAA), (market(AAA, id="AAAUSDC"), AAA)):
            with self.subTest(row["id"]), self.assertRaisesRegex(TrialContractError, "symbol differs"):
                VenueContract(json.dumps(row), 2000, LastTradeTracker(), instrument)

    def test_genesis_names_the_instrument_and_its_accounting_must_agree(self):
        def genesis(row, symbol):
            return dict(configuration=dict(trial=None if row is None else dict(venue=dict(market=row))),
                        initial_state=dict(accounting=dict(symbol=symbol)))
        self.assertEqual(genesis_instrument(genesis(None, "ETH/USDT")), ETH_USDT)
        self.assertEqual(genesis_instrument(genesis(market(AAA), "AAA/USDT")), AAA)
        for row, symbol in ((None, "AAA/USDT"), (market(AAA), "ETH/USDT")):
            with self.subTest(symbol), self.assertRaises(ValueError):
                genesis_instrument(genesis(row, symbol))


if __name__ == "__main__":
    unittest.main()
