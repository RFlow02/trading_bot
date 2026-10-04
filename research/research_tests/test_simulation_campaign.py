from dataclasses import FrozenInstanceError, replace
from unittest.mock import patch

import pytest

from integration.integration_files.paper_simulation_runner import run_paper_simulation
from research.research_files import simulation_campaign as campaign
from research.research_files.simulation_scenarios import ScenarioRegime
from research.research_tests.campaign_fixtures import analytics, execute_direct, policy, runtime, scenario


def run(configs=None, settings=None, quality=None):
    return campaign.run_simulation_campaign(configs if configs is not None else (scenario(),),
                                            settings or runtime(), quality or policy(), analytics())


def test_real_closed_loop_generates_quotes_orders_fills_accounting_and_report():
    report = run().run_reports[0]
    assert report.success, report.failure_message
    assert report.total_applied_fill_count > 0 and report.total_placed_order_count > 0
    assert any(s.quote_bid_prices and s.quote_ask_prices for s in report.observations.steps)
    assert report.final_accounting_state.fees_paid_quote > 0
    assert {f.side for f in report.observations.fills} == {"BID", "ASK"}


def test_seeded_campaigns_repeat_exactly_including_runtime_identifiers():
    configs = (scenario(seed=11), scenario(seed=12, regime=ScenarioRegime.TOXIC_FLOW))
    assert run(configs) == run(configs)


def test_all_regimes_complete_through_real_runner():
    result = run(tuple(scenario(regime=regime) for regime in ScenarioRegime))
    assert result.successful_episodes == len(ScenarioRegime), [(r.regime, r.failure_message) for r in result.run_reports]
    assert result.failed_episodes == 0


def test_each_episode_has_fresh_runtime_state_and_does_not_reuse_fill_ids():
    captured = []
    def observe(**kwargs):
        if len(captured) == 0 or kwargs["paper_exchange"] is not captured[-1]["paper_exchange"]:
            captured.append(dict(kwargs))
            assert kwargs["initial_processed_fill_ids"] == frozenset()
            assert kwargs["local_time_guard"].last_local_ms is None
            assert kwargs["id_generator"].next_sequence == 1
            assert kwargs["paper_exchange"].current_time_ms == scenario().initial_exchange_ms
            assert kwargs["order_store"].orders_by_client_id == {}
            assert kwargs["audit_trail"].entries() == ()
            assert kwargs["event_queue"].peek_next() is None
        return run_paper_simulation(**kwargs)
    with patch.object(campaign, "run_paper_simulation", side_effect=observe):
        result = run((scenario(), scenario()))
    assert result.successful_episodes == 2 and len(captured) == 2
    for name in ("order_store", "audit_trail", "id_generator", "paper_exchange", "event_queue", "local_time_guard"):
        assert captured[0][name] is not captured[1][name]
    assert captured[0]["paper_exchange"]._clock is not captured[1]["paper_exchange"]._clock
    assert {f.fill_id for f in result.run_reports[0].observations.fills}.isdisjoint(
        {f.fill_id for f in result.run_reports[1].observations.fills})


def test_real_fail_stop_error_discards_runtime_continues_and_counts_completed_steps():
    captured = []
    calls = 0
    def fail_after_one_completed_step(**kwargs):
        nonlocal calls
        calls += 1
        if not captured or captured[-1] is not kwargs["paper_exchange"]:
            captured.append(kwargs["paper_exchange"])
        if calls == 2:
            # Duplicate trade id -> genuine Paper error after the first completed step.
            step = kwargs["steps"][0]
            trades = [e for e in step.market_events if hasattr(e, "trade_id")]
            duplicate = replace(trades[0], exchange_timestamp_ms=trades[1].exchange_timestamp_ms)
            kwargs["steps"] = (replace(step, market_events=step.market_events + (duplicate,)),)
        return run_paper_simulation(**kwargs)
    with patch.object(campaign, "run_paper_simulation", side_effect=fail_after_one_completed_step):
        result = run((scenario(), scenario(seed=24)))
    first, second = result.run_reports
    assert not first.success and first.completed_step_count == 1
    assert first.failure_type == "ValueError" and "duplicate trade_id" in first.failure_message
    assert first.failure_phase == "execution" and first.final_accounting_state is None
    assert captured[0].failed and captured[0] is not captured[1]
    assert second.success and second.completed_step_count == second.requested_step_count
    assert result.successful_episodes == result.failed_episodes == 1


def test_interrupts_and_system_exit_propagate_instead_of_becoming_episode_reports():
    for exception in (KeyboardInterrupt(), SystemExit(7)):
        with patch.object(campaign, "run_paper_simulation", side_effect=exception):
            with pytest.raises(type(exception)):
                run((scenario(), scenario()))


def test_mismatched_symbol_tick_and_amount_grid_are_isolated_episode_failures():
    for bad in (scenario(symbol="ETH/USDT"), scenario(tick_size=0.02),
                scenario(displayed_quantity=0.15), scenario(trade_quantity=0.15)):
        result = run((bad, scenario()))
        assert result.failed_episodes == 1 and result.successful_episodes == 1
        assert result.run_reports[0].completed_step_count == 0
        assert result.run_reports[0].failure_type == "ValueError"


def test_full_plan_is_preflighted_before_any_mutable_runtime_or_step_execution():
    from research.research_files.simulation_scenarios import generate_synthetic_scenario
    config = scenario()
    steps = generate_synthetic_scenario(config)
    broken = steps[:-1] + (replace(steps[-1], target_exchange_ms=0),)
    with (patch.object(campaign, "generate_synthetic_scenario", return_value=broken),
          patch.object(campaign, "create_paper_exchange") as create):
        result = run()
    assert not result.run_reports[0].success
    assert result.run_reports[0].failure_phase == "preflight"
    assert result.run_reports[0].completed_step_count == 0
    create.assert_not_called()


def test_counts_quality_failures_regime_ratios_and_exact_raw_pnl():
    result = run((scenario(), scenario(trade_intensity=0), scenario(symbol="ETH/USDT")))
    reports = result.run_reports
    assert result.total_episodes == 3 and result.successful_episodes == 2 and result.failed_episodes == 1
    assert result.interpretable_episodes == sum(r.interpretable for r in reports)
    assert result.uninterpretable_episodes == sum(r.success and not r.interpretable for r in reports)
    assert result.interpretable_episodes + result.uninterpretable_episodes == result.successful_episodes
    summary = result.regime_summaries[0]
    assert summary.total_episodes == 3 and summary.failed_episodes == 1
    assert summary.order_fill_ratio_distribution.count == 2
    assert result.runtime_config == runtime() and result.evidence_kind == "SYNTHETIC_STRESS"
    assert reports[1].final_realized_pnl == 0 and reports[1].fees_paid_quote == 0


def test_empty_campaign_and_immutable_campaign_result():
    result = run(())
    assert result.total_episodes == result.failed_episodes == result.successful_episodes == 0
    assert result.run_reports == result.regime_summaries == ()
    with pytest.raises(FrozenInstanceError):
        result.total_episodes = 7


def test_per_step_runner_accumulation_matches_full_plan_economic_results():
    config = scenario()
    report = run((config,)).run_reports[0]
    steps, direct_result = execute_direct(config)
    assert report.final_accounting_state == direct_result.final_accounting_state
    assert report.total_applied_fill_count == len(direct_result.final_processed_fill_ids)
    assert report.completed_step_count == len(direct_result.step_results)


def test_runtime_rejects_mismatched_constraints_and_invalid_config_types():
    from quote_engine.quote_files.quote_engine import InstrumentConstraints
    for changes in ({"instrument_constraints": InstrumentConstraints(0.02, 0)},
                    {"quote_config": None}, {"max_book_age_ms": True}, {"volatility_config": 1}):
        with pytest.raises(ValueError):
            runtime(**changes)
    with pytest.raises(ValueError):
        campaign.run_simulation_campaign([scenario()], runtime(), policy())
