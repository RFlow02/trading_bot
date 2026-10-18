"""Operator-supplied listing announcement snapshot: it can only ADD observation vetoes.

The repository has no announcement source; an operator may supply a reviewed JSON snapshot. A matching
announcement (delisting, ST, suspension) excludes the market from discovery. The absence of a match never
changes the listing status: UNKNOWN stays UNKNOWN, nothing becomes SAFE, and announcement coverage remains
UNKNOWN unless a future, approved contract says otherwise. No release, consent or session decision reads this.
"""
from datetime import datetime
import hashlib

SCHEMA = "STARK_LISTING_ANNOUNCEMENTS_V1"
KINDS = ("DELISTING", "ST", "SUSPENSION")
ENTRY_KEYS = {"market_id", "kind", "announced_utc", "effective_utc", "reference"}


def _utc(value, name):
    if type(value) is not str or not value.endswith("Z"):
        raise ValueError(name + " must be an ISO-8601 UTC timestamp ending in Z")
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as error:
        raise ValueError(name + " must be an ISO-8601 UTC timestamp") from error
    return value


def load(raw):
    """Strict parse of the snapshot bytes; returns (snapshot, sha256)."""
    from orchestration.contracts import strict_loads
    value = strict_loads(raw)
    if type(value) is not dict or set(value) != {"schema", "source", "retrieved_utc", "entries"}:
        raise ValueError("announcement snapshot must have exactly schema, source, retrieved_utc, entries")
    if value["schema"] != SCHEMA or type(value["source"]) is not str or not value["source"].strip():
        raise ValueError("unknown announcement schema or empty source")
    _utc(value["retrieved_utc"], "retrieved_utc")
    if type(value["entries"]) is not list:
        raise ValueError("entries must be a list")
    for entry in value["entries"]:
        if type(entry) is not dict or set(entry) != ENTRY_KEYS:
            raise ValueError("each entry must have exactly " + ", ".join(sorted(ENTRY_KEYS)))
        if type(entry["market_id"]) is not str or not entry["market_id"] or entry["kind"] not in KINDS:
            raise ValueError("entry market_id must be text and kind one of " + ", ".join(KINDS))
        _utc(entry["announced_utc"], "announced_utc")
        if entry["effective_utc"] is not None:
            _utc(entry["effective_utc"], "effective_utc")
        if type(entry["reference"]) is not str:
            raise ValueError("entry reference must be text")
    return value, hashlib.sha256(raw).hexdigest()


def apply(safe_markets, audit, snapshot, sha256):
    """Veto audited rows that match an announcement; return the remaining safe markets and the evidence."""
    by_id = {}
    for entry in snapshot["entries"]:
        by_id.setdefault(entry["market_id"], []).append(entry)
    vetoed = []
    for row in audit:
        matches = by_id.get(row["market_id"]) if type(row.get("market_id")) is str else None
        row["announcements"] = matches or []
        if matches and row["reason"] is None:
            row.update(stage="EXCLUDED", reason="ANNOUNCED_" + sorted(m["kind"] for m in matches)[0])
            vetoed.append(row["symbol"])
    remaining = {s: m for s, m in safe_markets.items() if s not in vetoed}
    evidence = dict(schema=SCHEMA, source=snapshot["source"], retrieved_utc=snapshot["retrieved_utc"],
                    sha256=sha256, entries=len(snapshot["entries"]), vetoed=sorted(vetoed),
                    effect="VETO_ONLY", announcement_coverage="UNKNOWN",
                    semantics="A missing announcement is not evidence of safety; listing status is unchanged.")
    return remaining, evidence
