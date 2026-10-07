"""Controlled offline market discovery v1: plan and record, never trade/capture."""

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import subprocess

from pair_selection.selector_files.market_universe_updated import filter_gate0
from pair_selection.selector_files.market_history import evaluate_market_history
from research.research_files.discovery_gate import (
    DEFAULTS, GATE_VERSION, campaign_configuration, evaluate_gate, number, verify_campaign,
)
from research.research_files.discovery_state import (
    Registry, STRUCTURAL_REASONS, atomic_write, campaign, counters, encoded,
    read_artifact, replay, stamp, strict_json, utc,
)
from research.research_files.quote_distance_fill_proxy import validate_summary

CACHE_SCHEMA = 1


def git_head():
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def init_campaign(registry, campaign_id, now, budget, **configuration):
    return registry.append("CAMPAIGN_CREATED", campaign_id, now, git_commit=git_head(),
        details={"configuration": campaign_configuration(budget, **configuration),
                 "selector_version": "pair_selector_live_runner_v1", "priors_validated": False})


def cache_path(directory):
    return Path(directory) / "market_universe_cache.json"


def load_cache(directory):
    path = cache_path(directory)
    if not path.exists():
        return {"cache_schema_version": CACHE_SCHEMA, "universe": None, "history": {}}
    cache, _ = read_artifact(path)
    if cache.get("cache_schema_version") != CACHE_SCHEMA or type(cache.get("history")) is not dict:
        raise ValueError("invalid market cache schema; explicit refresh required")
    return cache


def fresh(timestamp, now, hours):
    age = utc(now) - utc(timestamp)
    return timedelta(0) <= age < timedelta(hours=hours)


def refresh_universe(directory, input_path, now, config, *, force=False):
    """Import explicit saved CCXT metadata/API evidence, using frozen Gate 0."""
    source, identity = read_artifact(input_path)
    timestamp = stamp(source["generated_at_utc"])
    if utc(timestamp) > utc(now) or type(source.get("source_id")) is not str:
        raise ValueError("invalid universe source timestamp/identifier")
    markets, api_symbols = source.get("markets"), source.get("api_symbols")
    if type(markets) is not dict or type(api_symbols) is not list:
        raise ValueError("universe requires markets mapping and api_symbols list")
    cache = load_cache(directory)
    previous = cache["universe"]
    if not force and previous and previous["artifact"]["sha256"] == identity["sha256"] and fresh(previous["evidence_at_utc"], now, config["universe_cache_ttl_hours"]):
        reconcile_structural_evidence(directory, previous, now)
        return {"cache_hits": len(previous["markets"]), "cache_misses": 0}
    eligible, statistics = filter_gate0(markets, api_symbols)
    kept = {}
    for symbol, market in sorted(markets.items()):
        if type(market) is not dict or not market.get("id") or not market.get("base") or not market.get("quote"):
            raise ValueError(f"missing market identity: {symbol}")
        reason = ("NOT_SPOT" if not market.get("spot") else "NOT_USDT" if market.get("quote") != "USDT"
                  else "INACTIVE_OR_DELISTED" if not market.get("active")
                  else "API_TRADING_UNAVAILABLE" if market["id"] not in api_symbols
                  else "LIMIT_MAKER_UNSUPPORTED" if "LIMIT_MAKER" not in (market.get("info") or {}).get("orderTypes", []) else None)
        kept[symbol] = {"market_id": market["id"], "base": market["base"], "quote": market["quote"],
            "spot": bool(market.get("spot")), "active": bool(market.get("active")),
            "api_enabled": market["id"] in api_symbols, "limit_maker_supported": reason != "LIMIT_MAKER_UNSUPPORTED" and "LIMIT_MAKER" in (market.get("info") or {}).get("orderTypes", []),
            "eligible": symbol in eligible, "reason_code": reason}
    cache["universe"] = {"evidence_at_utc": timestamp, "source_id": source["source_id"],
        "source_version": source.get("source_version"), "artifact": identity,
        "statistics": statistics, "markets": kept}
    # Identity changes invalidate history even when the spelling of a symbol survives.
    cache["history"] = {symbol: proof for symbol, proof in cache["history"].items()
                        if symbol in kept and proof["market_id"] == kept[symbol]["market_id"]}
    atomic_write(cache_path(directory), cache)
    reconcile_structural_evidence(directory, cache["universe"], now)
    return {"cache_hits": 0, "cache_misses": len(kept)}


def reconcile_structural_evidence(directory, universe, now):
    """An explicit refresh can clear an obsolete structural finding, never promote."""
    registry = Registry(directory)
    findings = {}
    for event in registry.load():
        if event["event_type"] == "SYMBOL_DROPPED_AFTER_PROFILE" and set(event["reason_codes"]) & STRUCTURAL_REASONS:
            findings[event["symbol"]] = event
        elif event["event_type"] == "STRUCTURAL_ELIGIBILITY_REFRESHED":
            findings.pop(event["symbol"], None)
    for symbol, event in sorted(findings.items()):
        market = universe["markets"].get(symbol)
        if market and market["eligible"] and utc(universe["evidence_at_utc"]) > utc(event["recorded_at_utc"]):
            registry.append("STRUCTURAL_ELIGIBILITY_REFRESHED", event["campaign_id"], now,
                symbol=symbol, result="ELIGIBLE_RECHECKED", reason_codes=["NEWER_STRUCTURAL_EVIDENCE"],
                source_artifacts=[universe["artifact"]], details={"market_id": market["market_id"],
                    "evidence_at_utc": universe["evidence_at_utc"]})


def history_hit(cache, symbol, required_days, now, config):
    proof = cache["history"].get(symbol)
    market = (cache.get("universe") or {}).get("markets", {}).get(symbol)
    return bool(proof and market and proof["market_id"] == market["market_id"]
        and proof["requested_history_days"] >= required_days
        and proof["evidence"]["history_gate_status"] == "PASS_HISTORY_PROVEN"
        and fresh(proof["evidence_at_utc"], now, config["history_cache_ttl_days"] * 24))


def refresh_history(directory, input_path, now, config, *, force=False):
    source, identity = read_artifact(input_path)
    timestamp = stamp(source["generated_at_utc"])
    if utc(timestamp) > utc(now) or not source.get("source_id") or type(source.get("records")) is not list:
        raise ValueError("invalid saved history evidence")
    cache, hits, misses = load_cache(directory), 0, 0
    for row in source["records"]:
        symbol, days = row["symbol"], row["requested_history_days"]
        market = (cache["universe"] or {}).get("markets", {}).get(symbol)
        if not market or row["market_id"] != market["market_id"]:
            raise ValueError("history market identity missing/mismatched")
        if not force and history_hit(cache, symbol, days, now, config):
            hits += 1
            continue
        reference_ms = int(utc(timestamp).timestamp() * 1000)
        evidence = evaluate_market_history(row["candles"], reference_ms, days)
        # Only successful proofs enter this cache; failure is not a blacklist.
        if evidence["history_gate_status"] == "PASS_HISTORY_PROVEN":
            cache["history"][symbol] = {"market_id": market["market_id"], "requested_history_days": days,
                "evidence_at_utc": timestamp, "source_id": source["source_id"],
                "source_version": source.get("source_version"), "artifact": identity, "evidence": evidence}
        else:
            cache["history"].pop(symbol, None)
        misses += 1
    atomic_write(cache_path(directory), cache)
    return {"cache_hits": hits, "cache_misses": misses}


def prescreen_artifact(path):
    data, identity = read_artifact(path)
    metadata, counts = data.get("metadata", {}), data.get("pipeline_counts", {})
    rows = data.get("prescreen_candidates")
    if metadata.get("format") != "pair_selector_live_runner_v1" or type(rows) is not list:
        raise ValueError("requires saved pair_selector_live_runner_v1 full prescreen artifact")
    if type(counts.get("prescreen_candidate_count")) is not int or len(rows) != counts["prescreen_candidate_count"]:
        raise ValueError("FULL_PRESCREEN_REQUIRED: exported list does not reconcile with full candidate count")
    if type(counts.get("eligible_markets")) is not int or counts["eligible_markets"] < len(rows):
        raise ValueError("structural universe size is missing/inconsistent")
    # Older selector files call this UTC but serialize a local aware offset.
    source_time = datetime.fromisoformat(metadata["utc_start"].replace("Z", "+00:00"))
    if source_time.tzinfo is None:
        raise ValueError("prescreen timestamp must have an explicit timezone")
    timestamp = stamp(source_time.astimezone(timezone.utc))
    if not metadata.get("entrypoint"):
        raise ValueError("prescreen source identifier missing")
    symbols, ranks = set(), []
    for row in rows:
        symbol, rank = row.get("symbol"), row.get("prescreen_rank")
        if type(symbol) is not str or not symbol or symbol in symbols or type(rank) is not int or rank < 1:
            raise ValueError("invalid/duplicate prescreen symbol or rank")
        if number(row.get("spread_bps"), minimum=0) is None or number(row.get("quote_volume"), minimum=0) is None:
            raise ValueError("prescreen metrics are missing/nonfinite")
        symbols.add(symbol)
        ranks.append(rank)
    if ranks and max(ranks) > len(rows):
        raise ValueError("prescreen rank exceeds full candidate count")
    identity.update(generated_at_utc=timestamp, source_id=metadata["entrypoint"], git_commit=metadata.get("git_head"))
    return sorted(rows, key=lambda r: (r["prescreen_rank"], r["symbol"])), identity, counts["eligible_markets"]


def build_plan(events, campaign_id, rows, identity, universe_size, cache, now, batch_size,
               *, mode="DISCOVERY", symbols=()):
    config = campaign(events, campaign_id)
    if mode not in ("DISCOVERY", "CONFIRMATION") or type(batch_size) is not int or batch_size <= 0:
        raise ValueError("invalid plan mode/batch size")
    if utc(identity["generated_at_utc"]) > utc(now):
        raise ValueError("prescreen timestamp is in the future")
    universe = cache.get("universe")
    if not universe or not fresh(universe["evidence_at_utc"], now, config["universe_cache_ttl_hours"]):
        raise ValueError("UNIVERSE_CACHE_MISS_OR_EXPIRED: explicit refresh-universe required; plan performs no network calls")
    if mode == "CONFIRMATION" and (not symbols or len(set(symbols)) != len(symbols)):
        raise ValueError("confirmation requires explicitly named, unique symbols")
    if mode == "DISCOVERY" and symbols:
        raise ValueError("discovery uses the full ordered prescreen; explicit symbols belong to confirmation")
    states = replay(events, now, config, campaign_id)
    selected, skipped, hits, misses = [], [], 0, 0
    row_symbols = {r["symbol"] for r in rows}
    if set(symbols) - row_symbols:
        raise ValueError("explicit confirmation symbol is absent from saved prescreen")
    for row in sorted(rows, key=lambda r: (r["prescreen_rank"], r["symbol"])):
        symbol = row["symbol"]
        state = states.get(symbol, {"status": "NEVER_OBSERVED", "ttl_active": {}, "structural_reason": None})
        status, active = state["status"], state["ttl_active"]
        market = universe["markets"].get(symbol)
        reason = None
        if market is None:
            misses += 1
            reason = "STRUCTURAL_CACHE_MISS"
        else:
            hits += 1
            if not market["eligible"] or state["structural_reason"]:
                reason = "STRUCTURAL_INELIGIBLE"
        if reason is None and mode == "CONFIRMATION":
            if symbol not in symbols:
                reason = "NOT_EXPLICIT_CONFIRMATION_SELECTION"
            elif status != "DISCOVERY_CANDIDATE":
                reason = "CONFIRMATION_REQUIRES_DISCOVERY_CANDIDATE"
        if reason is None and mode == "DISCOVERY":
            if status == "DISCOVERY_CANDIDATE":
                reason = "AWAITING_CONFIRMATION"
            elif status == "CONFIRMED_CANDIDATE":
                reason = "ALREADY_CONFIRMED"
            elif status in ("CONFIRMATION_FAILED", "CONFIRMATION_NOT_EVALUABLE"):
                reason = "NEW_RESEARCH_DECISION_REQUIRED"
            else:
                for key, code in (("calibration", "CALIBRATION_TTL_ACTIVE"), ("warmup_failure", "WARMUP_TTL_ACTIVE"),
                                  ("dynamic_failure", "DYNAMIC_FAILURE_TTL_ACTIVE"), ("latest_observation", "RECENTLY_OBSERVED"),
                                  ("acquisition_failure", "ACQUISITION_FAILURE_TTL_ACTIVE")):
                    if active.get(key):
                        reason = code
                        break
        required = config["min_market_history_days"]
        if reason is None and required is not None:
            if history_hit(cache, symbol, required, now, config):
                hits += 1
            else:
                misses += 1
                reason = "HISTORY_PROOF_MISSING_EXPIRED_OR_WEAKER"
        if reason is None and len(selected) >= batch_size:
            reason = "BATCH_LIMIT_REACHED"
        context = {"symbol": symbol, "prescreen_rank": row["prescreen_rank"],
                   "prescreen_metrics": {"spread_bps": row["spread_bps"], "quote_volume": row["quote_volume"]},
                   "registry_status_before_selection": status}
        if reason:
            skipped.append({**context, "reason_code": reason})
        else:
            selected.append({**context, "selection_reason": "EXPLICIT_CONFIRMATION" if mode == "CONFIRMATION" else "NEXT_ELIGIBLE_UNSEEN_OR_TTL_EXPIRED"})
    plan = {"plan_schema_version": 1, "campaign_id": campaign_id, "mode": mode,
        "generated_at_utc": stamp(now), "prescreen_artifact": deepcopy(identity),
        "requested_batch_size": batch_size, "selected_symbols": [r["symbol"] for r in selected],
        "selected": selected, "skipped": skipped, "skipped_counts": dict(sorted(Counter(r["reason_code"] for r in skipped).items())),
        "universe_sizes": {"structural_universe_size_at_prescreen": universe_size, "prescreen_eligible_size": len(rows)},
        "gate_version": config["gate"]["version"], "reference_cell": deepcopy(config["gate"]["reference_cell"]),
        "cache_hits": hits, "cache_misses": misses, "tested_to_date": counters(events, campaign_id)}
    plan["batch_id"] = hashlib.sha256(encoded(plan)).hexdigest()
    return plan


def plan_batch(registry, campaign_id, input_path, now, batch_size, *, mode="DISCOVERY", symbols=()):
    rows, identity, universe_size = prescreen_artifact(input_path)
    plan = build_plan(registry.load(), campaign_id, rows, identity, universe_size,
                      load_cache(registry.path.parent), now, batch_size, mode=mode, symbols=symbols)
    registry.append("BATCH_PLANNED", campaign_id, now, mode=mode, git_commit=git_head(),
        source_artifacts=[identity], details={"batch_id": plan["batch_id"],
            "considered_symbols": [r["symbol"] for r in rows], "selected_symbols": plan["selected_symbols"],
            "universe_sizes": plan["universe_sizes"], "skipped": plan["skipped"], "plan_sha256": hashlib.sha256(encoded(plan)).hexdigest()})
    return plan


def require_batch(events, campaign_id, batch_id, symbol, mode):
    matches = [e for e in events if e["event_type"] == "BATCH_PLANNED" and e["campaign_id"] == campaign_id
               and e["mode"] == mode and e["details"]["batch_id"] == batch_id]
    if len(matches) > 1:
        raise ValueError("ambiguous batch event; cannot establish plan time")
    if len(matches) != 1 or symbol not in matches[0]["details"]["selected_symbols"]:
        raise ValueError("symbol/mode is not selected in the named batch")
    return matches[0]


def observation_timestamp(value):
    """Older selector artifacts have aware local offsets despite the UTC field name."""
    if type(value) is not str:
        raise ValueError("observation timestamp missing")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("observation timestamp requires an explicit timezone")
    return stamp(parsed.astimezone(timezone.utc))


def register_void(registry, campaign_id, artifact_path, now, *, reason="OBSERVED_BEFORE_PLAN"):
    events = registry.load()
    campaign(events, campaign_id)
    data, identity = read_artifact(artifact_path)
    metadata = data.get("metadata", {})
    if type(metadata) is not dict or metadata.get("format") != "pair_selector_live_runner_v1":
        raise ValueError("unknown void artifact format")
    if reason != "OBSERVED_BEFORE_PLAN":
        raise ValueError("unsupported void reason")
    start = observation_timestamp(metadata.get("utc_start"))
    end = observation_timestamp(metadata.get("utc_end"))
    if utc(end) <= utc(start) or utc(end) > utc(now):
        raise ValueError("invalid void observation interval")
    exposed = data.get("live_observation_symbols")
    if (type(exposed) is not list or not exposed or
            any(type(s) is not str or not s for s in exposed) or len(set(exposed)) != len(exposed)):
        raise ValueError("authoritative live-exposed symbols missing/invalid")
    if metadata.get("execution_mode") == "PRESCREEN_ONLY":
        raise ValueError("prescreen-only artifact contains no live exposure")
    if any(e["event_type"] == "RUN_VOIDED" and e["details"]["void_run_id"] == identity["sha256"] for e in events):
        raise ValueError("void artifact SHA-256 already registered")
    return registry.append("RUN_VOIDED", campaign_id, now,
        capture_start=start, capture_end=end, source_artifacts=[identity],
        git_commit=metadata.get("git_head"), result="EXCLUDED_FROM_CAMPAIGN_TESTS",
        reason_codes=[reason], details={"void_run_id": identity["sha256"],
            "source_format": metadata["format"], "source_entrypoint": metadata.get("entrypoint"),
            "exposed_symbols": exposed, "observation_interval_source": "artifact metadata.utc_start/utc_end"})


def register_profile(registry, campaign_id, batch_id, symbol, now, *, mode="DISCOVERY", drop_reason=None,
                     note=None, artifact_path=None):
    events = registry.load()
    batch = require_batch(events, campaign_id, batch_id, symbol, mode)
    existing = any(e["event_type"] == "SYMBOL_PROFILED" and e["campaign_id"] == campaign_id and e["symbol"] == symbol
                   and e["details"].get("batch_id") == batch_id for e in events)
    if existing and not drop_reason:
        raise ValueError("profile already registered; do not overwrite historical results")
    if drop_reason and any(e["event_type"] in ("SYMBOL_DROPPED_AFTER_PROFILE", "CAPTURE_REGISTERED")
        and e["campaign_id"] == campaign_id and e["symbol"] == symbol
        and e["details"].get("batch_id") == batch_id for e in events):
        raise ValueError("profile already dropped/captured; cannot overwrite its outcome")
    sources = []
    if artifact_path:
        artifact, source = read_artifact(artifact_path)
        sources = [source]
        metadata = artifact.get("metadata", {})
        if type(metadata) is not dict:
            raise ValueError("invalid profile metadata")
        # utc_start is the explicit observation-boundary contract; never use mtime.
        if metadata.get("utc_start") is not None:
            start = observation_timestamp(metadata["utc_start"])
            if utc(start) < utc(batch["recorded_at_utc"]):
                registry.append("REGISTRATION_REJECTED", campaign_id, now, mode=mode, symbol=symbol,
                    source_artifacts=sources, result="REJECTED", reason_codes=["OBSERVED_BEFORE_PLAN"],
                    details={"batch_id": batch_id, "profile_observation_start": start,
                             "batch_planned_at_utc": batch["recorded_at_utc"]})
                return {"result": "REJECTED", "reason_codes": ["OBSERVED_BEFORE_PLAN"]}
    previous = replay(events, now, campaign(events, campaign_id), campaign_id).get(symbol, {}).get("status", "NEVER_OBSERVED")
    if not existing:
        registry.append("SYMBOL_PROFILED", campaign_id, now, mode=mode, symbol=symbol,
            source_artifacts=sources, result="PROFILE_ATTEMPT_RECORDED", details={"batch_id": batch_id, "note": note})
    if drop_reason:
        new = "STRUCTURALLY_INELIGIBLE" if drop_reason in STRUCTURAL_REASONS else f"{mode}_NOT_EVALUABLE" if drop_reason == "WARMUP_FAILED" else f"{mode}_FAILED"
        registry.append("SYMBOL_DROPPED_AFTER_PROFILE", campaign_id, now, mode=mode, symbol=symbol,
            source_artifacts=sources, reason_codes=[drop_reason], result="DROPPED", previous_status=previous,
            new_status=new, details={"batch_id": batch_id, "note": note})
        registry.append("STATUS_TRANSITION", campaign_id, now, mode=mode, symbol=symbol,
            previous_status=previous, new_status=new, reason_codes=[drop_reason])
    return {"result": "PROFILE_REGISTERED"}


def capture_identity(report, summary, report_identity, summary_identity, raw_path=None):
    """Verify existing provenance and stream raw boundaries, without R2 calculations."""
    metadata = report.get("metadata", {})
    if type(metadata) is not dict:
        raise ValueError("R2_METADATA_MISSING_OR_INVALID")
    if metadata.get("summary_sha256") != summary_identity["sha256"]:
        raise ValueError("SUMMARY_SHA256_MISMATCH_OR_MISSING")
    path = Path(raw_path or metadata.get("input", ""))
    identity = raw_capture_identity(summary, path, report_metadata=metadata)
    identity["source_artifacts"] = [report_identity, summary_identity, *identity["source_artifacts"]]
    return identity


def raw_capture_identity(summary, path, *, report_metadata=None, boundary_records=None):
    """Stream only bytes and session boundaries; never analyze the receive records."""
    path = Path(path)
    if not path.is_file():
        raise ValueError("RAW_CAPTURE_MISSING")
    digest, first, last = hashlib.sha256(), None, None
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            if first is None:
                first = strict_json(line.decode("utf-8-sig"))
            last = line
    if first is None or last is None or report_metadata is not None and digest.hexdigest() != report_metadata.get("raw_sha256"):
        raise ValueError("RAW_SHA256_MISMATCH_OR_EMPTY")
    last = strict_json(last.decode("utf-8"))
    if type(first) is not dict or type(last) is not dict or type(first.get("payload")) is not dict or type(last.get("payload")) is not dict:
        raise ValueError("CAPTURE_BOUNDARIES_MISSING_OR_INVALID")
    session = summary.get("session_id")
    records = (first, last) if report_metadata is None else (first, last, report_metadata)
    if not isinstance(session, str) or not session or any(r.get("session_id") != session for r in records):
        raise ValueError("SESSION_ID_MISMATCH_OR_MISSING")
    if first.get("record_type") != "SESSION_START" or last.get("record_type") != "SESSION_END":
        raise ValueError("CAPTURE_BOUNDARIES_MISSING")
    start_ms, end_ms = first["payload"].get("started_wall_clock_ms"), last["payload"].get("ended_wall_clock_ms")
    if type(start_ms) is not int or type(end_ms) is not int or end_ms <= start_ms:
        raise ValueError("INVALID_CAPTURE_INTERVAL")
    start = datetime.fromtimestamp(start_ms / 1000, timezone.utc)
    end = datetime.fromtimestamp(end_ms / 1000, timezone.utc)
    if boundary_records is not None:
        boundary_records.extend((first, last))
    return {"session_id": session, "window_id": session, "capture_start": stamp(start), "capture_end": stamp(end),
            "source_artifacts": [{"path": str(path.resolve()), "sha256": digest.hexdigest()}]}


def acquisition_provenance(summary, raw_path, summary_path):
    """This v1 accepts the existing pinned FAIL_STOP capture producer only."""
    from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
    if summary.get("format") != "MEXC_VALIDATED_CAPTURE_V1" or summary.get("schema_version") != 2:
        raise ValueError("unsupported acquisition summary format/schema")
    for field, supplied in (("output", raw_path), ("summary_output", summary_path)):
        saved = summary.get(field)
        if type(saved) is not str or not saved or Path(saved).resolve() != Path(supplied).resolve():
            raise ValueError(f"acquisition summary {field} path mismatch")
    provenance = summary.get("provenance")
    if (type(provenance) is not dict or provenance.get("ccxt_version") != CCXT_VERSION or
            provenance.get("installed_source_sha256") != SOURCE_PINS):
        raise ValueError("acquisition summary pinned adapter provenance mismatch")
    sources = provenance.get("repository_source_sha256")
    root = Path(__file__).resolve().parents[1]
    for name in ("market_data/market_files/validated_mexc.py", "market_data/market_files/book_integrity.py",
                 "market_data/market_files/mexc_stream_supervisor.py", "replay/replay_files/validated_market_recorder.py",
                 "research/run_mexc_validated_capture.py"):
        if type(sources) is not dict or sources.get(name) != hashlib.sha256((root / name).read_bytes()).hexdigest():
            raise ValueError(f"acquisition capture source provenance mismatch: {name}")
    if summary.get("book_policy") != "FAIL_STOP" or summary.get("transport_policy") != "FAIL_STOP":
        raise ValueError("unsupported acquisition failure shape: FAIL_STOP policies required")


def register_acquisition_failure(registry, campaign_id, batch_id, summary_path, raw_path, now):
    """Validate without writes; one audit append on success, no rows on rejection."""
    try:
        events = registry.load()
        campaign(events, campaign_id)
        batches = [e for e in events if e["event_type"] == "BATCH_PLANNED" and
                   e["campaign_id"] == campaign_id and e["details"]["batch_id"] == batch_id]
        if len(batches) != 1 or batches[0]["mode"] not in ("DISCOVERY", "CONFIRMATION"):
            raise ValueError("named batch missing or ambiguous")
        batch = batches[0]
        summary, summary_id = read_artifact(summary_path)
        if any(e["event_type"] == "ACQUISITION_FAILED" and
               e["details"]["summary_sha256"] == summary_id["sha256"] for e in events):
            raise ValueError("acquisition summary SHA-256 already registered")
        acquisition_provenance(summary, raw_path, summary_path)
        symbols = summary.get("symbols")
        if (type(symbols) is not list or any(type(s) is not str or not s for s in symbols) or
                len(set(symbols)) != len(symbols) or set(symbols) != set(batch["details"]["selected_symbols"])):
            raise ValueError("acquisition symbol set does not exactly match the named batch")
        boundaries = []
        identity = raw_capture_identity(summary, raw_path, boundary_records=boundaries)
        first, last = boundaries
        if (first.get("schema_version") != 2 or last.get("schema_version") != 2 or
                type(first["payload"].get("symbols")) is not list or
                set(first["payload"]["symbols"]) != set(symbols) or
                first["payload"].get("ccxt_version") != summary["provenance"]["ccxt_version"] or
                first["payload"].get("ccxt_source_sha256") != summary["provenance"]["installed_source_sha256"]["mexc"] or
                first["payload"].get("book_recovery_policy") != summary["book_policy"] or
                first["payload"].get("transport_recovery_policy") != summary["transport_policy"]):
            raise ValueError("raw acquisition boundary provenance/symbol mismatch")
        if utc(identity["capture_start"]) < utc(batch["recorded_at_utc"]):
            raise ValueError("OBSERVED_BEFORE_PLAN")
        if utc(identity["capture_end"]) > utc(now):
            raise ValueError("CAPTURE_END_IN_FUTURE")
        if type(summary.get("status")) is not str or not summary["status"] or summary["status"] == "COMPLETE":
            raise ValueError("unsupported acquisition failure shape: summary status missing or COMPLETE")
        receive = number(summary.get("receive_window_seconds"), minimum=0)
        error = summary.get("error")
        if (receive != 0 or summary.get("close_reason") != "CAPTURE_ERROR" or type(error) is not str or
                not error.startswith("TimeoutError: authoritative seed/two-push integrity gate timed out")):
            raise ValueError("unsupported acquisition failure shape: requires zero receive window and authoritative seed/two-push timeout")
        final = summary.get("final_states")
        if (type(final) is not dict or set(final) != set(symbols) or
                any(type(row) is not dict or type(row.get("state")) is not str or not row["state"] for row in final.values())):
            raise ValueError("unsupported acquisition failure shape: final states missing/invalid")
        failing = [s for s in symbols if final[s]["state"] != "ACTIVE"]
        healthy = [s for s in symbols if final[s]["state"] == "ACTIVE"]
        if not failing:
            raise ValueError("unsupported acquisition failure shape: no non-ACTIVE symbol; unattributable")
        elapsed = number(summary.get("elapsed_seconds"), minimum=0)
        duration = number(summary.get("requested_duration_seconds"), minimum=0)
        bootstrap = summary.get("bootstrap_requests")
        if elapsed is None or duration is None or duration <= 0 or type(bootstrap) is not int or bootstrap < 0:
            raise ValueError("acquisition timing/bootstrap accounting missing/invalid")
        raw_id = identity["source_artifacts"][0]
        details = {"batch_id": batch_id, "summary_sha256": summary_id["sha256"], "raw_sha256": raw_id["sha256"],
            "reason_code": "STARTUP_INTEGRITY_TIMEOUT", "final_states": deepcopy(final),
            "bootstrap_requests": bootstrap, "elapsed_seconds": elapsed, "requested_duration_seconds": duration,
            "receive_window_seconds": receive, "failing_symbols": failing, "healthy_symbols": healthy,
            "capture_start": identity["capture_start"], "capture_end": identity["capture_end"],
            "batch_planned_at_utc": batch["recorded_at_utc"], "error": error,
            "provenance": deepcopy(summary["provenance"]), "recorded_levels": deepcopy(summary.get("recorded_levels")),
            "depth_evidence": None}
    except (ValueError, KeyError, TypeError, OSError, OverflowError, UnicodeError) as error:
        return {"result": "REJECTED", "reason_codes": ["REGISTRATION_REJECTED"], "message": str(error)}
    identity["source_artifacts"] = [summary_id, raw_id]
    return registry.append("ACQUISITION_FAILED", campaign_id, now, mode=batch["mode"], **identity,
        git_commit=git_head(), result="ACQUISITION_FAILED", reason_codes=["STARTUP_INTEGRITY_TIMEOUT"], details=details)


def confirmation_rejection(events, campaign_id, symbol, identity, state, config):
    for event in events:
        if event["symbol"] != symbol or event["event_type"] not in ("GATE_EVALUATED", "PRE_CAMPAIGN_CALIBRATION"):
            continue
        same_source = any(a.get("sha256") == identity["source_artifacts"][-1]["sha256"] for a in event["source_artifacts"])
        if event["session_id"] == identity["session_id"] or same_source:
            return "CALIBRATION_WINDOW_REUSE" if event["event_type"] == "PRE_CAMPAIGN_CALIBRATION" else "SAME_CAPTURE"
    discovery = state.get("discovery_window")
    if not discovery or state["status"] != "DISCOVERY_CANDIDATE":
        return "CONFIRMATION_REQUIRES_DISCOVERY_CANDIDATE"
    start, end = utc(identity["capture_start"]), utc(identity["capture_end"])
    dstart, dend = utc(discovery["capture_start"]), utc(discovery["capture_end"])
    if start < dend and end > dstart:
        return "OVERLAPPING_WINDOW"
    if start - dend < timedelta(hours=config["confirmation_min_gap_hours"]):
        return "CONFIRMATION_GAP_TOO_SHORT"
    return None


def register_r2(registry, campaign_id, batch_id, symbol, report_path, summary_path, now,
                *, mode="DISCOVERY", raw_path=None):
    events = registry.load()
    config = campaign(events, campaign_id)
    batch = require_batch(events, campaign_id, batch_id, symbol, mode)
    if any(e["event_type"] == "SYMBOL_DROPPED_AFTER_PROFILE" and e["campaign_id"] == campaign_id
           and e["symbol"] == symbol and e["details"].get("batch_id") == batch_id for e in events):
        raise ValueError("dropped profile cannot proceed to capture; explicit new batch/research decision required")
    report, report_id = read_artifact(report_path)
    summary, summary_id = read_artifact(summary_path)
    previous = replay(events, now, config, campaign_id).get(symbol, {"status": "NEVER_OBSERVED"})
    identity, rejection = {"source_artifacts": [report_id, summary_id]}, None
    try:
        identity = capture_identity(report, summary, report_id, summary_id, raw_path)
        if utc(identity["capture_start"]) < utc(batch["recorded_at_utc"]):
            raise ValueError("OBSERVED_BEFORE_PLAN")
        if utc(identity["capture_end"]) > utc(now):
            raise ValueError("CAPTURE_END_IN_FUTURE")
        if summary.get("status") != "COMPLETE":
            raise ValueError("CAPTURE_SUMMARY_NOT_COMPLETE")
        if summary.get("receive_window_seconds") == 0:
            raise ValueError("NO_EVALUABLE_RECEIVE_WINDOW")
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as error:
        rejection = str(error)
    if rejection is None:
        if mode == "CONFIRMATION":
            rejection = confirmation_rejection(events, campaign_id, symbol, identity, previous, config)
        elif previous["status"] in ("DISCOVERY_CANDIDATE", "CONFIRMED_CANDIDATE", "CONFIRMATION_FAILED", "CONFIRMATION_NOT_EVALUABLE"):
            rejection = "NEW_RESEARCH_DECISION_REQUIRED"
        else:
            for event in events:
                if event["symbol"] == symbol and event["event_type"] in ("GATE_EVALUATED", "PRE_CAMPAIGN_CALIBRATION") and event["session_id"] == identity["session_id"]:
                    rejection = "CALIBRATION_WINDOW_REUSE" if event["event_type"] == "PRE_CAMPAIGN_CALIBRATION" else "SAME_CAPTURE"
                    break
        if rejection is None and any(event["event_type"] == "GATE_EVALUATED" and event["campaign_id"] == campaign_id
            and event["symbol"] == symbol and event["details"].get("batch_id") == batch_id for event in events):
            rejection = "BATCH_SYMBOL_ALREADY_EVALUATED"
    capture_valid = True
    try:
        validate_summary(summary, (symbol,))
        validation = report["capture_validation"]
        if type(validation) is not dict or validation.get("counts_match") is not True or validation.get("status") != "COMPLETE":
            raise ValueError("R2 capture integrity unavailable")
    except (ValueError, KeyError, TypeError):
        capture_valid = False
    outcome = evaluate_gate(report, symbol, config, capture_valid=capture_valid)
    if rejection is None and outcome["result"] == "REJECTED":
        rejection = outcome["reason_codes"][0]
    if rejection:
        registry.append("REGISTRATION_REJECTED", campaign_id, now, mode=mode, symbol=symbol,
            **identity, result="REJECTED", reason_codes=[rejection], metrics=outcome["metrics"],
            previous_status=previous["status"], new_status=previous["status"],
            details={"batch_id": batch_id, "batch_planned_at_utc": batch["recorded_at_utc"]})
        return {"result": "REJECTED", "reason_codes": [rejection], "metrics": outcome["metrics"]}
    common = {"mode": mode, "symbol": symbol, **identity, "git_commit": git_head(),
              "details": {"batch_id": batch_id, "capture_interval_source": "raw SESSION_START/SESSION_END wall clocks"}}
    registry.append("CAPTURE_REGISTERED", campaign_id, now, **common, result="VALIDATED" if capture_valid else "INVALID_OR_UNVERIFIED")
    registry.append("R2_RESULT_REGISTERED", campaign_id, now, **common, **outcome)
    status = ("DISCOVERY_CANDIDATE" if mode == "DISCOVERY" else "CONFIRMED_CANDIDATE") if outcome["result"] == "PASS" else f"{mode}_{'FAILED' if outcome['result'] == 'FAIL' else 'NOT_EVALUABLE'}"
    registry.append("GATE_EVALUATED", campaign_id, now, **common, **outcome, previous_status=previous["status"], new_status=status)
    registry.append("STATUS_TRANSITION", campaign_id, now, **common, previous_status=previous["status"], new_status=status, reason_codes=outcome["reason_codes"])
    return {**outcome, "new_status": status}


def register_calibration(registry, campaign_id, symbol, session_id, start, end, now, *, artifact_path=None):
    events = registry.load()
    campaign(events, campaign_id)
    if utc(end) <= utc(start) or utc(end) > utc(now):
        raise ValueError("invalid historical calibration interval")
    if any(e["symbol"] == symbol and e["session_id"] == session_id
           and e["event_type"] in ("GATE_EVALUATED", "PRE_CAMPAIGN_CALIBRATION") for e in events):
        raise ValueError("calibration window already registered/evaluated")
    sources = [read_artifact(artifact_path)[1]] if artifact_path else []
    return registry.append("PRE_CAMPAIGN_CALIBRATION", campaign_id, now, mode="CALIBRATION",
        symbol=symbol, window_id=session_id, session_id=session_id, capture_start=stamp(start), capture_end=stamp(end),
        source_artifacts=sources, result="EXCLUDED_FROM_CAMPAIGN_TESTS", new_status="PRE_CAMPAIGN_CALIBRATION",
        reason_codes=["GATE_DESIGNED_AFTER_OBSERVATION"], details={"calibration_only": True})


def status(registry, campaign_id, now):
    events = registry.load()
    config = campaign(events, campaign_id)
    states = replay(events, now, config, campaign_id)
    return {"campaign_id": campaign_id, "generated_at_utc": stamp(now), "configuration": config,
        "campaign_counts": counters(events, campaign_id), "global_counts": counters(events), "symbols": states,
        "awaiting_confirmation": sorted(s for s, state in states.items() if state["status"] == "DISCOVERY_CANDIDATE"),
        "confirmed_candidates": sorted(s for s, state in states.items() if state["status"] == "CONFIRMED_CANDIDATE"),
        "unresolved_profiles": sorted({(e["symbol"], e["details"]["batch_id"]) for e in events
            if e["event_type"] == "SYMBOL_PROFILED" and e["campaign_id"] == campaign_id
            and not any(later["symbol"] == e["symbol"] and later["campaign_id"] == campaign_id
                        and later["details"].get("batch_id") == e["details"]["batch_id"]
                        and later["event_type"] in ("SYMBOL_DROPPED_AFTER_PROFILE", "CAPTURE_REGISTERED") for later in events)})}


def summary_text(data):
    counts = data.get("campaign_counts", data.get("tested_to_date", {}))
    lines = [f"Campaign: {data['campaign_id']}; {GATE_VERSION}; exploratory/unvalidated.",
             "Candidate != edge; confirmed candidate != permission to trade."]
    if "selected_symbols" in data:
        lines += [f"Universe/prescreen: {data['universe_sizes']}; cache hits/misses: {data['cache_hits']}/{data['cache_misses']}",
                  f"Selected {data['mode']}: {', '.join(data['selected_symbols']) or '(none)'}",
                  f"Skipped: {data['skipped_counts']}"]
    for key, value in counts.items():
        if type(value) is int:
            lines.append(f"{key}: {value}")
    if "awaiting_confirmation" in data:
        lines += [f"Awaiting confirmation: {data['awaiting_confirmation']}", f"Confirmed candidates: {data['confirmed_candidates']}",
                  f"Unresolved profiles (record capture or explicit drop): {data['unresolved_profiles']}"]
    return "\n".join(lines) + "\n"


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("init-campaign", "refresh-universe", "refresh-history", "plan", "register-profile", "register-r2", "register-calibration", "register-void", "register-acquisition-failure", "status"):
        p = commands.add_parser(name)
        p.add_argument("--state-dir", type=Path, default=Path("research/state"))
        p.add_argument("--campaign-id", required=True)
        p.add_argument("--now", help="ISO-8601 UTC; injected clock, no sleeping")
        if name == "init-campaign":
            p.add_argument("--capital-budget-usdt", required=True)
            p.add_argument("--intended-capture-minutes", type=float, default=30)
            p.add_argument("--min-market-history-days", type=int)
            for key, default in DEFAULTS.items():
                p.add_argument("--" + key.replace("_", "-"), type=float, default=default)
        if name in ("refresh-universe", "refresh-history"):
            p.add_argument("--input", type=Path, required=True)
            p.add_argument("--" + name, action="store_true", dest="force", help="bypass a valid cache hit")
        if name == "plan":
            p.add_argument("--prescreen", type=Path, required=True)
            p.add_argument("--batch-size", type=int, required=True)
            p.add_argument("--mode", choices=("DISCOVERY", "CONFIRMATION"), default="DISCOVERY")
            p.add_argument("--symbols", nargs="*", default=[])
            p.add_argument("--output", type=Path, required=True)
            p.add_argument("--output-md", type=Path)
        if name in ("register-profile", "register-r2"):
            p.add_argument("--batch-id", required=True)
            p.add_argument("--symbol", required=True)
            p.add_argument("--mode", choices=("DISCOVERY", "CONFIRMATION"), default="DISCOVERY")
        if name == "register-profile":
            p.add_argument("--drop-reason")
            p.add_argument("--note")
            p.add_argument("--profile-artifact", type=Path)
        if name == "register-r2":
            p.add_argument("--report", type=Path, required=True)
            p.add_argument("--summary", type=Path, required=True)
            p.add_argument("--raw-capture", type=Path)
        if name == "register-calibration":
            p.add_argument("--symbol", required=True)
            p.add_argument("--session-id", required=True)
            p.add_argument("--capture-start", required=True)
            p.add_argument("--capture-end", required=True)
            p.add_argument("--artifact", type=Path)
        if name == "register-void":
            p.add_argument("--artifact", type=Path, required=True)
            p.add_argument("--reason", choices=("OBSERVED_BEFORE_PLAN",), required=True)
        if name == "register-acquisition-failure":
            p.add_argument("--batch-id", required=True)
            p.add_argument("--summary", type=Path, required=True)
            p.add_argument("--raw-capture", type=Path, required=True)
        if name == "status":
            p.add_argument("--output", type=Path)
            p.add_argument("--output-md", type=Path)
    return root


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        now, registry = utc(args.now), Registry(args.state_dir)
        if args.command == "init-campaign":
            result = init_campaign(registry, args.campaign_id, now, args.capital_budget_usdt,
                intended_capture_minutes=args.intended_capture_minutes, min_market_history_days=args.min_market_history_days,
                **{key: getattr(args, key) for key in DEFAULTS})
        elif args.command.startswith("refresh-"):
            config = campaign(registry.load(), args.campaign_id)
            operation = refresh_universe if args.command == "refresh-universe" else refresh_history
            result = operation(args.state_dir, args.input, now, config, force=args.force)
        elif args.command == "plan":
            protected = {registry.path.resolve(), cache_path(args.state_dir).resolve(), args.prescreen.resolve()}
            if args.output.resolve() in protected or args.output_md and args.output_md.resolve() in protected | {args.output.resolve()}:
                raise ValueError("outputs must not overwrite state/input evidence or each other")
            result = plan_batch(registry, args.campaign_id, args.prescreen, now, args.batch_size, mode=args.mode, symbols=args.symbols)
            atomic_write(args.output, result)
        elif args.command == "register-profile":
            result = register_profile(registry, args.campaign_id, args.batch_id, args.symbol, now,
                mode=args.mode, drop_reason=args.drop_reason, note=args.note, artifact_path=args.profile_artifact)
        elif args.command == "register-r2":
            result = register_r2(registry, args.campaign_id, args.batch_id, args.symbol,
                args.report, args.summary, now, mode=args.mode, raw_path=args.raw_capture)
        elif args.command == "register-calibration":
            result = register_calibration(registry, args.campaign_id, args.symbol, args.session_id,
                args.capture_start, args.capture_end, now, artifact_path=args.artifact)
        elif args.command == "register-void":
            result = register_void(registry, args.campaign_id, args.artifact, now, reason=args.reason)
        elif args.command == "register-acquisition-failure":
            result = register_acquisition_failure(registry, args.campaign_id, args.batch_id, args.summary, args.raw_capture, now)
        else:
            result = status(registry, args.campaign_id, now)
            protected = {registry.path.resolve(), cache_path(args.state_dir).resolve()}
            if args.output_md and args.output_md.resolve() in protected | ({args.output.resolve()} if args.output else set()):
                raise ValueError("status outputs must not overwrite state or each other")
            if args.output:
                if args.output.resolve() in {registry.path.resolve(), cache_path(args.state_dir).resolve()}:
                    raise ValueError("status output must not overwrite state")
                atomic_write(args.output, result)
        if hasattr(args, "output_md") and args.output_md:
            args.output_md.parent.mkdir(parents=True, exist_ok=True)
            args.output_md.write_text(summary_text(result), encoding="utf-8", newline="\n")
        print(summary_text(result) if "campaign_id" in result and "event_type" not in result else json.dumps(result, sort_keys=True, allow_nan=False))
        return 2 if result.get("result") == "REJECTED" else 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
