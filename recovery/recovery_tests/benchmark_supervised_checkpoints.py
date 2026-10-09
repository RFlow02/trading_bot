"""Small opt-in A.3.1 v1/v2 comparison, real supervised Paper and temporary SQLite.

python -B -m recovery.recovery_tests.benchmark_supervised_checkpoints --cycles 24 --repeats 3
Only the checkpoint version changes. Both versions run the complete validation;
no standalone producer, synthetic audit, disabled hook or runtime data is used.
"""

import argparse
import json
from pathlib import Path
from statistics import mean
import tempfile
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

from integration.integration_tests.test_risk_paper_closed_loop import fill_events
from recovery.recovery_files import fresh_session as fresh, state_codec as codec
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import ComparisonStatus, reconcile_paper_state
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.state_bridge import record_state_checkpoint, restore_owners, _state
from recovery.recovery_tests.test_supervised_session import initialize, cycle, private_session, records


def measure(version, cycles):
    durations = []
    def timed_checkpoint(*args, **kwargs):
        started = perf_counter()
        result = record_state_checkpoint(*args, **dict(kwargs, payload_version=version))
        durations.append(perf_counter() - started)
        return result
    with tempfile.TemporaryDirectory(prefix="stark-a31-benchmark-") as temporary:
        owner = RecoveryCoordinator()
        try:
            with patch.object(fresh, "uuid4", return_value=UUID(hex="1234567890abcdef1234567890abcdef")), \
                 patch.object(fresh, "record_state_checkpoint", side_effect=timed_checkpoint):
                initial = initialize(owner, Path(temporary) / "domain")
                started = perf_counter()
                for index in range(cycles):
                    # First partial fill, then steady valid cycles with growing audit.
                    cycle(owner, 1000 + 70 * index, 1070 + 70 * index,
                          events=fill_events() if index == 0 else ())
                elapsed = perf_counter() - started
            owned = private_session(owner)
            row_count = len(records(initial.journal_path))
            assert row_count == 1 + 4 * cycles
            assert len(durations) == cycles
            live = json.loads(owner.session_snapshot.state_json)
            started = perf_counter()
            restored = restore_owners(initial.journal_path, owned.risk.risk_config, verified_genesis=owned.genesis)
            restore_seconds = perf_counter() - started
            restored_state = _state(restored.order_store, restored.audit_trail, restored.accounting_state,
                restored.processed_fill_ids, restored.risk_session, restored.id_generator, restored.local_time_guard)
            assert restored_state == live
            started = perf_counter()
            inspection = inspect_recovery_history(initial.journal_path, owned.risk.risk_config, verified_genesis=owned.genesis)
            inspection_seconds = perf_counter() - started
            assert not inspection.tail_records and inspection.candidate.read_snapshot()["owners"] == live
            assert reconcile_paper_state(inspection, owned.paper).global_status is ComparisonStatus.MATCH
            owned._close()
            return dict(version=version, cycles=cycles, records=row_count,
                sqlite_bytes=Path(initial.journal_path).stat().st_size,
                cycle_total_seconds=elapsed, cycle_mean_seconds=elapsed / cycles,
                checkpoint_total_seconds=sum(durations), checkpoint_mean_seconds=mean(durations),
                restore_seconds=restore_seconds, inspection_seconds=inspection_seconds,
                owners_sha256=codec.digest(live), audit_entries=len(live["audit"]),
                immutable_prefix_sha256=codec.digest(dict(records=[dict(record_id=row.record_id, event_type=row.event_type,
                    payload_json=row.payload_json) for row in records(initial.journal_path)
                    if row.event_type != "RECOVERY_STATE_CHECKPOINT"])))
        finally:
            if private_session(owner) is not None:
                private_session(owner)._close()


def benchmark(cycles, repeats):
    results = []
    for repeat in range(repeats):
        # Alternate ordering to reduce one-sided warmup bias; always serial.
        pair = [measure(version, cycles) for version in ((1, 2) if repeat % 2 == 0 else (2, 1))]
        pair.sort(key=lambda value: value["version"])
        assert pair[0]["owners_sha256"] == pair[1]["owners_sha256"]
        assert pair[0]["immutable_prefix_sha256"] == pair[1]["immutable_prefix_sha256"]
        results.append(dict(repeat=repeat + 1, measurements=pair))
    return dict(cycles=cycles, repeats=repeats, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=24)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.cycles < 3 or args.repeats < 1:
        parser.error("at least three cycles and one repetition are required")
    print(json.dumps(benchmark(args.cycles, args.repeats), indent=2))
