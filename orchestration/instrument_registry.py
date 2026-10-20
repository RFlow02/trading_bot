"""Deny-by-default registry of instruments and their qualified capabilities.

Accepting a symbol in code is not support. An instrument may be used in a mode only if its
entry holds that mode's capability as QUALIFIED, unexpired, unrevoked and bound to the exact
source manifest it was qualified with; otherwise a named one-shot qualification trial declared by
the operator may admit exactly one launch whose prerequisites are qualified. Nothing here
promotes an entry: results never write the registry.
"""
from datetime import datetime
from pathlib import Path

from common.instrument import Instrument, InstrumentError
from orchestration.contracts import (ContractError, exact_keys, source_manifest, strict_loads, text)

SCHEMA = "STARK_INSTRUMENT_REGISTRY_V1"
CAPABILITIES = ("RESEARCH_OBSERVATION", "PAPER_FIXTURE", "CAUSAL_SHADOW", "PUBLIC_PAPER")
MODE_CAPABILITY = dict(RESEARCH="RESEARCH_OBSERVATION", PAPER_FIXTURE="PAPER_FIXTURE", SHADOW="CAUSAL_SHADOW",
                       PAPER="PUBLIC_PAPER")
# A first qualification trial needs the cheaper capabilities already qualified (no circular self-approval).
PREREQUISITES = dict(RESEARCH_OBSERVATION=(), PAPER_FIXTURE=(), CAUSAL_SHADOW=("PAPER_FIXTURE",),
                     PUBLIC_PAPER=("PAPER_FIXTURE", "CAUSAL_SHADOW"))
STATES = ("QUALIFIED", "NOT_QUALIFIED")
ENTRY_KEYS = {"instrument", "status", "capabilities", "plan_profile", "valid_until_utc", "revoked"}
QUALIFIED_KEYS = {"state", "scope", "evidence", "source_manifest_sha256"}
UNQUALIFIED_KEYS = {"state", "reason"}
TRIAL_KEYS = {"trial_id", "instrument", "capability", "max_launches", "operator", "reason"}
REPO = Path(__file__).resolve().parents[1]


class RegistryError(ContractError):
    pass


def _utc(value, name):
    try:
        moment = datetime.fromisoformat(text(value, name).replace("Z", "+00:00"))
    except ValueError as error:
        raise RegistryError(f"{name} is not an ISO UTC time") from error
    if moment.utcoffset() is None or moment.utcoffset().total_seconds() != 0:
        raise RegistryError(f"{name} must be UTC")
    return moment


class InstrumentRegistry:
    def __init__(self, value, *, repo_root=REPO, instrument_type=Instrument):
        exact_keys(value, {"schema", "registry_id", "code_sources", "entries"}, "instrument registry")
        if value["schema"] != SCHEMA:
            raise RegistryError("unknown registry schema")
        text(value["registry_id"], "registry_id")
        sources = value["code_sources"]
        if type(sources) is not list or not sources or any(type(s) is not str or s.startswith(("/", "\\")) or ".." in s
                                                           for s in sources):
            raise RegistryError("code_sources must list repository-relative source files")
        self.code_sources, self.repo_root, self.entries = tuple(sources), Path(repo_root), {}
        for entry in value["entries"]:
            # activity_policy (optional): this instrument's own activity eligibility; without it the activity
            # gate is UNKNOWN for the instrument (no reference fraction is inherited from another market).
            exact_keys({k: v for k, v in entry.items() if k != "activity_policy"}, ENTRY_KEYS, "registry entry")
            if "activity_policy" in entry:
                from orchestration.activity import ActivityPolicy
                exact_keys(entry["activity_policy"], {"min_samples", "min_quotable_fraction", "basis"}, "activity_policy")
                text(entry["activity_policy"]["basis"], "activity_policy.basis")
                ActivityPolicy(entry["activity_policy"]["min_samples"], entry["activity_policy"]["min_quotable_fraction"])
            try:
                instrument = instrument_type.from_payload(entry["instrument"])
            except InstrumentError as error:
                raise RegistryError(str(error)) from error
            if instrument.symbol in self.entries:
                raise RegistryError("duplicate registry entry: " + instrument.symbol)
            if set(entry["capabilities"]) != set(CAPABILITIES):
                raise RegistryError("every entry declares every capability, qualified or not")
            for name, capability in entry["capabilities"].items():
                if type(capability) is not dict or capability.get("state") not in STATES:
                    raise RegistryError(f"{name}: unknown capability state")
                if capability["state"] == "QUALIFIED":
                    exact_keys(capability, QUALIFIED_KEYS, name)
                    if type(capability["evidence"]) is not list or not capability["evidence"]:
                        raise RegistryError(f"{name}: a qualified capability names its evidence")
                    if capability["source_manifest_sha256"] is not None:
                        text(capability["source_manifest_sha256"], name + ".source_manifest_sha256")
                else:
                    exact_keys(capability, UNQUALIFIED_KEYS, name)
                    text(capability["reason"], name + ".reason")
            if entry["valid_until_utc"] is not None:
                _utc(entry["valid_until_utc"], "valid_until_utc")
            if entry["revoked"] is not None:
                text(entry["revoked"], "revoked")
            text(entry["status"], "status")
            text(entry["plan_profile"], "plan_profile")
            self.entries[instrument.symbol] = (instrument, entry)
        self._manifest = None

    @classmethod
    def load(cls, path, **arguments):
        return cls(strict_loads(Path(path).read_bytes()), **arguments)

    def manifest_sha256(self):
        if self._manifest is None:
            self._manifest = source_manifest(self.repo_root, self.code_sources)["sha256"]
        return self._manifest

    def activity_policy(self, symbol):
        """The instrument's declared activity policy (ActivityPolicy), or None when not declared."""
        from orchestration.activity import ActivityPolicy
        found = self.entries.get(symbol)
        value = None if found is None else found[1].get("activity_policy")
        return None if value is None else ActivityPolicy(value["min_samples"], value["min_quotable_fraction"])

    def instrument(self, symbol):
        found = self.entries.get(symbol)
        return None if found is None else found[0]

    def resolve(self, symbol, mode, *, now_utc, trial=None, trials_used=0):
        """QUALIFIED, QUALIFICATION_TRIAL (one declared launch) or REFUSED, with ordered reasons."""
        capability = MODE_CAPABILITY.get(mode)
        if capability is None:
            raise RegistryError("unknown mode: " + str(mode))
        found = self.entries.get(symbol)
        if found is None:
            return dict(status="REFUSED", capability=capability, reasons=["INSTRUMENT_NOT_IN_REGISTRY"])
        instrument, entry = found
        reasons = []
        if entry["revoked"] is not None:
            reasons.append("ENTRY_REVOKED")
        if entry["valid_until_utc"] is not None and _utc(now_utc, "now") >= _utc(entry["valid_until_utc"], "valid_until"):
            reasons.append("ENTRY_EXPIRED")
        held = entry["capabilities"][capability]
        if not reasons and held["state"] == "QUALIFIED":
            if held["source_manifest_sha256"] is not None and held["source_manifest_sha256"] != self.manifest_sha256():
                return dict(status="REFUSED", capability=capability, reasons=["CODE_COMPATIBILITY_DIFFERS"])
            return dict(status="QUALIFIED", capability=capability, reasons=[], scope=held["scope"])
        if not reasons:
            reasons.append(f"{capability}_NOT_QUALIFIED")
        if trial is None or reasons != [f"{capability}_NOT_QUALIFIED"]:
            return dict(status="REFUSED", capability=capability, reasons=reasons)
        exact_keys(trial, TRIAL_KEYS, "qualification trial")
        if trial["instrument"] != symbol or trial["capability"] != capability:
            return dict(status="REFUSED", capability=capability, reasons=reasons + ["QUALIFICATION_TRIAL_NOT_FOR_THIS"])
        if trial["max_launches"] != 1 or trials_used >= 1:
            return dict(status="REFUSED", capability=capability, reasons=reasons + ["QUALIFICATION_TRIAL_CONSUMED"])
        missing = [name for name in PREREQUISITES[capability]
                   if entry["capabilities"][name]["state"] != "QUALIFIED"
                   or (entry["capabilities"][name]["source_manifest_sha256"] not in (None, self.manifest_sha256()))]
        if missing:
            return dict(status="REFUSED", capability=capability,
                        reasons=reasons + ["QUALIFICATION_TRIAL_PREREQUISITE_MISSING:" + ",".join(missing)])
        return dict(status="QUALIFICATION_TRIAL", capability=capability, reasons=reasons, trial_id=text(trial["trial_id"], "trial_id"))


def main(argv=None):
    """Print the source manifest of a registry's code_sources (to bind a newly qualified capability)."""
    import argparse
    import json
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--registry", required=True)
    args = parser.parse_args(argv)
    registry = InstrumentRegistry.load(args.registry)
    print(json.dumps(source_manifest(registry.repo_root, registry.code_sources), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
