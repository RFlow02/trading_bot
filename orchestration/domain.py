"""The orchestrator's persistent domain: identity, control lease, hash-chained lifecycle, start intents.

Layout (one canonical domain; every managed launch uses it, nothing creates a second one to
escape history):

    <root>/DOMAIN.json              immutable identity and succession policy (operator init)
    <root>/control/                 control lease, events.ndjson, start-intents/, results/, artifacts/,
                                    consent-inbox/ (operator deposits consents; never written here)
    <root>/recovery/                the RecoveryCoordinator's stable domain (native lease and lineage)
    <root>/evidence/<launch-key>/   one new runner output per launch

The events log is the control plane's only state authority: canonical rows with sequence and
previous digest, appended with flush+fsync by the single lease holder. A gap, fork, truncation
or illegal arc refuses to load (quarantine), never repaired. A start intent is written
(create-exclusive, fsync) before any child is spawned; an intent without a terminal result at
boot means a possible effect, hence QUARANTINED: no automatic restart, ever.
"""
from datetime import datetime, timezone
import os
from pathlib import Path

from orchestration.contracts import (ContractError, canonical_sha256, dumps, exact_keys, strict_loads, text,
                                     write_exclusive)
from recovery.recovery_files.session_ownership import SessionLease, SessionOwnershipError

DOMAIN_SCHEMA = "STARK_ORCHESTRATOR_DOMAIN_V1"
EVENT_SCHEMA = "STARK_SESSION_LIFECYCLE_V1"
SUCCESSION_POLICIES = ("STRICT_SAME_SYMBOL",)  # FLAT_USDT / INVENTORY_CARRY: prepared, not approved
DOMAIN_KEYS = {"schema", "domain_id", "created_at_utc", "succession_policy", "consent_registry"}
EVENT_KEYS = {"schema", "sequence", "previous_sha256", "domain_id", "campaign_id", "kind", "from_state", "to_state",
              "launch_key", "native_session_id", "utc", "reason_codes", "refs"}
GENESIS_DIGEST = "0" * 64
STATES = ("BOOT_SAFE", "IDLE", "EVALUATING", "NO_SESSION", "PLANNING", "WAIT_AUTHORIZATION", "PREFLIGHT", "LAUNCHED",
          "VERIFYING", "RECONCILING", "COOLDOWN", "QUARANTINED", "BLOCKED_INVENTORY", "STOPPED")
TRANSITIONS = {
    None: {"BOOT_SAFE"},
    "BOOT_SAFE": {"IDLE", "QUARANTINED", "BLOCKED_INVENTORY", "STOPPED"},
    "IDLE": {"EVALUATING", "STOPPED"},
    "EVALUATING": {"NO_SESSION", "PLANNING", "STOPPED"},
    "PLANNING": {"WAIT_AUTHORIZATION", "PREFLIGHT", "NO_SESSION", "STOPPED"},
    "WAIT_AUTHORIZATION": {"PREFLIGHT", "NO_SESSION", "STOPPED"},
    "PREFLIGHT": {"LAUNCHED", "NO_SESSION", "STOPPED"},
    "LAUNCHED": {"VERIFYING", "QUARANTINED"},
    "VERIFYING": {"RECONCILING", "QUARANTINED"},
    "RECONCILING": {"COOLDOWN", "BLOCKED_INVENTORY", "QUARANTINED"},
    "NO_SESSION": {"COOLDOWN", "STOPPED"},
    "COOLDOWN": {"IDLE", "STOPPED"},
    "QUARANTINED": {"STOPPED"},
    "BLOCKED_INVENTORY": {"STOPPED"},
    "STOPPED": {"BOOT_SAFE"},  # a new campaign: boot re-reads the domain and stops again if blocked
}
TERMINAL_HOLDS = ("QUARANTINED", "BLOCKED_INVENTORY")


class DomainError(ContractError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def create_domain(root, domain_id, *, consent_registry=None, created_at_utc=None):
    """Operator initialization, once: the root must not exist or be empty."""
    root = Path(root).resolve()
    if root.exists() and any(root.iterdir()):
        raise DomainError("domain root exists and is not empty")
    if consent_registry is not None:
        consent_registry = str(Path(consent_registry).resolve())
    value = dict(schema=DOMAIN_SCHEMA, domain_id=text(domain_id, "domain_id"),
                 created_at_utc=created_at_utc or utc_now(), succession_policy="STRICT_SAME_SYMBOL",
                 consent_registry=consent_registry)
    for name in ("control/start-intents", "control/results", "control/artifacts", "control/consent-inbox",
                 "recovery", "evidence"):
        (root / name).mkdir(parents=True, exist_ok=False)
    write_exclusive(root / "DOMAIN.json", value)
    return root


class Domain:
    """The single control-lease holder of one domain; open() verifies identity and the whole log."""

    def __init__(self, root, lease, identity, events):
        self.root, self._lease, self.identity = root, lease, identity
        self.last, self.counters = None, dict(events=0)
        self._tail = GENESIS_DIGEST
        for event in events:
            self._observe(event)

    @classmethod
    def open(cls, root):
        root = Path(root).resolve()
        if root.is_symlink() or not (root / "DOMAIN.json").is_file():
            raise DomainError("not an initialized orchestrator domain")
        identity = strict_loads((root / "DOMAIN.json").read_bytes())
        exact_keys(identity, DOMAIN_KEYS, "DOMAIN.json")
        if identity["schema"] != DOMAIN_SCHEMA or identity["succession_policy"] not in SUCCESSION_POLICIES:
            raise DomainError("unknown domain schema or succession policy")
        for name in ("control", "recovery", "evidence", "control/start-intents", "control/results"):
            path = root / name
            if path.is_symlink() or not path.is_dir():
                raise DomainError("domain layout altered: " + name)
        try:
            lease = SessionLease(root / "control" / "lease")
        except SessionOwnershipError as error:
            raise DomainError("domain control is held by another orchestrator") from error
        try:
            return cls(root, lease, identity, _read_events(root / "control" / "events.ndjson", identity["domain_id"]))
        except BaseException:
            lease.close()
            raise

    def close(self):
        self._lease.close()

    @property
    def recovery_root(self):
        return self.root / "recovery"

    @property
    def state(self):
        return None if self.last is None else self.last["to_state"]

    def _observe(self, event):
        self.last, self._tail = event, event_digest(event)
        counters = self.counters
        counters["events"] += 1
        if event["kind"] == "LAUNCH_INTENT_WRITTEN":
            counters["launches"] = counters.get("launches", 0) + 1
        if event["kind"] == "CAMPAIGN_START":
            counters["campaigns"] = counters.get("campaigns", 0) + 1
        for ref in event["refs"]:
            if ref.get("role") == "qualification_trial":
                counters.setdefault("trials", {})[ref["trial_id"]] = counters.get("trials", {}).get(ref["trial_id"], 0) + 1

    def transition(self, kind, to_state, *, campaign_id, reason_codes=(), refs=(), launch_key=None,
                   native_session_id=None, utc=None):
        """Append one legal arc (single writer, fsync). Illegal arcs are refused, not logged."""
        self._lease.require_owned()
        from_state = self.state
        if to_state not in STATES or to_state not in TRANSITIONS[from_state]:
            raise DomainError(f"illegal lifecycle arc {from_state} -> {to_state}")
        event = dict(schema=EVENT_SCHEMA, sequence=self.counters["events"] + 1, previous_sha256=self._tail,
                     domain_id=self.identity["domain_id"], campaign_id=campaign_id, kind=text(kind, "kind"),
                     from_state=from_state, to_state=to_state, launch_key=launch_key,
                     native_session_id=native_session_id, utc=utc or utc_now(),
                     reason_codes=list(reason_codes), refs=list(refs))
        path = self.root / "control" / "events.ndjson"
        with path.open("ab") as stream:
            stream.write(dumps(event))
            stream.flush()
            os.fsync(stream.fileno())
        self._observe(event)
        return event

    def intent_path(self, launch_key):
        return self.root / "control" / "start-intents" / f"{launch_key}.json"

    def result_path(self, launch_key):
        return self.root / "control" / "results" / f"{launch_key}.json"

    def write_intent(self, launch_key, payload):
        self._lease.require_owned()
        try:
            return write_exclusive(self.intent_path(launch_key), payload)
        except FileExistsError as error:
            raise DomainError("LAUNCH_KEY_ALREADY_USED: a second start is refused") from error

    def write_result(self, launch_key, payload):
        self._lease.require_owned()
        return write_exclusive(self.result_path(launch_key), payload)

    def unresolved_intents(self):
        """Start intents without a terminal result: possible effects of unknown outcome."""
        intents = sorted(p.stem for p in (self.root / "control" / "start-intents").glob("*.json"))
        return [key for key in intents if not self.result_path(key).is_file()]

    def artifact(self, name, value):
        self._lease.require_owned()
        return write_exclusive(self.root / "control" / "artifacts" / name, value)

    def altered_artifacts(self):
        """Every artifact referenced by path and sha256 in the log, re-read: altered or missing ones."""
        from orchestration.contracts import sha256_bytes
        altered = []
        for event in _read_events(self.root / "control" / "events.ndjson", self.identity["domain_id"]):
            for ref in event["refs"]:
                if "path" in ref and "sha256" in ref:
                    path = Path(ref["path"])
                    if not path.is_file() or sha256_bytes(path.read_bytes()) != ref["sha256"]:
                        altered.append(ref["path"])
        return altered

    def consent_for(self, plan_sha256):
        """The operator-deposited consent file for this exact plan, or None. Never created or verified here:
        the runner verifies and spends it natively."""
        path = self.root / "control" / "consent-inbox" / f"{plan_sha256}.json"
        return path if path.is_file() and not path.is_symlink() else None


def event_digest(event):
    return canonical_sha256(event)


def _read_events(path, domain_id):
    """Stream and verify the whole chain; any defect refuses the domain (operator review, never repaired)."""
    if not path.exists():
        return
    previous, state = GENESIS_DIGEST, None
    with path.open("rb") as stream:
        for number, line in enumerate(stream, start=1):
            if not line.endswith(b"\n"):
                raise DomainError(f"lifecycle log truncated at row {number}")
            event = strict_loads(line)
            exact_keys(event, EVENT_KEYS, "lifecycle event")
            if (event["schema"] != EVENT_SCHEMA or event["sequence"] != number or event["previous_sha256"] != previous
                    or event["domain_id"] != domain_id or event["from_state"] != state
                    or event["to_state"] not in TRANSITIONS.get(state, ())):
                raise DomainError(f"lifecycle log chain broken at row {number}")
            if dumps(event) != line:
                raise DomainError(f"lifecycle log row {number} is not canonical")
            previous, state = event_digest(event), event["to_state"]
            yield event  # streamed: the log is never held in memory
