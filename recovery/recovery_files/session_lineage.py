"""Minimal append-only succession facts, under the existing domain lifetime lease.

Trusted local filesystem and serial lease owner, as in A.3. No ordering from
UUIDs/mtime, no caller-selected predecessor, migration, rollback or retry.
"""

from dataclasses import asdict
import json
import os

from recovery.recovery_files.durable_journal import JournalValidationError, _canonical_payload
from recovery.recovery_files.state_codec import digest


LINEAGE_FILE = ".session_lineage.jsonl"


class SessionLineageError(ValueError):
    """Missing, partial or ambiguous continuity; never permission to initialize."""


def _require(condition, message):
    if not condition:
        raise SessionLineageError(message)


def _link(genesis, predecessor):
    return dict(version=1, session_id=genesis.session_id, predecessor_id=predecessor,
                genesis_sha256=digest(asdict(genesis)))


def _encoded(links):
    return b"".join((_canonical_payload(link) + "\n").encode("utf-8") for link in links)


def verify_lineage(root, verified_sessions):
    """Return authoritative links and exact existing bytes, without mutations.

    All sessions must already pass the journal/clean-halt/exposure validators.
    With no index, only an empty domain or ONE legacy v1 certificate can be
    rooted. The latter is a singleton anchor, not an invented past chronology.
    New v2 clean certificates attest their specific recorded lineage row.
    """
    path = root / LINEAGE_FILE
    if not path.exists():
        _require(len(verified_sessions) <= 1, "multiple legacy sessions have no authoritative succession")
        if not verified_sessions:
            return (), None
        previous = next(iter(verified_sessions.values()))
        _require(previous["version"] == 1, "required session lineage is missing")
        return (_link(previous["genesis"], None),), None
    _require(path.is_file() and not path.is_symlink(), "invalid session lineage file")
    raw = path.read_bytes()
    _require(bool(raw) and raw.endswith(b"\n"), "empty or interrupted session lineage")
    try:
        links = tuple(json.loads(line.decode("utf-8")) for line in raw.splitlines())
        _require(_encoded(links) == raw, "noncanonical session lineage")
    except (ValueError, UnicodeError, TypeError, JournalValidationError) as error:
        raise SessionLineageError("invalid session lineage") from error
    seen, previous = set(), None
    for index, link in enumerate(links):
        _require(type(link) is dict and set(link) == {"version", "session_id", "predecessor_id", "genesis_sha256"}
                 and type(link["version"]) is int and link["version"] == 1, "invalid lineage record schema")
        identity = link["session_id"]
        _require(type(identity) is str and identity in verified_sessions and identity not in seen,
                 "duplicate or unverified lineage session")
        _require(link["predecessor_id"] == previous, "lineage fork, gap or order ambiguity")
        facts = verified_sessions[identity]
        _require(link == _link(facts["genesis"], previous), "lineage identity/genesis differs")
        if facts["version"] == 1:
            _require(index == 0, "legacy succession cannot be retroactively inferred")
        else:
            _require(facts["lineage_sha256"] == digest(link), "clean halt lineage witness differs")
        seen.add(identity)
        previous = identity
    _require(seen == set(verified_sessions), "lineage omits a domain session")
    return links, raw


def register_session(root, previous_links, expected_bytes, genesis):
    """Append and sync one new link, then independently confirm exact bytes.

    Caller retains the lease and has confirmed fresh genesis. No existing file
    is recreated if lost, no previous link is overwritten. A first file may
    include the single verified legacy anchor followed by this new session.
    Any incomplete/unacknowledged write leaves the new directory unresolved.
    """
    _require(genesis.session_id not in {link["session_id"] for link in previous_links}, "session identity reused")
    predecessor = previous_links[-1]["session_id"] if previous_links else None
    link = _link(genesis, predecessor)
    path = root / LINEAGE_FILE
    if expected_bytes is None:
        addition = _encoded((*previous_links, link))
        with path.open("xb") as output:
            output.write(addition)
            output.flush()
            os.fsync(output.fileno())
        confirmed = addition
    else:
        _require(expected_bytes == _encoded(previous_links), "verified lineage bytes differ")
        addition = _encoded((link,))
        with path.open("r+b") as output:
            _require(output.read() == expected_bytes, "lineage changed before registration")
            output.seek(0, os.SEEK_END)
            output.write(addition)
            output.flush()
            os.fsync(output.fileno())
        confirmed = expected_bytes + addition
    _require(path.read_bytes() == confirmed, "lineage write is not confirmed")
    return link
