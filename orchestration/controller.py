"""The campaign: one serial, finite state machine over a persistent domain.

BOOT_SAFE -> IDLE -> EVALUATING -> (NO_SESSION | PLANNING) -> [WAIT_AUTHORIZATION] -> PREFLIGHT ->
LAUNCHED -> VERIFYING -> RECONCILING -> (COOLDOWN | BLOCKED_INVENTORY | QUARANTINED) -> ... -> STOPPED.

Autonomous: discovery/selection, gating, planning, launch, monitoring of the child, verification,
reconciliation and re-evaluation. Never autonomous: consent (Paper waits for an operator-deposited
consent for the exact plan, verified and spent natively by the runner), restart after an ambiguous
launch (QUARANTINED), restart over residual inventory (BLOCKED_INVENTORY), a new root, a reset
balance. Every limit is finite and explicit; a missing one refuses the configuration.
"""
from decimal import Decimal
import json
from pathlib import Path
import shutil
import sys
import time

from common.instrument import ETH_USDT, Instrument
from orchestration import planner
from orchestration.activity import ActivityLimits, ActivityPolicy, activity_gate
from orchestration.contracts import (ContractError, canonical_sha256, check_ref, exact_keys, positive_int,
                                     strict_loads, text, write_exclusive)
from orchestration.decision import decide
from orchestration.domain import Domain, DomainError
from orchestration.economic import economic_evaluator
from orchestration.instrument_registry import InstrumentRegistry
from orchestration.succession import LOSS_EXHAUSTED, NativeExtendedSuccession, NativeStrictSuccession
from orchestration.results import classify
from orchestration.supervisor import child_argv, launch_once

CONFIG_SCHEMA = "STARK_ORCHESTRATOR_CONFIG_V1"
CONFIG_KEYS = {"schema", "campaign_id", "mode", "domain_root", "registry", "economic", "activity", "limits",
               "session", "qualification_trial", "reference_plan"}
LIMIT_KEYS = {"max_iterations", "max_launches", "max_consecutive_no_session", "cooldown_ms", "selection_ttl_ms",
              "max_authorization_wait_ms", "authorization_poll_ms", "child_timeout_s", "min_free_disk_bytes"}
SESSION_KEYS = dict(PAPER_FIXTURE={"cycles", "scenario", "segment_frames"}, SHADOW={"hours"}, PAPER={"hours"},
                    RESEARCH=set())


def load_config(path):
    value = strict_loads(Path(path).read_bytes())
    validate_config(value)
    return value


OPTIONAL_CONFIG_KEYS = {"succession_extension", "campaign_loss"}


def validate_config(value):
    exact_keys({k: v for k, v in value.items() if k not in OPTIONAL_CONFIG_KEYS}, CONFIG_KEYS, "orchestrator configuration")
    if "succession_extension" in value:
        exact_keys(value["succession_extension"], {"inventory_carry", "flat_usdt_rebind"}, "succession_extension")
        from research.run_mexc_supervised_paper import SUCCESSION_CONTRACT_RELEASED
        if value["mode"] != "PAPER_FIXTURE" and not SUCCESSION_CONTRACT_RELEASED:
            raise ContractError("SUCCESSION_EXTENSION_IS_OFFLINE_ONLY: not released for public modes")
    if "campaign_loss" in value:
        from orchestration.contracts import decimal_text
        exact_keys(value["campaign_loss"], {"max_loss_quote", "max_mark_age_ms"}, "campaign_loss")
        if decimal_text(value["campaign_loss"]["max_loss_quote"], "max_loss_quote") <= 0:
            raise ContractError("max_loss_quote must be positive")
        positive_int(value["campaign_loss"]["max_mark_age_ms"], "max_mark_age_ms")
    if value["schema"] != CONFIG_SCHEMA:
        raise ContractError("unknown configuration schema")
    text(value["campaign_id"], "campaign_id")
    if value["mode"] not in SESSION_KEYS:
        raise ContractError("unknown mode")
    exact_keys(value["limits"], LIMIT_KEYS, "limits")
    for name in LIMIT_KEYS:
        positive_int(value["limits"][name], "limits." + name, zero=name == "cooldown_ms")
    exact_keys(value["session"], SESSION_KEYS[value["mode"]], "session")
    exact_keys(value["economic"], {"evaluator", "policy"}, "economic")
    exact_keys(value["activity"], {"min_samples", "min_quotable_fraction"}, "activity")
    ActivityPolicy(**value["activity"])
    exact_keys(value["registry"], {"path", "sha256"}, "registry")
    exact_keys(value["reference_plan"], {"path", "sha256"}, "reference_plan")
    return value


class Orchestrator:
    def __init__(self, config, *, research, clock_ms=None, sleep=time.sleep, python=None):
        self.config = validate_config(config)
        self.mode, self.campaign = config["mode"], config["campaign_id"]
        if getattr(research, "targeted_research", False) and (
                self.mode != "RESEARCH" or config["limits"]["max_iterations"] != 1):
            raise ContractError("TARGETED_RESEARCH requires mode RESEARCH and max_iterations=1")
        self.research, self.sleep = research, sleep
        self.clock_ms = clock_ms or (lambda: time.time_ns() // 1_000_000)
        self.python = python or sys.executable
        self.registry = InstrumentRegistry(strict_loads(check_ref(config["registry"], name="registry")))
        reference = strict_loads(check_ref(config["reference_plan"], name="reference_plan"))
        self.limits = ActivityLimits.from_plan(reference)
        self.policy = ActivityPolicy(**config["activity"])
        self.economic = economic_evaluator(config["economic"]["evaluator"], config["economic"]["policy"])
        self.policy_sha256 = canonical_sha256({k: config[k] for k in ("mode", "economic", "activity", "limits",
                                                                      "session", "registry", "reference_plan")})
        self.domain = None
        self.summary = dict(campaign_id=self.campaign, mode=self.mode, iterations=[], stop=None)

    # -- lifecycle helpers
    def _to(self, kind, state, **extra):
        return self.domain.transition(kind, state, campaign_id=self.campaign, **extra)

    def _artifact(self, kind, payload):
        name = f"{self.domain.counters['events']:06d}-{kind}-{canonical_sha256(payload)[:16]}.json"
        return self.domain.artifact(name, dict(schema="STARK_" + kind.upper() + "_V1", payload=payload))

    def _stop(self, reason):
        self._to("CAMPAIGN_STOP", "STOPPED", reason_codes=[reason])
        self.summary["stop"] = reason
        return self.summary

    def _stop_requested(self):
        return (self.domain.root / "control" / "STOP").exists()

    def _candidate_plan(self, symbol, metadata):
        """The mode's effective runner plan shape for this candidate (Risk/fees/limits), before any decision."""
        market = metadata.get(symbol)
        if market is None:
            return None
        if self.mode == "PAPER_FIXTURE":
            from orchestration.fixture_child import fixture_effective_plan
            return fixture_effective_plan(market, self.config["session"]["cycles"])
        from research.live_multi_epoch_plan import build
        return build(market, self.config["session"].get("hours", 1))[0]  # RESEARCH: the 1 h plan's gates

    # -- the campaign
    def run(self):
        root = Path(self.config["domain_root"])
        self.domain = Domain.open(root)
        try:
            from research.run_mexc_supervised_paper import risk_config
            reference = strict_loads(check_ref(self.config["reference_plan"], name="reference_plan"))
            budget = self.config.get("campaign_loss")
            config = risk_config(reference["risk_config"])
            self.succession = (NativeStrictSuccession(self.domain, config, loss_budget=budget)
                               if "succession_extension" not in self.config else
                               NativeExtendedSuccession(self.domain, config, self.config["succession_extension"],
                                                        loss_budget=budget))
            return self._run()
        finally:
            self.domain.close()

    def _boot(self):
        state = self.domain.state
        if state in ("LAUNCHED", "VERIFYING", "RECONCILING") or self.domain.unresolved_intents():
            if state not in ("QUARANTINED", "STOPPED", "BLOCKED_INVENTORY"):
                # An interrupted campaign may have produced effects of unknown outcome: hold, never resume.
                self._to("BOOT_FOUND_UNRESOLVED_LAUNCH", "QUARANTINED", reason_codes=["UNRESOLVED_START_INTENT"])
        if self.domain.state not in (None, "STOPPED", "QUARANTINED", "BLOCKED_INVENTORY"):
            self._to("BOOT_FOUND_INTERRUPTED_CAMPAIGN", "STOPPED", reason_codes=["INTERRUPTED_WITHOUT_LAUNCH"])
        if self.domain.state in ("QUARANTINED", "BLOCKED_INVENTORY"):
            self._to("BOOT_HOLD_PERSISTS", "STOPPED", reason_codes=["DOMAIN_HELD_" + self.domain.state])
        self._to("CAMPAIGN_START", "BOOT_SAFE", refs=[dict(role="config", policy_sha256=self.policy_sha256)])
        if self.domain.unresolved_intents():
            self._to("BOOT_UNRESOLVED_INTENT", "QUARANTINED", reason_codes=["UNRESOLVED_START_INTENT"])
            return "QUARANTINED"
        altered = self.domain.altered_artifacts()
        if altered:
            self._to("BOOT_ARTIFACT_ALTERED", "QUARANTINED", reason_codes=["ARTIFACT_ALTERED"] + altered[:8])
            return "QUARANTINED"
        try:
            portfolio = self.succession.view()
        except ContractError as error:  # an unverifiable history: hold, never repair
            self._to("BOOT_SUCCESSION_UNVERIFIABLE", "QUARANTINED", reason_codes=["SUCCESSION_UNVERIFIABLE: " + str(error)])
            return "QUARANTINED"
        self.summary["boot_portfolio"] = dict(status=portfolio["status"], problems=portfolio["problems"],
                                              residual_inventory=portfolio.get("residual_inventory"),
                                              backend=self.succession.name, contract=self.succession.contract)
        hold, reasons = self.succession.boot_hold(portfolio)
        if hold == "BLOCKED_INVENTORY":
            self._to("BOOT_RESIDUAL_INVENTORY", "BLOCKED_INVENTORY", reason_codes=reasons)
            return "BLOCKED_INVENTORY"
        if hold is not None:
            self._to("BOOT_DOMAIN_BLOCKED", "QUARANTINED", reason_codes=reasons)
            return "QUARANTINED"
        self._to("BOOT_OK", "IDLE")
        return "IDLE"

    def _run(self):
        held = self._boot()
        if held != "IDLE":
            return self._stop("DOMAIN_HELD_" + held)
        limits, no_session = self.config["limits"], 0
        for iteration in range(limits["max_iterations"]):
            if self._stop_requested():
                return self._stop("OPERATOR_STOP")
            outcome = self._iteration(iteration)
            self.summary["iterations"].append(outcome)
            if outcome["terminal"]:
                return self._stop(outcome["terminal"])
            no_session = no_session + 1 if outcome["outcome"] == "NO_SESSION" else 0
            if no_session >= limits["max_consecutive_no_session"]:
                return self._stop("MAX_CONSECUTIVE_NO_SESSION")
            if self.domain.counters.get("launches", 0) >= limits["max_launches"] and iteration + 1 < limits["max_iterations"]:
                return self._stop("MAX_LAUNCHES")
            self.sleep(limits["cooldown_ms"] / 1000)
            if iteration + 1 < limits["max_iterations"]:
                self._to("COOLDOWN_ELAPSED", "IDLE")
        return self._stop("MAX_ITERATIONS")

    def _iteration(self, iteration):
        limits, now = self.config["limits"], self.clock_ms()
        self._to("EVALUATION_START", "EVALUATING")
        observed = self.research.observe(now, limits["selection_ttl_ms"])
        selection, metadata = observed["selection"], observed["metadata"]
        research_refs = {}
        if "legacy_report" in observed:
            research_refs["research_report_ref"] = self._artifact("research_report", observed["legacy_report"])
        selection_ref = self._artifact("selection", dict(selection=selection, activity=observed["activity"], **research_refs))
        from research.run_mexc_supervised_paper import risk_config
        from research.run_mexc_supervised_paper import FeeSchedule
        portfolio = self.succession.view()
        trials = self.domain.counters.get("trials", {})
        trial = self.config["qualification_trial"]
        registry, activity, economic, operational, accounting, transforms = {}, {}, {}, {}, {}, {}
        for row in selection["results"]:
            symbol = row["symbol"]
            registry[symbol] = self.registry.resolve(symbol, self.mode, now_utc=_utc(now), trial=trial,
                trials_used=trials.get(trial["trial_id"], 0) if trial else 0)
            plan = self._candidate_plan(symbol, metadata)
            limits_of = self.limits if plan is None else ActivityLimits.from_plan(plan)
            own = self.registry.activity_policy(symbol)
            if own is None:  # the campaign floor never stands in for an instrument's own declared policy
                activity[symbol] = dict(status="UNKNOWN", reasons=["ACTIVITY_POLICY_NOT_DECLARED_FOR_INSTRUMENT"],
                                        evidence=observed["activity"].get(symbol))
            else:  # the stricter of the instrument's policy and the campaign floor
                effective = ActivityPolicy(max(own.min_samples, self.policy.min_samples),
                                           max(own.min_quotable_fraction, self.policy.min_quotable_fraction))
                activity[symbol] = activity_gate(observed["activity"].get(symbol), effective, limits_of)
            economic[symbol] = self.economic.evaluate(symbol=symbol, selection=row, activity=activity[symbol])
            if plan is None:
                operational[symbol] = dict(status="UNKNOWN", reasons=["VENUE_METADATA_UNAVAILABLE"], evidence=None)
                continue
            gate, initial, transforms[symbol] = self.succession.gate(portfolio, symbol,
                initial_quote=plan["owner_inputs"]["quote_quantity"], marks=observed.get("marks"), now_ms=now,
                risk_config=risk_config(plan["risk_config"]), mode=self.mode,
                fee_schedule=FeeSchedule(**{k: Decimal(v) for k, v in plan["owner_inputs"]["fee_schedule"].items()}))
            from research import run_mexc_supervised_paper as runner_module
            if self.mode == "PAPER" and symbol != ETH_USDT.symbol and not runner_module.ORCHESTRATED_CONSENT_RELEASED:
                # Only the released ETH consent exists; the multi-symbol consent is wired but not released.
                gate = dict(status="FAIL", reasons=["MULTI_SYMBOL_CONSENT_NOT_RELEASED"], evidence=None)
            if self.domain.counters.get("launches", 0) >= limits["max_launches"]:
                gate = dict(status="FAIL", reasons=["CAMPAIGN_LAUNCH_BUDGET_EXHAUSTED"], evidence=None)
            operational[symbol], accounting[symbol] = gate, initial
        if "listing_risk" in observed:
            from pair_selection.selector_files.listing_risk import session_veto
            operational = {s: session_veto(gate, observed["listing_risk"].get(s)) for s, gate in operational.items()}
        decision = decide(mode=self.mode, selection=selection, activity=activity, registry_resolutions=registry,
                          economic=economic, operational=operational, now_ms=now, policy_sha256=self.policy_sha256)
        decision_ref = self._artifact("decision", decision)
        result = dict(iteration=iteration, decision_id=decision["decision_id"], outcome=decision["outcome"],
                      selected=decision["selected_instrument"], decision_ref=decision_ref, terminal=None,
                      candidates={c["symbol"]: c["reasons"] for c in decision["ordered_candidates"]})
        if decision["outcome"] == "NO_SESSION" or self.mode == "RESEARCH":
            reason = "RESEARCH_COMPLETE" if self.mode == "RESEARCH" else "NO_ADMISSIBLE_CANDIDATE"
            self._to("DECISION_NO_SESSION", "NO_SESSION", reason_codes=[reason],
                     refs=[dict(role="decision", **decision_ref), dict(role="selection", **selection_ref)])
            self._to("NO_SESSION_COOLDOWN", "COOLDOWN")
            result["outcome"] = "NO_SESSION"
            if any(LOSS_EXHAUSTED in gate["reasons"] for gate in operational.values()):
                result["terminal"] = LOSS_EXHAUSTED  # the campaign stops; nothing is liquidated
            return result
        symbol = decision["selected_instrument"]
        return self._session(result, decision, symbol, metadata[symbol], accounting[symbol], registry[symbol], portfolio,
                             transforms[symbol])

    def _session(self, result, decision, symbol, market, initial, resolution, portfolio, transform):
        limits = self.config["limits"]
        self._to("CANDIDATE_SELECTED", "PLANNING", refs=[dict(role="decision", **result["decision_ref"])])
        instrument = self.registry.instrument(symbol)
        if Instrument.from_market(market) != instrument:
            self._to("PLAN_REFUSED", "NO_SESSION", reason_codes=["VENUE_IDENTITY_DIFFERS_FROM_REGISTRY"])
            self._to("NO_SESSION_COOLDOWN", "COOLDOWN")
            return dict(result, outcome="NO_SESSION")
        generation = self.domain.counters.get("launches", 0) + 1
        root = self.succession.root(decision["decision_id"])  # the native Recovery root of this session
        if self.mode == "PAPER_FIXTURE":
            runner_plan = planner.fixture_plan(instrument=instrument, market=market, initial_accounting=initial,
                recovery_root=root, decision_id=decision["decision_id"], session=self.config["session"],
                succession_contract=self.succession.contract)
        else:
            runner_plan = planner.orchestrated_plan(instrument=instrument, market=market, hours=self.config["session"]["hours"],
                initial_accounting=initial, recovery_root=root, domain_id=self.domain.identity["domain_id"],
                succession_contract=self.succession.contract,
                decision_id=decision["decision_id"], stop_file=self.domain.root / "control" / "STOP")
        plan_sha = canonical_sha256(runner_plan)
        output = self.domain.root / "evidence" / f"{plan_sha[:24]}-g{generation}"
        key = planner.launch_key(domain_id=self.domain.identity["domain_id"], decision_id=decision["decision_id"],
                                 runner_plan_sha256=plan_sha, output=output, generation=generation)
        plan_ref = write_exclusive(self.domain.root / "evidence" / f"{key}.plan.json", runner_plan)
        consent = None
        if self.mode == "PAPER":
            self._to("PLAN_PUBLISHED", "WAIT_AUTHORIZATION", refs=[dict(role="runner_plan", plan_sha256=plan_sha, **plan_ref)])
            deadline = self.clock_ms() + limits["max_authorization_wait_ms"]
            while (consent := self.domain.consent_for(plan_sha)) is None and self.clock_ms() < deadline:
                if self._stop_requested():
                    break
                self.sleep(limits["authorization_poll_ms"] / 1000)
            if consent is None:
                # The plan is superseded; nothing was consumed. A new decision needs a new plan and consent.
                self._to("AUTHORIZATION_NOT_PROVIDED", "NO_SESSION", reason_codes=["AUTHORIZATION_NOT_PROVIDED"])
                self._to("NO_SESSION_COOLDOWN", "COOLDOWN")
                return dict(result, outcome="NO_SESSION", reason="AUTHORIZATION_NOT_PROVIDED")
        self._to("PREFLIGHT_START", "PREFLIGHT", refs=[dict(role="runner_plan", plan_sha256=plan_sha, **plan_ref)])
        refusal = self._preflight(plan_ref, plan_sha, output, portfolio, decision)
        if refusal:
            self._to("PREFLIGHT_REFUSED", "NO_SESSION", reason_codes=refusal)
            self._to("NO_SESSION_COOLDOWN", "COOLDOWN")
            return dict(result, outcome="NO_SESSION", reason=refusal)
        if self.mode == "PAPER_FIXTURE":
            argv = child_argv("orchestration.fixture_child", ["--plan", plan_ref["path"], "--output", output],
                              python=self.python)
        else:
            argv = child_argv("research.run_mexc_supervised_paper", ["--live", "--plan", plan_ref["path"], "--output", output]
                              + (["--execution", "paper-simulated", "--consent", str(consent)] if consent else []),
                              python=self.python)
        before = self.succession.sessions_before(portfolio)
        trial_ref = ([dict(role="qualification_trial", trial_id=resolution["trial_id"])]
                     if resolution["status"] == "QUALIFICATION_TRIAL" else [])
        launch = launch_once(self.domain, launch_key=key, campaign_id=self.campaign, argv=argv,
                             intent=dict(decision_id=decision["decision_id"], runner_plan=plan_ref, output=str(output),
                                         generation=generation, symbol=symbol, mode=self.mode, refs=trial_ref),
                             timeout_s=limits["child_timeout_s"], native_session_before=before)
        self._to("CHILD_ENDED", "VERIFYING", launch_key=key, refs=trial_ref + [dict(role="launch_result", status=launch["status"])])
        from research.run_mexc_supervised_paper import risk_config
        report, _ = classify(mode=self.mode, launch=launch, recovery_root=root,
                                 risk_config=risk_config(self._plan_risk(runner_plan, market)),
                                 evidence_dir=output, sessions_before=before)
        report_ref = self._artifact("session_qualification", report)
        result.update(launch_key=key, report=report, report_ref=report_ref)
        if report["technical_verdict"] == "RUNNER_UNRESOLVED":
            self._to("RUNNER_UNRESOLVED", "QUARANTINED", launch_key=key, reason_codes=["RUNNER_UNRESOLVED"])
            return dict(result, outcome="LAUNCHED", terminal="QUARANTINED_RUNNER_UNRESOLVED")
        self._to("VERIFIED", "RECONCILING", launch_key=key, native_session_id=report["native_session_id"],
                 refs=[dict(role="qualification_report", **report_ref)])
        after, hold = self.succession.closed(report=report, root=root, launch_key=key)
        result["succession"] = dict(backend=self.succession.name, transform=transform, status=after["status"],
                                    contract=self.succession.contract, residual_inventory=after.get("residual_inventory"))
        if hold == "BLOCKED_INVENTORY":
            self._to("RESIDUAL_INVENTORY", "BLOCKED_INVENTORY", launch_key=key, reason_codes=["RESIDUAL_INVENTORY_REQUIRES_DECISION"])
            return dict(result, outcome="LAUNCHED", terminal="BLOCKED_INVENTORY")
        if hold is not None or report["technical_verdict"] not in ("VERIFIED_CLEAN", "VERIFIED_CLEAN_WITH_INVENTORY",
                                                                    "NO_SESSION_CREATED"):
            self._to("NOT_SUCCESSOR_ELIGIBLE", "QUARANTINED", launch_key=key,
                     reason_codes=[report["technical_verdict"], "DOMAIN_" + after["status"]])
            return dict(result, outcome="LAUNCHED", terminal="QUARANTINED_" + report["technical_verdict"])
        self._to("RECONCILED", "COOLDOWN", launch_key=key, reason_codes=[report["technical_verdict"]])
        return dict(result, outcome="LAUNCHED")

    def _plan_risk(self, runner_plan, market):
        if runner_plan.get("schema") == planner.FIXTURE_SCHEMA:
            from orchestration.fixture_child import fixture_effective_plan
            return fixture_effective_plan(market, runner_plan["cycles"])["risk_config"]
        return runner_plan["risk_config"]

    def _preflight(self, plan_ref, plan_sha, output, portfolio, decision):
        """Outer checks only; the native preflight (attestation, consent, Q0, metadata, readiness) stays in the runner."""
        reasons = []
        try:
            if canonical_sha256(strict_loads(check_ref(plan_ref, name="runner plan"))) != plan_sha:
                reasons.append("PLAN_CHANGED_AFTER_PUBLICATION")
        except ContractError:
            reasons.append("PLAN_CHANGED_AFTER_PUBLICATION")
        if self._stop_requested():
            reasons.append("OPERATOR_STOP")
        if self.clock_ms() >= decision["expires_at_ms"]:
            reasons.append("DECISION_EXPIRED")
        if Path(output).exists():
            reasons.append("OUTPUT_EXISTS")
        if self.domain.unresolved_intents():
            reasons.append("UNRESOLVED_START_INTENT")
        if shutil.disk_usage(self.domain.root).free < self.config["limits"]["min_free_disk_bytes"]:
            reasons.append("DISK_ADMISSION_REFUSED")
        if self.succession.fingerprint(self.succession.view()) != self.succession.fingerprint(portfolio):
            reasons.append("PREDECESSOR_CHANGED")
        return reasons


def _utc(now_ms):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(now_ms / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
