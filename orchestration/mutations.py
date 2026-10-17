"""Orchestrator mutation matrix: each mutant breaks one safety invariant and must be killed by a named test.

Runs in a separate clean checkout (never this one): python -B -s -m orchestration.mutations
--checkout ../trading_bot_orch_mut --output DIR. Engine: the qualified MEC harness (same apply/run rules:
an import or syntax error is INVALID_DETECTION, not a kill). IDs follow the design's M01..M24 where the
invariant lives in the orchestrator; native invariants (consent registry, OMS, Risk, Clock, A4) keep their
own qualified matrices and are not re-mutated here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from research.ER05_MULTI_EPOCH_CLOCK.mutations import apply, run_tests

T = "orchestration.orchestration_tests."
GATES, E2E, DOMAIN, SUP, PLAN, PATH = (T + "test_gates", T + "test_e2e.E2E", T + "test_domain.DomainTests",
                                      T + "test_supervision_portfolio", T + "test_orchestrated_plan.OrchestratedPlanTests",
                                      T + "test_instrument_path.InstrumentTests")
MUTATIONS = [
    dict(id="M01", invariant="rank 1 is never selected without its technical (registry) gate",
         sites=[("orchestration/decision.py", 'admitted = all(gates[name]["status"] == "PASS" for name in GROUPS)',
                 'admitted = all(gates[name]["status"] == "PASS" for name in GROUPS if name != "technical")')],
         tests=[GATES + ".DecisionTests.test_rank_one_refused_selects_rank_two_with_reasons"]),
    dict(id="M02", invariant="UNKNOWN never passes a gate",
         sites=[("orchestration/decision.py", 'admitted = all(gates[name]["status"] == "PASS" for name in GROUPS)',
                 'admitted = all(gates[name]["status"] in ("PASS", "UNKNOWN") for name in GROUPS)')],
         tests=[GATES + ".DecisionTests.test_no_session_unknown_and_determinism"]),
    dict(id="M03", invariant="an expired selection cannot be decided on",
         sites=[("orchestration/decision.py", 'if now_ms >= selection["expires_at_ms"]:', "if False:")],
         tests=[GATES + ".DecisionTests.test_stale_partial_and_duplicate_selections"]),
    dict(id="M04", invariant="the market id is read from metadata, never derived from the symbol spelling",
         sites=[("common/instrument.py", 'return cls(market["symbol"], market["id"], market["base"], market["quote"])',
                 'return cls(market["symbol"], market["base"] + market["quote"], market["base"], market["quote"])')],
         tests=[PATH + ".test_identity_is_checked_not_derived"]),
    dict(id="M05", invariant="the decoder admits only its instrument's symbol",
         sites=[("market_data/market_files/mexc_d1_decoder.py",
                 "                or message.symbol != self.instrument.market_id):", "                ):")],
         tests=[PATH + ".test_decoder_accepts_only_its_instrument"]),
    dict(id="M08", invariant="the venue preflight checks the market id of its instrument",
         sites=[("integration/integration_files/venue_preflight.py",
                 "market.get('id',instrument.market_id)!=instrument.market_id", "False")],
         tests=[PATH + ".test_venue_checks_follow_the_instrument"]),
    dict(id="M09", invariant="no consent is accepted for an instrument other than ETH/USDT",
         sites=[("research/run_mexc_supervised_paper.py", "    if (consent is not None and instrument != ETH_USDT\n",
                 "    if (False\n")],
         tests=[PLAN + ".test_no_consent_can_authorize_another_instrument_and_nothing_is_touched"]),
    dict(id="M10", invariant="the legacy plan schema stays ETH/USDT-only",
         sites=[("research/run_mexc_supervised_paper.py", '            or (not orchestrated and plan["symbol"] != "ETH/USDT")):',
                 "            ):")],
         tests=[PLAN + ".test_legacy_plans_are_unchanged"]),
    dict(id="M11", invariant="a start intent is create-exclusive (no second start for a key)",
         sites=[("orchestration/contracts.py", '    with path.open("xb") as stream:', '    with path.open("wb") as stream:')],
         tests=[DOMAIN + ".test_start_intents_are_at_most_once_and_unresolved_ones_are_reported"]),
    dict(id="M12", invariant="every launch uses the one persistent Recovery root (no new root per launch)",
         sites=[("orchestration/succession.py", "    def root(self, decision_id):\n        return self.domain.recovery_root",
                 "    def root(self, decision_id):\n        return self.domain.root / \"evidence\" / f\"recovery-{decision_id[-12:]}\"")],
         tests=[E2E + ".test_full_cycle_twice_then_no_session"]),
    dict(id="M13", invariant="an unresolved start intent is never resumed (boot quarantines)",
         sites=[("orchestration/controller.py",
                 '        if state in ("LAUNCHED", "VERIFYING", "RECONCILING") or self.domain.unresolved_intents():',
                 "        if False:"),
                ("orchestration/controller.py",
                 '        if self.domain.unresolved_intents():\n            self._to("BOOT_UNRESOLVED_INTENT"',
                 '        if False:\n            self._to("BOOT_UNRESOLVED_INTENT"')],
         tests=[E2E + ".test_an_interrupted_launch_quarantines_and_is_never_resumed"]),
    dict(id="M14", invariant="the successor starts from the predecessor's exact balances (no reset)",
         sites=[("orchestration/portfolio.py", "        accounting = dict(portfolio[\"head_accounting\"])",
                 "        accounting = dict(symbol=symbol, base_quantity=\"0\", quote_quantity=str(initial_quote), "
                 "average_cost=None, realized_pnl=\"0\", fees_paid_quote=\"0\")")],
         tests=[SUP + ".SuccessionUnitTests.test_the_head_balances_are_carried_exactly_never_reset"]),
    dict(id="M15", invariant="prepared succession extensions refuse until approved",
         sites=[("orchestration/succession_extensions.py", "APPROVED = frozenset()",
                 'APPROVED = frozenset({"FLAT_USDT_SUCCESSION_V1", "INVENTORY_CARRY_SUCCESSION_V1"})')],
         tests=[SUP + ".SuccessionUnitTests.test_prepared_extensions_refuse_until_approved"]),
    dict(id="M20", invariant="a non-clean halt is never classified as a clean successor",
         sites=[("orchestration/results.py", '    elif session["state"] not in ("CLEAN", "CLEAN_WITH_INVENTORY"):', "    elif False:")],
         tests=[E2E + ".test_residual_inventory_blocks_the_domain_for_good"]),
    dict(id="O01", invariant="residual inventory blocks the domain (no restart around it)",
         sites=[("orchestration/portfolio.py", '        status = "BLOCKED_RESIDUAL_INVENTORY"', '        status = "READY"')],
         tests=[E2E + ".test_residual_inventory_blocks_the_domain_for_good"]),
    dict(id="O02", invariant="a quiet market is ineligible against the frozen freshness limits",
         sites=[("orchestration/activity.py", 'if summary["quotable_fraction"] < policy.min_quotable_fraction:',
                 'if summary["quotable_fraction"] < 0:')],
         tests=[GATES + ".ActivityTests.test_quiet_markets_are_ineligible_with_reasons"]),
    dict(id="O03", invariant="cross-symbol succession is refused by the orchestrator, not only natively",
         sites=[("orchestration/portfolio.py", '        if portfolio["symbol"] != symbol:', "        if False:")],
         tests=[E2E + ".test_another_instrument_end_to_end_then_cross_symbol_refused"]),
    dict(id="O04", invariant="a plan altered after publication is never launched",
         sites=[("orchestration/controller.py",
                 '            if canonical_sha256(strict_loads(check_ref(plan_ref, name="runner plan"))) != plan_sha:',
                 "            if False:")],
         tests=[E2E + ".test_a_plan_altered_while_waiting_is_never_launched_and_the_domain_then_holds"]),
    dict(id="O05", invariant="altered artifacts referenced by the lifecycle hold the domain",
         sites=[("orchestration/controller.py", "        altered = self.domain.altered_artifacts()", "        altered = []")],
         tests=[E2E + ".test_a_plan_altered_while_waiting_is_never_launched_and_the_domain_then_holds"]),
    dict(id="O06", invariant="the lifecycle log is hash-chained (an edited row refuses the domain)",
         sites=[("orchestration/domain.py", 'or event["previous_sha256"] != previous\n', "\n")],
         tests=[DOMAIN + ".test_tampered_truncated_or_reordered_logs_refuse_to_load"]),
    dict(id="O07", invariant="one control lease per domain",
         sites=[("orchestration/domain.py", '            lease = SessionLease(root / "control" / "lease")',
                 '            lease = type("NoLease", (), {"close": lambda s: None, "require_owned": lambda s: None})()')],
         tests=[DOMAIN + ".test_create_once_and_single_control_holder"]),
    dict(id="O08", invariant="Paper never runs without a consent deposited for the exact plan",
         sites=[("orchestration/controller.py", "            if consent is None:\n                # The plan is superseded",
                 "            if False:\n                # The plan is superseded")],
         tests=[E2E + ".test_paper_waits_for_consent_and_never_creates_one"]),
]


SC, FS_, RT, OC = ("recovery/recovery_files/succession_contract.py", "recovery/recovery_files/fresh_session.py",
                   "research/run_mexc_supervised_paper.py", "recovery/recovery_files/orchestrated_consent.py")
NATIVE, EXT, GATE = ("recovery.recovery_tests.test_succession_contract",
                     T + "test_succession_extension", T + "test_orchestrated_plan.ReleaseGateTests")
MUTATIONS += [
    dict(id="A01", invariant="CLEAN_WITH_INVENTORY requires a declared inventory-carry contract",
         sites=[(FS_, '        return (self.succession_contract is not None and self.succession_contract["inventory_carry"]\n'
                      '                and self.multi_epoch', '        return (True\n                and self.multi_epoch')],
         tests=[NATIVE + ".NativeSuccessionTests.test_without_a_contract_inventory_still_quarantines"]),
    dict(id="A02", invariant="an inventory predecessor admits only an inventory-carry successor",
         sites=[(SC, '        if inventory and not (contract and contract["inventory_carry"]):', '        if False:')],
         tests=[NATIVE + ".NativeSuccessionTests.test_inventory_halt_carry_and_refusals"]),
    dict(id="A03", invariant="the inventory witness must equal the sealed final owners",
         sites=[(FS_, '                   and data["inventory_witness"]["accounting"] == owners["accounting"])', '                   )')],
         tests=[NATIVE + ".NativeSuccessionTests.test_altered_or_missing_inventory_certificates_are_refused"]),
    dict(id="A04", invariant="only a contract-declared, GENESIS-equal inventory passes the native preflight",
         sites=[(FS_, '(self.accounting.base_quantity == 0 or self._carried_genesis())', 'True')],
         tests=[NATIVE + ".NativeSuccessionTests.test_crash_cuts_and_inventory_from_nowhere_are_refused"]),
    dict(id="A05", invariant="a first session starts flat (no inventory from nowhere)",
         sites=[(FS_, '    if previous is None and succession_contract is not None and initial_accounting.base_quantity != 0:',
                 '    if False:')],
         tests=[NATIVE + ".NativeSuccessionTests.test_crash_cuts_and_inventory_from_nowhere_are_refused"]),
    dict(id="A06", invariant="CLEAN_WITH_INVENTORY is never written as a CLEAN certificate",
         sites=[(FS_, '_save_new(self.directory / (INVENTORY_HALT_FILE if inventory else "clean_halt.json"), certificate)',
                 '_save_new(self.directory / "clean_halt.json", certificate)')],
         tests=[NATIVE + ".NativeSuccessionTests.test_inventory_halt_carry_and_refusals"]),
    dict(id="B01", invariant="a rebind carries cash, P&L and fees exactly",
         sites=[(SC, 'and initial["symbol"] != previous_final["symbol"] and initial == dict(previous_final, symbol=initial["symbol"]):',
                 'and initial["symbol"] != previous_final["symbol"]:')],
         tests=[NATIVE + ".NativeSuccessionTests.test_flat_usdt_rebind"]),
    dict(id="B02", invariant="a rebind is admitted only from a flat, non-inventory predecessor",
         sites=[(SC, 'contract["flat_usdt_rebind"] and not inventory and _flat(previous_final)', 'contract["flat_usdt_rebind"]')],
         tests=[NATIVE + ".ContractUnitTests.test_links"]),
    dict(id="C01", invariant="the multi-symbol consent is refused until released",
         sites=[(RT, '        if not ORCHESTRATED_CONSENT_RELEASED:\n', '        if False:\n')],
         tests=[GATE + ".test_public_activation_is_refused_before_any_effect"]),
    dict(id="C02", invariant="a public succession contract is refused until released",
         sites=[(RT, '    if orchestration is not None and "succession_contract" in orchestration and not SUCCESSION_CONTRACT_RELEASED:',
                 '    if False:')],
         tests=[GATE + ".test_public_activation_is_refused_before_any_effect"]),
    dict(id="C03", invariant="a consent binds its domain",
         sites=[(OC, '    if consent["domain_id"] != domain_id:', '    if False:')],
         tests=[EXT + ".OrchestratedConsentTests.test_binding"]),
    dict(id="C04", invariant="a consent binds its instrument",
         sites=[(OC, '    if consent["symbol"] != instrument.symbol or consent["instrument_sha256"] != instrument_sha256(instrument):',
                 '    if False:')],
         tests=[EXT + ".OrchestratedConsentTests.test_binding"]),
    dict(id="D01", invariant="inventory is valued at the prudent best bid",
         sites=[("orchestration/succession.py", 'equity += base * Decimal(str(mark["bid"]))', 'equity += base * Decimal(str(mark["ask"]))')],
         tests=[EXT + ".EquityTests.test_mark_to_market"]),
    dict(id="D02", invariant="a stale or future mark is refused",
         sites=[("orchestration/succession.py", '                or not 0 <= now_ms - mark["observed_at_ms"] <= budget["max_mark_age_ms"]):',
                 '                ):')],
         tests=[EXT + ".EquityTests.test_mark_to_market"]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    checkout, out, python = Path(args.checkout).resolve(), Path(args.output).resolve(), sys.executable
    out.mkdir(parents=True, exist_ok=False)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True, text=True).stdout.strip()
    if subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True).stdout.strip():
        raise SystemExit("the mutation checkout must be clean")
    rows = []
    for mutation in [m for m in MUTATIONS if not args.only or m["id"] in args.only]:
        baseline, log = run_tests(checkout, mutation["tests"], python)
        (out / f"{mutation['id']}_baseline.log").write_text(log, encoding="utf-8")
        row = dict(id=mutation["id"], invariant=mutation["invariant"], tests=mutation["tests"], baseline=baseline,
                   sites=[dict(file=f, old_sha256=hashlib.sha256(o.encode()).hexdigest()) for f, o, _ in mutation["sites"]])
        if baseline["exit"] or baseline["failed"]:
            row["verdict"] = "BASELINE_NOT_GREEN"
        else:
            originals = apply(checkout, mutation["sites"])
            try:
                mutated, log = run_tests(checkout, mutation["tests"], python)
            finally:
                for name, text in originals.items():
                    (checkout / name).write_bytes(text.encode("utf-8"))
            (out / f"{mutation['id']}_mutated.log").write_text(log, encoding="utf-8")
            row["mutated"] = mutated
            row["verdict"] = "INVALID_DETECTION" if mutated["invalid"] else "DETECTED" if mutated["failed"] else "SURVIVED"
        rows.append(row)
        print(row["id"], row["verdict"], row.get("mutated", {}).get("failed", [])[:2], flush=True)
    clean = not subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True).stdout.strip()
    summary = dict(schema="STARK_ORCHESTRATOR_MUTATION_MATRIX_V1", head=head, python=sys.version, rows=rows,
                   checkout_clean_after=clean, counts={v: sum(r["verdict"] == v for r in rows) for v in
                                                       ("DETECTED", "SURVIVED", "INVALID_DETECTION", "BASELINE_NOT_GREEN")})
    (out / "MUTATION_MATRIX.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary["counts"]))
    return 0 if summary["counts"]["DETECTED"] == len(rows) and clean else 1


if __name__ == "__main__":
    sys.exit(main())
