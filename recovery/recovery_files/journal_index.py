"""Long-run checkpoint v4 (D-LR-2/3): derived journal index, a pure function of each record.

The index is an accelerator, never an authority. Every row is derived from exactly
one journal record and written in that record's own transaction, so no durable state
exists with a record but without its rows. Rows are insert-only facts keyed by
(kind, key, sequence); a lookup reads the latest or earliest fact for a key. The
streaming replay recomputes each record's rows and compares them with the table;
any missing, extra or different row is an integrity failure (fail-closed, never
repaired). IDs are opaque keys: nothing assumes they are sequential.

Kinds:
  CYCLE     key=cycle_id                         (RECOVERY_CYCLE_STARTED)
  PLACE     key=client_order_id, value=decision  (OMS_PREPARED_BATCH, PLACE command)
  CANCEL    key=client_order_id, value=decision  (OMS_PREPARED_BATCH, CANCEL command)
  EXCHANGE  key=exchange_order_id, client        (PAPER_FEEDBACK_OBSERVED response with an exchange id)
  FILL      key=fill_id, client, value=identity  (PAPER_FEEDBACK_OBSERVED FILL_RECEIVED)
  RETIRE    key=client_order_id, value=payload   (v4 RECOVERY_STATE_CHECKPOINT closed record)
  REOPEN    key=client_order_id, value=payload   (v4 RECOVERY_STATE_CHECKPOINT closed record)
"""
import hashlib
import json

INDEX_TABLE = """CREATE TABLE journal_index (
    kind TEXT NOT NULL CHECK (kind IN ('CYCLE','PLACE','CANCEL','EXCHANGE','FILL','RETIRE','REOPEN')),
    key TEXT NOT NULL CHECK (typeof(key) = 'text' AND length(key) > 0),
    sequence INTEGER NOT NULL CHECK (typeof(sequence) = 'integer' AND sequence > 0),
    client_order_id TEXT,
    value TEXT,
    PRIMARY KEY (kind, key, sequence)
)"""
INDEX_BY_SEQUENCE = "CREATE INDEX journal_index_by_sequence ON journal_index(sequence)"
INDEXED_SCHEMA_VERSION = 2


def _sha256(value):
    return hashlib.sha256(json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def fill_identity_sha256(encoded_response, session_id):
    """Global fill identity exactly as state_bridge._fill_registry builds it."""
    identity = dict(encoded_response, session_id=session_id)
    identity.pop("processed_at_ms")
    return _sha256(identity)


def payload_sha256(order_payload):
    return _sha256(order_payload)


def rows_for(event_type, payload):
    """Index rows (kind, key, client_order_id, value) of one record, first occurrence per (kind, key)."""
    rows, seen = [], set()

    def add(kind, key, client=None, value=None):
        if (kind, key) not in seen:
            seen.add((kind, key))
            rows.append((kind, key, client, value))
    if type(payload) is not dict:
        return rows
    if event_type == "RECOVERY_CYCLE_STARTED":
        add("CYCLE", payload["cycle_id"])
    elif event_type == "OMS_PREPARED_BATCH":
        for command in payload["commands"]:
            client = command["order"]["client_order_id"]
            kind = "PLACE" if command["command_type"] == "PLACE" else "CANCEL"
            # Later commands of one batch supersede earlier ones for the same order.
            if (kind, client) in seen:
                rows[:] = [row for row in rows if (row[0], row[1]) != (kind, client)]
                seen.discard((kind, client))
            add(kind, client, client, payload["decision_id"])
    elif event_type == "PAPER_FEEDBACK_OBSERVED":
        for response in payload["execution_responses"]:
            if response.get("exchange_order_id") is not None:
                add("EXCHANGE", response["exchange_order_id"], response["client_order_id"])
            if response.get("response_type") == "FILL_RECEIVED":
                add("FILL", response["fill_id"], response["client_order_id"],
                    fill_identity_sha256(response, payload["session_id"]))
    elif event_type == "RECOVERY_STATE_CHECKPOINT" and payload.get("version") == 4:
        for record in payload["state"]["closed"]["records"]:
            add(record["kind"], record["client_order_id"], record["client_order_id"], payload_sha256(record["order"]))
    return rows
