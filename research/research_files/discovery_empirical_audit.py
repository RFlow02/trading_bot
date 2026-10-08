"""Read-only helpers for auditing existing Discovery Gate evidence.

No capture, campaign mutation, file writes, clock or network. Gate diagnostics
are derived from the existing evaluator and retain missing-evidence precedence.
"""

import hashlib
import math
from pathlib import Path

from research.research_files import discovery_gate as gate
from research.research_files.discovery_state import strict_json

SIDES = ("BID", "ASK")
NOT_EVALUABLE = "NOT_EVALUABLE"


class AuditError(ValueError):
    pass


def verify_artifact(path, declared_sha256=None):
    """Check precisely the supplied path; never relocate or repair evidence."""
    path = Path(path)
    result = {"path": str(path), "declared_sha256": declared_sha256, "actual_sha256": None}
    if not path.is_file():
        return {**result, "status": "NOT_AVAILABLE"}
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    status = ("HASH_MISMATCH" if declared_sha256 is not None and digest != declared_sha256
              else "VERIFIED" if declared_sha256 is not None else "HASH_RECORDED_NO_DECLARATION")
    return {**result, "actual_sha256": digest, "status": status}


def window_inventory(events):
    """Registry identities, not filenames; voids/acquisition failures are separate."""
    windows, exclusions, seen = [], [], set()
    for line, event in enumerate(events, 1):
        kind = event["event_type"]
        if kind in ("RUN_VOIDED", "ACQUISITION_FAILED", "REGISTRATION_REJECTED"):
            exclusions.append({"registry_line": line, "event": event})
        if kind not in ("PRE_CAMPAIGN_CALIBRATION", "GATE_EVALUATED"):
            continue
        identity = (event["campaign_id"], event["symbol"], event["session_id"])
        if identity in seen:
            raise AuditError("DUPLICATE_WINDOW_IDENTITY")
        seen.add(identity)
        windows.append({"registry_line": line,
                        "cohort": "CALIBRATION" if kind == "PRE_CAMPAIGN_CALIBRATION" else "CLEAN_TEST",
                        "event": event})
    return {"windows": windows, "excluded_events": exclusions}


def select_reference(report, symbol, configuration):
    matches = [cell for cell in report.get("stateful_queue_free_proxy", {}).get("scenarios", [])
               if cell.get("symbol") == symbol and
               all(cell.get(k) == v for k, v in configuration["gate"]["reference_cell"].items())]
    if len(matches) != 1:
        raise AuditError("REFERENCE_CELL_MISSING_OR_DUPLICATED")
    return matches[0]


def _empty_counts():
    return {"n_negative": 0, "n_zero": 0, "n_positive": 0, "n_missing_or_invalid": 0}


def _count(counts, value):
    if type(value) not in (int, float) or not math.isfinite(value):
        counts["n_missing_or_invalid"] += 1
    else:
        counts["n_negative" if value < 0 else "n_zero" if value == 0 else "n_positive"] += 1


def _ratios(counts):
    counts = dict(counts)
    valid = counts["n_negative"] + counts["n_zero"] + counts["n_positive"]
    nonzero = counts["n_negative"] + counts["n_positive"]
    counts.update(n_valid=valid, n_nonzero=nonzero,
                  p_negative=counts["n_negative"]/valid if valid else NOT_EVALUABLE,
                  z=counts["n_zero"]/valid if valid else NOT_EVALUABLE,
                  p_positive=counts["n_positive"]/valid if valid else NOT_EVALUABLE,
                  q=counts["n_negative"]/nonzero if nonzero else NOT_EVALUABLE)
    return counts


def sign_distribution(values):
    counts = _empty_counts()
    for value in values:
        _count(counts, value)
    return _ratios(counts)


def stream_fill_metrics(path, symbols, configuration, *, expected_rows=None, expected_fills=None):
    """Stream authentic FILL rows, preserving scenario/side/horizon separation."""
    reference = configuration["gate"]["reference_cell"]
    horizons = configuration["gate"]["horizons_seconds"]
    counts = {(symbol, side, horizon): _empty_counts()
              for symbol in symbols for side in SIDES for horizon in horizons}
    fills = {(symbol, side): 0 for symbol in symbols for side in SIDES}
    prices = {}
    total_rows = total_fills = 0
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            total_rows += 1
            row = strict_json(line)
            if type(row) is not dict or not isinstance(row.get("event_type"), str):
                raise AuditError("INVALID_JOURNAL_ROW")
            if row["event_type"] != "FILL":
                continue
            total_fills += 1
            symbol = row.get("symbol")
            if symbol not in symbols or not all(row.get(k) == v for k, v in reference.items()):
                continue
            side = row.get("side")
            if side not in SIDES:
                raise AuditError("INVALID_FILL_SIDE")
            try:
                budget = gate.positive_decimal(row.get("capital_budget_usdt_decimal"))
            except ValueError as error:
                raise AuditError("FILL_CAPITAL_UNAVAILABLE") from error
            if budget != gate.positive_decimal(configuration["capital_budget_usdt_decimal"]):
                raise AuditError("FILL_CAPITAL_MISMATCH")
            fills[symbol, side] += 1
            price = row.get("pre_fill_mid")
            if gate.number(price, minimum=0) is not None and price > 0:
                prices.setdefault(symbol, price)
            for horizon in horizons:
                key = f"post_fill_move_{horizon}s_bps"
                if key not in row:
                    raise AuditError("POST_FILL_FIELDS_NOT_AVAILABLE")
                _count(counts[symbol, side, horizon], row[key])
    if expected_rows is not None and total_rows != expected_rows:
        raise AuditError("JOURNAL_ROW_COUNT_MISMATCH")
    if expected_fills is not None and total_fills != expected_fills:
        raise AuditError("JOURNAL_FILL_COUNT_MISMATCH")
    return {"cells": {f"{symbol}|{side}|{horizon}s": _ratios(value)
                      for (symbol, side, horizon), value in counts.items()},
            "fill_counts": {f"{symbol}|{side}": count for (symbol, side), count in fills.items()},
            "first_reference_fill_mid": prices, "total_rows": total_rows, "total_fills": total_fills}


def compare_original(stats, all_metrics, horizon):
    """Mismatched reconstruction stays non-authoritative; original is untouched."""
    original_n = all_metrics.get(f"valid_post_fill_move_{horizon}s_samples")
    original_ratio = all_metrics.get(f"negative_post_fill_move_{horizon}s_ratio")
    count_matches = type(original_n) is int and original_n == stats["n_valid"]
    expected = stats["p_negative"]
    ratio_matches = (original_ratio is None if expected == NOT_EVALUABLE else
                     gate.number(original_ratio, minimum=0, maximum=1) is not None and
                     math.isclose(original_ratio, expected, rel_tol=0, abs_tol=2*math.ulp(expected)))
    return {"status": "MATCH" if count_matches and ratio_matches else "MISMATCH",
            "authoritative_reconstruction": count_matches and ratio_matches,
            "original_n": original_n, "original_ratio": original_ratio,
            "count_matches": count_matches, "ratio_matches": ratio_matches}


def _criterion(parts):
    states = [part["state"] for part in parts.values()]
    return {"state": next((s for s in (NOT_EVALUABLE, "FAIL", "NOT_VERIFIED") if s in states), "PASS"),
            "parts": parts}


def diagnose_gate(report, symbol, configuration, *, capture_valid):
    """Use authoritative evaluate_gate reasons/metrics, not a second policy."""
    outcome = gate.evaluate_gate(report, symbol, configuration, capture_valid=capture_valid)
    reasons, metrics = set(outcome["reason_codes"]), outcome["metrics"]
    if outcome["result"] == "REJECTED" or "REFERENCE_CELL_MISSING_OR_DUPLICATED" in reasons:
        return {"outcome": outcome,
                "criteria": {k: {"state": "FAIL" if k == "A" and outcome["result"] == "REJECTED"
                                  else "NOT_VERIFIED", "parts": {}} for k in "ABCDEFG"}}

    def part(label, failure=None, unavailable=()):
        missing = label not in metrics or f"MISSING_OR_INVALID:{label}" in reasons
        state = NOT_EVALUABLE if missing or reasons.intersection(unavailable) else "FAIL" if failure in reasons else "PASS"
        return {"value": metrics.get(label), "state": state}

    criteria = {}
    a_reasons = reasons.intersection({"VALID_CAPTURE_OR_R2_REPORT_UNAVAILABLE",
                                      "R2_CONFIGURATION_CAPITAL_MISMATCH", "R2_CONFIGURATION_CAPITAL_UNAVAILABLE"})
    criteria["A"] = {"state": NOT_EVALUABLE if a_reasons else "PASS", "parts": {},
                     "reason_codes": sorted(a_reasons)}
    b = {"duration_ms": part("observation_monotonic_ms", unavailable=("OBSERVATION_TOO_SHORT",))}
    c, d, e = {}, {}, {}
    for side in SIDES:
        e[side] = part(f"{side}.touch_supported_fill_ratio", f"{side}_TOUCH_RATIO_BELOW_MINIMUM")
        for horizon in configuration["gate"]["horizons_seconds"]:
            label = f"{side}:{horizon}s"
            b[label] = part(f"{side}.valid_post_fill_move_{horizon}s_samples",
                            unavailable=(f"INSUFFICIENT_SAMPLES:{label}",))
            c[label] = part(f"{side}.post_fill_move_{horizon}s_bps.p50",
                            f"POST_FILL_MEDIAN_BELOW_TOLERANCE:{label}",
                            ("SPREAD_DEFINITION_MISSING_OR_MISMATCHED", "MISSING_OR_INVALID:spread_p50_bps"))
            d[label] = part(f"{side}.negative_post_fill_move_{horizon}s_ratio",
                            f"NEGATIVE_RATIO_ABOVE_MAXIMUM:{label}")
    criteria.update(B=_criterion(b), C=_criterion(c), D=_criterion(d), E=_criterion(e),
                    F=_criterion({"release_ratio": part("release_ratio", "RELEASE_RATIO_BELOW_MINIMUM",
                                                          ("RELEASE_RATIO_NOT_EVALUABLE",))}),
                    G=_criterion({"blocked_fraction": part("bid_blocked_observation_fraction",
                                                              "BID_BLOCKED_FRACTION_ABOVE_MAXIMUM")}))
    return {"outcome": outcome, "criteria": criteria}


def registry_concordance(outcome, event):
    return {"result_matches": outcome["result"] == event["result"],
            "reason_codes_match": sorted(outcome["reason_codes"]) == sorted(event["reason_codes"]),
            "metrics_match": outcome["metrics"] == event["metrics"]}
