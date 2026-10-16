"""G2 bounded live state: incremental checkpoint v3 and incremental reconciliation.

Online acceleration for an explicitly opted-in v3 session only. The journal stays
the authority: halt, restart and offline inspection replay it in full
(state_bridge._restore_state_v3). Nothing here caches a MATCH:

- Owner comparison: live owners and the isolated projection are compared on the
  projection's working set, on every client ID the cycle touched and on every
  key either side's observed containers report as mutated. Untouched retired
  orders are unchanged on both sides by construction of that tracking; when the
  tracking cannot be proven (replaced container, non-append audit mutation) the
  original full comparison runs instead.
- Paper reconciliation: the original per-order and per-response comparison
  functions run on every unsettled or changed client ID. An ID settles only
  after a comparison with all checks MATCH, both lifecycles terminal and no
  pending Paper event; any later change on either side reopens it. Paper clock
  regression, a non-append ledger mutation or a replaced container falls back
  to the original full reconciliation.

Long-run checkpoint v4 (journal given): the same logical v3 state, and the same
checkpoint bytes apart from the version, with physical retirement. After each
checkpoint COMMIT, retired orders leave live and projected owners, Paper and the
reconciliation state; their history stays in the journal, reachable through its
derived index. A response or fill for a retired order rehydrates it from the
journal before OMS application. v4 never falls back to full in-memory history:
where v3 would rebuild it, v4 fails closed.

D-LR-5 (approved deviation E2): a retired REJECTED order stays in the OMS store only
while its rejection time can still matter, i.e. until it is older than the decision
time minus the longest of the two windows that read it: Risk REJECT_BURST (when the
rule is enabled) and the OMS reject cooldown (run_oms_cycle reads rejected_since(symbol,
now - REJECT_COOLDOWN_MS) to hold PLACEs on a just-rejected side). Decision times never
decrease, so an evicted rejection can never fall inside a later window: the OMS plan and
the RiskDecision are identical, while RiskInputs.recent_reject_timestamps_ms holds only
the rejects of that span plus at most one cycle of margin.
"""
import json

from decimal import localcontext
import hashlib
from types import SimpleNamespace

from oms.oms_files.action_planner import CommandType
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.oms_engine import REJECT_COOLDOWN_MS
from oms.oms_files.order_models import OrderStatus
from paper_execution.paper_files.paper_models import PaperEventType, PaperOrderStatus, PlaceArrivalPolicy
from recovery.recovery_files import checkpoint_v3 as v3
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.journal_index import fill_identity_sha256, payload_sha256
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.history_inspection import (
    HistoricalCandidate, RecoveryInspection, TailStatus, _feedback, _prepared,
)
from recovery.recovery_files.paper_reconciliation import (
    ComparisonStatus, EvidenceCheck, _check, _compare_order, _compare_responses, _status, reconcile_paper_state,
    verified_pending_cancels,
)
from recovery.recovery_files.prepared_batch_journal import _order
from recovery.recovery_files.state_bridge import (
    RecoveryStateError, _cycle_inputs, _fill_registry, _fresh_owners, _project_audit, _require, _state,
    _touched_ids, feedback_time,
)


_TERMINAL_PAPER = (PaperOrderStatus.FILLED, PaperOrderStatus.REMOVED, PaperOrderStatus.REJECTED)
_CANCEL_EVENTS = (PaperEventType.CANCEL_ARRIVAL, PaperEventType.CANCEL_EFFECTIVE)


def load_retired(lookup, record_at, client_id, before):
    """(payload, OrderState, {CommandType: decision}) of a retired order from the indexed journal, or None.

    lookup(kind, key, latest=..., before=...) reads index facts strictly before the
    record `before` (the journal as it stood when that record was written: a replay
    must not see later facts); record_at(sequence) reads one validated record. The
    payload is the RETIRE record of its own v4 checkpoint and must match the index
    hash; a later REOPEN means the order is not retired.
    """
    retire = lookup("RETIRE", client_id, latest=True, before=before)
    if retire is None:
        return None
    reopen = lookup("REOPEN", client_id, latest=True, before=before)
    _require(reopen is None or reopen[0] < retire[0], "index: a reopened order is not retired")
    payload = json.loads(record_at(retire[0]).payload_json)
    _require(payload.get("version") == 4, "index: retirement outside a v4 checkpoint")
    found = [record["order"] for record in payload["state"]["closed"]["records"]
             if record["kind"] == "RETIRE" and record["client_order_id"] == client_id]
    _require(len(found) == 1 and payload_sha256(found[0]) == retire[2], "index: retired payload differs")
    decisions = {}
    for kind, command_type in (("PLACE", CommandType.PLACE), ("CANCEL", CommandType.CANCEL)):
        row = lookup(kind, client_id, latest=True, before=before)
        if row is not None:
            decisions[command_type] = row[2]
    return found[0], codec.order(found[0]), decisions


def reject_cutoff(config, decision_ms):
    """D-LR-5: rejection times below this never matter again (Risk REJECT_BURST, OMS reject cooldown)."""
    rule = config.reject_burst
    return decision_ms - max(REJECT_COOLDOWN_MS, rule.reject_window_ms if rule.enabled else 0)


def _identity(response, session_id):
    identity = dict(_response(response), session_id=session_id)
    identity.pop("processed_at_ms")
    return identity


class BoundedOwners:
    """Isolated v3 projection owners plus accumulators, advanced once per checkpoint."""

    def __init__(self, genesis_record, genesis, config, *, journal=None):
        # v4 (long-run): physical retirement backed by the indexed journal.
        self.journal, self.physical = journal, journal is not None
        _require(not self.physical or journal.indexed, "physical retirement requires an indexed journal")
        self.fills_of = {}       # v4: client ID -> fill IDs resident for it
        self.evictions = 0       # v4: orders physically retired so far
        self.unmodeled_mark = 0  # v4: Paper opportunities recorded before the previous checkpoint
        self.rejected_resident = {}  # v4 D-LR-5: retired REJECTED client ID -> rejection time, kept in the window
        self.last_decision_ms = None
        owners = _fresh_owners(genesis)
        self.session_id = genesis_record.session_id
        self.genesis, self.config = genesis, config
        self.store, self.audit, self.guard = owners["store"], owners["audit"], owners["guard"]
        self.generator, self.fees = owners["generator"], owners["fees"]
        self.accounting, self.fills = owners["accounting"], owners["fills"]
        self.expected_session = genesis["initial_state"]["risk_session"]
        self.registry = {}  # fill_id -> (identity, response): global fill identity
        self.new_registry_ids = []  # registry additions not yet seen by reconciliation
        self.retired = {}   # client ID -> canonical payload at retirement
        self.working = set()
        self.closed = (0, v3.EMPTY_CHAIN)
        self.audit_chain = v3.EMPTY_CHAIN
        self.fill_chain, self.fill_count = v3.EMPTY_CHAIN, 0
        self.last_final_time = None
        self.cycles = 0
        self.last_live_fills = self.last_proj_fills = None
        self.settled = set()
        self.recon = _ReconciliationState()
        self.recon_touched = set()
        self.store.drain_changed_keys()
        self.witness_sha256 = codec.digest(self._witness())

    # -- witness and integrity of the projection -------------------------------------------------
    def _witness(self):
        orders, index = v3.working_set_view(self.store, self.working)
        return v3.owners_witness(orders=orders, exchange_index=index,
            accounting=codec.accounting_payload(self.accounting), risk_session=self.expected_session,
            id_generator=dict(prefix=self.generator.prefix, next_sequence=self.generator.next_sequence),
            last_local_ms=self.guard.last_local_ms, audit=(self.audit.entry_count(), self.audit_chain),
            closed=self.closed, fills=(self.fill_count, self.fill_chain))

    def _require_projection_unchanged(self):
        changed_orders, changed_ids = self.store.drain_changed_keys()
        _require(not changed_orders and not changed_ids and self.store.tracking_intact
                 and self.audit.append_only_intact and codec.digest(self._witness()) == self.witness_sha256,
                 "verified acceleration owners changed")

    def _no_full_history(self):
        if self.physical:
            raise RecoveryStateError("v4 bounded owners keep no full history; fail closed instead of a full fallback")

    def _full_state(self):
        self._no_full_history()
        session = codec.session(self.expected_session, self.config)
        return _state(self.store, self.audit, self.accounting, self.fills, session, self.generator, self.guard)

    # -- live versus projection --------------------------------------------------------------------
    def owners_equal(self, live, touched=frozenset()):
        """Same verdict as _state(live) == _state(projection), raising the same
        invariant errors, restricted to what can have changed."""
        store, audit, fills = live["order_store"], live["audit_trail"], live["processed_fill_ids"]
        _require(type(fills) is frozenset, "processed_fill_ids must be frozenset")
        live_orders, live_ids = store.drain_changed_keys()
        proj_orders, proj_ids = self.store.drain_changed_keys()
        if not (store.tracking_intact and audit.append_only_intact and self.store.tracking_intact
                and self.audit.append_only_intact):
            equal = _state(store, audit, live["accounting_state"], fills, live["risk_session"], live["id_generator"],
                           live["local_time_guard"]) == self._full_state()
            self.last_live_fills = self.last_proj_fills = None
            return equal
        symbol = live["accounting_state"].symbol
        keys = self.working | touched | live_orders | proj_orders
        live_map, proj_map = store.orders_by_client_id, self.store.orders_by_client_id
        live_index, proj_index = store.client_id_by_exchange_id, self.store.client_id_by_exchange_id
        exchange_ids = set(live_ids) | set(proj_ids)
        for key in keys:  # live invariants first, exactly as _state(live) would raise
            order = live_map.get(key)
            if order is not None:
                _require(key == order.client_order_id and order.symbol == symbol, "invalid client index or order symbol")
                if order.exchange_order_id is not None:
                    exchange_ids.add(order.exchange_order_id)
            other = proj_map.get(key)
            if other is not None and other.exchange_order_id is not None:
                exchange_ids.add(other.exchange_order_id)
        for exchange_id in exchange_ids:
            client_id = live_index.get(exchange_id)
            if client_id is not None:
                owner = live_map.get(client_id)
                _require(owner is not None and owner.exchange_order_id == exchange_id,
                         "inconsistent or duplicate exchange index")
        for key in keys:
            order = live_map.get(key)
            if order is not None and order.exchange_order_id is not None:
                _require(live_index.get(order.exchange_order_id) == key, "inconsistent or duplicate exchange index")
        if len(live_map) != len(proj_map) or len(live_index) != len(proj_index):
            return False
        for key in keys:
            order, other = live_map.get(key), proj_map.get(key)
            if (order is None) != (other is None) or (order is not None and _order(order) != _order(other)):
                return False
        if any(live_index.get(value) != proj_index.get(value) for value in exchange_ids):
            return False
        generator, guard = live["id_generator"], live["local_time_guard"]
        if (codec.accounting_payload(live["accounting_state"]) != codec.accounting_payload(self.accounting)
                or codec.session_payload(live["risk_session"]) != self.expected_session
                or (generator.prefix, generator.next_sequence) != (self.generator.prefix, self.generator.next_sequence)
                or guard.last_local_ms != self.guard.last_local_ms
                or audit.entry_count() != self.audit.entry_count()):
            return False
        if not (fills is self.last_live_fills and self.fills is self.last_proj_fills) and fills != self.fills:
            return False
        self.last_live_fills, self.last_proj_fills = fills, self.fills
        return True

    def verify_live(self, live):
        """Reconciliation preflight: projection untouched, then live == projection."""
        self._require_projection_unchanged()
        return self.owners_equal(live)

    # -- checkpoint ----------------------------------------------------------------------------------
    # -- v4: retired orders live in the journal ---------------------------------------------------------
    def _load_retired(self, client_id, before):
        return load_retired(self.journal.index_lookup, self.journal.record_at, client_id, before)

    def _known_fill(self, response, before):
        """Client ID that first journaled this fill ID before `before`, or None; identity must match."""
        row = self.journal.index_lookup("FILL", response.fill_id, latest=False, before=before)
        if row is None:
            return None
        _require(fill_identity_sha256(dict(_response(response)), self.session_id) == row[2],
                 "incompatible global fill identity/ownership/payload")
        return row[1]

    def rehydrate(self, owners, responses, before, *, projection=False):
        """Reinstate retired orders the responses refer to; return their already-processed fill IDs.

        Used identically for the live owners (after the feedback COMMIT, before OMS
        application) and for the projection (before projecting the cycle). An ID the
        journal does not know is left alone: the OMS then refuses it exactly as with
        full history. Rare path: never taken while Paper keeps every order it can
        still report on.
        """
        store, audit, fills = owners["order_store"], owners["audit_trail"], owners["processed_fill_ids"]
        known, seen = set(), set()
        for response in responses:
            client_id = response.client_order_id
            if client_id not in seen:
                seen.add(client_id)
                order = store.get_by_client_id(client_id)
                undecided = all((client_id, kind) not in audit._latest_prepared and (client_id, kind) not in audit._lr_decisions
                                for kind in (CommandType.PLACE, CommandType.CANCEL))
                if order is None or undecided or (projection and client_id not in self.working
                                                  and client_id not in self.retired):
                    loaded = self._load_retired(client_id, before)
                    if loaded is not None:
                        payload, restored, decisions = loaded
                        if order is None:
                            store.add(restored)
                        else:
                            _require(_order(order) == payload, "resident retired order differs from its journal payload")
                        if projection:
                            self.retired[client_id] = payload
                        for command_type, decision in decisions.items():
                            audit.restore_decision(client_id, command_type, decision)
            if (response.response_type is ExecutionResponseType.FILL_RECEIVED and response.fill_id not in fills
                    and response.fill_id not in known):
                owner = self._known_fill(response, before)
                if owner is not None:
                    known.add(response.fill_id)
                    if projection:
                        self.fills_of.setdefault(owner, set()).add(response.fill_id)
        return frozenset(known)

    def evict_retired(self, live, paper):
        """After the checkpoint COMMIT: physically drop every retired order everywhere.

        Returns the fill IDs the live dedup set must forget. The projection witness
        covers only the working set and cumulative chains, so it is unchanged.
        """
        if not self.physical:
            return frozenset()
        retired = sorted(self.retired)
        state, store, live_store, live_audit = self.recon, self.store, live["order_store"], live["audit_trail"]
        forgotten = set()
        for client_id in retired:
            order = store.get_by_client_id(client_id)
            _require(client_id not in self.working and order is not None and v3.retirable(order),
                     "eviction of a working or non-retirable order")
            forgotten |= self.fills_of.pop(client_id, set())
            if order.status is OrderStatus.REJECTED:  # stays while Risk can still count its timestamp
                self.rejected_resident[client_id] = order.updated_at_ms
            else:
                store.evict(client_id)
                if live_store.get_by_client_id(client_id) is not None:
                    live_store.evict(client_id)
            for response in state.generated_by_id.pop(client_id, ()):
                state.generated.pop(response.fill_id, None)
            for mapping in (state.responses_by_id, state.paper_by_id, state.fills_by_id):
                mapping.pop(client_id, None)
            state.maker_rejected.discard(client_id)
            state.unsettled.discard(client_id)
            self.settled.discard(client_id)
        cutoff = reject_cutoff(self.config, self.last_decision_ms)
        for client_id, rejected_at in list(self.rejected_resident.items()):
            if rejected_at < cutoff:
                store.evict(client_id)
                if live_store.get_by_client_id(client_id) is not None:
                    live_store.evict(client_id)
                del self.rejected_resident[client_id]
        _require(not forgotten & set(self.new_registry_ids), "eviction of a fill not yet reconciled")
        for fill_id in forgotten:
            del self.registry[fill_id]
        self.fills = self.fills - forgotten
        position = state.audit_offset  # entries the reconciliation already ingested
        self.audit.discard_before(position, retired)
        live_audit.discard_before(position, retired)
        resident = [client_id for client_id in retired if paper.get_order(client_id) is not None]
        paper.evict_settled(resident, responses_before=state.response_offset, makers_before=state.maker_offset)
        # Opportunities older than the previous checkpoint: one cycle of lag, whether or not diagnostics run.
        paper.discard_unmodeled_before(self.unmodeled_mark)
        self.unmodeled_mark = paper.unmodeled_count()
        self.retired.clear()
        self.evictions += len(retired)
        self.store.drain_changed_keys()
        return frozenset(forgotten)

    def checkpoint_state(self, cycle, live, feedback_sequence=None):
        """Advance the projection by one completed cycle and return the v3 state."""
        self._require_projection_unchanged()
        start, prepared, feedback = cycle
        symbol = self.accounting.symbol
        _prepared(prepared, symbol)
        _feedback(feedback)
        _require(self.last_final_time is None or feedback["final_time_ms"] >= self.last_final_time,
                 "observed Paper feedback clock regressed")
        audit = live["audit_trail"]
        count = self.audit.entry_count()
        if audit.append_only_intact:
            encoded = [codec.audit_payload(entry) for entry in audit.entries_from(count)]
        else:
            self._no_full_history()
            full = _state(live["order_store"], audit, live["accounting_state"], live["processed_fill_ids"],
                          live["risk_session"], live["id_generator"], live["local_time_guard"])["audit"]
            _require(full[:count] == [codec.audit_payload(entry) for entry in self.audit.entries()],
                     "committed audit prefix changed")
            encoded = full[count:]
        self.guard.accept(start["decision_processed_at_ms"])
        self.guard.accept(feedback_time(start, feedback))
        self.last_decision_ms = start["decision_processed_at_ms"]
        new_registry = {}
        commands, responses, action_times = _cycle_inputs(start, prepared, feedback, symbol)
        if self.physical:
            _require(type(feedback_sequence) is int, "v4 checkpoint requires the feedback record sequence")
            rehydrated = self.rehydrate(dict(order_store=self.store, audit_trail=self.audit, processed_fill_ids=self.fills),
                                        responses, feedback_sequence, projection=True)
            for fill_id in rehydrated:
                self.registry[fill_id] = ("REHYDRATED_FROM_JOURNAL", None)
            self.fills = self.fills | rehydrated
        for response in _fill_registry(((start, prepared, feedback),), self.session_id):
            identity = _identity(response, self.session_id)
            if response.fill_id in self.registry:
                stored = self.registry[response.fill_id][0]
                if stored == "REHYDRATED_FROM_JOURNAL":  # identity already checked against the index
                    _require(self._known_fill(response, feedback_sequence) is not None,
                             "incompatible global fill identity/ownership/payload")
                else:
                    _require(stored == identity, "incompatible global fill identity/ownership/payload")
            else:
                new_registry[response.fill_id] = (identity, response)
        touched, new_fills = set(), []

        def observe(entry, applied):
            touched.update(_touched_ids(entry))
            if applied is not None and getattr(applied, "applied_fill", None) is not None:
                new_fills.append(applied.applied_fill.fill_id)

        with localcontext(codec.arithmetic_context(self.genesis["configuration"]["decimal_context"])):
            self.fills, self.accounting = _project_audit(encoded, self.store, self.audit, self.generator, self.fills,
                self.accounting, self.fees, commands, responses, action_times, on_entry=observe)
        self.registry.update(new_registry)
        self.new_registry_ids.extend(sorted(new_registry))
        if self.physical:
            for fill_id, (_, response) in new_registry.items():
                self.fills_of.setdefault(response.client_order_id, set()).add(fill_id)
        expected = dict(self.genesis["initial_state"]["risk_session"], latch=prepared["risk"]["decision"]["next_latch"])
        _require(codec.session_payload(codec.session(expected, self.config)) == expected,
                 "Risk latch or original baseline mismatch")
        self.expected_session = expected
        _require(len(self.registry) == len(self.fills) and all(fill_id in self.fills for fill_id in new_registry),
                 "fill registry and OMS dedup disagree")
        _require(self.owners_equal(live, frozenset(touched)),
                 "snapshot owners/indices/accounting/IDs/clock disagree with frozen projection")
        records = []
        for client_id in sorted(key for key in touched if key in self.retired):
            payload = _order(self.store.get_by_client_id(client_id))
            if payload != self.retired[client_id]:
                records.append(v3.closed_record("REOPEN", payload))
        for client_id in sorted((self.settled & self.working) - touched):
            order = self.store.get_by_client_id(client_id)
            if v3.retirable(order):
                records.append(v3.closed_record("RETIRE", _order(order)))
        records.sort(key=lambda record: record["client_order_id"])
        try:
            v3.apply_closed_records(self.store, self.retired, records, touched)
            closed_chain = v3.chain_all(self.closed[1], v3.CLOSED_DOMAIN, records)
            audit_chain = v3.chain_all(self.audit_chain, v3.AUDIT_DOMAIN, encoded)
            for fill_id in new_fills:
                self.fill_chain = v3.chain(self.fill_chain, v3.FILLS_DOMAIN, v3.fill_record(fill_id))
        except v3.CheckpointV3Error as error:
            raise RecoveryStateError(str(error)) from error
        self.fill_count += len(new_fills)
        for record in records:
            (self.working.add if record["kind"] == "REOPEN" else self.working.discard)(record["client_order_id"])
        self.working |= {key for key in touched if key not in self.retired and key in self.store.orders_by_client_id}
        self.settled -= touched
        self.recon_touched |= touched
        state = dict(audit=dict(from_entry=count, to_entry=count + len(encoded), entries=encoded),
                     closed=dict(from_record=self.closed[0], to_record=self.closed[0] + len(records), records=records),
                     chains=dict(audit=audit_chain, closed=closed_chain))
        self.closed, self.audit_chain = (self.closed[0] + len(records), closed_chain), audit_chain
        self.last_final_time = feedback["final_time_ms"]
        self.cycles += 1
        self.store.drain_changed_keys()
        self.witness_sha256 = codec.digest(self._witness())
        state["owners_sha256"] = self.witness_sha256
        return state

    # -- reconciliation ------------------------------------------------------------------------------
    def _legacy_inspection(self, checkpoint_record, covered_sequence):
        self._no_full_history()
        snapshot = dict(owners=self._full_state(),
            fill_responses=[_response(self.registry[key][1]) for key in sorted(self.registry)],
            risk_config=codec.config_payload(self.config), last_confirmed_final_time_ms=self.last_final_time)
        if "place_arrival_policy" in self.genesis["configuration"]:
            snapshot["place_arrival_policy"] = self.genesis["configuration"]["place_arrival_policy"]
        text = _canonical_payload(snapshot)
        candidate = HistoricalCandidate(self.session_id, checkpoint_record.record_id, covered_sequence, text,
                                        hashlib.sha256(text.encode("utf-8")).hexdigest())
        return RecoveryInspection(candidate, checkpoint_record.record_id, covered_sequence, (), TailStatus.COMPLETE_HISTORY, ())

    def reconcile(self, paper, checkpoint_record, covered_sequence):
        """(global status, verified pending-cancel IDs) equal to the original
        reconcile_paper_state(full inspection, paper) on this verified state."""
        state = self.recon
        changed, intact = paper.reconciliation_changes()
        now = paper.current_time_ms
        if not intact or (state.last_now is not None and now < state.last_now) or not self.audit.append_only_intact:
            report = reconcile_paper_state(self._legacy_inspection(checkpoint_record, covered_sequence), paper)
            self.recon = _ReconciliationState()
            self.settled.clear()
            self.recon.full_fallbacks = state.full_fallbacks + 1
            self.recon.needs_rebuild = True
            return report.global_status, verified_pending_cancels(report), report.paper_execution_session_id
        if state.needs_rebuild:
            state.unsettled |= set(self.store.orders_by_client_id) | {o.client_order_id for o in paper.orders_snapshot()}
            self.new_registry_ids = sorted(self.registry)
            state.needs_rebuild = False
        dirty = set(changed) | self.recon_touched
        self.recon_touched = set()
        state.ingest(self, paper, dirty)
        events = paper.event_queue.pending_events()
        pending_ids, scheduled = set(), {}
        for event in events:
            if event.client_order_id is not None:
                pending_ids.add(event.client_order_id)
                if event.event_type in _CANCEL_EVENTS:
                    scheduled.setdefault(event.client_order_id, []).append(event)
        dirty |= pending_ids
        for client_id in dirty:
            self.settled.discard(client_id)
        active = state.unsettled | dirty
        complete, failed, paper_session = paper.execution_evidence_complete, paper.failed, paper.execution_session_id
        declared = PlaceArrivalPolicy(self.genesis["configuration"].get("place_arrival_policy",
                                                                       PlaceArrivalPolicy.HISTORICAL_REST.value))
        maker = declared is paper.place_arrival_policy is PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED
        cutoff = self.last_final_time
        checks = [_check("session", "SESSION_ID_MATCH" if self.session_id == paper_session
                         else "SESSION_BINDING_NOT_ATTESTED", self.session_id, paper_session,
                         unresolved=self.session_id != paper_session),
                  _check("coverage", "PAPER_ORDER_INVENTORY_COMPLETE", True, True),
                  _check("coverage", "PAPER_RESPONSE_RECORDING_COMPLETE", True, complete, unresolved=not complete)]
        if declared is not PlaceArrivalPolicy.HISTORICAL_REST or paper.place_arrival_policy is not PlaceArrivalPolicy.HISTORICAL_REST:
            checks.append(_check("configuration", "PLACE_ARRIVAL_POLICY", declared, paper.place_arrival_policy))
        times = [] if state.settled_bound is None else [state.settled_bound]
        if cutoff is not None:
            times.append(cutoff)
            checks.append(_check("clock", "CONFIRMED_FEEDBACK_CUTOFF", cutoff, cutoff))
        else:
            checks.append(EvidenceCheck("clock", ComparisonStatus.UNRESOLVED, "CONFIRMED_FEEDBACK_FINAL_TIME_NOT_IN_CANDIDATE"))
        checks.append(_check("failure", "PAPER_INVALIDATED" if failed else "PAPER_NOT_FAILED", False, failed, unresolved=failed))
        orders, responses, per_id = [], [], {}
        for client_id in sorted(active):
            historical = self.store.get_by_client_id(client_id)
            paper_order = paper.get_order(client_id)
            local = []
            ledger = state.fills_by_id.get(client_id, ())
            observations = [(value, False) for value in state.responses_by_id.get(client_id, ())
                            if value.response_type is not ExecutionResponseType.FILL_RECEIVED]
            observations += [(value, True) for value in ledger]
            response_comparisons = _compare_responses(state.paper_by_id.get(client_id, ()), observations, complete, local)
            if paper_order is not None and historical is None:
                local.append(_check("ownership", "PAPER_ORPHAN", None, client_id, unresolved=True))
            for response in state.paper_by_id.get(client_id, ()):
                local.append(_check("ownership", "GENERATED_RESPONSE_OWNER_PRESENT", True, paper_order is not None))
                local.append(_check("clock", "GENERATED_RESPONSE_NOT_AFTER_CLOCK", True, response.processed_at_ms <= now))
            comparison = None
            if historical is not None or paper_order is not None:
                comparison = _compare_order(client_id, historical, (), ledger, (), state.responses_by_id.get(client_id, ()),
                    paper_order, now, ledger, state.generated_by_id.get(client_id, ()), complete,
                    scheduled.get(client_id, ()), maker and client_id in state.maker_rejected)
                orders.append(comparison)
            responses.extend(response_comparisons)
            checks.extend(local)
            times.extend(state.times(client_id, historical))
            per_id[client_id] = (comparison, response_comparisons, local, historical, paper_order)
        lower = max(times) if times else None
        if lower is not None:
            checks.append(_check("clock", "EXCHANGE_CLOCK_LOWER_BOUND", True, now >= lower))
        else:
            checks.append(EvidenceCheck("clock", ComparisonStatus.UNRESOLVED, "EXCHANGE_CLOCK_BOUND_MISSING"))
        if cutoff is not None and now > cutoff:
            checks.append(_check("clock", "EXCHANGE_ADVANCED_AFTER_FEEDBACK", cutoff, now, unresolved=True))
        next_event = events[0] if events else None
        if next_event is not None and next_event.scheduled_at_ms < now:
            checks.append(_check("clock", "PENDING_EVENT_BEFORE_CLOCK", now, next_event.scheduled_at_ms))
        aggregate = (tuple(checks) + tuple(check for order in orders for check in order.checks)
                     + tuple(check for value in responses for check in value.checks))
        status = _status(aggregate)
        report = SimpleNamespace(global_status=status, checks=tuple(checks), paper_responses=tuple(responses),
                                 orders=tuple(orders), paper_execution_session_id=paper_session)
        state.last_report = report  # observation only: the verdict's evidence for this call
        pending = verified_pending_cancels(report)
        for client_id, (comparison, response_comparisons, local, historical, paper_order) in per_id.items():
            if (comparison is not None and comparison.status is ComparisonStatus.MATCH
                    and all(value.status is ComparisonStatus.MATCH for value in response_comparisons)
                    and all(check.status is ComparisonStatus.MATCH for check in local)
                    and historical is not None and v3.retirable(historical) and client_id not in pending_ids
                    and (paper_order.status in _TERMINAL_PAPER if paper_order is not None
                         else historical.status.value == "REJECTED")):
                state.settle(client_id, historical)
                self.settled.add(client_id)
            else:
                state.unsettled.add(client_id)
        state.last_now = now
        return status, pending, paper_session


class _ReconciliationState:
    """Per-client durable observations, Paper responses and fills, by client ID."""

    def __init__(self):
        self.audit_offset = self.response_offset = self.maker_offset = 0
        self.last_now = None
        self.unsettled, self.maker_rejected = set(), set()
        self.responses_by_id, self.fills_by_id, self.paper_by_id, self.generated_by_id = {}, {}, {}, {}
        self.generated = {}  # Paper-generated fill identities (global)
        self.settled_bound = None
        self.full_fallbacks = 0
        self.needs_rebuild = False

    def ingest(self, owners, paper, dirty):
        session = owners.session_id
        for entry in owners.audit.entries_from(self.audit_offset):
            if entry.execution_response is not None:
                response = entry.execution_response
                self.responses_by_id.setdefault(response.client_order_id, []).append(response)
            dirty.update(_touched_ids(entry))
        self.audit_offset = owners.audit.entry_count()
        for fill_id in owners.new_registry_ids:
            identity, response = owners.registry[fill_id]
            if fill_id in self.generated:
                _require(self.generated[fill_id] == identity, "incompatible global fill identity/ownership/payload")
            group = self.fills_by_id.setdefault(response.client_order_id, [])
            group.append(response)
            group.sort(key=lambda value: value.fill_id)
            dirty.add(response.client_order_id)
        owners.new_registry_ids = []
        for response in paper.execution_responses_from(self.response_offset):
            self.paper_by_id.setdefault(response.client_order_id, []).append(response)
            dirty.add(response.client_order_id)
            if response.response_type is ExecutionResponseType.FILL_RECEIVED:
                identity = _identity(response, session)
                if response.fill_id in self.generated:
                    _require(self.generated[response.fill_id] == identity, "incompatible global fill identity/ownership/payload")
                    continue
                if response.fill_id in owners.registry:
                    _require(owners.registry[response.fill_id][0] == identity, "incompatible global fill identity/ownership/payload")
                self.generated[response.fill_id] = identity
                group = self.generated_by_id.setdefault(response.client_order_id, [])
                group.append(response)
                group.sort(key=lambda value: value.fill_id)
        self.response_offset = paper.execution_response_count()
        for assessment in paper.maker_arrival_assessments_from(self.maker_offset):
            if assessment.rejected:
                self.maker_rejected.add(assessment.client_order_id)
            dirty.add(assessment.client_order_id)
        self.maker_offset = paper.maker_arrival_count()
        self.unsettled |= dirty

    def times(self, client_id, historical):
        values = []
        if historical is not None and historical.last_exchange_event_ms is not None:
            values.append(historical.last_exchange_event_ms)
        for response in self.fills_by_id.get(client_id, ()):
            values.append(response.processed_at_ms)
            if response.exchange_timestamp_ms is not None:
                values.append(response.exchange_timestamp_ms)
        return values

    def settle(self, client_id, historical):
        times = self.times(client_id, historical)
        if times:
            self.settled_bound = max(times + ([] if self.settled_bound is None else [self.settled_bound]))
        self.unsettled.discard(client_id)
