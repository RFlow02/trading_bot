"""Single-writer append-only registry and pure replay; no network or scheduler."""

from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

from research.research_files.discovery_gate import verify_campaign

SCHEMA = 1
MODES = ("DISCOVERY", "CONFIRMATION", "CALIBRATION")
EVENT_TYPES = {
    "CAMPAIGN_CREATED", "BATCH_PLANNED", "SYMBOL_PROFILED", "SYMBOL_DROPPED_AFTER_PROFILE",
    "CAPTURE_REGISTERED", "R2_RESULT_REGISTERED", "GATE_EVALUATED", "STATUS_TRANSITION",
    "PRE_CAMPAIGN_CALIBRATION", "REGISTRATION_REJECTED",
    "STRUCTURAL_ELIGIBILITY_REFRESHED", "RUN_VOIDED", "ACQUISITION_FAILED",
}
STRUCTURAL_REASONS = {"NOT_SPOT", "NOT_USDT", "INACTIVE_OR_DELISTED",
                      "API_TRADING_UNAVAILABLE", "LIMIT_MAKER_UNSUPPORTED"}


def utc(value=None):
    if value is None:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if not isinstance(parsed, datetime) or parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("timestamp must be ISO-8601 UTC with Z or +00:00")
    return parsed.astimezone(timezone.utc)


def stamp(value):
    return utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key {key}")
            result[key] = value
        return result
    def reject(value):
        raise ValueError(f"nonfinite JSON constant {value}")
    def floating(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("JSON number exceeds finite float range")
        return parsed
    return json.loads(text, object_pairs_hook=pairs, parse_constant=reject, parse_float=floating)


def read_artifact(path):
    path = Path(path).resolve()
    data = path.read_bytes()
    result = strict_json(data.decode("utf-8-sig"))
    if type(result) is not dict:
        raise ValueError(f"artifact must be a JSON object: {path}")
    return result, {"path": str(path), "sha256": hashlib.sha256(data).hexdigest()}


def atomic_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def validate_event(event):
    required = {"registry_schema_version", "event_id", "event_type", "recorded_at_utc",
                "campaign_id", "mode", "symbol", "window_id", "session_id", "capture_start",
                "capture_end", "source_artifacts", "git_commit", "model_version", "result",
                "reason_codes", "metrics", "previous_status", "new_status", "details"}
    if type(event) is not dict or set(event) != required or type(event["registry_schema_version"]) is not int or event["registry_schema_version"] != SCHEMA:
        raise ValueError("invalid registry event schema")
    if event["event_type"] not in EVENT_TYPES or event["mode"] not in MODES:
        raise ValueError("unknown event type/mode")
    for key in ("event_id", "campaign_id", "recorded_at_utc", "model_version"):
        if type(event[key]) is not str or not event[key]:
            raise ValueError(f"invalid {key}")
    utc(event["recorded_at_utc"])
    for key in ("capture_start", "capture_end"):
        if event[key] is not None:
            utc(event[key])
    if type(event["details"]) is not dict or type(event["metrics"]) is not dict:
        raise ValueError("invalid registry details/metrics")
    if type(event["reason_codes"]) is not list or type(event["source_artifacts"]) is not list:
        raise ValueError("invalid reasons/artifacts")
    if any(type(reason) is not str or not reason for reason in event["reason_codes"]):
        raise ValueError("invalid reason code")
    if any(type(source) is not dict for source in event["source_artifacts"]):
        raise ValueError("invalid source artifact")
    for key in ("symbol", "session_id", "window_id"):
        if event[key] is not None and (type(event[key]) is not str or not event[key]):
            raise ValueError(f"invalid {key}")
    if event["capture_start"] is not None and event["capture_end"] is not None and utc(event["capture_end"]) <= utc(event["capture_start"]):
        raise ValueError("invalid capture interval")
    kind, details = event["event_type"], event["details"]
    if kind == "ACQUISITION_FAILED":
        validate_acquisition_event(event)
    if kind == "RUN_VOIDED":
        exposed = details.get("exposed_symbols")
        identity = details.get("void_run_id")
        if (type(identity) is not str or len(identity) != 64 or
                any(c not in "0123456789abcdef" for c in identity) or
                type(exposed) is not list or not exposed or
                any(type(s) is not str or not s for s in exposed) or len(set(exposed)) != len(exposed)):
            raise ValueError("invalid void identity/exposed symbols")
        if (event["result"] != "EXCLUDED_FROM_CAMPAIGN_TESTS" or
                event["reason_codes"] != ["OBSERVED_BEFORE_PLAN"] or
                any(event[k] is not None for k in ("symbol", "session_id", "window_id", "previous_status", "new_status")) or
                event["capture_start"] is None or event["capture_end"] is None or
                utc(event["capture_end"]) > utc(event["recorded_at_utc"]) or
                details.get("source_format") != "pair_selector_live_runner_v1" or
                len(event["source_artifacts"]) != 1 or
                event["source_artifacts"][0].get("sha256") != identity or
                not event["source_artifacts"][0].get("path")):
            raise ValueError("invalid void provenance/semantics")
    if kind == "BATCH_PLANNED":
        if not isinstance(details.get("batch_id"), str) or not details["batch_id"]:
            raise ValueError("batch ID missing")
        for key in ("considered_symbols", "selected_symbols"):
            values = details.get(key)
            if type(values) is not list or any(type(v) is not str or not v for v in values) or len(set(values)) != len(values):
                raise ValueError(f"invalid batch {key}")
        if not set(details["selected_symbols"]) <= set(details["considered_symbols"]) or type(details.get("universe_sizes")) is not dict:
            raise ValueError("invalid batch selection/universe sizes")
    if kind in ("SYMBOL_PROFILED", "SYMBOL_DROPPED_AFTER_PROFILE"):
        if event["symbol"] is None or not isinstance(details.get("batch_id"), str) or not details["batch_id"]:
            raise ValueError("profile symbol/batch missing")
    if kind == "GATE_EVALUATED":
        if event["mode"] not in ("DISCOVERY", "CONFIRMATION") or event["result"] not in ("PASS", "FAIL", "NOT_EVALUABLE"):
            raise ValueError("invalid gate result/mode")
        if any(event[k] is None for k in ("symbol", "session_id", "capture_start", "capture_end")):
            raise ValueError("gate window identity/interval missing")
        expected = ("DISCOVERY_CANDIDATE" if event["mode"] == "DISCOVERY" else "CONFIRMED_CANDIDATE") if event["result"] == "PASS" else f"{event['mode']}_{'FAILED' if event['result'] == 'FAIL' else 'NOT_EVALUABLE'}"
        if event["new_status"] != expected:
            raise ValueError("gate result/status mismatch")


def validate_acquisition_event(event):
    details = event["details"]
    for key in ("summary_sha256", "raw_sha256"):
        value = details.get(key)
        if type(value) is not str or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("invalid acquisition artifact identity")
    final = details.get("final_states")
    if (type(final) is not dict or not final or
            any(type(s) is not str or not s or type(row) is not dict or
                type(row.get("state")) is not str or not row["state"] for s, row in final.items())):
        raise ValueError("invalid acquisition final states")
    for key in ("failing_symbols", "healthy_symbols"):
        values = details.get(key)
        if type(values) is not list or any(type(v) is not str or not v for v in values) or len(set(values)) != len(values):
            raise ValueError("invalid acquisition symbol attribution")
    if (not details["failing_symbols"] or
            set(details["failing_symbols"]) != {s for s, row in final.items() if row["state"] != "ACTIVE"} or
            set(details["healthy_symbols"]) != {s for s, row in final.items() if row["state"] == "ACTIVE"}):
        raise ValueError("invalid acquisition symbol attribution")
    if (event["mode"] not in ("DISCOVERY", "CONFIRMATION") or
            event["result"] != "ACQUISITION_FAILED" or event["reason_codes"] != ["STARTUP_INTEGRITY_TIMEOUT"] or
            details.get("reason_code") != "STARTUP_INTEGRITY_TIMEOUT" or
            any(event[k] is not None for k in ("symbol", "previous_status", "new_status")) or event["metrics"] or
            any(event[k] is None for k in ("session_id", "window_id", "capture_start", "capture_end")) or
            event["window_id"] != event["session_id"] or
            not isinstance(details.get("batch_id"), str) or not details["batch_id"] or
            type(details.get("receive_window_seconds")) not in (int, float) or details["receive_window_seconds"] != 0 or
            details.get("capture_start") != event["capture_start"] or details.get("capture_end") != event["capture_end"] or
            utc(event["capture_start"]) < utc(details["batch_planned_at_utc"]) or
            utc(event["capture_end"]) > utc(event["recorded_at_utc"]) or details.get("depth_evidence") is not None or
            len(event["source_artifacts"]) != 2 or
            any(source.get("sha256") != details[key] or not source.get("path") for source, key in
                zip(event["source_artifacts"], ("summary_sha256", "raw_sha256")))):
        raise ValueError("invalid acquisition failure semantics/provenance")


class Registry:
    def __init__(self, directory):
        self.path = Path(directory) / "exploration_registry.jsonl"

    def load(self):
        events, ids, campaigns, voids, acquisitions = [], set(), set(), set(), set()
        if not self.path.exists():
            return events
        with self.path.open("rb") as stream:
            for line_number, line in enumerate(stream, 1):
                try:
                    if not line.endswith(b"\n"):
                        raise ValueError("truncated line (missing final newline)")
                    event = strict_json(line.decode("utf-8"))
                    validate_event(event)
                    if event["event_id"] in ids:
                        raise ValueError("duplicate event_id")
                    if event["event_type"] == "RUN_VOIDED":
                        identity = event["details"]["void_run_id"]
                        if identity in voids:
                            raise ValueError("duplicate void artifact SHA-256")
                        voids.add(identity)
                    if event["event_type"] == "ACQUISITION_FAILED":
                        identity = event["details"]["summary_sha256"]
                        if identity in acquisitions:
                            raise ValueError("duplicate acquisition summary SHA-256")
                        acquisitions.add(identity)
                    if event["event_type"] == "CAMPAIGN_CREATED":
                        if event["campaign_id"] in campaigns:
                            raise ValueError("duplicate campaign")
                        verify_campaign(event["details"]["configuration"])
                        campaigns.add(event["campaign_id"])
                    elif event["campaign_id"] not in campaigns:
                        raise ValueError("event precedes campaign creation")
                    ids.add(event["event_id"])
                    events.append(event)
                except (ValueError, KeyError, TypeError, UnicodeError) as error:
                    raise ValueError(f"registry line {line_number}: {error}; no automatic repair") from error
        return events

    def append(self, event_type, campaign_id, now, *, mode="DISCOVERY", event_id=None, **fields):
        events = self.load()
        event = dict(registry_schema_version=SCHEMA, event_id=event_id or "pending",
            event_type=event_type, recorded_at_utc=stamp(now), campaign_id=campaign_id,
            mode=mode, symbol=None, window_id=None, session_id=None, capture_start=None,
            capture_end=None, source_artifacts=[], git_commit=None, model_version="CONTROLLED_DISCOVERY_MANAGER_V1",
            result=None, reason_codes=[], metrics={}, previous_status=None, new_status=None, details={})
        if set(fields) - set(event):
            raise ValueError("unknown registry fields")
        event.update(fields)
        if event_id is None:
            event["event_id"] = hashlib.sha256(encoded({"index": len(events), "event": event})).hexdigest()
        if any(old["event_id"] == event["event_id"] for old in events):
            raise ValueError("duplicate event_id")
        validate_event(event)
        if event_type == "RUN_VOIDED" and any(old["event_type"] == "RUN_VOIDED" and
                old["details"]["void_run_id"] == event["details"]["void_run_id"] for old in events):
            raise ValueError("void artifact SHA-256 already registered")
        if event_type == "ACQUISITION_FAILED" and any(old["event_type"] == "ACQUISITION_FAILED" and
                old["details"]["summary_sha256"] == event["details"]["summary_sha256"] for old in events):
            raise ValueError("acquisition summary SHA-256 already registered")
        created = any(old["event_type"] == "CAMPAIGN_CREATED" and old["campaign_id"] == campaign_id for old in events)
        if event_type == "CAMPAIGN_CREATED":
            if created:
                raise ValueError("campaign already exists")
            verify_campaign(event["details"]["configuration"])
        elif not created:
            raise ValueError("unknown campaign")
        line = (json.dumps(event, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
        return event


def campaign(events, campaign_id):
    matches = [e for e in events if e["campaign_id"] == campaign_id and e["event_type"] == "CAMPAIGN_CREATED"]
    if len(matches) != 1:
        raise ValueError("unknown or duplicate campaign")
    config = matches[0]["details"]["configuration"]
    verify_campaign(config)
    return config


def replay(events, now, config, campaign_id):
    """Campaign statuses are separate; observation TTL memory spans campaigns."""
    verify_campaign(config)
    now = utc(now)
    symbols = {}
    def observations():
        for event in events:
            if event["event_type"] == "RUN_VOIDED":
                for symbol in event["details"]["exposed_symbols"]:
                    yield {**event, "symbol": symbol}
            elif event["event_type"] == "ACQUISITION_FAILED":
                for symbol in event["details"]["failing_symbols"]:
                    yield {**event, "symbol": symbol}
            else:
                yield event

    for event in observations():
        symbol = event["symbol"]
        if symbol is None:
            continue
        state = symbols.setdefault(symbol, {"status": "NEVER_OBSERVED", "latest_observation": None,
            "latest_observation_kind": None, "latest_observation_batch_id": None, "warmup_profile_observation": None,
            "dynamic_failure": None, "warmup_failure": None, "calibration": None,
            "discovery_window": None, "structural_reason": None})
        time = event["capture_end"] or event["recorded_at_utc"]
        if event["event_type"] == "ACQUISITION_FAILED":
            previous = state.get("acquisition_failure")
            if previous is None or utc(time) >= utc(previous):
                state["acquisition_failure"] = time
        if event["event_type"] in ("SYMBOL_PROFILED", "CAPTURE_REGISTERED", "RUN_VOIDED"):
            if state["latest_observation"] is None or utc(time) >= utc(state["latest_observation"]):
                state["latest_observation"] = time
                state["latest_observation_kind"] = event["event_type"]
                state["latest_observation_batch_id"] = event["details"].get("batch_id")
        if event["event_type"] == "PRE_CAMPAIGN_CALIBRATION":
            if state["calibration"] is None or utc(time) >= utc(state["calibration"]):
                state["calibration"] = time
        if event["event_type"] == "SYMBOL_DROPPED_AFTER_PROFILE":
            reason = next((r for r in event["reason_codes"] if r in STRUCTURAL_REASONS), None)
            if reason:
                state["structural_reason"] = reason
            elif "WARMUP_FAILED" in event["reason_codes"]:
                state["warmup_failure"] = time
                if state["latest_observation_kind"] == "SYMBOL_PROFILED" and state["latest_observation_batch_id"] == event["details"].get("batch_id"):
                    state["warmup_profile_observation"] = state["latest_observation"]
            else:
                state["dynamic_failure"] = time
        if event["event_type"] == "STRUCTURAL_ELIGIBILITY_REFRESHED":
            state["structural_reason"] = None
            if state["status"] == "STRUCTURALLY_INELIGIBLE":
                state["status"] = "NEVER_OBSERVED"
        if event["event_type"] == "GATE_EVALUATED" and event["result"] in ("FAIL", "NOT_EVALUABLE"):
            state["dynamic_failure"] = time
        if event["campaign_id"] == campaign_id and event["event_type"] in ("GATE_EVALUATED", "STATUS_TRANSITION"):
            state["status"] = event["new_status"]
            if event["new_status"] == "DISCOVERY_CANDIDATE":
                state["discovery_window"] = {k: event[k] for k in ("session_id", "capture_start", "capture_end", "source_artifacts")}
    for state in symbols.values():
        active = {}
        for key, hours in (("latest_observation", config["recent_observation_ttl_hours"]),
                           ("dynamic_failure", config["dynamic_failure_ttl_hours"]),
                           ("warmup_failure", config["warmup_failure_ttl_hours"]),
                           ("calibration", config["recent_observation_ttl_hours"])):
            # Warm-up failures use their own shorter TTL, not the recent TTL.
            value = state[key]
            active[key] = value is not None and now < utc(value) + timedelta(hours=hours)
        if state["warmup_profile_observation"] and state["latest_observation"] == state["warmup_profile_observation"]:
            active["latest_observation"] = False
        # Dedicated acquisition memory; never reuse profile warmup exceptions.
        if "acquisition_failure" in state:
            active["acquisition_failure"] = now < utc(state["acquisition_failure"]) + timedelta(hours=config["warmup_failure_ttl_hours"])
        if state["structural_reason"]:
            state["status"] = "STRUCTURALLY_INELIGIBLE"
        elif state["status"] == "NEVER_OBSERVED":
            if active["latest_observation"]:
                state["status"] = "RECENTLY_OBSERVED"
            elif active["calibration"]:
                state["status"] = "PRE_CAMPAIGN_CALIBRATION"
        state["ttl_active"] = active
    return {symbol: symbols[symbol] for symbol in sorted(symbols)}


def counters(events, campaign_id=None):
    selected = [e for e in events if campaign_id is None or e["campaign_id"] == campaign_id]
    sets = defaultdict(set)
    counts = Counter()
    durations = []
    for event in selected:
        kind, symbol = event["event_type"], event["symbol"]
        if kind == "BATCH_PLANNED":
            sets["distinct_symbols_considered"].update(event["details"]["considered_symbols"])
            sets["distinct_symbols_planned"].update(event["details"]["selected_symbols"])
        if kind == "SYMBOL_PROFILED":
            sets["distinct_symbols_profiled"].add(symbol)
            counts["profile_attempts_registered"] += 1
        if kind == "SYMBOL_DROPPED_AFTER_PROFILE":
            counts["symbols_dropped_after_profile"] += 1
            sets["distinct_symbols_dropped_after_profile"].add(symbol)
        if kind == "CAPTURE_REGISTERED" and event["result"] == "VALIDATED":
            sets["distinct_symbols_observed"].add(symbol)
            counts["validated_capture_windows_registered"] += 1
        if kind == "PRE_CAMPAIGN_CALIBRATION":
            counts["calibration_windows_registered"] += 1
        if kind == "RUN_VOIDED":
            counts["voided_runs_registered"] += 1
            sets["distinct_voided_symbols"].update(event["details"]["exposed_symbols"])
        if kind == "ACQUISITION_FAILED":
            counts["acquisition_attempts_failed"] += 1
            sets["distinct_acquisition_failed_symbols"].update(event["details"]["failing_symbols"])
        if kind == "GATE_EVALUATED":
            prefix = event["mode"].lower()
            counts[f"{prefix}_windows_completed"] += 1
            if event["result"] in ("PASS", "FAIL"):
                counts[f"{prefix}_windows_evaluable"] += 1
            durations.append({"symbol": symbol, "session_id": event["session_id"], "mode": event["mode"],
                              "observation_monotonic_ms": event["metrics"].get("observation_monotonic_ms")})
        if kind == "GATE_EVALUATED":
            if event["new_status"] == "DISCOVERY_CANDIDATE":
                sets["discovery_candidates_found"].add((event["campaign_id"], symbol))
            if event["new_status"] == "CONFIRMED_CANDIDATE":
                sets["confirmed_candidates_found"].add((event["campaign_id"], symbol))
    names = ("distinct_symbols_considered", "distinct_symbols_planned", "distinct_symbols_profiled",
             "distinct_symbols_observed", "distinct_symbols_dropped_after_profile", "discovery_candidates_found", "confirmed_candidates_found",
             "distinct_voided_symbols", "distinct_acquisition_failed_symbols")
    result = {name: len(sets[name]) for name in names}
    result.update({name: counts[name] for name in ("symbols_dropped_after_profile", "discovery_windows_completed",
        "discovery_windows_evaluable", "confirmation_windows_completed", "confirmation_windows_evaluable", "calibration_windows_registered",
        "profile_attempts_registered", "validated_capture_windows_registered", "voided_runs_registered", "acquisition_attempts_failed")})
    result["observed_window_durations"] = durations
    result["prescreen_universe_sizes"] = [e["details"]["universe_sizes"] for e in selected if e["event_type"] == "BATCH_PLANNED"]
    return result
