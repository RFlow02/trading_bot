"""Canonical artifact digest; exact Recovery convention, without newline."""
import hashlib
import json

def canonical_sha256(value):
    return hashlib.sha256(json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

