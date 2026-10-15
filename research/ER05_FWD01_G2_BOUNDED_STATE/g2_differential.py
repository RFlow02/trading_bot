"""G2 Phase 3: differential equivalence of the v3 bounded path against the original.

Runs the 28 native benchmark trajectories (4 profiles x horizons 0,1,2,10,25,50,100)
or one long trajectory, in a chosen mode:
  v2  opt-in incremental recovery with v2 checkpoints (the FWD-01 baseline path)
  v3  opt-in incremental recovery with v3 bounded checkpoints (this G2 work)
Per cycle it records a digest of everything economic the owners produced
(Risk inputs/decision, Quote, desired orders, OMS commands, routed orders,
responses, Accounting, dedup, latch). In v3 mode every health reconciliation
is ALSO computed with the original full algorithm (full journal inspection,
full owner comparison, full Paper reconciliation) and both verdicts are stored;
any difference is reported. At the end a full restore_owners replay must equal
the live owners. Evidence is written outside the source tree; no network.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from uuid import UUID


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('v2', 'v3'), required=True)
    parser.add_argument('--cycles', type=int)
    parser.add_argument('--profile', default='offline_churn')
    parser.add_argument('--no-fills', action='store_true')
    parser.add_argument('--no-legacy-shadow', action='store_true', help='skip the per-cycle full legacy verdict (long runs)')
    args = parser.parse_args()
    repo, out = Path(args.repository).resolve(), Path(args.output).resolve()
    if out.is_relative_to(repo):
        parser.error('evidence must be outside the source tree')
    out.mkdir(parents=True, exist_ok=False)
    sys.path[:] = [str(repo)] + [entry for entry in sys.path if entry and Path(entry).resolve().is_relative_to(
        Path(sys.base_prefix).resolve())]
    from recovery.recovery_benchmarks import benchmark_paper_qualification as bench
    from recovery.recovery_files import fresh_session
    from recovery.recovery_files.fresh_session import TimedCycleResult
    from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
    from recovery.recovery_files.history_inspection import inspect_recovery_history
    from recovery.recovery_files.paper_reconciliation import ComparisonStatus, reconcile_paper_state, verified_pending_cancels
    from recovery.recovery_files.state_bridge import _state, restore_owners
    from recovery.recovery_files.health_evidence import signal
    from recovery.recovery_tests.test_supervised_session import private_session
    from paper_execution.paper_files.paper_models import AggressiveTradeEvent
    from risk.risk_files.risk_models import HealthState

    original_events = bench.synthetic_events
    if args.no_fills:
        bench.synthetic_events = lambda *a, **k: tuple(item for item in original_events(*a, **k)
            if not isinstance(getattr(item, 'event', item), AggressiveTradeEvent))

    def legacy_health(session):
        """The original non-incremental _reconciliation_health, on the same session."""
        rows = session.journal.read_records()
        state = _state(session.store, session.audit, session.accounting, session.fills, session.risk, session.ids, session.guard)
        if session.completed_cycles == 0:
            return None
        inspection = inspect_recovery_history(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        if inspection.candidate is None or inspection.tail_records or not rows or rows[-1] != session.last_checkpoint:
            return signal(HealthState.UNAVAILABLE, 'RECONCILIATION_UNRESOLVED')
        if inspection.candidate.read_snapshot()['owners'] != state:
            return signal(HealthState.BAD, 'CURRENT_OWNERS_DIFFER')
        report = reconcile_paper_state(inspection, session.paper)
        if report.session_id != session.session_id or report.paper_execution_session_id != session.session_id:
            return signal(HealthState.BAD, 'RECONCILIATION_SESSION_DIFFERS')
        if report.global_status is ComparisonStatus.MATCH:
            return signal(HealthState.OK, 'CURRENT_RECONCILIATION_MATCH')
        if verified_pending_cancels(report):
            return signal(HealthState.UNAVAILABLE, 'RECONCILIATION_CANCEL_PENDING')
        return signal(HealthState.BAD if report.global_status is ComparisonStatus.MISMATCH else HealthState.UNAVAILABLE,
                      'RECONCILIATION_' + report.global_status.value)

    run = dict(cycles=[], health=[], mismatches=[], reports=[])
    original_recon = fresh_session._FreshPaperSession._reconciliation_health
    original_cycle, original_timed = RecoveryCoordinator.run_cycle, RecoveryCoordinator.run_timed_cycle
    original_init, original_halt = RecoveryCoordinator.initialize_fresh_session, RecoveryCoordinator.halt

    def reconciliation(self):
        try:
            result = original_recon(self)
        except Exception as error:
            result = ('RAISED', type(error).__name__, str(error))
            legacy = None
            if args.mode == 'v3' and not args.no_legacy_shadow:
                try:
                    legacy = legacy_health(self)
                    legacy = (legacy.state.value, legacy.cause) if legacy else None
                except Exception as legacy_error:
                    legacy = ('RAISED', type(legacy_error).__name__, str(legacy_error))
                if legacy != result and not (legacy and legacy[0] == 'RAISED' and legacy[1] == result[1]):
                    run['mismatches'].append(dict(cycle=self.completed_cycles, v3=result, legacy=legacy))
            run['health'].append((self.completed_cycles, result))
            raise
        observed = (result.state.value, result.cause)
        if args.mode == 'v3' and not args.no_legacy_shadow and self.completed_cycles:
            legacy = legacy_health(self)
            expected = (legacy.state.value, legacy.cause)
            if expected != observed:
                run['mismatches'].append(dict(cycle=self.completed_cycles, v3=observed, legacy=expected))
        run['health'].append((self.completed_cycles, observed))
        return result

    def economic(step):
        decision, feedback = step.decision_result, step.feedback_result
        risk = decision.risk_result
        return _digest(dict(
            risk_inputs=None if risk is None else asdict(risk.risk_inputs) if risk.risk_inputs else None,
            risk_decision=None if risk is None else asdict(risk.risk_decision),
            quote=None if decision.quote_decision is None else asdict(decision.quote_decision),
            desired=None if decision.desired_orders is None else asdict(decision.desired_orders),
            commands=[asdict(value) for value in decision.oms_result.prepared_commands],
            routed=[asdict(value) for value in decision.routed_orders],
            responses=[asdict(value) for value in feedback.remapped_responses],
            accounting=asdict(feedback.accounting_state), fills=sorted(feedback.processed_fill_ids),
            latch=asdict(step.next_risk_session.latch)))

    def run_cycle(self, *a, **k):
        step = original_cycle(self, *a, **k)
        run['cycles'].append(economic(step))
        return step

    def run_timed(self, *a, **k):
        result = original_timed(self, *a, **k)
        run['cycles'].append(economic(result.step) if type(result) is TimedCycleResult else ('SKIP', result.reason))
        return result

    def initialize(owner, **kw):
        kw['incremental_recovery'] = True
        if args.mode == 'v3':
            kw['checkpoint_version'] = 3
        return original_init(owner, **kw)

    def halt(owner):
        session = private_session(owner)
        if session.completed_cycles:
            inspection = inspect_recovery_history(session.path, session.risk.risk_config, verified_genesis=session.genesis)
            run['reports'].append(_digest(asdict(reconcile_paper_state(inspection, session.paper))))
            restored = restore_owners(session.path, session.risk.risk_config, verified_genesis=session.genesis)
            live = _state(session.store, session.audit, session.accounting, session.fills, session.risk, session.ids, session.guard)
            replayed = _state(restored.order_store, restored.audit_trail, restored.accounting_state,
                restored.processed_fill_ids, restored.risk_session, restored.id_generator, restored.local_time_guard)
            run['restore_equal'] = live == replayed
        return original_halt(owner)

    cases = ([(args.profile, args.cycles - 1)] if args.cycles else
             [(kind, horizon) for kind in bench.PROFILES for horizon in (0, 1, 2, 10, 25, 50, 100)])
    result = dict(mode=args.mode, fills=not args.no_fills, legacy_shadow=args.mode == 'v3' and not args.no_legacy_shadow,
                  python=sys.version, cases={})
    for kind, horizon in cases:
        run.update(cycles=[], health=[], mismatches=[], reports=[], restore_equal=None)
        started = time.perf_counter()
        with patch.object(RecoveryCoordinator, 'run_cycle', run_cycle), \
                patch.object(RecoveryCoordinator, 'run_timed_cycle', run_timed), \
                patch.object(RecoveryCoordinator, 'initialize_fresh_session', initialize), \
                patch.object(RecoveryCoordinator, 'halt', halt), \
                patch.object(fresh_session._FreshPaperSession, '_reconciliation_health', reconciliation), \
                patch.object(fresh_session, 'uuid4', return_value=UUID(int=1)):
            sample = bench.trajectory(out / f'{kind}_{horizon}', kind, max_checkpoint=horizon,
                                      reconciliation_repeats=1, instrumented=False, trace_all=True)
        keys = ('completed_cycles', 'journal_records', 'counts', 'risk_reasons', 'accounting', 'orders_retained',
                'audit_entries', 'processed_fill_ids', 'normalized_final_state_sha256', 'quarantine_reason', 'clean_halt',
                'quarantine', 'halt_denied', 'aborted_at_checkpoint', 'error', 'stopped_by_safety',
                'normalized_quarantine_sha256')
        witness = {key: sample.get(key) for key in keys}
        witness.update(cycles_sha256=_digest(run['cycles']), health_sha256=_digest(run['health']),
                       halt_reconciliation_sha256=_digest(run['reports']), restore_equal=run['restore_equal'])
        blocking = [row['event_loop_blocking_ms'] for row in sample['all_cycles']]
        result['cases'][f'{kind}@{horizon}'] = dict(witness=witness, mismatches=run['mismatches'],
            health_causes=sorted({str(item[1]) for item in run['health']}), wall_seconds=time.perf_counter() - started,
            normalized_journal_sha256=sample.get('normalized_journal_sha256'), blocking_ms=blocking)
        print(f'{kind}@{horizon}: {sample.get("completed_cycles")} cycles, mismatches={len(run["mismatches"])}', flush=True)
        (out / 'RESULTS.json').write_text(json.dumps(result, sort_keys=True, indent=1, default=str) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
