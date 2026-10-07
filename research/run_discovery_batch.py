"""One explicit, resumable DISCOVERY batch; no scheduler, confirmation or retries."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from itertools import product
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from research import discovery_manager as manager
from research.research_files.discovery_gate import positive_decimal, number
from research.research_files.discovery_state import Registry, atomic_write, campaign, encoded, read_artifact, stamp, strict_json, utc
from research.research_files.quote_distance_fill_proxy import sha256_file, validate_summary
from research.research_files.quote_distance_fill_proxy_v2_r2 import DISTANCES_BPS, REARM_DELAYS_MS, REQUOTE_LATENCIES_MS
from research.run_pair_selection import load_selector_config, parser as selector_parser

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "ONE_BATCH_DISCOVERY_RUN_V1"
STAGES = ("universe", "universe_import", "prescreen", "history", "history_import", "plan",
          "capture", "capture_handling", "r2", "registration", "status", "summary")
REGISTRATION_EVENTS = ("CAPTURE_REGISTERED", "R2_RESULT_REGISTERED", "GATE_EVALUATED", "STATUS_TRANSITION")
CAPTURE_SOURCES = ("market_data/market_files/validated_mexc.py", "market_data/market_files/book_integrity.py",
    "market_data/market_files/mexc_stream_supervisor.py", "replay/replay_files/validated_market_recorder.py",
    "research/run_mexc_validated_capture.py")
SUCCESS = {"BATCH_REGISTERED", "ACQUISITION_FAILURE_REGISTERED", "NO_ELIGIBLE_SYMBOLS"}
INTERPRETATION = "EXPLORATORY_UNVALIDATED; candidate != edge; confirmed candidate != permission to trade"


class RunError(ValueError):
    pass


def execute(argv):
    return subprocess.run(argv, cwd=ROOT, shell=False, capture_output=True, text=True, encoding="utf-8", check=False)


def capture_source_hashes():
    return {name: sha256_file(ROOT / name) for name in CAPTURE_SOURCES}


def identity(path):
    path = Path(path).resolve()
    return {"path": str(path), "sha256": sha256_file(path)}


def publish_json(path, data):
    # Existing public exporter owns the same exclusive atomic publication contract.
    from research.research_files.discovery_input_export import write_snapshot
    return write_snapshot(path, data)


@contextmanager
def state_lock(directory, output, now):
    path = Path(directory) / ".discovery_batch.lock"
    token = encoded({"token": uuid.uuid4().hex, "pid": os.getpid(), "output_dir": str(output), "created_at_utc": stamp(now)})
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise RunError(f"LOCK_HELD_OR_STALE: {path}; no automatic removal; verify the owner has stopped before operator removal") from None
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(token)
            stream.flush()
            os.fsync(stream.fileno())
        yield
    finally:
        if path.read_bytes() != token:
            raise RunError("LOCK_OWNERSHIP_CHANGED: preserved lock; operator review required")
        path.unlink()


def registration_states(events, campaign_id, batch_id, symbols, expected_sources=None, session=None):
    """Classify the entire cohort before any new registry mutation."""
    result = {}
    for symbol in symbols:
        rows = [e for e in events if e["campaign_id"] == campaign_id and e["symbol"] == symbol
                and e["details"].get("batch_id") == batch_id]
        if not rows:
            result[symbol] = {"state": "NONE", "result": None}
            continue
        if [e["event_type"] for e in rows] != list(REGISTRATION_EVENTS):
            result[symbol] = {"state": "PARTIAL", "result": None, "event_ids": [e["event_id"] for e in rows]}
            continue
        if any(e["mode"] != "DISCOVERY" or session is not None and e["session_id"] != session or
               expected_sources is not None and e["source_artifacts"] != expected_sources for e in rows):
            raise RunError(f"REGISTRY_ARTIFACT_DISAGREEMENT: {symbol}")
        gate, transition = rows[2:]
        if (rows[0]["result"] != "VALIDATED" or rows[1]["result"] != gate["result"] or
                gate["result"] not in ("PASS", "FAIL", "NOT_EVALUABLE") or
                transition["new_status"] != gate["new_status"] or transition["reason_codes"] != gate["reason_codes"] or
                any(e["capture_start"] != rows[0]["capture_start"] or e["capture_end"] != rows[0]["capture_end"] for e in rows)):
            raise RunError(f"REGISTRATION_OUTCOME_DISAGREEMENT: {symbol}")
        result[symbol] = {"state": "COMPLETE", "result": gate["result"], "new_status": gate["new_status"],
                          "reason_codes": gate["reason_codes"], "event_ids": [e["event_id"] for e in rows]}
    return result


class BatchRunner:
    def __init__(self, args, *, executor=execute, clock=None):
        self.args, self.executor = args, executor
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.output = args.output_dir.resolve()
        self.state_dir = args.state_dir.resolve()
        self.registry = Registry(self.state_dir)
        self.manifest_path = self.output / "batch_run_manifest.json"
        self.paths = {key: self.output / name for key, name in (
            ("universe", "universe.json"), ("prescreen", "prescreen_only.json"), ("history", "history.json"),
            ("plan", "discovery_batch.json"), ("capture_raw", "capture.raw.jsonl"),
            ("capture_summary", "capture.summary.json"), ("status", "campaign_status.json"),
            ("summary", "batch_run_summary.json"))}
        self.paths.update({key: self.output / "r2" / name for key, name in (
            ("r2", "r2.json"), ("r2_md", "r2.md"), ("r2_ledger", "r2.ledger.jsonl"), ("r2_profile", "r2.profile.json"))})
        self.config = campaign(self.registry.load(), args.campaign_id)
        load_selector_config(args.selector_config)
        if self.config["min_market_history_days"] != args.min_market_history_days:
            raise RunError("CAMPAIGN_PARAMETER_MISMATCH: history days must match the persisted campaign")
        if self.config["intended_capture_minutes"] * 60 != args.capture_duration_seconds:
            raise RunError("CAMPAIGN_PARAMETER_MISMATCH: capture duration must match the persisted campaign")
        if self.output == self.state_dir or self.output.is_relative_to(self.state_dir) or self.state_dir.is_relative_to(self.output):
            raise RunError("output directory must be separate from state directory")
        legacy = selector_parser().parse_args(["--selector-config", str(args.selector_config)])
        self.parameters = {key: getattr(args, key) for key in (
            "campaign_id", "batch_size", "budget", "min_quote_volume", "min_spread_bps", "max_spread_bps",
            "max_depth_participation_ratio", "min_market_history_days", "capture_duration_seconds")}
        self.parameters.update(state_dir=str(self.state_dir), output_dir=str(self.output),
            selector_config=identity(args.selector_config), campaign_configuration=self.config,
            prescreen_nonbinding_defaults={key: getattr(legacy, key) for key in (
                "duration_seconds", "sample_interval_seconds", "prescreen_count", "live_candidate_count")},
            capture_settings={"book_policy": "FAIL_STOP", "transport_policy": "FAIL_STOP", "band_bps": 100,
                              "max_levels_per_side": 5000}, journal_mode="fills", tick_size_supplied=False)
        self.manifest = None

    def save(self):
        self.manifest["updated_at_utc"] = stamp(self.clock())
        self.manifest["manifest_sha256"] = hashlib.sha256(encoded({k: v for k, v in self.manifest.items() if k != "manifest_sha256"})).hexdigest()
        atomic_write(self.manifest_path, self.manifest)

    def checkpoint(self):
        raw = self.registry.path.read_bytes()
        cache = manager.cache_path(self.state_dir)
        self.manifest["state_checkpoint"] = {"registry_bytes": len(raw), "registry_sha256": hashlib.sha256(raw).hexdigest(),
                                             "cache_sha256": sha256_file(cache) if cache.exists() else None}

    def sources_unchanged(self):
        if capture_source_hashes() != self.manifest["capture_source_sha256"]:
            raise RunError("CAPTURE_SOURCE_CHANGED: capture producer bytes changed during the run; do not register")

    def remember(self, *keys):
        for key in keys:
            self.manifest["artifacts"][key] = identity(self.paths[key])

    def verify_artifacts(self):
        for key, saved in self.manifest["artifacts"].items():
            if key not in self.paths or type(saved) is not dict or set(saved) != {"path", "sha256"} or saved["path"] != str(self.paths[key]):
                raise RunError(f"MANIFEST_ARTIFACT_PATH_MISMATCH: {key}")
            if identity(self.paths[key]) != saved:
                raise RunError(f"ARTIFACT_SHA256_MISMATCH: {key}; preserved evidence; no repair")

    def load_or_create(self):
        if self.manifest_path.exists():
            value, _ = read_artifact(self.manifest_path)
            checksum = hashlib.sha256(encoded({k: v for k, v in value.items() if k != "manifest_sha256"})).hexdigest()
            if (value.get("format") != FORMAT or type(value.get("manifest_schema_version")) is not int or
                    value["manifest_schema_version"] != 1 or value.get("manifest_sha256") != checksum or
                    value.get("parameters") != self.parameters or value.get("campaign_id") != self.args.campaign_id or
                    value.get("state_dir") != str(self.state_dir) or set(value.get("stages", {})) != set(STAGES)):
                raise RunError("MANIFEST_CONTRACT_MISMATCH: checksum, schema, campaign, state or parameters differ; no repair")
            for row in value["stages"].values():
                if type(row) is not dict or row.get("state") not in ("PENDING", "STARTED", "COMPLETE", "SKIPPED", "FAILED"):
                    raise RunError("MANIFEST_STAGE_MISMATCH")
            self.manifest = value
            self.verify_artifacts()
            self.sources_unchanged()
            self.verify_checkpoint()
            return
        if self.output.exists() and any(self.output.iterdir()):
            raise RunError("OUTPUT_DIRECTORY_IN_USE: requires a new/unused directory or a valid manifest")
        self.output.mkdir(parents=True, exist_ok=True)
        warnings = ["batch-size exceeds the only validated capture size (3); no capacity claim"] if self.args.batch_size > 3 else []
        for warning in warnings:
            print(f"WARNING: {warning}", file=sys.stderr)
        self.manifest = {"format": FORMAT, "manifest_schema_version": 1, "manifest_sha256": None,
            "run_id": uuid.uuid4().hex, "campaign_id": self.args.campaign_id, "state_dir": str(self.state_dir),
            "runner_git_head": manager.git_head(), "parameters": self.parameters,
            "created_at_utc": stamp(self.clock()), "updated_at_utc": None,
            "capture_source_sha256": capture_source_hashes(), "warnings": warnings,
            "stages": {key: {"state": "PENDING", "started_at_utc": None, "completed_at_utc": None} for key in STAGES},
            "artifacts": {}, "batch_id": None, "selected_symbols": [], "capture_session_id": None,
            "capture_outcome": None, "acquisition_result": None, "registrations": {}, "final_statuses": {},
            "research_outcome": None, "failure": None, "state_checkpoint": None}
        self.checkpoint()
        self.save()

    def verify_checkpoint(self):
        checkpoint = self.manifest["state_checkpoint"]
        raw = self.registry.path.read_bytes()
        length = checkpoint["registry_bytes"]
        if len(raw) < length or hashlib.sha256(raw[:length]).hexdigest() != checkpoint["registry_sha256"]:
            raise RunError("REGISTRY_PREFIX_CHANGED: no automatic repair")
        pending = [key for key, row in self.manifest["stages"].items() if row["state"] == "STARTED"]
        if len(raw) != length:
            extra = [strict_json(line.decode("utf-8")) for line in raw[length:].splitlines()]
            stage = pending[0] if len(pending) == 1 else None
            if stage == "plan":
                if len(extra) != 1 or extra[0]["event_type"] != "BATCH_PLANNED" or not self.paths["plan"].is_file():
                    raise RunError("PLAN_REGISTRY_DISAGREEMENT: plan was partially published; never create a second plan")
                self.validate_plan()
            elif stage == "registration":
                symbol = self.manifest["stages"][stage].get("symbol")
                if any(e["symbol"] != symbol or e["campaign_id"] != self.args.campaign_id or
                       e["details"].get("batch_id") != self.manifest["batch_id"] for e in extra):
                    raise RunError("REGISTRY_UNEXPECTED_APPEND")
                self.reconcile()
            elif stage == "capture_handling":
                if len(extra) != 1 or extra[0]["event_type"] != "ACQUISITION_FAILED":
                    raise RunError("ACQUISITION_REGISTRY_DISAGREEMENT")
                self.acquisition_event()
            else:
                raise RunError("REGISTRY_CHECKPOINT_MISMATCH: unexpected append; no automatic repair")
        cache = manager.cache_path(self.state_dir)
        if (sha256_file(cache) if cache.exists() else None) != checkpoint["cache_sha256"]:
            raise RunError("CACHE_CHECKPOINT_MISMATCH: interrupted import or manual mutation; operator review required")

    def stage_start(self, key, **details):
        self.manifest["failure"] = None
        self.manifest["stages"][key].update(state="STARTED", started_at_utc=stamp(self.clock()), **details)
        self.save()

    def stage_done(self, key, *, skipped=False):
        if key in ("universe_import", "history_import"):
            checkpoint = self.manifest["state_checkpoint"]
            raw = self.registry.path.read_bytes()
            length = checkpoint["registry_bytes"]
            if len(raw) < length or hashlib.sha256(raw[:length]).hexdigest() != checkpoint["registry_sha256"]:
                raise RunError("REGISTRY_PREFIX_CHANGED_DURING_IMPORT")
            extra = [strict_json(line.decode("utf-8")) for line in raw[length:].splitlines()]
            if any(key != "universe_import" or e["event_type"] != "STRUCTURAL_ELIGIBILITY_REFRESHED" or
                   e["source_artifacts"] != [self.manifest["artifacts"]["universe"]] for e in extra):
                raise RunError("REGISTRY_UNEXPECTED_APPEND_DURING_IMPORT")
            manager.load_cache(self.state_dir)
        else:
            self.verify_checkpoint()
        self.manifest["stages"][key].update(state="SKIPPED" if skipped else "COMPLETE", completed_at_utc=stamp(self.clock()))
        self.checkpoint()
        self.save()

    def done(self, key):
        return self.manifest["stages"][key]["state"] in ("COMPLETE", "SKIPPED")

    def command(self, stage, module, argv, *, mutation=False, allow_failure=False):
        self.verify_checkpoint()
        if mutation:
            self.sources_unchanged()
            self.reconcile()
        command = [sys.executable, "-B", "-m", module, *map(str, argv)]
        self.manifest["stages"][stage]["argv"] = command
        self.save()
        result = self.executor(command)
        code = result if type(result) is int else result.returncode
        stdout = getattr(result, "stdout", "") or ""
        stderr = getattr(result, "stderr", "") or ""
        self.manifest["stages"][stage].update(return_code=code, stdout_tail=stdout[-2000:], stderr_tail=stderr[-2000:])
        self.save()
        if code != 0 and not allow_failure:
            raise RunError(f"STAGE_COMMAND_FAILED: {stage}, exit {code}; {stderr[-500:]}")
        return code, stdout

    def manager_args(self, command):
        return [command, "--state-dir", self.state_dir, "--campaign-id", self.args.campaign_id]

    def evidence_stage(self, stage, module, argv, validator):
        if self.done(stage):
            validator()
            return
        previous = self.manifest["stages"][stage]["state"]
        if self.paths[stage].exists():
            if previous != "STARTED":
                raise RunError(f"UNOWNED_ARTIFACT: {stage}; never overwrite")
        else:
            if stage == "plan" and previous == "STARTED":
                raise RunError("PLAN_STAGE_UNCERTAIN: no published plan after its first invocation; never call plan twice")
            self.stage_start(stage)
            self.command(stage, module, argv, mutation=module == "research.discovery_manager")
        validator()
        self.remember(stage)
        self.stage_done(stage)

    def validate_universe(self):
        from research.research_files.discovery_input_export import UNIVERSE_SOURCE, structural_markets
        data, _ = read_artifact(self.paths["universe"])
        if data.get("artifact_schema_version") != 1 or data.get("source_id") != UNIVERSE_SOURCE or type(data.get("api_symbols")) is not list:
            raise RunError("UNIVERSE_CONTRACT_MISMATCH")
        structural_markets(data["markets"])

    def validate_prescreen(self):
        data, _ = read_artifact(self.paths["prescreen"])
        manager.prescreen_artifact(self.paths["prescreen"])
        if data["metadata"].get("execution_mode") != "PRESCREEN_ONLY" or data["metadata"].get("status") != "PRESCREEN_COMPLETE" or data.get("live_observation_symbols") != []:
            raise RunError("PRESCREEN_ONLY_REQUIRED: no pre-plan live profile")
        supplied = data["configuration"]["prescreen"]
        for key in ("budget", "min_quote_volume", "min_spread_bps", "max_spread_bps"):
            if supplied.get(key) != getattr(self.args, key):
                raise RunError(f"PRESCREEN_PARAMETER_MISMATCH: {key}")
        if data["configuration"].get("max_depth_participation_ratio") != self.args.max_depth_participation_ratio:
            raise RunError("PRESCREEN_PARAMETER_MISMATCH: max_depth_participation_ratio")

    def validate_history(self):
        from research.research_files.discovery_input_export import HISTORY_SOURCE
        data, _ = read_artifact(self.paths["history"])
        rows, _, _ = manager.prescreen_artifact(self.paths["prescreen"])
        records = data.get("records")
        if (data.get("artifact_schema_version") != 1 or data.get("source_id") != HISTORY_SOURCE or type(records) is not list or
                [r.get("symbol") for r in records] != [r["symbol"] for r in rows] or
                any(r.get("requested_history_days") != self.args.min_market_history_days or
                    r.get("acquisition_status") not in ("SUCCESS", "UNAVAILABLE") or type(r.get("candles")) is not list or
                    r["acquisition_status"] == "UNAVAILABLE" and r["candles"] for r in records) or
                data.get("universe_snapshot", {}).get("sha256") != self.manifest["artifacts"]["universe"]["sha256"] or
                data.get("prescreen_artifact", {}).get("sha256") != self.manifest["artifacts"]["prescreen"]["sha256"]):
            raise RunError("FULL_COHORT_HISTORY_REQUIRED: cohort, parameters or provenance disagree")

    def validate_plan(self):
        plan, _ = read_artifact(self.paths["plan"])
        matches = [e for e in self.registry.load() if e["campaign_id"] == self.args.campaign_id and
                   e["event_type"] == "BATCH_PLANNED" and e["details"]["batch_id"] == plan.get("batch_id")]
        if (len(matches) != 1 or plan.get("campaign_id") != self.args.campaign_id or plan.get("mode") != "DISCOVERY" or
                matches[0]["mode"] != "DISCOVERY" or matches[0]["details"]["selected_symbols"] != plan.get("selected_symbols") or
                matches[0]["details"]["plan_sha256"] != hashlib.sha256(encoded(plan)).hexdigest() or
                matches[0]["recorded_at_utc"] != plan.get("generated_at_utc") or
                plan.get("prescreen_artifact", {}).get("sha256") != self.manifest["artifacts"]["prescreen"]["sha256"] or
                plan.get("requested_batch_size") != self.args.batch_size or
                plan.get("gate_version") != self.config["gate"]["version"] or plan.get("reference_cell") != self.config["gate"]["reference_cell"]):
            raise RunError("PLAN_ARTIFACT_REGISTRY_DISAGREEMENT: never replan")
        if self.manifest["batch_id"] is not None and (self.manifest["batch_id"] != plan["batch_id"] or self.manifest["selected_symbols"] != plan["selected_symbols"]):
            raise RunError("MANIFEST_PLAN_DISAGREEMENT")
        first_plan = self.manifest["batch_id"] is None
        self.manifest["batch_id"], self.manifest["selected_symbols"] = plan["batch_id"], plan["selected_symbols"]
        if first_plan:
            self.manifest["registrations"] = {s: {"state": "NONE", "result": None} for s in plan["selected_symbols"]}

    def reconcile(self):
        if self.manifest["batch_id"] is None:
            return {}
        sources = [self.manifest["artifacts"][key] for key in ("r2", "capture_summary", "capture_raw")] if "r2" in self.manifest["artifacts"] else None
        states = registration_states(self.registry.load(), self.args.campaign_id, self.manifest["batch_id"],
                                     self.manifest["selected_symbols"], sources, self.manifest["capture_session_id"])
        for symbol, row in states.items():
            if row["state"] == "PARTIAL":
                self.manifest["registrations"][symbol] = row
                raise RunError(f"PARTIAL_REGISTRATION: {symbol}; expected exactly four ordered events; never replay or repair")
        for symbol, saved in self.manifest["registrations"].items():
            if symbol not in states or saved["state"] == "COMPLETE" and states[symbol] != saved:
                raise RunError(f"MANIFEST_REGISTRATION_DISAGREEMENT: {symbol}")
        return states

    def validate_capture(self):
        self.sources_unchanged()
        data, _ = read_artifact(self.paths["capture_summary"])
        if (type(data.get("symbols")) is not list or len(set(data["symbols"])) != len(data["symbols"]) or
                set(data["symbols"]) != set(self.manifest["selected_symbols"])):
            raise RunError("CAPTURE_PLAN_SYMBOL_MISMATCH")
        manager.acquisition_provenance(data, self.paths["capture_raw"], self.paths["capture_summary"])
        interval = manager.raw_capture_identity(data, self.paths["capture_raw"])
        plan, _ = read_artifact(self.paths["plan"])
        if utc(interval["capture_start"]) < utc(plan["generated_at_utc"]) or utc(interval["capture_end"]) > utc(self.clock()):
            raise RunError("CAPTURE_PLAN_INTERVAL_MISMATCH")
        if self.manifest["capture_session_id"] is not None and self.manifest["capture_session_id"] != interval["session_id"]:
            raise RunError("CAPTURE_SESSION_MISMATCH")
        self.manifest["capture_session_id"] = interval["session_id"]
        return data

    def acquisition_event(self):
        rows = [e for e in self.registry.load() if e["event_type"] == "ACQUISITION_FAILED" and
                e["details"]["summary_sha256"] == self.manifest["artifacts"]["capture_summary"]["sha256"]]
        if not rows:
            return None
        sources = [self.manifest["artifacts"][key] for key in ("capture_summary", "capture_raw")]
        if len(rows) != 1 or rows[0]["campaign_id"] != self.args.campaign_id or rows[0]["details"]["batch_id"] != self.manifest["batch_id"] or rows[0]["source_artifacts"] != sources:
            raise RunError("ACQUISITION_ARTIFACT_REGISTRY_DISAGREEMENT")
        return rows[0]

    def capture(self):
        if self.done("capture"):
            return self.validate_capture()
        previous = self.manifest["stages"]["capture"]["state"]
        if previous == "FAILED":
            raise RunError(self.manifest["capture_outcome"] or "CAPTURE_INTERRUPTED")
        if previous == "STARTED":
            if not self.paths["capture_summary"].is_file() or not self.paths["capture_raw"].is_file():
                self.manifest["capture_outcome"] = "CAPTURE_INTERRUPTED"
                raise RunError("CAPTURE_INTERRUPTED: no complete saved artifacts; start a fresh run directory manually, never resume capture")
        else:
            if self.paths["capture_raw"].exists() or self.paths["capture_summary"].exists():
                raise RunError("UNOWNED_CAPTURE_ARTIFACT: never overwrite")
            self.sources_unchanged()
            self.stage_start("capture")
            try:
                self.command("capture", "research.run_mexc_validated_capture", ["--symbols", *self.manifest["selected_symbols"],
                    "--duration-seconds", self.args.capture_duration_seconds, "--recovery-policy", "FAIL_STOP",
                    "--transport-recovery-policy", "FAIL_STOP", "--record-band-bps", 100,
                    "--record-max-levels-per-side", 5000, "--output", self.paths["capture_raw"]], allow_failure=True)
            except (Exception, KeyboardInterrupt):
                if not self.paths["capture_summary"].is_file():
                    self.manifest["capture_outcome"] = "CAPTURE_INTERRUPTED"
                    raise RunError("CAPTURE_INTERRUPTED: operator must start a fresh run directory; no automatic rerun") from None
                # A complete component artifact can survive an executor/process interruption.
        if not self.paths["capture_summary"].is_file() or not self.paths["capture_raw"].is_file():
            self.manifest["capture_outcome"] = "CAPTURE_INTERRUPTED"
            raise RunError("CAPTURE_INTERRUPTED: capture summary/raw missing; manual fresh run required")
        data = self.validate_capture()
        self.remember("capture_raw", "capture_summary")
        self.stage_done("capture")
        return data

    def handle_capture(self, data):
        if self.done("capture_handling"):
            if self.manifest["capture_outcome"] == "ACQUISITION_FAILURE_REGISTERED" and self.acquisition_event() is None:
                raise RunError("ACQUISITION_EVENT_MISSING")
            return
        self.stage_start("capture_handling")
        if data.get("status") == "COMPLETE" and number(data.get("receive_window_seconds"), minimum=0) is not None and data["receive_window_seconds"] > 0:
            validate_summary(data, tuple(self.manifest["selected_symbols"]))
            self.manifest["capture_outcome"] = "COMPLETE"
        elif (data.get("status") != "COMPLETE" and number(data.get("receive_window_seconds"), minimum=0) == 0 and
                type(data.get("error")) is str and data["error"].startswith("TimeoutError: authoritative seed/two-push integrity gate timed out")):
            event = self.acquisition_event()
            if event is None:
                code, output = self.command("capture_handling", "research.discovery_manager", [*self.manager_args("register-acquisition-failure"),
                    "--batch-id", self.manifest["batch_id"], "--summary", self.paths["capture_summary"],
                    "--raw-capture", self.paths["capture_raw"]], mutation=True, allow_failure=True)
                response = strict_json(output.strip())
                if code != 0 or response.get("event_type") != "ACQUISITION_FAILED":
                    self.manifest["capture_outcome"] = "CAPTURE_FAILED_UNSUPPORTED"
                    raise RunError(f"CAPTURE_FAILED_UNSUPPORTED: acquisition registration rejected: {response}")
                event = self.acquisition_event()
            if event is None:
                raise RunError("ACQUISITION_EVENT_MISSING")
            self.manifest["acquisition_result"] = event
            self.manifest["capture_outcome"] = "ACQUISITION_FAILURE_REGISTERED"
        else:
            self.manifest["capture_outcome"] = "CAPTURE_INTERRUPTED" if data.get("close_reason") == "INTERRUPTED" else "CAPTURE_FAILED_UNSUPPORTED"
            raise RunError(f"{self.manifest['capture_outcome']}: preserved artifacts; manually start a fresh run directory/new plan")
        self.stage_done("capture_handling")

    def validate_r2(self, folder):
        report_path, markdown, ledger, profile_path = [folder / name for name in ("r2.json", "r2.md", "r2.ledger.jsonl", "r2.profile.json")]
        if not all(p.is_file() for p in (report_path, markdown, ledger, profile_path)):
            raise RunError("R2_OUTPUTS_INCOMPLETE")
        report, _ = read_artifact(report_path)
        profile, _ = read_artifact(profile_path)
        markdown.read_text(encoding="utf-8")
        metadata, config = report["metadata"], report["configuration"]
        cells = report["stateful_queue_free_proxy"]["scenarios"]
        expected_cells = set(product(self.manifest["selected_symbols"], ("CONTINUOUS",), DISTANCES_BPS, REARM_DELAYS_MS, REQUOTE_LATENCIES_MS))
        actual_cells = [(c["symbol"], c["tick_mode"], c["distance_bps"], c["rearm_delay_ms"], c["requote_latency_ms"]) for c in cells]
        ledger_rows = 0
        with ledger.open(encoding="utf-8") as stream:
            for line in stream:
                row = strict_json(line)
                if row.get("event_type") != "FILL" or row.get("symbol") not in self.manifest["selected_symbols"]:
                    raise RunError("R2_LEDGER_CONTRACT_MISMATCH")
                ledger_rows += 1
        if (metadata.get("analyzer") != "QUOTE_DISTANCE_FILL_PROXY_V2_R2" or metadata.get("session_id") != self.manifest["capture_session_id"] or
                Path(metadata.get("input", "")).resolve() != self.paths["capture_raw"] or
                Path(metadata.get("summary", "")).resolve() != self.paths["capture_summary"] or
                metadata.get("raw_sha256") != self.manifest["artifacts"]["capture_raw"]["sha256"] or
                metadata.get("summary_sha256") != self.manifest["artifacts"]["capture_summary"]["sha256"] or
                config.get("distances_bps") != list(DISTANCES_BPS) or config.get("rearm_delays_ms") != list(REARM_DELAYS_MS) or
                config.get("requote_latencies_ms") != list(REQUOTE_LATENCIES_MS) or config.get("symbols") != self.manifest["selected_symbols"] or
                positive_decimal(config.get("capital_budget_usdt_decimal")) != positive_decimal(self.config["capital_budget_usdt_decimal"]) or
                report.get("capture_validation", {}).get("counts_match") is not True or
                report["journal"].get("mode") != "fills" or report["ledger"].get("sha256") != sha256_file(ledger) or
                report["journal"].get("sha256") != report["ledger"]["sha256"] or
                report["journal"].get("persisted_row_count") != ledger_rows or report["journal"].get("fill_event_count") != ledger_rows or
                report["ledger"].get("row_count") != ledger_rows or
                len(actual_cells) != len(expected_cells) or set(actual_cells) != expected_cells or
                any(positive_decimal(c.get("capital_budget_usdt_decimal")) != positive_decimal(self.config["capital_budget_usdt_decimal"]) for c in cells) or
                profile.get("format") != "R2_AGGREGATE_PROFILE_V1" or profile.get("profile_schema_version") != 1 or
                profile.get("journal_mode") != "fills" or profile.get("instrumentation", {}).get("tracemalloc_enabled") is not False or
                profile.get("symbol_count") != len(self.manifest["selected_symbols"]) or
                profile.get("observed_scenario_count") != len(actual_cells) or
                profile.get("fill_event_count") != ledger_rows or profile.get("persisted_journal_rows") != ledger_rows or
                profile.get("output_bytes") != {"json": report_path.stat().st_size, "markdown": markdown.stat().st_size, "ledger": ledger.stat().st_size} or
                profile.get("scenario_count") != len(self.manifest["selected_symbols"]) * len(DISTANCES_BPS) * len(REARM_DELAYS_MS) * len(REQUOTE_LATENCIES_MS)):
            raise RunError("R2_REPORT_PROFILE_CONTRACT_MISMATCH")
        return report

    def r2(self):
        final, scratch = self.output / "r2", self.output / "r2.partial"
        if self.done("r2"):
            report = self.validate_r2(final)
            return
        previous = self.manifest["stages"]["r2"]["state"]
        if final.exists():
            if previous != "STARTED" or scratch.exists():
                raise RunError("R2_PUBLICATION_DISAGREEMENT: never overwrite published evidence")
            report = self.validate_r2(final)
        else:
            if scratch.exists():
                if previous != "STARTED" or scratch.is_symlink() or scratch.resolve().parent != self.output:
                    raise RunError("UNOWNED_R2_SCRATCH: no deletion")
                # This fixed, verified child is explicitly runner-owned scratch only.
                if any(p.is_symlink() or not p.resolve().is_relative_to(scratch.resolve()) for p in scratch.rglob("*")):
                    raise RunError("R2_SCRATCH_SYMLINK: preserved; operator review required")
                shutil.rmtree(scratch)
            self.stage_start("r2")
            scratch.mkdir()
            self.command("r2", "research.analyze_quote_distance_fill_proxy_v2_r2", ["--input", self.paths["capture_raw"],
                "--summary", self.paths["capture_summary"], "--symbols", *self.manifest["selected_symbols"],
                "--capital-budget-usdt", self.config["capital_budget_usdt_decimal"], "--journal-mode", "fills",
                "--output-json", scratch / "r2.json", "--output-md", scratch / "r2.md",
                "--output-ledger-jsonl", scratch / "r2.ledger.jsonl", "--profile-json", scratch / "r2.profile.json"])
            report = self.validate_r2(scratch)
            # The entire verified set becomes visible together; economic bytes are not rewritten.
            if final.exists():
                raise RunError("R2_FINAL_ALREADY_EXISTS")
            os.rename(scratch, final)
        self.manifest["r2_producer_ledger_path"] = report["ledger"]["path"]
        self.remember("r2", "r2_md", "r2_ledger", "r2_profile")
        self.stage_done("r2")

    def register(self):
        if self.done("registration"):
            states = self.reconcile()
            if any(row["state"] != "COMPLETE" for row in states.values()):
                raise RunError("REGISTRATION_STAGE_DISAGREEMENT")
            return
        states = self.reconcile()  # All symbols, before the first mutation.
        for symbol in self.manifest["selected_symbols"]:
            if states[symbol]["state"] == "COMPLETE":
                self.manifest["registrations"][symbol] = states[symbol]
                self.verify_checkpoint()
                self.checkpoint()
                self.save()
                continue
            self.stage_start("registration", symbol=symbol)
            _, output = self.command("registration", "research.discovery_manager", [*self.manager_args("register-r2"),
                "--batch-id", self.manifest["batch_id"], "--symbol", symbol, "--report", self.paths["r2"],
                "--summary", self.paths["capture_summary"], "--raw-capture", self.paths["capture_raw"]], mutation=True)
            response = strict_json(output.strip())
            if response.get("result") not in ("PASS", "FAIL", "NOT_EVALUABLE"):
                raise RunError(f"REGISTRATION_REJECTED: {symbol}")
            states = self.reconcile()
            if states[symbol]["state"] != "COMPLETE" or states[symbol]["result"] != response["result"]:
                raise RunError(f"REGISTRATION_COMMAND_DISAGREEMENT: {symbol}")
            self.manifest["registrations"][symbol] = states[symbol]
            self.verify_checkpoint()
            self.checkpoint()
            self.save()
        self.stage_done("registration")

    def finish(self, outcome):
        for key in ("capture", "capture_handling", "r2", "registration"):
            if not self.done(key):
                self.stage_done(key, skipped=True)
        if not self.done("status"):
            if self.paths["status"].exists() and self.manifest["stages"]["status"]["state"] != "STARTED":
                raise RunError("UNOWNED_STATUS_ARTIFACT")
            if not self.paths["status"].exists():
                self.stage_start("status")
                self.command("status", "research.discovery_manager", [*self.manager_args("status"), "--output", self.paths["status"]])
            status, _ = read_artifact(self.paths["status"])
            actual = manager.status(self.registry, self.args.campaign_id, utc(status["generated_at_utc"]))
            if actual != status:
                raise RunError("STATUS_ARTIFACT_REGISTRY_DISAGREEMENT")
            self.manifest["final_statuses"] = {s: row["status"] for s, row in status["symbols"].items()}
            self.remember("status")
            self.stage_done("status")
        status, _ = read_artifact(self.paths["status"])
        prescreen, _ = read_artifact(self.paths["prescreen"])
        history, _ = read_artifact(self.paths["history"])
        capture = read_artifact(self.paths["capture_summary"])[0] if "capture_summary" in self.manifest["artifacts"] else {}
        summary = {"summary_schema_version": 1, "campaign_id": self.args.campaign_id, "batch_id": self.manifest["batch_id"],
            "selected_symbols": self.manifest["selected_symbols"], "prescreen_count": len(prescreen["prescreen_candidates"]),
            "history_successes": sum(r["acquisition_status"] == "SUCCESS" for r in history["records"]),
            "history_unavailable": sum(r["acquisition_status"] == "UNAVAILABLE" for r in history["records"]),
            "capture_outcome": self.manifest["capture_outcome"], "capture_elapsed_seconds": capture.get("elapsed_seconds"),
            "capture_receive_window_seconds": capture.get("receive_window_seconds"),
            "recorder_dropped_events": capture.get("recorder_health", {}).get("dropped_event_count"),
            "recorder_rejected_events": capture.get("recorder_health", {}).get("rejected_event_count"),
            "max_queue_backlog": capture.get("max_queue_backlog"), "bootstrap_requests": capture.get("bootstrap_requests"),
            "r2_artifact": self.manifest["artifacts"].get("r2"), "r2_profile": self.manifest["artifacts"].get("r2_profile"),
            "registrations": self.manifest["registrations"], "campaign_counts": status["campaign_counts"],
            "awaiting_confirmation": status["awaiting_confirmation"], "research_outcome": outcome, "interpretation": INTERPRETATION}
        if not self.done("summary"):
            if self.paths["summary"].exists():
                if self.manifest["stages"]["summary"]["state"] != "STARTED" or read_artifact(self.paths["summary"])[0] != summary:
                    raise RunError("SUMMARY_PUBLICATION_DISAGREEMENT")
            else:
                self.stage_start("summary")
                publish_json(self.paths["summary"], summary)
            self.remember("summary")
            self.stage_done("summary")
        elif read_artifact(self.paths["summary"])[0] != summary:
            raise RunError("SUMMARY_MANIFEST_DISAGREEMENT")
        self.manifest["research_outcome"] = outcome
        self.manifest["failure"] = None
        self.save()
        return summary

    def flow(self):
        if self.manifest["capture_outcome"] in ("CAPTURE_FAILED_UNSUPPORTED", "CAPTURE_INTERRUPTED"):
            raise RunError(f"{self.manifest['capture_outcome']}: terminal capture outcome; use a fresh run directory manually")
        self.reconcile()
        self.evidence_stage("universe", "research.export_discovery_inputs", ["universe", "--output", self.paths["universe"]], self.validate_universe)
        if not self.done("universe_import"):
            self.stage_start("universe_import")
            self.command("universe_import", "research.discovery_manager", [*self.manager_args("refresh-universe"),
                "--input", self.paths["universe"], "--refresh-universe"], mutation=True)
            self.stage_done("universe_import")
        self.evidence_stage("prescreen", "research.run_pair_selection", ["--prescreen-only", "--selector-config", self.args.selector_config.resolve(),
            "--budget", self.args.budget, "--min-quote-volume", self.args.min_quote_volume,
            "--min-spread-bps", self.args.min_spread_bps, "--max-spread-bps", self.args.max_spread_bps,
            "--max-depth-participation-ratio", self.args.max_depth_participation_ratio, "--output", self.paths["prescreen"]], self.validate_prescreen)
        self.evidence_stage("history", "research.export_discovery_inputs", ["history", "--universe-snapshot", self.paths["universe"],
            "--prescreen", self.paths["prescreen"], "--min-market-history-days", self.args.min_market_history_days,
            "--output", self.paths["history"]], self.validate_history)
        if not self.done("history_import"):
            self.stage_start("history_import")
            self.command("history_import", "research.discovery_manager", [*self.manager_args("refresh-history"),
                "--input", self.paths["history"], "--refresh-history"], mutation=True)
            self.stage_done("history_import")
        self.evidence_stage("plan", "research.discovery_manager", [*self.manager_args("plan"),
            "--prescreen", self.paths["prescreen"], "--batch-size", self.args.batch_size, "--output", self.paths["plan"]], self.validate_plan)
        self.reconcile()
        if not self.manifest["selected_symbols"]:
            return self.finish("NO_ELIGIBLE_SYMBOLS")
        capture = self.capture()
        self.handle_capture(capture)
        if self.manifest["capture_outcome"] == "ACQUISITION_FAILURE_REGISTERED":
            return self.finish("ACQUISITION_FAILURE_REGISTERED")
        self.r2()
        self.register()
        return self.finish("BATCH_REGISTERED")

    def run(self):
        with state_lock(self.state_dir, self.output, self.clock()):
            self.load_or_create()
            try:
                return self.flow()
            except (Exception, KeyboardInterrupt) as error:
                if self.manifest["stages"]["registration"]["state"] == "STARTED":
                    try:
                        self.reconcile()
                    except Exception as reconciliation_error:
                        error = reconciliation_error
                self.manifest["failure"] = {"type": type(error).__name__, "message": str(error), "at_utc": stamp(self.clock())}
                if self.manifest["capture_outcome"] in ("CAPTURE_INTERRUPTED", "CAPTURE_FAILED_UNSUPPORTED"):
                    self.manifest["research_outcome"] = self.manifest["capture_outcome"]
                    self.manifest["stages"]["capture_handling"]["state"] = "FAILED"
                    for key in ("capture_raw", "capture_summary"):
                        if self.paths[key].is_file():
                            self.remember(key)
                self.save()
                raise


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--state-dir", type=Path, required=True)
    cli.add_argument("--campaign-id", required=True)
    cli.add_argument("--selector-config", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    cli.add_argument("--batch-size", type=int, default=3, help="operational size; above three warns, without a capacity claim")
    for name, default in (("budget", 10), ("min-quote-volume", 500000), ("min-spread-bps", 8), ("max-spread-bps", 25),
                          ("max-depth-participation-ratio", 0.06666666666666667), ("capture-duration-seconds", 1800)):
        cli.add_argument(f"--{name}", type=float, default=default)
    cli.add_argument("--min-market-history-days", type=int, default=30)
    return cli


def main(argv=None, *, executor=execute, clock=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if (args.batch_size <= 0 or args.min_market_history_days <= 0 or any(not math.isfinite(getattr(args, key)) or getattr(args, key) < 0 for key in (
            "budget", "min_quote_volume", "min_spread_bps", "max_spread_bps", "max_depth_participation_ratio", "capture_duration_seconds")) or
                args.budget <= 0 or args.capture_duration_seconds <= 0 or not 0 < args.max_depth_participation_ratio <= 1 or args.min_spread_bps > args.max_spread_bps):
            raise RunError("invalid finite positive operational/prescreen parameters")
        runner = BatchRunner(args, executor=executor, clock=clock)
        result = runner.run()
    except (Exception, KeyboardInterrupt) as error:
        print(f"discovery batch failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
