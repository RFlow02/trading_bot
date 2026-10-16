"""Independent Clock oracle for STARK_MULTI_EPOCH_CLOCK_V1 journals (qualification protocol section 2.3).

A deliberately simple interpreter, written from the contract (D-MEC-1..7, B0 freeze) and NOT from the
candidate's ClockCursor: it re-implements the domain hashes, the session-local time, the outward exchange
interval arithmetic (exact rationals) and the barrier rules, reading only raw journal payloads. It imports
no candidate module. It answers: which epoch is authoritative after each record, with which chain, and does
every START/FEEDBACK/transition respect the contract? A disagreement with the candidate's replay is a finding.

Usage: python -m research.ER05_MULTI_EPOCH_CLOCK.clock_oracle JOURNAL.sqlite3 [--every-record]
"""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys

NS_PER_MS = 1_000_000
PPM = 1_000_000
ROOT, EPOCH, CHAIN = "STARK/CLOCK/ROOT/V1", "STARK/CLOCK/EPOCH/V1", "STARK/CLOCK/CHAIN/V1"
TRANSITION, START, FEEDBACK, CHECKPOINT = ("CLOCK_EPOCH_TRANSITION", "RECOVERY_CYCLE_STARTED",
                                           "PAPER_FEEDBACK_OBSERVED", "RECOVERY_STATE_CHECKPOINT")


class OracleFinding(AssertionError):
    """The journal violates the Clock contract as the oracle reads it."""


def check(condition, message):
    if not condition:
        raise OracleFinding(message)


def h(domain, *parts):
    digest = hashlib.sha256(domain.encode("ascii") + b"\x00")
    for part in parts:
        data = json.dumps(part, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False).encode("utf-8")
        digest.update(len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


def interval(q, t):
    """Outward integer-ms [lower, upper] of qualification descriptor q at monotonic t (exact rationals)."""
    sample = q["sample"]
    check(sample["response_received_monotonic_ns"] <= t <= q["expires_monotonic_ns"], "observation outside the epoch")
    u = q["quantization_ms"] + q["server_event_skew_ms"]
    lower = Fraction(sample["server_timestamp_ms"] - u) + Fraction((PPM - q["drift_ppm"]) * (t - sample["response_received_monotonic_ns"]), PPM * NS_PER_MS)
    upper = Fraction(sample["server_timestamp_ms"] + u) + Fraction((PPM + q["drift_ppm"]) * (t - sample["request_started_monotonic_ns"]), PPM * NS_PER_MS)
    return math.floor(lower), math.ceil(upper)


def local_ms(a0, o):
    check(o["monotonic_before_ns"] >= a0["monotonic_after_ns"], "observation precedes A0")
    return (a0["wall_ns"] + o["monotonic_before_ns"] - a0["monotonic_before_ns"]) // NS_PER_MS


class Oracle:
    def __init__(self, genesis):
        payload = json.loads(genesis["payload_json"])
        config = payload["configuration"]
        check(payload["version"] == 2 and config["clock_contract"] == "STARK_MULTI_EPOCH_CLOCK_V1", "not a multi-epoch GENESIS")
        self.session = genesis["session_id"]
        self.local, self.policy, q0 = config["local_clock"], config["clock_policy"], config["q0"]
        self.root = h(ROOT, self.session, self.local, self.policy, q0)
        check(self.root == config["clock_root"], "Clock root differs from its descriptors")
        check(q0["index"] == 0 and q0["previous_epoch_id"] is None, "Q0 must be epoch 0")
        self.timing = self.policy["timing"]
        self.active, self.active_id = q0, h(EPOCH, self.session, self.root, 0, None, q0)
        self.chain, self.pending, self.cycles, self.transitions = h(CHAIN, self.root, self.active_id), None, 0, 0
        self.start, self.previous, self.last_feedback = None, None, None

    def state(self):
        return dict(active_index=self.active["index"], active_epoch_id=self.active_id, clock_chain=self.chain,
                    transitions=self.transitions, cycles=self.cycles,
                    pending_barrier=None if self.pending is None else dict(sequence=self.pending["sequence"],
                                                                           transition_id=self.pending["transition_id"]))

    def record(self, row):
        kind, payload = row["event_type"], json.loads(row["payload_json"])
        if kind == TRANSITION:
            self._transition(row, payload)
        elif kind == START:
            self._start(payload)
        elif kind == FEEDBACK:
            check(self.start is not None and payload["epoch_index"] == self.start["epoch_index"]
                  and payload["epoch_id"] == self.start["epoch_id"], "FEEDBACK epoch differs from its START")
            observed = payload["clock"]["feedback"]
            check(local_ms(self.local["anchor"], observed) == payload["feedback_processed_at_ms"], "FEEDBACK time is not A0 time")
            check(observed["monotonic_after_ns"] <= self.start["feedback_deadline_monotonic_ns"], "FEEDBACK after its deadline")
            self.last_feedback = observed
        self.previous = (row, payload)

    def _start(self, p):
        check(p["epoch_index"] == self.active["index"] and p["epoch_id"] == self.active_id
              and p["clock_chain"] == self.chain, "START is not bound to the active epoch and chain")
        d = p["decision_clock"]
        if self.pending is None:
            check(p["barrier"] is None, "a barrier proof without a barrier")
        else:
            proof = p["barrier"]
            check(type(proof) is dict and proof.get("sequence") == self.pending["sequence"]
                  and proof.get("transition_id") == self.pending["transition_id"], "first START must prove its barrier")
            c, ready = proof["complete"], self.pending["ready"]
            check(ready["monotonic_after_ns"] <= c["monotonic_before_ns"] and c["monotonic_after_ns"] <= self.pending["deadline"]
                  and c["monotonic_after_ns"] <= d["monotonic_before_ns"], "barrier completion late or misordered")
            self.pending = None
        check(local_ms(self.local["anchor"], d) == p["decision_processed_at_ms"], "decision local time is not A0 time")
        q = self.active["qualification"]
        lower, _ = interval(q, d["monotonic_before_ns"])
        t = self.timing
        check(p["target_exchange_ms"] == min(lower - t["publication_delay_ms"], p["previous_frontier_ms"] + t["max_step_ms"]),
              "target frontier differs from the active epoch geometry")
        check(p["feedback_deadline_monotonic_ns"] == d["monotonic_before_ns"] + t["feedback_budget_ms"] * NS_PER_MS
              and p["feedback_deadline_monotonic_ns"] <= q["expires_monotonic_ns"], "feedback deadline outside the epoch")
        self.cycles += 1
        check(self.cycles <= self.policy["max_total_cycles"], "cycle capacity exceeded")
        self.start = p

    def _transition(self, row, p):
        check(self.previous is not None and self.previous[0]["event_type"] == CHECKPOINT
              and self.previous[0]["sequence"] == row["sequence"] - 1, "a barrier must follow a checkpoint")
        check(self.pending is None and self.last_feedback is not None, "a barrier needs a completed cycle since the last one")
        successor = p["successor"]
        check(p["index"] == self.active["index"] + 1 == successor["index"] and p["index"] < self.policy["max_epochs"],
              "epoch index skips, repeats or exceeds the limit")
        check(p["previous_epoch_id"] == self.active_id == successor["previous_epoch_id"] and p["previous_chain"] == self.chain,
              "barrier parent differs from the active epoch")
        identifier = h(EPOCH, self.session, self.root, successor["index"], successor["previous_epoch_id"], successor)
        check(identifier == p["successor_epoch_id"], "successor identity differs")
        q, s = self.active["qualification"], successor["qualification"]
        for name in ("quantization_ms", "server_event_skew_ms", "drift_ppm", "wall_monotonic_tolerance_ns", "local_drift_ppm"):
            check(s[name] == self.policy[name], "successor assumptions differ from the policy")
        check(s["sample"]["request_started_monotonic_ns"] > q["sample"]["response_received_monotonic_ns"],
              "successor sample is not after the active sample")
        b = p["boundary"]
        ready, deadline = b["ready"], b["commit_deadline_monotonic_ns"]
        reserve = self.policy["stop_reserve_ms"] * NS_PER_MS
        check(self.last_feedback["monotonic_after_ns"] <= ready["monotonic_before_ns"], "barrier before the last feedback")
        check(ready["monotonic_after_ns"] <= deadline and deadline + reserve <= q["expires_monotonic_ns"]
              and deadline + reserve <= s["expires_monotonic_ns"], "commit deadline does not keep the stop reserve")
        interval(s, ready["monotonic_before_ns"])  # the successor already covers the barrier
        at = b["overlap"]["observation"]["monotonic_after_ns"]
        previous_iv, successor_iv = interval(q, at), interval(s, at)
        check(max(previous_iv[0], successor_iv[0]) <= min(previous_iv[1], successor_iv[1]), "epoch intervals are disjoint")
        closure = b["closure"]
        before, after = closure["before"]["monotonic_before_ns"], closure["after"]["monotonic_after_ns"]
        for epoch in (q, s):
            check(interval(epoch, before)[0] <= closure["server_time_ms"] <= interval(epoch, after)[1],
                  "independent closure outside an epoch")
        check(p["envelope"]["segment_forecast"].get("sufficient") is True, "barrier without a sufficient forecast")
        self.chain = h(CHAIN, self.chain, p)
        self.active, self.active_id = successor, identifier
        self.pending = dict(sequence=row["sequence"], transition_id=row["record_id"], ready=ready, deadline=deadline)
        self.transitions += 1


def read_rows(path):
    connection = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        columns = ("sequence", "session_id", "record_id", "event_type", "correlation_id", "payload_json")
        for values in connection.execute(f"SELECT {', '.join(columns)} FROM journal_records ORDER BY sequence"):
            yield dict(zip(columns, values))
    finally:
        connection.close()


def interpret(path, *, at_records=None):
    """Final Clock state, and the state after each sequence in at_records (a set) if given."""
    rows = read_rows(path)
    oracle, states = Oracle(next(rows)), {}
    expected = 2
    for row in rows:
        check(row["sequence"] == expected and row["session_id"] == oracle.session, "journal sequence gap or foreign record")
        expected += 1
        oracle.record(row)
        if at_records is not None and row["sequence"] in at_records:
            states[row["sequence"]] = oracle.state()
    return oracle.state(), states


def main():
    path = sys.argv[1]
    state, _ = interpret(path)
    print(json.dumps(state, indent=1))


if __name__ == "__main__":
    main()
