"""Opt-in multi-epoch Clock (STARK_MULTI_EPOCH_CLOCK_V1): one fixed session-local time, renewed exchange epochs.

D-MEC-1. The legacy ClockQualification/CycleClock/TimedProfile are untouched. A
multi-epoch session keeps ONE local time for its whole life: the original anchor A0
of Q0 and the declared local jitter/drift, with a finite horizon. Only the exchange
authority is renewed, Q0 -> Q1 -> ..., each Qk being a native ClockQualification as
acquired (own sample, own selection anchor, own expiry, the same assumptions).

  local(o) = floor((A0.wall_ns + o.monotonic_before_ns - A0.monotonic_before_ns) / 1e6)

An EpochQualification is the read view one cycle uses: local time and local
anomalies from A0, exchange intervals and expiry from Qk. With Q0 alone it equals
Q0 exactly (same anchor, formulas and bounds). Nothing here installs an epoch: the
owning session changes authority only through its durable barrier (D-MEC-4).

D-MEC-2 identities are canonical JSON hashes with distinct domain separators; they
are not signatures and do not replace trusted persistent provenance.
"""
from dataclasses import asdict, dataclass
import hashlib
import json

from integration.integration_files.causal_clock import ClockQualification, NS_PER_MS, _CycleClockCore
from integration.integration_files.clock_discipline import local_anomalies
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from replay.replay_files.raw_market_models import ClockSample

CLOCK_CONTRACT = "STARK_MULTI_EPOCH_CLOCK_V1"
ROOT_DOMAIN = "STARK/CLOCK/ROOT/V1"
EPOCH_DOMAIN = "STARK/CLOCK/EPOCH/V1"
CHAIN_DOMAIN = "STARK/CLOCK/CHAIN/V1"
MANIFEST_DOMAIN = "STARK/CLOCK/MANIFEST/V1"


def _integer(value, name, *, positive=False):
    if type(value) is not int or value < (1 if positive else 0):
        raise ValueError(f"{name} must be an explicit {'positive' if positive else 'non-negative'} integer")


def canonical(value):
    """Canonical JSON bytes: sorted keys, compact separators, no NaN/Infinity, UTF-8."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False).encode("utf-8")


def domain_hash(domain, *parts):
    """SHA256 of a domain separator and length-prefixed canonical parts (no ambiguous concatenation)."""
    digest = hashlib.sha256(domain.encode("ascii") + b"\x00")
    for part in parts:
        data = canonical(part)
        digest.update(len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


def is_digest(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def observation_payload(observation):
    return dict(wall_ns=observation.wall_ns, monotonic_before_ns=observation.monotonic_before_ns,
                monotonic_after_ns=observation.monotonic_after_ns)


def qualification_payload(q):
    """Every field of a ClockQualification (sample and anchor integral), as plain JSON data."""
    return dict(sample=asdict(q.sample), anchor=observation_payload(q.anchor), expires_monotonic_ns=q.expires_monotonic_ns,
                quantization_ms=q.quantization_ms, server_event_skew_ms=q.server_event_skew_ms, drift_ppm=q.drift_ppm,
                wall_monotonic_tolerance_ns=q.wall_monotonic_tolerance_ns, qualification_ref=q.qualification_ref,
                local_drift_ppm=q.local_drift_ppm)


def qualification_from_payload(value):
    if type(value) is not dict or set(value) != {"sample", "anchor", "expires_monotonic_ns", "quantization_ms",
            "server_event_skew_ms", "drift_ppm", "wall_monotonic_tolerance_ns", "qualification_ref", "local_drift_ppm"}:
        raise ValueError("invalid Clock qualification descriptor")
    q = ClockQualification(ClockSample(**value["sample"]), ReceiveClock(**value["anchor"]), value["expires_monotonic_ns"],
        value["quantization_ms"], value["server_event_skew_ms"], value["drift_ppm"], value["wall_monotonic_tolerance_ns"],
        value["qualification_ref"], value["local_drift_ppm"])
    if qualification_payload(q) != value:
        raise ValueError("noncanonical Clock qualification descriptor")
    return q


@dataclass(frozen=True)
class SessionLocalClock:
    """The one local time of a multi-epoch session: A0 and the declared local model, finite."""

    anchor: ReceiveClock
    wall_monotonic_tolerance_ns: int
    local_drift_ppm: int
    horizon_monotonic_ns: int

    def __post_init__(self):
        if type(self.anchor) is not ReceiveClock:
            raise ValueError("original anchor A0 is required")
        self.anchor.__post_init__()
        _integer(self.wall_monotonic_tolerance_ns, "wall/monotonic tolerance")
        _integer(self.local_drift_ppm, "local drift")
        _integer(self.horizon_monotonic_ns, "local horizon")
        if not self.local_drift_ppm < NS_PER_MS:
            raise ValueError("explicit local drift bound must be below one million ppm")
        if self.horizon_monotonic_ns < self.anchor.monotonic_after_ns:
            raise ValueError("local horizon precedes the anchor")

    def local_ms(self, observation):
        if type(observation) is not ReceiveClock:
            raise ValueError("local time requires an original ReceiveClock")
        if observation.monotonic_before_ns < self.anchor.monotonic_after_ns:
            raise ValueError("observation precedes the fixed local anchor")
        if observation.monotonic_after_ns > self.horizon_monotonic_ns:
            raise ValueError("observation is beyond the finite session-local horizon")
        return (self.anchor.wall_ns + observation.monotonic_before_ns - self.anchor.monotonic_before_ns) // NS_PER_MS

    def local_anomalies(self, previous, current):
        return local_anomalies(previous, current, jitter_ns=self.wall_monotonic_tolerance_ns, drift_ppm=self.local_drift_ppm)

    def descriptor(self):
        return dict(anchor=observation_payload(self.anchor), wall_monotonic_tolerance_ns=self.wall_monotonic_tolerance_ns,
                    local_drift_ppm=self.local_drift_ppm, horizon_monotonic_ns=self.horizon_monotonic_ns)

    @classmethod
    def from_descriptor(cls, value):
        if type(value) is not dict or set(value) != {"anchor", "wall_monotonic_tolerance_ns", "local_drift_ppm",
                                                     "horizon_monotonic_ns"}:
            raise ValueError("invalid session-local Clock descriptor")
        local = cls(ReceiveClock(**value["anchor"]), value["wall_monotonic_tolerance_ns"], value["local_drift_ppm"],
                    value["horizon_monotonic_ns"])
        if local.descriptor() != value:
            raise ValueError("noncanonical session-local Clock descriptor")
        return local


@dataclass(frozen=True)
class ExchangeEpoch:
    """Exchange authority k: a native ClockQualification exactly as selected, plus its binding."""

    index: int
    qualification: ClockQualification
    campaign_sha256: str
    previous_epoch_id: str | None

    def __post_init__(self):
        _integer(self.index, "epoch index")
        if type(self.qualification) is not ClockQualification:
            raise ValueError("an epoch is a native ClockQualification")
        self.qualification.__post_init__()
        if self.qualification.local_drift_ppm is None:
            raise ValueError("an epoch requires an explicit local drift bound")
        if not is_digest(self.campaign_sha256):
            raise ValueError("an epoch requires the digest of its acquisition campaign")
        if (self.index == 0) != (self.previous_epoch_id is None) or (
                self.previous_epoch_id is not None and not is_digest(self.previous_epoch_id)):
            raise ValueError("only epoch 0 has no predecessor")

    @property
    def expires_monotonic_ns(self):
        return self.qualification.expires_monotonic_ns

    def exchange_interval(self, monotonic_ns):
        return self.qualification.exchange_interval(monotonic_ns)

    def descriptor(self):
        return dict(index=self.index, qualification=qualification_payload(self.qualification),
                    campaign_sha256=self.campaign_sha256, previous_epoch_id=self.previous_epoch_id)

    @classmethod
    def from_descriptor(cls, value):
        if type(value) is not dict or set(value) != {"index", "qualification", "campaign_sha256", "previous_epoch_id"}:
            raise ValueError("invalid exchange epoch descriptor")
        epoch = cls(value["index"], qualification_from_payload(value["qualification"]), value["campaign_sha256"],
                    value["previous_epoch_id"])
        if epoch.descriptor() != value:
            raise ValueError("noncanonical exchange epoch descriptor")
        return epoch


def session_clock_root(session_id, local, policy, epoch0):
    """root = H(domain_root, session_id, local_clock, clock_policy, descriptor_Q0); no GENESIS dependency."""
    if type(session_id) is not str or not session_id or type(policy) is not dict:
        raise ValueError("session identity and explicit Clock policy are required")
    return domain_hash(ROOT_DOMAIN, session_id, local.descriptor(), policy, epoch0.descriptor())


def epoch_id(session_id, root, epoch):
    """epoch_id(k) = H(domain_epoch, session_id, root, k, previous_epoch_id_or_null, descriptor_Qk)."""
    if not is_digest(root):
        raise ValueError("a Clock root digest is required")
    return domain_hash(EPOCH_DOMAIN, session_id, root, epoch.index, epoch.previous_epoch_id, epoch.descriptor())


def chain_start(root, first_epoch_id):
    return domain_hash(CHAIN_DOMAIN, root, first_epoch_id)


def chain_step(previous_chain, transition_payload):
    """chain(k+1) = H(domain_chain, chain(k), canonical transition payload)."""
    if not is_digest(previous_chain) or type(transition_payload) is not dict:
        raise ValueError("chain step requires the previous chain and the transition payload")
    return domain_hash(CHAIN_DOMAIN, previous_chain, transition_payload)


@dataclass(frozen=True)
class EpochQualification:
    """One epoch's read view: local time from A0, exchange from Qk. Equals Q0 when k = 0 and A0 = Q0.anchor."""

    local: SessionLocalClock
    epoch: ExchangeEpoch
    epoch_id: str

    def __post_init__(self):
        if type(self.local) is not SessionLocalClock or type(self.epoch) is not ExchangeEpoch or not is_digest(self.epoch_id):
            raise ValueError("session-local Clock, exchange epoch and its identity are required")
        q = self.epoch.qualification
        if (q.wall_monotonic_tolerance_ns, q.local_drift_ppm) != (self.local.wall_monotonic_tolerance_ns,
                                                                 self.local.local_drift_ppm):
            raise ValueError("epoch local assumptions differ from the session-local Clock")
        if self.epoch.index == 0 and q.anchor != self.local.anchor:
            raise ValueError("epoch 0 must carry the session anchor A0")
        if self.local.anchor.monotonic_after_ns > q.expires_monotonic_ns:
            raise ValueError("epoch expires before the session anchor")

    # -- the ClockQualification read interface ----------------------------------------------------
    @property
    def sample(self):
        return self.epoch.qualification.sample

    @property
    def anchor(self):
        return self.local.anchor

    @property
    def expires_monotonic_ns(self):
        return min(self.epoch.expires_monotonic_ns, self.local.horizon_monotonic_ns)

    @property
    def quantization_ms(self):
        return self.epoch.qualification.quantization_ms

    @property
    def server_event_skew_ms(self):
        return self.epoch.qualification.server_event_skew_ms

    @property
    def drift_ppm(self):
        return self.epoch.qualification.drift_ppm

    @property
    def wall_monotonic_tolerance_ns(self):
        return self.local.wall_monotonic_tolerance_ns

    @property
    def local_drift_ppm(self):
        return self.local.local_drift_ppm

    @property
    def qualification_ref(self):
        return self.epoch.qualification.qualification_ref

    def local_anomalies(self, previous, current):
        return self.local.local_anomalies(previous, current)

    def exchange_interval(self, monotonic_ns):
        if type(monotonic_ns) is int and monotonic_ns > self.local.horizon_monotonic_ns:
            raise ValueError("Clock qualification is unavailable or expired")
        return self.epoch.exchange_interval(monotonic_ns)

    def local_ms(self, observation):
        return self.local.local_ms(observation)


class EpochCycleClock(_CycleClockCore):
    """CycleClock arithmetic and gates for one cycle under one EpochQualification (never a CycleClock).

    The epoch is fixed for D, route, feedback and completion; START/FEEDBACK v3 add
    the epoch identity. The owning session admits this exact type through its private
    closed-loop link only.
    """

    _QUALIFICATION = EpochQualification

    @property
    def epoch_index(self):
        return self._qualification.epoch.index

    @property
    def epoch_id(self):
        return self._qualification.epoch_id

    def start_evidence(self):
        return dict(super().start_evidence(), epoch_index=self.epoch_index, epoch_id=self.epoch_id)

    def feedback_evidence(self):
        return dict(super().feedback_evidence(), epoch_index=self.epoch_index, epoch_id=self.epoch_id)


@dataclass(frozen=True)
class EpochTimedProfile:
    """Explicit assumptions of one owned multi-epoch session (the TimedProfile of D-MEC-1).

    Same budgets and meaning as TimedProfile; the qualification is replaced by the
    session-local clock, Q0 and the fingerprinted policy. Renewals happen only
    through the owning session's durable barrier, never through this object.
    """

    local: SessionLocalClock
    q0: ExchangeEpoch
    policy: dict
    publication_delay_ms: int
    routing_budget_ms: int
    feedback_budget_ms: int
    max_step_ms: int
    expiry_margin_ms: int
    completeness_ref: str
    clock_sampler: object

    def __post_init__(self):
        if type(self.local) is not SessionLocalClock or type(self.q0) is not ExchangeEpoch or self.q0.index != 0:
            raise ValueError("session-local Clock and exchange epoch 0 are required")
        if self.q0.qualification.anchor != self.local.anchor:
            raise ValueError("Q0 must carry the session anchor A0")
        if type(self.policy) is not dict or not callable(self.clock_sampler):
            raise ValueError("explicit Clock policy and Clock sampler are required")
        for name in ("publication_delay_ms", "routing_budget_ms", "feedback_budget_ms", "max_step_ms", "expiry_margin_ms"):
            _integer(getattr(self, name), name)
        if type(self.completeness_ref) is not str or not self.completeness_ref.strip() or len(self.completeness_ref) > 128:
            raise ValueError("explicit completeness assumption is required")
        if self.max_step_ms < 1 or self.feedback_budget_ms < self.routing_budget_ms:
            raise ValueError("invalid step or feedback budget")

    def provisional_view(self):
        """Q0 view for checks before the session identity exists (no identity is derived from it)."""
        return EpochQualification(self.local, self.q0, "0" * 64)
