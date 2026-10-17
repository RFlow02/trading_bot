"""Session planning: one immutable runner plan per decision, hashed before any authorization.

PAPER_FIXTURE plans run the offline fixture (synthetic feed, native owners) inside the persistent
domain. SHADOW/PAPER plans are STARK_ORCHESTRATED_PAPER_PLAN_V1 for the public runner, derived
from the declared live multi-epoch plan with an allowlisted diff (instrument, domain, initial
Accounting from the verified predecessor, decision binding). Economic parameters, Risk, Health,
timing and the frozen parents are not changed; a plan never carries a consent, a Q0 or a permit.
"""
import copy
from pathlib import Path

from common.instrument import Instrument
from orchestration.contracts import ContractError, canonical_sha256, exact_keys, text

FIXTURE_SCHEMA = "STARK_ORCHESTRATED_FIXTURE_PLAN_V1"
ORCHESTRATED_SCHEMA = "STARK_ORCHESTRATED_PAPER_PLAN_V1"
FIXTURE_KEYS = {"schema", "instrument", "market", "initial_accounting", "recovery_root", "decision_id", "cycles",
                "scenario", "segment_frames", "journal_dictionary", "trade_id_store", "progressive",
                "succession_contract"}
FIXTURE_SCENARIOS = ("flat", "churn", "fills")
ACCOUNTING_KEYS = {"symbol", "base_quantity", "quote_quantity", "average_cost", "realized_pnl", "fees_paid_quote"}
DICTIONARY = "783ced56088fae507fb7f60d7801b75818a5159e23cfee3d3295926cabf85009"


def instrument_market(instrument, reference_market):
    """A venue row for an offline instrument: the reference row with only its identity rebound (fixtures only)."""
    market = copy.deepcopy(reference_market)
    market.update(id=instrument.market_id, symbol=instrument.symbol, base=instrument.base, quote=instrument.quote,
                  baseId=instrument.base, quoteId=instrument.quote, lowercaseId=instrument.market_id.lower())
    if isinstance(market.get("info"), dict):
        market["info"] = dict(market["info"], symbol=instrument.market_id, baseAsset=instrument.base,
                              quoteAsset=instrument.quote)
    return market


def fixture_plan(*, instrument, market, initial_accounting, recovery_root, decision_id, session, succession_contract=None):
    exact_keys(session, {"cycles", "scenario", "segment_frames"}, "fixture session")
    plan = dict(schema=FIXTURE_SCHEMA, instrument=instrument.payload(), market=market,
                initial_accounting=dict(initial_accounting), recovery_root=str(Path(recovery_root).resolve()),
                decision_id=decision_id, cycles=session["cycles"], scenario=session["scenario"],
                segment_frames=session["segment_frames"], journal_dictionary=DICTIONARY, trade_id_store=True,
                progressive=True, succession_contract=succession_contract)
    validate_fixture_plan(plan)
    return plan


def validate_fixture_plan(plan):
    exact_keys(plan, FIXTURE_KEYS, "fixture plan")
    if plan["schema"] != FIXTURE_SCHEMA:
        raise ContractError("not a fixture plan")
    instrument = Instrument.from_payload(plan["instrument"])
    if Instrument.from_market(plan["market"]) != instrument:
        raise ContractError("fixture market row differs from the planned instrument")
    validate_accounting(plan["initial_accounting"], instrument)
    if type(plan["cycles"]) is not int or not 5 <= plan["cycles"] <= 20_000:
        raise ContractError("fixture cycles must be 5..20000")
    if plan["scenario"] not in FIXTURE_SCENARIOS:
        raise ContractError("unknown fixture scenario")
    if plan["segment_frames"] is not None and (type(plan["segment_frames"]) is not int or plan["segment_frames"] < 10):
        raise ContractError("segment_frames must be null or >= 10")
    if plan["succession_contract"] is not None:
        from recovery.recovery_files.succession_contract import SuccessionContractError, validate_contract
        try:
            validate_contract(plan["succession_contract"])
        except SuccessionContractError as error:
            raise ContractError(str(error)) from error
    if not Path(plan["recovery_root"]).is_absolute():
        raise ContractError("recovery_root must be absolute")
    text(plan["decision_id"], "decision_id")
    return instrument


def validate_accounting(value, instrument):
    from orchestration.contracts import decimal_text
    exact_keys(value, ACCOUNTING_KEYS, "initial_accounting")
    if value["symbol"] != instrument.symbol:
        raise ContractError("initial Accounting names another instrument")
    base = decimal_text(value["base_quantity"], "base_quantity")
    decimal_text(value["quote_quantity"], "quote_quantity")
    decimal_text(value["realized_pnl"], "realized_pnl", nonnegative=False)
    decimal_text(value["fees_paid_quote"], "fees_paid_quote")
    if (base == 0) != (value["average_cost"] is None):
        raise ContractError("average_cost must be null exactly when base is zero")
    if value["average_cost"] is not None:
        decimal_text(value["average_cost"], "average_cost")
    return value


def orchestrated_plan(*, instrument, market, hours, initial_accounting, recovery_root, decision_id, stop_file,
                      domain_id="unbound-domain", succession_contract=None):
    """SHADOW/PAPER runner plan: the live multi-epoch declaration plus the allowlisted orchestration diff."""
    from research.live_multi_epoch_plan import build
    from research.run_mexc_supervised_paper import validate_paper_plan
    base, _ = build(market, hours)
    plan = copy.deepcopy(base)
    # Allowlisted diff: the initial balances are the verified predecessor's final Accounting (continuity, not
    # a new capital decision); the runner validator requires owner inputs and Accounting to agree exactly.
    plan["owner_inputs"].update(base_quantity=initial_accounting["base_quantity"],
                                quote_quantity=initial_accounting["quote_quantity"])
    plan.update(schema=ORCHESTRATED_SCHEMA, symbol=instrument.symbol, orchestration=dict(
        instrument=instrument.payload(), recovery_root=str(Path(recovery_root).resolve()),
        initial_accounting=dict(initial_accounting), decision_id=decision_id,
        stop_file=str(Path(stop_file).resolve()), domain_id=domain_id,
        **({} if succession_contract is None else dict(succession_contract=dict(succession_contract)))))
    validate_paper_plan(plan)
    return plan


def launch_key(*, domain_id, decision_id, runner_plan_sha256, output, generation):
    return canonical_sha256(dict(domain_id=domain_id, decision_id=decision_id, runner_plan_sha256=runner_plan_sha256,
                                 output=str(output), generation=generation))

