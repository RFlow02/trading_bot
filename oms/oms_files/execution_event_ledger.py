"""Event and cancel-attempt identity in front of the OMS response handler (audit O02/O03).

The legacy core (`apply_execution_response`) has no event identity: a second delivery of the same ORDER_REJECTED
raises, and a late CANCEL_REJECTED of an earlier cancel attempt clears the pending flag of a newer attempt, because
the two rejections cannot be told apart. This envelope adds the missing identity without changing the core, its
OrderState or the frozen journal payloads:

- every execution event has a venue identity (`event_id`): order acceptance/rejection per client order, fill per
  fill id, cancel outcome per cancel attempt;
- a re-delivery with identical content (ignoring the local receipt time) is a DUPLICATE: no transition;
- the same identity with different content is a conflict and raises (never last-write-wins, never swallowed);
- every cancel request gets an attempt id when it is prepared; a CANCEL_REJECTED of an attempt that is no longer the
  current one is STALE: it is recorded and does not touch the order; an unknown attempt raises. A CANCEL_CONFIRMED
  of any issued attempt still applies, because the cancellation itself is final;
- the ledger is rebuilt exactly from its own records after a restart.

Two phases: `classify` decides without mutating; `commit` records only after the core transition succeeded.
"""
from dataclasses import asdict, dataclass, replace
from enum import Enum
import hashlib
import json

from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response, apply_execution_response_with_audit

CANCEL_TYPES = (ExecutionResponseType.CANCEL_CONFIRMED, ExecutionResponseType.CANCEL_REJECTED)


class ExecutionEventError(ValueError):
    pass


class EventConflict(ExecutionEventError):
    pass


class UnknownCancelAttempt(ExecutionEventError):
    pass


class Admission(str, Enum):
    APPLY = 'APPLY'
    DUPLICATE = 'DUPLICATE'
    STALE = 'STALE'


@dataclass(frozen=True)
class ExecutionEvent:
    response: ExecutionResponse
    cancel_attempt_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.response, ExecutionResponse):
            raise ExecutionEventError('response must be an ExecutionResponse')
        cancel = self.response.response_type in CANCEL_TYPES
        if cancel and (type(self.cancel_attempt_id) is not str or not self.cancel_attempt_id):
            raise ExecutionEventError('a cancel outcome must name its cancel attempt')
        if not cancel and self.cancel_attempt_id is not None:
            raise ExecutionEventError('only cancel outcomes carry a cancel attempt')

    @property
    def event_id(self):
        r = self.response
        if r.response_type is ExecutionResponseType.FILL_RECEIVED:
            return 'fill:' + r.fill_id
        if r.response_type in CANCEL_TYPES:
            return f'cancel:{r.response_type.value}:{self.cancel_attempt_id}'
        return f'order:{r.response_type.value}:{r.client_order_id}'

    def digest(self):
        """Content identity: everything except the local receipt time (differs on every delivery)."""
        payload = asdict(replace(self.response, processed_at_ms=0))
        payload['response_type'] = self.response.response_type.value
        payload['cancel_attempt_id'] = self.cancel_attempt_id
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class ExecutionEventLedger:
    def __init__(self):
        self._seen = {}          # event_id -> content digest
        self._attempts = {}      # client_order_id -> issued attempt ids, oldest first
        self.records = []        # durable, JSON-serializable; replayed by from_records
        self.counts = {a.value: 0 for a in Admission}

    def register_cancel_attempt(self, client_order_id):
        if type(client_order_id) is not str or not client_order_id:
            raise ExecutionEventError('client_order_id required')
        attempts = self._attempts.setdefault(client_order_id, [])
        attempt = f'{client_order_id}/cancel-{len(attempts) + 1}'
        attempts.append(attempt)
        self.records.append(dict(kind='attempt', client_order_id=client_order_id, attempt_id=attempt))
        return attempt

    def current_attempt(self, client_order_id):
        attempts = self._attempts.get(client_order_id)
        return attempts[-1] if attempts else None

    def classify(self, event):
        if not isinstance(event, ExecutionEvent):
            raise ExecutionEventError('ExecutionEvent required')
        known = self._seen.get(event.event_id)
        if known is not None:
            if known != event.digest():
                raise EventConflict('same execution event identity with different content: ' + event.event_id)
            return Admission.DUPLICATE
        if event.response.response_type in CANCEL_TYPES:
            attempts = self._attempts.get(event.response.client_order_id, [])
            if event.cancel_attempt_id not in attempts:
                raise UnknownCancelAttempt('cancel outcome for an attempt never issued: ' + event.cancel_attempt_id)
            if (event.response.response_type is ExecutionResponseType.CANCEL_REJECTED
                    and event.cancel_attempt_id != attempts[-1]):
                return Admission.STALE
        return Admission.APPLY

    def commit(self, event, admission):
        if admission is not Admission.DUPLICATE:
            self._seen[event.event_id] = event.digest()
        self.counts[admission.value] += 1
        self.records.append(dict(kind='event', event_id=event.event_id, digest=event.digest(),
                                 admission=admission.value))

    @classmethod
    def from_records(cls, records):
        """Rebuild after a restart; refuses records that this ledger could not have produced."""
        ledger = cls()
        for record in records:
            if record.get('kind') == 'attempt':
                if ledger.register_cancel_attempt(record['client_order_id']) != record['attempt_id']:
                    raise ExecutionEventError('cancel attempt records out of order')
            elif record.get('kind') == 'event':
                admission = Admission(record['admission'])
                known = ledger._seen.get(record['event_id'])
                if admission is Admission.DUPLICATE:
                    if known != record['digest']:
                        raise ExecutionEventError('duplicate record without its original event')
                elif known is not None:
                    raise ExecutionEventError('event recorded twice as new')
                else:
                    ledger._seen[record['event_id']] = record['digest']
                ledger.counts[admission.value] += 1
                ledger.records.append(dict(record))
            else:
                raise ExecutionEventError('unknown ledger record')
        return ledger


def apply_execution_event(event, ledger, store, processed_fill_ids, audit_trail=None, decision_id=None):
    """Admit then apply. Returns (admission, ExecutionApplyResult or None). Errors propagate (fail-stop)."""
    admission = ledger.classify(event)
    result = None
    if admission is Admission.APPLY:
        if audit_trail is None:
            result = apply_execution_response(event.response, store, processed_fill_ids)
        else:
            result = apply_execution_response_with_audit(event.response, store, processed_fill_ids, audit_trail,
                                                         decision_id)
    ledger.commit(event, admission)
    return admission, result
