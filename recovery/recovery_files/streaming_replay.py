"""Long-run D-LR-4: replay a journal from GENESIS without materializing its history.

The archive is read progressively (iter_checked, fetchmany) on a read-only connection.
Every record passes the same validation and the same history state machine as the
full replay (state_bridge._history, in its bounded-cursor mode); each completed cycle
is applied with the same frozen transitions (_project_audit, apply_closed_records),
and its v3 witness is checked at EVERY checkpoint (the full replay checks the last).

For a v4 (indexed) journal the replay owners retire orders physically exactly like
the live session, rehydrate a retired order from the index when a later cycle refers
to it, and the derived index is recomputed record by record and compared with the
table (a missing, extra or different row fails closed). A v3 journal is replayed the
same way without eviction: its owners keep every order, as v3 promises.

Memory: one window of records plus the replay owners (the working set for v4).
Time: O(history). For a v4 journal the same pass digests every verified record and
index row (D-LR-8 seal, journal_seal.py): a clean halt certifies it, so a successor
re-reads bytes instead of replaying again.

D-LR-9: StreamingVerifier is the same replay made resumable. A live v4 session can
advance it between cycles, on its own read-only connection and its own owners;
replay_journal is that verifier run in one call, with identical verdicts.
"""
from contextlib import closing
from dataclasses import dataclass
from decimal import localcontext
import json
from pathlib import Path
import sqlite3

from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.order_models import OrderStatus
from recovery.recovery_files import checkpoint_v3 as v3
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.bounded_state import load_retired, reject_cutoff
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalIntegrityError, fetch_record, index_lookup, index_rows_at, iter_checked_from,
    read_only_journal_uri, schema_version)
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.journal_index import INDEXED_SCHEMA_VERSIONS, fill_identity_sha256, rows_for
from recovery.recovery_files.journal_seal import SealDigest, record_row, seal_schema_for
from recovery.recovery_files.epoch_journal import TRANSITION, carry_orders
from recovery.recovery_files.evidence_segments import SEGMENT_SEALED
from recovery.recovery_files.state_bridge import (
    RecoveryIncompleteError, RecoveryStateError, _cycle_inputs, _fill_registry, _fresh_owners, _genesis, _history,
    _project_audit, _require, _touched_ids, cycle_identity_check, feedback_time)


class _Window:
    """Absolute-index view of GENESIS plus the records since the last scanned one."""

    def __init__(self, genesis):
        self.genesis, self.base, self.retained, self.count = genesis, 1, [], 1

    def __len__(self):
        return self.count

    def __bool__(self):
        return True

    def __iter__(self):
        raise TypeError("the streaming window is not iterable: history is never materialized")

    def __getitem__(self, index):
        if index < 0:
            index += self.count
        if index == 0:
            return self.genesis
        if not self.base <= index < self.count:
            raise IndexError("record not retained by the streaming window")
        return self.retained[index - self.base]

    def append(self, record):
        self.retained.append(record)
        self.count += 1

    def trim(self):
        if self.count > 1:
            self.base, self.retained = self.count - 1, self.retained[-1:]


@dataclass(frozen=True)
class StreamingReplay:
    """Independently replayed owners; the working set (v4) or every order (v3)."""
    session_id: str
    checkpoint_record: object
    checkpoint_version: int
    order_store: object
    audit_trail: object
    accounting_state: object
    processed_fill_ids: frozenset
    risk_session: object
    id_generator: object
    local_time_guard: object
    working: frozenset
    witness_sha256: str
    records: int
    cycles: int
    tail_records: tuple
    indexed: bool
    index_rows: int
    evictions: int
    max_resident_orders: int
    witness: dict | None = None  # canonical owner witness of the last checkpoint
    seal: dict | None = None     # v4 (D-LR-8): digest of every record and index row read
    control_tail: tuple = ()     # multi-epoch: verified barrier records after the last checkpoint
    clock: dict | None = None    # multi-epoch: final Clock cursor state (active epoch, chain, pending barrier)


class _ReplayOwners:
    def __init__(self, genesis, session_id, config, indexed, lookup, record_at):
        owners = _fresh_owners(genesis)
        self.genesis, self.session_id, self.config = genesis, session_id, config
        self.indexed, self.lookup, self.record_at = indexed, lookup, record_at
        self.store, self.audit, self.guard = owners["store"], owners["audit"], owners["guard"]
        self.generator, self.fees = owners["generator"], owners["fees"]
        self.accounting, self.fills = owners["accounting"], owners["fills"]
        self.registry = {}            # resident fill ID -> global identity digest
        self.fills_of = {}            # client ID -> resident fill IDs
        self.retired = {}             # client ID -> payload (v3: every retired order; v4: this cycle only)
        self.retired_resident = {}  # v4 D-LR-5: retired REJECTED orders kept while inside the reject window
        self.fill_chain, self.fill_count = v3.EMPTY_CHAIN, 0
        self.expected_session = genesis["initial_state"]["risk_session"]
        self.evictions = self.max_resident = 0
        self.witness_sha256 = self.witness = None

    def _rehydrate(self, responses, before):
        seen = set()
        for response in responses:
            client_id = response.client_order_id
            if client_id not in seen:
                seen.add(client_id)
                order = self.store.get_by_client_id(client_id)
                if order is None or client_id in self.retired_resident:
                    loaded = load_retired(self.lookup, self.record_at, client_id, before)
                    if loaded is not None:
                        payload, restored, decisions = loaded
                        if order is None:
                            self.store.add(restored)
                        else:
                            _require(v3._order(order) == payload, "resident retired order differs from its journal payload")
                        self.retired[client_id] = payload
                        self.retired_resident.pop(client_id, None)
                        for command_type, decision in decisions.items():
                            self.audit.restore_decision(client_id, command_type, decision)
            if (response.response_type is ExecutionResponseType.FILL_RECEIVED and response.fill_id not in self.fills):
                row = self.lookup("FILL", response.fill_id, latest=False, before=before)
                if row is not None:
                    self.fills = self.fills | {response.fill_id}
                    self.registry[response.fill_id] = row[2]
                    self.fills_of.setdefault(row[1], set()).add(response.fill_id)

    def apply(self, cycle, state, feedback_sequence):
        start, batch, feedback = cycle
        self.guard.accept(start["decision_processed_at_ms"])
        self.guard.accept(feedback_time(start, feedback))
        commands, responses, action_times = _cycle_inputs(start, batch, feedback, self.accounting.symbol)
        if self.indexed:
            self._rehydrate(responses, feedback_sequence)
        for response in _fill_registry((cycle,), self.session_id):
            identity = fill_identity_sha256(_response(response), self.session_id)
            if response.fill_id in self.registry:
                _require(self.registry[response.fill_id] == identity, "incompatible global fill identity/ownership/payload")
            else:
                self.registry[response.fill_id] = identity
        touched, new_fills = set(), []

        def observe(entry, applied):
            touched.update(_touched_ids(entry))
            if applied is not None and getattr(applied, "applied_fill", None) is not None:
                new_fills.append((applied.applied_fill.fill_id, applied.order.client_order_id))
        records = state["closed"]["records"]
        with localcontext(codec.arithmetic_context(self.genesis["configuration"]["decimal_context"])):
            self.fills, self.accounting = _project_audit(state["audit"]["entries"], self.store, self.audit, self.generator,
                self.fills, self.accounting, self.fees, commands, responses, action_times, on_entry=observe)
            try:
                v3.apply_closed_records(self.store, self.retired, records, touched)
                for fill_id, client_id in new_fills:
                    self.fill_chain = v3.chain(self.fill_chain, v3.FILLS_DOMAIN, v3.fill_record(fill_id))
                    self.fills_of.setdefault(client_id, set()).add(fill_id)
            except v3.CheckpointV3Error as error:
                raise RecoveryStateError(str(error)) from error
        self.fill_count += len(new_fills)
        _require(set(self.registry) == set(self.fills), "fill registry and OMS dedup disagree")
        self.expected_session = dict(self.genesis["initial_state"]["risk_session"], latch=batch["risk"]["decision"]["next_latch"])
        _require(codec.session_payload(codec.session(self.expected_session, self.config)) == self.expected_session,
                 "Risk latch or original baseline mismatch")
        working = set(self.store.orders_by_client_id) - set(self.retired) - set(self.retired_resident)
        orders, index = v3.working_set_view(self.store, working)
        chains = state["chains"]
        witness = v3.owners_witness(orders=orders, exchange_index=index, accounting=codec.accounting_payload(self.accounting),
            risk_session=self.expected_session,
            id_generator=dict(prefix=self.generator.prefix, next_sequence=self.generator.next_sequence),
            last_local_ms=self.guard.last_local_ms, audit=(state["audit"]["to_entry"], chains["audit"]),
            closed=(state["closed"]["to_record"], chains["closed"]), fills=(self.fill_count, self.fill_chain))
        self.witness_sha256, self.witness = codec.digest(witness), witness
        _require(self.witness_sha256 == state["owners_sha256"],
                 "snapshot owners/indices/accounting/IDs/clock disagree with frozen projection")
        self.max_resident = max(self.max_resident, len(self.store.orders_by_client_id))
        if self.indexed:
            self._evict(start["decision_processed_at_ms"])
        return frozenset(working)

    def _evict(self, decision_ms):
        retired, forgotten = sorted(self.retired), set()
        for client_id in retired:
            order = self.store.get_by_client_id(client_id)
            if order.status is OrderStatus.REJECTED:
                self.retired_resident[client_id] = order.updated_at_ms
            else:
                self.store.evict(client_id)
            forgotten |= self.fills_of.pop(client_id, set())
        cutoff = reject_cutoff(self.config, decision_ms)  # D-LR-5, exactly as the live session
        for client_id, rejected_at in list(self.retired_resident.items()):
            if rejected_at < cutoff:
                self.store.evict(client_id)
                del self.retired_resident[client_id]
        for fill_id in forgotten:
            del self.registry[fill_id]
        self.fills = self.fills - forgotten
        self.audit.discard_before(self.audit.entry_count(), retired)
        self.store.drain_changed_keys()
        self.evictions += len(retired)
        self.retired.clear()


def _evidence_errors(method):
    """Every verifier step maps malformed evidence to RecoveryStateError, as the one-shot replay did."""
    def checked(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except RecoveryStateError:
            self.close()
            raise
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error) as error:
            self.close()
            raise RecoveryStateError("invalid restoration evidence") from error
        except BaseException:
            self.close()  # e.g. JournalIntegrityError: never keep the read-only connection after a failure
            raise
    return checked


class StreamingVerifier:
    """replay_journal made resumable (D-LR-9): same validation, history, owners, index check and seal.

    advance() verifies the records committed since the previous call, in sequence order,
    on a private read-only connection; checkpoints are applied as they are reached and
    the records after the last one stay pending. finish() closes the verification exactly
    as the one-shot replay ends. Independent of any live owner: it reads committed bytes.
    """

    @_evidence_errors
    def __init__(self, journal_path, verified_config, *, verified_genesis, batch=256):
        path = Path(journal_path)
        self.connection = None
        if not path.is_file():
            raise RecoveryIncompleteError("journal is absent")
        self.connection = connection = sqlite3.connect(read_only_journal_uri(path), uri=True)
        self.config, self.reference, self.batch = verified_config, verified_genesis, batch
        DurableJournal._check_schema(connection)
        if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise JournalIntegrityError("SQLite integrity check failed")
        self.indexed = indexed = schema_version(connection) in INDEXED_SCHEMA_VERSIONS

        def lookup(kind, key, latest=True, before=None):
            return index_lookup(connection, kind, key, latest=latest, before=before)
        first = next(iter_checked_from(connection, 0, batch=1, limit=1), None)
        _require(first is not None, "journal is empty")
        self.window = _Window(first)
        genesis = _genesis(self.window, verified_genesis, verified_config)
        self.cursor = {"cycle_unique": cycle_identity_check(lookup)} if indexed else {}

        def epoch_records(index):
            row = connection.execute("SELECT sequence FROM journal_records WHERE record_id=?",
                (f"{verified_genesis.session_id}:epoch:{index}",)).fetchone()
            _require(row is not None, "historical epoch record is absent")
            return fetch_record(connection, row[0]), fetch_record(connection, row[0] + 1)
        self.cursor["epoch_lookup"] = epoch_records

        def command_records(kind, client, before):
            row = index_lookup(connection, kind, client, before=before)
            if row is None:
                return None
            return (json.loads(fetch_record(connection, row[0] - 1).payload_json),
                    json.loads(fetch_record(connection, row[0]).payload_json))
        self.cursor["command_lookup"] = command_records
        self.owners = _ReplayOwners(genesis, verified_genesis.session_id, verified_config, indexed, lookup,
                                    lambda sequence: fetch_record(connection, sequence))
        self.index_rows = 0
        self.seal = SealDigest(seal_schema_for(schema_version(connection))) if indexed else None
        if indexed:
            _require(index_rows_at(connection, first.sequence) == [], "derived index differs from its record")
            self.seal.record(record_row(first))
        self.last_checkpoint = self.version = self.working = None
        self.cycles = self.records = 1
        self.last_sequence = first.sequence
        self.pending = []

    @_evidence_errors
    def advance(self, max_records=None):
        """Verify up to max_records newly committed records (all of them by default); returns how many."""
        _require(self.connection is not None, "verifier is closed")
        processed = 0
        for record in iter_checked_from(self.connection, self.last_sequence, batch=self.batch, limit=max_records):
            processed += 1
            self.records += 1
            self.last_sequence = record.sequence
            self.window.append(record)
            self.pending.append(record)
            if self.indexed:
                expected = sorted(rows_for(record.event_type, json.loads(record.payload_json)))
                _require(index_rows_at(self.connection, record.sequence) == expected, "derived index differs from its record")
                self.index_rows += len(expected)
                self.seal.record(record_row(record))
                self.seal.index(record.sequence, expected)
            if record.event_type == TRANSITION:
                # D-MEC-5: the carried orders must be exactly the replay's own active orders at the barrier.
                carried = json.loads(record.payload_json).get("carry", {}).get("orders")
                _require(self.last_checkpoint is not None
                         and carried == carry_orders(self.owners.store, self.owners.accounting.symbol),
                         "barrier carry manifest differs from the replayed working set")
            if record.event_type != "RECOVERY_STATE_CHECKPOINT":
                continue
            _, completed, checkpoints, _ = _history(self.window, self.reference, self.config, _cursor=self.cursor,
                                                    _bounded=True)
            checkpoint, payload = checkpoints[-1]
            _require(checkpoint == record and payload["version"] in (3, 4), "streaming replay requires v3 or v4 checkpoints")
            _require(self.indexed == (payload["version"] == 4), "v4 checkpoints require the indexed journal schema")
            self.working = self.owners.apply(completed[-1], payload["state"], record.sequence - 1)
            self.last_checkpoint, self.version, self.cycles = record, payload["version"], self.cycles + 1
            self.pending = []
            self.window.trim()
        return processed

    @_evidence_errors
    def finish(self, *, allow_incomplete=False, integrity=False):
        """End of the verification, as replay_journal ends; the verifier is closed afterwards."""
        connection = self.connection
        _require(connection is not None, "verifier is closed")
        try:
            if integrity and connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise JournalIntegrityError("SQLite integrity check failed")
            tail, control_tail = tuple(self.pending), ()
            if tail:
                _, _, _, stage = _history(self.window, self.reference, self.config, _cursor=self.cursor, _bounded=True,
                                          allow_incomplete=True)
                if stage == "START" and all(record.event_type in (TRANSITION, SEGMENT_SEALED) for record in tail):
                    # A verified barrier or evidence-segment seal between cycles, not an unresolved cycle.
                    tail, control_tail = (), tail
                elif not allow_incomplete:
                    raise RecoveryIncompleteError("unresolved journal tail")
            if self.indexed:
                _require(connection.execute("SELECT COUNT(*) FROM journal_index").fetchone()[0] == self.index_rows,
                         "derived index has rows no record justifies")
            if self.last_checkpoint is None:
                raise RecoveryIncompleteError("no completed checkpoint; not an empty restored session")
            owners = self.owners
            return StreamingReplay(self.reference.session_id, self.last_checkpoint, self.version, owners.store,
                owners.audit, owners.accounting, owners.fills, codec.session(owners.expected_session, self.config),
                owners.generator, owners.guard, self.working, owners.witness_sha256, self.records, self.cycles - 1, tail,
                self.indexed, self.index_rows, owners.evictions, owners.max_resident, owners.witness,
                None if self.seal is None else self.seal.seal(), control_tail,
                self.cursor["clock"].state() if self.cursor.get("clock") is not None else None)
        finally:
            self.close()

    def close(self):
        connection, self.connection = getattr(self, "connection", None), None
        if connection is not None:
            connection.close()


def replay_journal(journal_path, verified_config, *, verified_genesis, batch=256, allow_incomplete=False):
    """Bounded, independent replay of one journal; the same verdicts as the full replay.

    Returns StreamingReplay at the last complete checkpoint. An unresolved tail raises
    RecoveryIncompleteError unless allow_incomplete (its records are then reported).
    """
    verifier = StreamingVerifier(journal_path, verified_config, verified_genesis=verified_genesis, batch=batch)
    try:
        verifier.advance()
        return verifier.finish(allow_incomplete=allow_incomplete)
    finally:
        verifier.close()
