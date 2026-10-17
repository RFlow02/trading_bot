"""STARK Autonomous Session Orchestrator CLI (finite campaigns; no daemon, no scheduler).

  init    create a domain once (operator):    --domain DIR --domain-id ID [--consent-registry DIR]
  run     run one finite campaign:            --config CONFIG.json
  status  print the domain state and portfolio (read-only): --domain DIR --reference-plan PLAN.json

Modes: RESEARCH (public observation and ranking, no session), PAPER_FIXTURE (offline synthetic
feed, native owners), SHADOW (public, execution disabled), PAPER (public, simulated execution;
each launch waits for an operator-deposited consent for the exact plan). Public modes access
MEXC public endpoints and require the operator's authorization to run; this file never places
an order, never uses credentials and never writes a consent.

  <runtime>\\python.exe -E -s -B -m research.run_session_orchestrator run --config CONFIG.json
"""
import argparse
import json
from pathlib import Path
import sys

from orchestration.contracts import strict_loads


def _research(config):
    from orchestration.activity import ActivityLimits
    from orchestration.contracts import check_ref
    limits = ActivityLimits.from_plan(strict_loads(check_ref(config["reference_plan"], name="reference_plan")))
    research = config.get("research")
    if config["mode"] == "PAPER_FIXTURE":
        raise SystemExit("PAPER_FIXTURE campaigns are driven by orchestration.e2e (scripted research windows)")
    from orchestration.evaluation import LiveResearchSource
    from research.run_pair_selection import load_selector_config, parser, validate_arguments
    args = parser().parse_args(research["argv"])
    validate_arguments(args)
    selector_config, evidence = load_selector_config(args.selector_config)
    return LiveResearchSource(args=args, selector_config=selector_config, config_evidence=evidence, limits=limits,
                              ttl_ms=config["limits"]["selection_ttl_ms"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--domain", required=True)
    init.add_argument("--domain-id", required=True)
    init.add_argument("--consent-registry")
    run = sub.add_parser("run")
    run.add_argument("--config", required=True)
    run.add_argument("--research-argv", help="JSON list of research.run_pair_selection arguments (public modes)")
    status = sub.add_parser("status")
    status.add_argument("--domain", required=True)
    status.add_argument("--reference-plan", required=True)
    args = parser.parse_args(argv)
    if args.command == "init":
        from orchestration.domain import create_domain
        print(create_domain(args.domain, args.domain_id, consent_registry=args.consent_registry))
        return 0
    if args.command == "status":
        from orchestration.domain import Domain
        from orchestration.portfolio import inspect
        from research.run_mexc_supervised_paper import risk_config
        domain = Domain.open(args.domain)
        try:
            plan = strict_loads(Path(args.reference_plan).read_bytes())
            print(json.dumps(dict(state=domain.state, counters=domain.counters,
                                  unresolved_intents=domain.unresolved_intents(),
                                  portfolio=inspect(domain.recovery_root, risk_config(plan["risk_config"]))),
                             indent=1, default=str))
        finally:
            domain.close()
        return 0
    from orchestration.controller import Orchestrator, load_config
    config = load_config(args.config)
    research_argv = json.loads(args.research_argv) if args.research_argv else None
    if config["mode"] != "PAPER_FIXTURE" and research_argv is None:
        raise SystemExit("public modes need --research-argv (the research.run_pair_selection arguments)")
    summary = Orchestrator(config, research=_research(dict(config, research=dict(argv=research_argv)))).run()
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
