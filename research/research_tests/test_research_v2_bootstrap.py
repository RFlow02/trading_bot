"""Native cache/seed/fault behavior on identical deterministic messages; no network."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from market_data.market_files.book_integrity import BookValidity
from market_data.market_tests.test_book_adoption import A, delta, snapshot
from research.research_files.research_bootstrap import ResearchMexc
from research.run_pair_selection import parser, validate_arguments


def context(policy="OBSERVE", **kwargs):
    e = ResearchMexc(policy=policy, **kwargs)
    e.set_markets([dict(id='BTCUSDT', symbol=A, base='BTC', quote='USDT', spot=True,
                       type='spot', precision=dict(price=.01, amount=.001))])
    c = SimpleNamespace(subscriptions={'orderbook:' + A: {}}, resolve=lambda *x: None,
                        reject=lambda *x: None)
    e.book_supervisor.attach_transport(c)
    return e, c


def push(e, c, head=99, tail=102):
    e.handle_order_book(c, dict(symbol='BTCUSDT', sendTime='1000', publicAggreDepths=delta(head, tail)))


class BootstrapTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_delay_is_26th_callback_and_observe_does_not_change_it(self):
        e, c = context()
        spawned = []
        e.spawn = lambda *args: spawned.append(args)
        for _ in range(25):
            push(e, c)
        self.assertEqual(spawned, [])
        push(e, c)
        self.assertEqual(len(spawned), 1)
        self.assertEqual(e.snapshot_request_count, 0)
        self.assertEqual(len(e.orderbooks[A].cache), 26)
        await e.close()

    async def test_first_delta_seed_preserves_two_push_validation_and_original_delay(self):
        e, c = context("FIRST_DELTA_SEED")
        original = dict(e.options['watchOrderBook'])
        e.fetch_order_book = AsyncMock(return_value=snapshot())
        push(e, c)
        await asyncio.gather(*list(e._early_tasks))
        self.assertEqual(e.book_supervisor.books[A].state, BookValidity.VALIDATING)
        push(e, c, 103, 105)
        self.assertTrue(e.book_supervisor.consumable(A))
        e.fetch_order_book.assert_awaited_once_with(A, 2000, {})
        self.assertEqual(e.options['watchOrderBook'], original)
        self.assertEqual(e.orderbooks[A]['nonce'], 105)
        report = e.bootstrap_report()
        self.assertEqual(report['snapshot_request_count'], 1)
        self.assertTrue(any(x['kind'] == 'REST_START' for x in report['trace']))
        await e.close()

    async def test_slow_rest_single_flight_even_when_native_threshold_is_reached(self):
        e, c = context("FIRST_DELTA_SEED")
        gate = asyncio.Event()
        async def fetch(*args):
            await gate.wait()
            return snapshot()
        e.fetch_order_book = AsyncMock(side_effect=fetch)
        native = []
        e.spawn = lambda *args: native.append(args)
        push(e, c)
        await asyncio.sleep(0)
        for _ in range(25):
            push(e, c)
        self.assertEqual(len(native), 1)
        await e.load_order_book(c, 'orderbook:' + A, A)
        self.assertEqual(e.snapshot_request_count, 1)
        gate.set()
        await asyncio.gather(*list(e._early_tasks))
        # Repeated overlapping cached ranges must fail closed, never become ACTIVE.
        self.assertEqual(e.book_supervisor.books[A].state, BookValidity.FAIL_STOP)
        await e.close()

    async def test_rest_failure_or_incompatible_seed_never_recovers_silently(self):
        for failure in (RuntimeError('REST fault'), None):
            e, c = context("FIRST_DELTA_SEED")
            e.fetch_order_book = AsyncMock(side_effect=failure, return_value=snapshot(1))
            push(e, c)
            await asyncio.gather(*list(e._early_tasks))
            self.assertEqual(e.book_supervisor.books[A].state, BookValidity.FAIL_STOP)
            push(e, c, 103, 105)
            self.assertEqual(e.snapshot_request_count, 1)
            self.assertFalse(e.book_supervisor.consumable(A))
            await e.close()

    async def test_close_cancels_pending_experiment_without_fetch_or_revival(self):
        e, c = context("FIRST_DELTA_SEED")
        e.fetch_order_book = AsyncMock()
        push(e, c)
        await e.close()
        e.fetch_order_book.assert_not_awaited()
        self.assertFalse(e.book_supervisor.consumable(A))

    async def test_trace_capacity_reports_loss_without_changing_seed_outcome(self):
        e, c = context("FIRST_DELTA_SEED", trace_limit=1)
        e.fetch_order_book = AsyncMock(return_value=snapshot())
        push(e, c)
        await asyncio.gather(*list(e._early_tasks))
        push(e, c, 103, 105)
        self.assertTrue(e.book_supervisor.consumable(A))
        self.assertEqual(e.bootstrap_report()['status'], 'UNAVAILABLE')
        await e.close()

    async def test_early_snapshot_can_be_worse_when_rest_replica_is_initially_behind(self):
        outcomes = {}
        for policy in ('OBSERVE','FIRST_DELTA_SEED'):
            e,c = context(policy)
            tasks = []
            e.spawn = lambda method,*args: tasks.append(asyncio.create_task(method(*args)))
            async def fetch(*args):
                return snapshot(1 if e.callback_count < 10 else 100)
            e.fetch_order_book = fetch
            for i in range(32):
                push(e,c,99 if i==0 else 100+3*i,102+3*i)
                for _ in range(6): await asyncio.sleep(0)
            await asyncio.gather(*tasks)
            outcomes[policy] = e.book_supervisor.books[A].state
            await e.close()
        self.assertEqual(outcomes['OBSERVE'],BookValidity.ACTIVE)
        self.assertEqual(outcomes['FIRST_DELTA_SEED'],BookValidity.FAIL_STOP)


class ArgumentsTests(unittest.TestCase):
    def test_research_adapter_flag_cannot_enter_discovery_or_default(self):
        args = parser().parse_args(['--selector-config', 'unused', '--research-bootstrap', 'OBSERVE'])
        with self.assertRaises(ValueError):
            validate_arguments(args)
        self.assertIsNone(parser().parse_args(['--selector-config', 'unused']).research_bootstrap)
