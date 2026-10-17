"""Explicit Multi-Epoch trial evidence; native Paper diagnostics remain V3.

No live runner is enabled. The journal owns Clock and execution; this file only
records observations and independently binds them to original captured inputs.
"""
from contextlib import closing
from dataclasses import asdict
import hashlib
from itertools import islice
import json
import sqlite3

from integration.integration_files.epoch_clock import chain_step
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.epoch_journal import ClockCursor, TRANSITION
from recovery.recovery_files.execution_evidence import genesis_instrument, captured_events, inputs_digest
from recovery.recovery_files.state_bridge import _history
from recovery.recovery_files.supervised_trial import SupervisedTrial
from recovery.recovery_files.trial_evidence import (TrialEvidence, TrialEvidenceError, _read_evidence_schema,
                                                    _verify_trial_evidence)

SCHEMA = 'STARK_TRIAL_EVIDENCE_V2'


class EpochTrialEvidence(TrialEvidence):
    _schema = SCHEMA

    def __init__(self, path, *, max_bytes, owner):
        if owner.clock_status is None:
            raise TrialEvidenceError('owned Multi-Epoch Clock required')
        self.owner = owner
        super().__init__(path, max_bytes=max_bytes)

    def append(self, kind, payload):
        authority = self.owner.clock_status
        if authority is None:
            raise TrialEvidenceError('Clock authority unavailable; evidence cannot be backfilled')
        return super().append(kind, dict(payload, clock_authority=authority))


class SegmentedEpochTrialEvidence(EpochTrialEvidence):
    """V2 evidence written as D-LR-10 segments: evidence-k.ndjson, one chain across all files.

    The capacity is per segment (HARD_FACTOR x the policy target); a segment closes only when
    sealed. Rows are the same bytes as EpochTrialEvidence writes into one file.
    """

    def __init__(self, directory, *, owner, policy):
        from pathlib import Path
        from recovery.recovery_files.evidence_segments import HARD_FACTOR, validate_segment_policy
        if owner.clock_status is None:
            raise TrialEvidenceError('owned Multi-Epoch Clock required')
        self.owner, self.directory = owner, Path(directory)
        self.policy = validate_segment_policy(policy)
        self.max_bytes, self.index, self.sealed_bytes = HARD_FACTOR * self.policy['max_bytes'], 0, 0
        self.sequence, self.previous, self.failed = 0, '0' * 64, None
        self._open()

    def total_bytes(self):
        return self.sealed_bytes + self.bytes

    def _open(self):
        from recovery.recovery_files.evidence_segments import SegmentFile, segment_names
        self.path = self.directory / segment_names(self.index)[1]
        self._file, self.first, self.bytes = SegmentFile(self.path), self.sequence, 0

    def due(self):
        return self.bytes >= self.policy['max_bytes']

    def close_segment(self):
        """Close evidence segment `index` (fsync) and open the next; returns its sealed description."""
        from recovery.recovery_files.evidence_segments import segment_names
        if self.failed or self._file is None:
            raise TrialEvidenceError('evidence writer is failed or closed: ' + str(self.failed))
        current = self._file
        sealed = dict(name=segment_names(self.index)[1], sha256=current.close(), bytes=current.bytes, rows=current.rows,
                      first=self.first, last=self.sequence - 1, tail_sha256=self.previous)
        self.sealed_bytes += current.bytes
        self.index += 1
        self._open()
        return sealed


def read_epoch_evidence(path):
    return _read_evidence_schema(path, SCHEMA)


class EpochSupervisedTrial(SupervisedTrial):
    def __init__(self, **arguments):
        if type(arguments.get('evidence')) not in (EpochTrialEvidence, SegmentedEpochTrialEvidence):
            raise TrialEvidenceError('explicit V2 evidence writer required')
        self.initial_ref = arguments['qualification'].qualification_ref
        self.offered_bindings = []
        super().__init__(**arguments)

    def _qualification_margin(self, observation):
        forecast = self.timing_forecast(observation)
        return dict(sufficient=forecast['sufficient'], scope='OWNED_SEGMENT_AND_STOP_RESERVE')

    def timing_forecast(self, decision, *, first_decision_delay_ms=None):
        return self.owner.epoch_timing_forecast(decision, first_decision_delay_ms=first_decision_delay_ms)

    def cycle(self, market, *, schedule):
        self.q = self.owner.clock_view
        self.offered_bindings = self.owner.certify_clock_events(tuple(self.adapter.pending))
        try:
            return super().cycle(market, schedule=schedule)
        finally:
            self.offered_bindings = []

    def _cycle_row(self, *arguments):
        row = super()._cycle_row(*arguments)
        row.update(q0_ref=self.initial_ref, epoch_ref=self.q.qualification_ref,
                   event_clock_bindings=self.offered_bindings)
        return row

    def renew(self, *, market, candidate, campaign, closure):
        from risk.risk_files.risk_models import ControlInputs
        result = self.owner.renew_clock_epoch(market_state=market, risk_control=ControlInputs(False),
            candidate=candidate, campaign=campaign, closure=closure, pending_public_events=tuple(self.adapter.pending))
        self.q = self.owner.clock_view
        self.evidence.append('RENEWAL', dict(transition_id=result['record'].record_id,
            transition_sha256=hashlib.sha256(result['record'].payload_json.encode()).hexdigest(),
            complete=asdict(result['complete']), prepare_ms=result['prepare_ms'],
            commit_to_complete_ms=result['commit_to_complete_ms']))
        return result


def verify_epoch_trial_evidence(evidence_path, journal_path, *, verified_config, verified_genesis,
                                expected_final_sha256, frames_path):
    """Offline semantic verifier, never an operational authorization.

    Full-history reference verification materializes the trial and native Paper
    replay. The authoritative recovery verifier remains the bounded streaming one.
    """
    try:
        rows = read_epoch_evidence(evidence_path)
        result = _verify_trial_evidence(evidence_path, journal_path, _rows=rows,
            expected_final_sha256=expected_final_sha256, frames_path=frames_path)
        problems = result['problems']
        with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
            records = DurableJournal._read_checked(connection)
        history = {}
        _history(records, verified_genesis, verified_config, _cursor=history)
        cursor = history['clock']
        if cursor is None:
            raise TrialEvidenceError('V2 evidence requires the new journal contract')
        original = captured_events(path=frames_path, instrument=genesis_instrument(json.loads(records[0].payload_json)))
        by_digest = {inputs_digest((item,)): item for item in original.timed}
        initial = ClockCursor(records[0].session_id, json.loads(records[0].payload_json)['configuration'])
        state = initial.state()
        expected, transitions = {}, {}
        for record in records:
            payload = json.loads(record.payload_json)
            if record.event_type == TRANSITION:
                if set(payload['campaign']) != {'rows', 'anchor', 'selected_index', 'warmup', 'procedure'}:
                    problems.append(record.record_id + ': FULL_ACQUISITION_PROCEDURE_NOT_RECORDED')
                state.update(active_index=payload['index'], active_epoch_id=payload['successor_epoch_id'],
                    clock_chain=chain_step(state['clock_chain'], payload), transitions=state['transitions'] + 1,
                    pending_barrier=dict(sequence=record.sequence, transition_id=record.record_id))
                transitions[record.record_id] = record
            elif record.event_type == 'RECOVERY_CYCLE_STARTED':
                state.update(cycles=state['cycles'] + 1, pending_barrier=None)
            expected[record.sequence] = dict(state, clock_root=cursor.root, journal_sequence=record.sequence)
        seen, last_sequence = [], 0
        for row in rows:
            payload = row['payload']
            authority = payload['clock_authority']
            sequence = authority['journal_sequence']
            if type(sequence) is not int or sequence < last_sequence or expected.get(sequence) != authority:
                problems.append(f"row {row['sequence']}: CLOCK_AUTHORITY_DIFFERS_FROM_JOURNAL")
            last_sequence = sequence
            bindings = payload.get('event_clock_bindings', [])
            if row['kind'] == 'CYCLE':
                if len(bindings) != payload['admitted_events'] + payload['deferred_events']:
                    problems.append(payload['cycle_id'] + ': EVENT_BINDING_COVERAGE_DIFFERS')
                identities = [binding['input_sha256'] for binding in bindings]
                if len(set(identities)) != len(identities):
                    problems.append(payload['cycle_id'] + ': DUPLICATE_EVENT_CLOCK_BINDING')
                for certificate in bindings:
                    _check_original_certificate(certificate, cursor, by_digest)
                admitted = tuple(by_digest[b['input_sha256']] for b in bindings
                    if b['exchange_timestamp_ms'] <= payload['target_frontier_ms']
                    and b['available']['monotonic_after_ns'] <= payload['decision']['monotonic_before_ns'])
                if len(admitted) != payload['admitted_events'] or inputs_digest(admitted) != payload['execution_diagnostics']['inputs_sha256']:
                    problems.append(payload['cycle_id'] + ': ADMITTED_CLOCK_BINDINGS_DIFFER_FROM_NATIVE_INPUTS')
            if row['kind'] == 'RENEWAL':
                record = transitions[payload['transition_id']]
                if payload['transition_sha256'] != hashlib.sha256(record.payload_json.encode()).hexdigest():
                    problems.append('RENEWAL_PAYLOAD_DIFFERS')
                # Checked journals are gapless from 1: records after this one start at its sequence.
                proof = next((json.loads(r.payload_json)['barrier'] for r in islice(records, record.sequence, None)
                    if r.event_type == 'RECOVERY_CYCLE_STARTED'), None)
                if proof is None:
                    from pathlib import Path
                    from recovery.recovery_files.fresh_session import verify_halted_session_offline
                    directory=Path(journal_path).parent
                    verify_halted_session_offline(directory,verified_config)
                    certificate=json.loads((directory/'clean_halt.json').read_text(encoding='utf-8'))
                    if certificate['genesis'] != __import__('dataclasses').asdict(verified_genesis):
                        raise TrialEvidenceError('clean certificate GENESIS differs from the retained reference')
                    proof=certificate['barrier_complete']
                    if proof is None or proof['complete']!=payload['complete'] or proof['transition_id']!=record.record_id:
                        problems.append('RENEWAL_COMPLETION_DIFFERS')
                elif proof['complete'] != payload['complete'] or proof['transition_id'] != record.record_id:
                    problems.append('RENEWAL_COMPLETION_DIFFERS')
                seen.append(record.record_id)
        if seen != list(transitions):
            problems.append('RENEWAL_ROWS_NOT_CONTIGUOUS_OR_COMPLETE')
        for record in transitions.values():
            for certificate in json.loads(record.payload_json)['carry']['public_events']:
                _check_original_certificate(certificate, cursor, by_digest)
        result.update(status='QUALIFIED_EVIDENCE' if not problems else 'UNQUALIFIED',
                      clock=cursor.state(), clock_schema=SCHEMA)
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        return dict(status='UNQUALIFIED', cycles=0,
                    problems=[f'CLOCK_EVIDENCE_INVALID: {type(error).__name__}: {error}'])


def _check_original_certificate(certificate, cursor, originals):
    item = originals.get(certificate['input_sha256'])
    if item is None:
        raise TrialEvidenceError('Clock certificate has no original captured input')
    received, available = cursor.epoch_at(item.received), cursor.epoch_at(item.available)
    upper = cursor.descriptor(*received).exchange_interval(item.received.monotonic_after_ns)[1]
    expected = dict(exchange_timestamp_ms=item.event.exchange_timestamp_ms, kind=type(item.event).__name__,
        symbol=item.event.symbol, received=asdict(item.received), available=asdict(item.available),
        receipt_epoch=list(received), availability_epoch=list(available), receipt_upper_ms=upper,
        input_sha256=inputs_digest((item,)), provenance=asdict(item.provenance))
    if certificate != expected or item.event.exchange_timestamp_ms > upper:
        raise TrialEvidenceError('Clock certificate differs from original input or original receipt authority')
