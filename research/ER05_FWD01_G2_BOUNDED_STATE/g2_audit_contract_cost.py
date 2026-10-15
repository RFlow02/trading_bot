"""Cost of the Risk full-audit snapshot contract as the session audit grows.

Times AuditTrail.entries() plus the two _validate_tuple passes and the
prepared-command validation of build_order_inputs on N realistic entries
(alternating PLACE/CANCEL COMMAND_PREPARED and state updates). Pure CPU, offline.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from oms.oms_files.audit_trail import AuditEntry, AuditTrail
from oms.oms_tests.test_g2_operational_indexes import prepared_entry
from oms.oms_files.action_planner import CommandType
from integration.integration_files import risk_inputs_builder, risk_order_inputs
from oms.oms_files.audit_trail import AuditEntry as Entry


def main():
    results = []
    trail, built = AuditTrail(), 0
    for target in (1_000, 10_000, 20_000, 45_000, 90_000):
        while built < target:
            kind = CommandType.PLACE if built % 2 == 0 else CommandType.CANCEL
            trail.append(prepared_entry(f"d{built}", f"o{built // 2}", kind, built))
            built += 1
        samples = []
        for _ in range(30):
            started = time.perf_counter_ns()
            entries = trail.entries()
            risk_inputs_builder._validate_tuple(entries, "audit_entries", Entry)
            risk_order_inputs._validate_tuple(entries, "audit_entries", Entry)
            for entry in entries:  # the prepared-structure loop of build_order_inputs
                prepared = entry.prepared_command
                if prepared is None:
                    continue
                if prepared.command.command_type is CommandType.CANCEL:
                    actual = prepared.command.actual_order
                    (actual.client_order_id, actual.symbol) != (prepared.order.client_order_id, prepared.order.symbol)
            samples.append((time.perf_counter_ns() - started) / 1e6)
        samples.sort()
        results.append(dict(entries=target, median_ms=samples[len(samples) // 2], p90_ms=samples[int(len(samples) * .9)]))
        print(json.dumps(results[-1]))
    print(json.dumps(dict(per_1000_entries_ms=(results[-1]['median_ms'] - results[0]['median_ms']) / ((90_000 - 1_000) / 1000))))


if __name__ == "__main__":
    main()
