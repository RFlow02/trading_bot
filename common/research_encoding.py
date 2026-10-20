"""Canonical Research JSON bytes. No recorder, exchange, or execution dependency."""
import hashlib
import json

def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode('utf-8')

def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()
