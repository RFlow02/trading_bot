from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext

import pytest

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from research.research_files.simulation_baselines import SYNTHETIC_BASELINE_V1
from research.research_files.simulation_observations import SimulationFillObservation
from research.research_files.simulation_reconciliation import reconcile_simulation_balances
from research.research_files.simulation_report import build_simulation_run_report
from research.research_tests.campaign_fixtures import execute_direct
from research.research_files.simulation_scenarios import ScenarioRegime


def initial():
    return SYNTHETIC_BASELINE_V1.runtime_config.initial_accounting_state


def fill(side="BID", price=100.0, quantity=1.0, identity="f1", sequence=1):
    return SimulationFillObservation(sequence, identity, "order", "SYNTH/USDT", side,
                                     price, quantity, 1_000_002, 1)


def target(base, quote, fees="0"):
    return replace(initial(), base_quantity=Decimal(base), quote_quantity=Decimal(quote),
                   fees_paid_quote=Decimal(fees))


def test_bid_reconstruction_with_nonzero_maker_fee():
    result = reconcile_simulation_balances(initial(), (fill(),),
                                           FeeSchedule(Decimal("0.001"), Decimal("0.5")), target("6", "399.9", "0.1"))
    assert result.matches and result.expected_base_quantity == 6
    assert result.expected_quote_quantity == Decimal("399.9")
    assert result.expected_fees_paid_quote == Decimal("0.1")


def test_ask_reconstruction_with_nonzero_maker_fee():
    result = reconcile_simulation_balances(initial(), (fill("ASK", 101),),
                                           FeeSchedule(Decimal("0.001"), Decimal("0.5")), target("4", "600.899", "0.101"))
    assert result.matches and result.expected_base_quantity == 4
    assert result.expected_quote_quantity == Decimal("600.899")


def test_multiple_fills_and_initial_cumulative_fees_are_not_lost_or_double_counted():
    fills = (fill(), fill("ASK", 101, 0.5, "f2", 2), fill("BID", 99, 0.2, "f3", 2))
    start = replace(initial(), fees_paid_quote=Decimal("3"))
    result = reconcile_simulation_balances(start, fills, FeeSchedule(Decimal("0.001"), Decimal("0.5")),
                                           target("5.7", "430.5297", "3.1703"))
    assert result.matches and result.expected_fees_paid_quote == Decimal("3.1703")


def test_zero_maker_fee_and_zero_fills_use_exact_original_balances():
    baseline = SYNTHETIC_BASELINE_V1
    result = reconcile_simulation_balances(initial(), (fill(), fill("ASK", 101, 1, "f2", 2)),
                                           baseline.runtime_config.fee_schedule, target("5", "501"))
    assert result.matches and result.expected_fees_paid_quote == 0
    empty = reconcile_simulation_balances(initial(), (), baseline.runtime_config.fee_schedule, initial())
    assert empty.matches and empty.expected_quote_quantity == 500


def test_each_corrupted_final_balance_or_fee_is_detected_without_correction():
    actual = target("6", "400")
    for field in ("base_quantity", "quote_quantity", "fees_paid_quote"):
        corrupted = replace(actual, **{field: getattr(actual, field) + Decimal("0.00000001")})
        result = reconcile_simulation_balances(initial(), (fill(),),
                                               SYNTHETIC_BASELINE_V1.runtime_config.fee_schedule, corrupted)
        assert not result.matches
        assert getattr(result, "actual_" + field) == getattr(corrupted, field)


def test_reconciliation_is_immutable_and_does_not_reconstruct_cost_basis_or_pnl():
    actual = replace(target("6", "400"), average_cost=Decimal("999"), realized_pnl=Decimal("12345"))
    result = reconcile_simulation_balances(initial(), (fill(),), SYNTHETIC_BASELINE_V1.runtime_config.fee_schedule, actual)
    assert result.matches
    with pytest.raises(FrozenInstanceError):
        result.matches = False


def test_duplicate_wrong_symbol_side_and_invalid_numeric_fill_evidence_is_rejected():
    for fills in ((fill(), fill()), (replace(fill(), symbol="OTHER"),),
                  (replace(fill(), side="BUY"),), (replace(fill(), fill_price=float("nan")),),
                  (replace(fill(), fill_quantity=0),), (replace(fill(), sequence=0),)):
        with pytest.raises(ValueError):
            reconcile_simulation_balances(initial(), fills, SYNTHETIC_BASELINE_V1.runtime_config.fee_schedule, initial())


def test_reconstruction_preserves_precision_in_low_decimal_context():
    with localcontext() as context:
        context.prec = 6
        result = reconcile_simulation_balances(initial(), (fill(price=99.123456, quantity=0.123456),),
            FeeSchedule(Decimal("0.0001"), Decimal("0")),
            target("5.123456", "487.7613908775256064", "0.0012237385383936"))
    assert result.matches


def test_corruption_adds_integrity_issue_preserving_execution_success_and_original_state():
    baseline = SYNTHETIC_BASELINE_V1
    config = baseline.scenario_config(ScenarioRegime.CALM, 41, 60)
    steps, result = execute_direct(config, baseline.runtime_config)
    bad_state = replace(result.final_accounting_state, quote_quantity=result.final_accounting_state.quote_quantity + Decimal("1"))
    corrupted = replace(result, final_accounting_state=bad_state)
    report = build_simulation_run_report(config, steps, corrupted, baseline.quality_policy, baseline.analytics_config,
        initial_accounting_state=baseline.runtime_config.initial_accounting_state, fee_schedule=baseline.runtime_config.fee_schedule)
    assert report.success and not report.interpretable and report.failure_type is None
    assert not report.balance_reconciliation.matches
    assert any(issue.startswith("balance_reconciliation_mismatch") for issue in report.quality_issues)
    assert report.final_accounting_state is bad_state
