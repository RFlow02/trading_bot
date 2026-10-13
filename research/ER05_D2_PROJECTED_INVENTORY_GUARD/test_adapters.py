"""Additional public-adapter checks; do not duplicate the historical test suite."""
from dataclasses import replace
from decimal import Decimal as D
from fractions import Fraction as F

from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle
from research.ER05_B_MULTIBAND_QUALIFICATION import scenario as b
from research.ER05_D1_ZERO_FEE_PROJECTED_RISK import projected_risk as candidate
from risk.risk_files.risk_models import ControlInputs


def decision(rt):
    return run_paper_decision_cycle(market_state=b.market(1000),accounting_state=rt['accounting'],
        order_store=rt['store'],fee_schedule=rt['fees'],quote_config=rt['quotes'],
        instrument_constraints=rt['constraints'],execution_constraints=rt['execution'],
        inventory_config=rt['inventory'],id_generator=rt['generator'],audit_trail=rt['audit'],
        paper_exchange=rt['paper'],latency_config=rt['latency'],decision_id='risk-caps',processed_at_ms=4000,
        risk_session=rt['session'],risk_control=ControlInputs(False))


def test_enabled_risk_hard_ratio_binds_before_strategic_ratio():
    rt=b.runtime()
    caps=replace(rt['session'].risk_config.max_inventory,hard_max_base_ratio=D('.15'))
    rt['session']=replace(rt['session'],risk_config=replace(rt['session'].risk_config,max_inventory=caps))
    result=decision(rt)
    ctx=result.oms_result.projected_inventory
    assert ctx['max_base_ratio']=='0.15'
    assert F(ctx['admitted']['ratio'])<=F('.15')
    assert result.risk_result.risk_decision.action.name=='ALLOW'
    assert any(x['action']!='ACCEPT' for x in ctx['bids'])


def test_enabled_risk_notional_binds_and_disabled_caps_do_not_bind():
    for enabled in (True,False):
        rt=b.runtime()
        caps=replace(rt['session'].risk_config.max_inventory,enabled=enabled,max_base_notional=D('100'))
        rt['session']=replace(rt['session'],risk_config=replace(rt['session'].risk_config,max_inventory=caps))
        result=decision(rt)
        prepared=[p.order for p in result.oms_result.prepared_commands]
        assert prepared and all(p.side=='BID' for p in prepared)
        total=sum(F(str(p.original_quantity)) for p in prepared)*100
        if enabled:
            assert total<=100
            assert result.oms_result.projected_inventory['max_base_notional']=='100'
        else:
            assert total>100
            assert result.oms_result.projected_inventory is None


def test_independent_candidate_counterexamples_are_preserved():
    # Candidate defect: proposed qty below the cap is not itself floored.
    kept,_,_=candidate.guard_new_bids(F(0),F(1000),F(100),F(0),[],[candidate.Bid(F(100),F('.015'))],
        limit_ratio=F('.9'),amount_step=F('.01'),minimum_amount=F('.01'),minimum_notional=F(1))
    assert kept[0].quantity % F('.01')!=0
    # Candidate does not reject L>1; this invalid limit permits negative cash.
    # For valid L<=1 the ratio bound itself implies the cash cap, including L=1.
    kept,_,_=candidate.guard_new_bids(F(0),F(1),F(100),F(0),[],[candidate.Bid(F(100),F('.02'))],
        limit_ratio=F('1.1'),amount_step=F('.001'),minimum_amount=F('.001'),minimum_notional=F(1))
    assert candidate.project(F(0),F(1),F(100),F(0),kept)['quote']<0
    # Equality is labeled breached by D1; new production distinguishes equality.
    _,_,flag=candidate.guard_new_bids(F(9),F(100),F(100),F(0),[],[],
        limit_ratio=F('.9'),amount_step=F('.01'),minimum_amount=F('.01'),minimum_notional=F(1))
    assert flag=='NON_PREVENTABLE_RESTING_EXPOSURE'
