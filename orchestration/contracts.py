"""Strict artifact contracts: canonical digests, exact key sets, create-exclusive durable writes.

Every orchestrator artifact is an envelope {schema, artifact_id, scope, created_at_utc, producer,
inputs, payload}. References are {path, sha256} of the bytes. Unknown fields, duplicate JSON
keys, NaN/Inf and missing references are refused; nothing defaults to PASS.
"""
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path

from recovery.recovery_files.supervised_trial import canonical_sha256

SCOPES = ("EXAMPLE_ONLY", "OFFLINE_FIXTURE", "PHYSICAL_FIXTURE", "PUBLIC_RESEARCH", "PUBLIC_SHADOW", "PUBLIC_PAPER")
ENVELOPE_KEYS = {"schema", "artifact_id", "scope", "created_at_utc", "producer", "inputs", "payload"}
PRODUCER_KEYS = {"code_sha", "source_manifest_ref", "config_ref", "runtime_ref"}
GATE_STATUSES = ("PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE")


class ContractError(ValueError):
    pass


def strict_loads(data):
    """JSON with duplicate keys and non-finite numbers refused."""
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ContractError("duplicate JSON key: " + key)
            value[key] = item
        return value

    def constant(name):
        raise ContractError("non-finite JSON number: " + name)
    try:
        return json.loads(data, object_pairs_hook=unique, parse_constant=constant)
    except (ValueError, TypeError) as error:
        if isinstance(error, ContractError):
            raise
        raise ContractError("invalid JSON: " + str(error)) from error


def dumps(value):
    """Canonical bytes (sorted keys, compact separators, no NaN): the convention of canonical_sha256."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def ref(path):
    path = Path(path).resolve()
    return dict(path=str(path), sha256=sha256_bytes(path.read_bytes()))


def check_ref(value, *, name="reference"):
    """Re-read a reference: exact keys, file present, same bytes. Returns the bytes."""
    exact_keys(value, {"path", "sha256"}, name)
    path = Path(value["path"])
    if not path.is_file():
        raise ContractError(f"{name} missing: {path}")
    data = path.read_bytes()
    if sha256_bytes(data) != value["sha256"]:
        raise ContractError(f"{name} bytes differ from their reference: {path}")
    return data


def load_ref(value, *, name="reference"):
    return strict_loads(check_ref(value, name=name))


def exact_keys(value, keys, name):
    if type(value) is not dict or set(value) != set(keys):
        raise ContractError(f"{name} must have exactly {sorted(keys)}")
    return value


def text(value, name):
    if type(value) is not str or not value.strip():
        raise ContractError(f"{name} must be non-empty text")
    return value


def positive_int(value, name, *, zero=False):
    if type(value) is not int or value < (0 if zero else 1):
        raise ContractError(f"{name} must be a {'non-negative' if zero else 'positive'} integer")
    return value


def finite_number(value, name, *, low=None, high=None):
    if type(value) not in (int, float) or value != value or value in (float("inf"), float("-inf")):
        raise ContractError(f"{name} must be a finite number")
    if (low is not None and value < low) or (high is not None and value > high):
        raise ContractError(f"{name} outside [{low}, {high}]")
    return value


def decimal_text(value, name, *, nonnegative=True):
    """Canonical Decimal strings for money; never floats or bool-as-int."""
    if type(value) is not str:
        raise ContractError(f"{name} must be a decimal string")
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ContractError(f"{name} is not a decimal") from error
    if not number.is_finite() or (nonnegative and number < 0):
        raise ContractError(f"{name} must be a finite{' non-negative' if nonnegative else ''} decimal")
    return number


def write_exclusive(path, value):
    """Create-exclusive, complete write, flush and fsync; returns the reference. Never overwrites."""
    path = Path(path)
    data = dumps(value)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return dict(path=str(path.resolve()), sha256=sha256_bytes(data))


def envelope(schema, artifact_id, scope, created_at_utc, producer, inputs, payload):
    value = dict(schema=schema, artifact_id=artifact_id, scope=scope, created_at_utc=created_at_utc,
                 producer=producer, inputs=list(inputs), payload=payload)
    validate_envelope(value, schema)
    return value


def validate_envelope(value, schema, *, payload_keys=None, scopes=SCOPES):
    exact_keys(value, ENVELOPE_KEYS, "artifact envelope")
    if value["schema"] != schema:
        raise ContractError(f"schema {value['schema']!r} is not {schema}")
    text(value["artifact_id"], "artifact_id")
    if value["scope"] not in scopes:
        raise ContractError("unknown or inadmissible scope: " + str(value["scope"]))
    text(value["created_at_utc"], "created_at_utc")
    producer = exact_keys(value["producer"], PRODUCER_KEYS, "producer")
    text(producer["code_sha"], "producer.code_sha")
    for name in ("source_manifest_ref", "config_ref", "runtime_ref"):
        if producer[name] is not None:
            exact_keys(producer[name], {"path", "sha256"}, "producer." + name)
    if type(value["inputs"]) is not list:
        raise ContractError("inputs must be a list of references")
    for item in value["inputs"]:
        exact_keys(item, {"path", "sha256"}, "input reference")
    if payload_keys is not None:
        exact_keys(value["payload"], payload_keys, schema + " payload")
    return value


def semantic_id(prefix, payload):
    """Deterministic identity of a semantic payload (no diagnostic timestamps inside)."""
    return f"{prefix}-{canonical_sha256(payload)[:32]}"


def source_manifest(root, relative_paths):
    """Digest of the exact source files a capability was qualified with (code compatibility)."""
    root = Path(root)
    # Line endings normalized: a Windows checkout (CRLF) and the committed blob (LF) are the same source.
    files = {rel: sha256_bytes((root / rel).read_bytes().replace(b"\r\n", b"\n")) for rel in sorted(relative_paths)}
    return dict(files=files, sha256=canonical_sha256(files))
