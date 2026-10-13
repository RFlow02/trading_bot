"""Phase A: frozen public contracts and the ER05-D2 guard, qualified together."""
from dataclasses import replace
from pathlib import Path
import inspect
import unittest
from unittest.mock import patch

from integration.integration_files import paper_closed_loop, paper_decision_cycle
from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
from integration.integration_files.paper_closed_loop import (
    run_historical_unguarded_paper_closed_loop_step, run_paper_closed_loop_step,
)
from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle
from recovery.recovery_files import recovery_coordinator
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from research.ER05_B_MULTIBAND_QUALIFICATION import scenario as b
from risk.risk_files.risk_models import ControlInputs

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = "run_historical_unguarded_paper_closed_loop_step"


def tight_runtime():
    """Three funded BIDs whose full batch would breach a 0.2 strategic ratio."""
    rt = b.runtime(); b.seed(rt)
    rt['inventory'] = replace(rt['inventory'], max_base_ratio=.2, target_base_ratio=.1)
    return rt


def closed_loop_kwargs(rt, risk_enabled):
    kwargs = dict(market_state=b.market(1000), accounting_state=rt['accounting'], processed_fill_ids=frozenset(),
        order_store=rt['store'], fee_schedule=rt['fees'], quote_config=rt['quotes'],
        instrument_constraints=rt['constraints'], execution_constraints=rt['execution'], inventory_config=rt['inventory'],
        id_generator=rt['generator'], audit_trail=rt['audit'], paper_exchange=rt['paper'], latency_config=rt['latency'],
        local_time_guard=rt['guard'], decision_id='d3', decision_processed_at_ms=4000,
        feedback_processed_at_ms=4020, target_exchange_ms=1020)
    if risk_enabled:
        kwargs.update(risk_session=rt['session'], risk_control=ControlInputs(False))
    return kwargs


def decision_kwargs(rt, risk_enabled):
    kwargs = closed_loop_kwargs(rt, risk_enabled)
    for name in ('processed_fill_ids', 'local_time_guard', 'feedback_processed_at_ms', 'target_exchange_ms'):
        kwargs.pop(name)
    kwargs['processed_at_ms'] = kwargs.pop('decision_processed_at_ms')
    return kwargs


def placed_bids(result):
    decision = getattr(result, 'decision_result', result)
    return [p.order for p in decision.oms_result.prepared_commands if p.command.command_type.value == 'PLACE']


class FrozenContractRepairTests(unittest.TestCase):
    def test_public_signatures_have_no_guard_opt_out(self):
        for function in (run_paper_decision_cycle, run_paper_closed_loop_step):
            parameters = inspect.signature(function).parameters
            self.assertNotIn('projected_inventory_guard', parameters)
            self.assertEqual(tuple(parameters)[-1], 'health_inputs')
        for function, kwargs in ((run_paper_decision_cycle, decision_kwargs), (run_paper_closed_loop_step, closed_loop_kwargs)):
            rt = tight_runtime()
            with self.assertRaises(TypeError):
                function(**kwargs(rt, False), projected_inventory_guard=False)
            # Refused at the call boundary: no order, audit entry or Paper effect.
            self.assertEqual(rt['store'].active_orders(b.SYMBOL), ())
            self.assertEqual(rt['audit'].entries(), ())
            self.assertEqual(rt['paper'].orders_snapshot(), ())
            self.assertFalse(rt['paper'].failed)

    def test_public_paths_are_guarded_by_default_with_and_without_risk(self):
        for risk_enabled in (False, True):
            for function, kwargs in ((run_paper_decision_cycle, decision_kwargs), (run_paper_closed_loop_step, closed_loop_kwargs)):
                with self.subTest(function=function.__name__, risk=risk_enabled):
                    rt = tight_runtime()
                    result = function(**kwargs(rt, risk_enabled))
                    decision = getattr(result, 'decision_result', result)
                    self.assertEqual(len(decision.desired_orders.orders), 3)
                    bids = placed_bids(result)
                    self.assertTrue(bids and all(o.side == 'BID' for o in bids))
                    self.assertLess(sum(o.original_quantity for o in bids), 3.)
                    self.assertIsNotNone(decision.oms_result.projected_inventory)

    def test_historical_entry_point_is_explicit_and_unguarded(self):
        for risk_enabled in (False, True):
            rt = tight_runtime()
            result = run_historical_unguarded_paper_closed_loop_step(**closed_loop_kwargs(rt, risk_enabled))
            self.assertIsNone(result.decision_result.oms_result.projected_inventory)
            self.assertEqual(len(placed_bids(result)), 3)
        rt = tight_runtime()
        with self.assertRaises(TypeError):
            run_historical_unguarded_paper_closed_loop_step(**closed_loop_kwargs(rt, False), projected_inventory_guard=True)
        self.assertIn('research', inspect.getdoc(run_historical_unguarded_paper_closed_loop_step).lower())

    def test_supervised_recovery_delegates_to_guarded_entry_point_only(self):
        self.assertIs(recovery_coordinator._paper_closed_loop.run_paper_closed_loop_step, run_paper_closed_loop_step)
        self.assertNotIn('projected_inventory_guard', inspect.signature(RecoveryCoordinator.run_paper_step).parameters)
        # No operational package reaches the research-only historical entry point.
        offenders = []
        for package in ('recovery', 'integration', 'oms', 'paper_execution', 'risk', 'accounting', 'quote_engine',
                        'market_data', 'pair_selection', 'common'):
            for path in (ROOT / package).rglob('*.py'):
                if path.name != 'paper_closed_loop.py' and HISTORICAL in path.read_text(encoding='utf-8'):
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])
        source = inspect.getsource(recovery_coordinator) + inspect.getsource(paper_closed_loop.run_paper_closed_loop_step)
        self.assertNotIn('projected_inventory_guard=False', source)

    def test_snapshot_call_shape_and_single_coherent_tuple(self):
        for risk_enabled in (False, True):
            with self.subTest(risk=risk_enabled):
                rt = tight_runtime()
                with patch.object(paper_decision_cycle, 'build_capital_cycle_snapshot', wraps=build_capital_cycle_snapshot) as builder, \
                        patch.object(rt['store'], 'active_orders', wraps=rt['store'].active_orders) as read:
                    result = run_paper_closed_loop_step(**closed_loop_kwargs(rt, risk_enabled))
                self.assertEqual(builder.call_count, 1)
                if risk_enabled:
                    # Risk path: one read shared by capital, Risk, diff and guard.
                    self.assertEqual(read.call_count, 1)
                    self.assertIn('active_orders', builder.call_args.kwargs)
                    context = result.decision_result.oms_result.projected_inventory
                    self.assertIsNotNone(context)
                else:
                    # Frozen legacy call shape; the guard's tuple is the second
                    # read of the legacy path (formerly the OMS diff read).
                    self.assertEqual(builder.call_args.args, (rt['accounting'], rt['store'], rt['fees']))
                    self.assertEqual(builder.call_args.kwargs, {})
                    self.assertEqual(read.call_count, 2)

    def test_incoherent_second_read_refused_before_quote_oms_or_paper_effects(self):
        rt = tight_runtime()
        b.step(rt, 'initial', 1020)          # resident BIDs exist now
        resident = rt['store'].active_orders(b.SYMBOL)
        self.assertTrue(resident)
        audit_before, ids_before = len(rt['audit'].entries()), rt['generator'].next_sequence
        kwargs = decision_kwargs(rt, False)
        kwargs['market_state'] = b.market(rt['paper'].current_time_ms)
        kwargs['processed_at_ms'] = rt['paper'].current_time_ms + 3000
        with patch.object(rt['store'], 'active_orders', side_effect=[resident, resident[1:]]), \
                patch.object(paper_decision_cycle, 'generate_quotes') as quotes:
            with self.assertRaisesRegex(ValueError, 'capital snapshot'):
                run_paper_decision_cycle(**kwargs)
        quotes.assert_not_called()
        self.assertEqual(len(rt['audit'].entries()), audit_before)
        self.assertEqual(rt['generator'].next_sequence, ids_before)
        self.assertFalse(rt['paper'].failed)


if __name__ == '__main__':
    unittest.main()
