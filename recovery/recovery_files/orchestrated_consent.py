"""PROPOSED multi-symbol consent STARK_ORCHESTRATED_CONSENT_V1 (verifier only; NOT wired into any runner).

The released consent (supervised_trial.CONSENT_STATEMENT) names ETH/USDT and stays the only one the runner
accepts. This verifier implements the proposed contract for review and offline tests: one consent binds one
plan, one instrument, one domain and one runtime, for exactly one simulated session; it is spent through
the existing one-shot registry (consent_registry.reserve_consent), unchanged. No wildcard, no list of
instruments, no renewal, no campaign-wide authorization. Enabling it in the runner is a separate decision.
"""
from common.instrument import Instrument, InstrumentError
from recovery.recovery_files.supervised_trial import TrialContractError, canonical_sha256

SCHEMA = "STARK_ORCHESTRATED_CONSENT_V1"
STATEMENT = ("I explicitly authorize exactly one supervised STARK trial with SIMULATED Paper execution on the "
             "public MEXC SPOT instrument, domain, plan and runtime bound in this consent. No real order, no private "
             "endpoint, no credentials.")
KEYS = {"schema", "statement", "execution", "symbol", "instrument_sha256", "domain_id", "plan_sha256",
        "runtime_manifest_sha256", "not_after_wall_ms", "operator"}
STATUS = "PROPOSED_NOT_ENABLED"


def instrument_sha256(instrument):
    return canonical_sha256(instrument.payload())


def verify_orchestrated_consent(consent, *, plan, domain_id, runtime_manifest_sha256, now_wall_ms):
    """Every field against the attested facts; returns what reserve_consent spends (digest of the whole consent)."""
    if type(consent) is not dict or set(consent) != KEYS:
        raise TrialContractError("CONSENT_FORMAT_INVALID")
    if consent["schema"] != SCHEMA or consent["statement"] != STATEMENT or consent["execution"] != "PAPER_SIMULATED_ONLY":
        raise TrialContractError("CONSENT_STATEMENT_DIFFERS")
    orchestration = plan.get("orchestration") if type(plan) is dict else None
    if orchestration is None:
        raise TrialContractError("CONSENT_REQUIRES_AN_ORCHESTRATED_PLAN")
    try:
        instrument = Instrument.from_payload(orchestration["instrument"])
    except InstrumentError as error:
        raise TrialContractError("CONSENT_PLAN_INSTRUMENT_INVALID") from error
    if consent["symbol"] != instrument.symbol or consent["instrument_sha256"] != instrument_sha256(instrument):
        raise TrialContractError("CONSENT_INSTRUMENT_DIFFERS")
    if consent["plan_sha256"] != canonical_sha256(plan):
        raise TrialContractError("CONSENT_PLAN_DIFFERS")
    if consent["domain_id"] != domain_id:
        raise TrialContractError("CONSENT_DOMAIN_DIFFERS")
    if consent["runtime_manifest_sha256"] != runtime_manifest_sha256:
        raise TrialContractError("CONSENT_RUNTIME_DIFFERS")
    if type(consent["not_after_wall_ms"]) is not int or now_wall_ms > consent["not_after_wall_ms"]:
        raise TrialContractError("CONSENT_EXPIRED")
    if type(consent["operator"]) is not str or not consent["operator"].strip():
        raise TrialContractError("CONSENT_OPERATOR_MISSING")
    return dict(consent_sha256=canonical_sha256(consent), operator=consent["operator"], execution="PAPER_SIMULATED_ONLY",
                not_after_wall_ms=consent["not_after_wall_ms"], symbol=instrument.symbol, domain_id=domain_id)
