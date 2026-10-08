"""Read-only descriptive bands on authentic R2 post-fill observations.

No alternative gate, campaign writes, clock or network. Epsilon zero is the
original sign convention. Band predicates never override sample sufficiency.
"""

from fractions import Fraction
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import post_fill_move_bps
from research.research_files import discovery_empirical_audit as empirical
from research.research_files import discovery_gate as gate
from research.research_files.discovery_state import strict_json

EPSILON_BPS = (0.0, 1e-14, 1e-13, 1e-12, 1e-11, 1e-10, 1e-9, 1e-8)


def band_profile(values, *, observation_sufficient=True):
    """All fixed bands; qualified D stays NOT_EVALUABLE below the valid floor.

    d_ratio_condition is the numerical inequality alone, including small samples.
    d_qualified also requires original duration/provenance and the valid floor.
    Neither is an outcome of the complete gate.
    """
    if type(observation_sufficient) is not bool:
        raise ValueError("observation_sufficient must be explicit bool")
    values = tuple(values)
    baseline = empirical.sign_distribution(values)
    valid = tuple(value for value in values if gate.number(value) is not None)
    n = len(valid)
    if n != baseline["n_valid"]:
        raise empirical.AuditError("VALID_DENOMINATOR_MISMATCH")
    sufficient = observation_sufficient and n >= gate.GATE_CONFIG["min_samples_per_side_horizon"]
    rows = []
    for epsilon in EPSILON_BPS:
        negative = sum(x < -epsilon for x in valid)
        zero = sum(abs(x) <= epsilon for x in valid)
        positive = sum(x > epsilon for x in valid)
        assert negative + zero + positive == n
        outside = negative + positive
        ratio = negative/n if n else None
        conditional = negative/outside if outside else None
        condition = ("NOT_EVALUABLE" if ratio is None else
                     "FAIL" if ratio > gate.GATE_CONFIG["max_negative_post_fill_ratio"] else "PASS")
        row = {"epsilon_bps": epsilon, "n_valid": n,
               "n_missing_or_invalid": baseline["n_missing_or_invalid"],
               "n_negative": negative, "n_zero_or_near_zero": zero,
               "n_positive": positive, "n_outside_band": outside,
               "n_exact_zero": baseline["n_zero"], "n_near_zero_nonzero": zero-baseline["n_zero"],
               "n_near_negative": baseline["n_negative"]-negative,
               "n_near_positive": baseline["n_positive"]-positive,
               "fraction_zero_or_near_zero": zero/n if n else None,
               "negative_ratio": ratio, "negative_ratio_outside_band": conditional,
               "delta_n_negative": negative-baseline["n_negative"],
               "delta_n_zero_or_near_zero": zero-baseline["n_zero"],
               "delta_n_positive": positive-baseline["n_positive"],
               "delta_negative_ratio": ratio-baseline["p_negative"] if n else None,
               "delta_fraction_zero_or_near_zero": zero/n-baseline["z"] if n else None,
               "delta_negative_ratio_outside_band": conditional-baseline["q"]
               if conditional is not None and baseline["q"] != "NOT_EVALUABLE" else None,
               "sample_sufficient": sufficient, "d_ratio_condition": condition,
               "d_qualified": condition if sufficient else "NOT_EVALUABLE"}
        rows.append(row)
    for row in rows:
        row["d_original_ratio_condition"] = rows[0]["d_ratio_condition"]
        row["d_original_qualified"] = rows[0]["d_qualified"]
        row["d_ratio_condition_changed"] = row["d_ratio_condition"] != rows[0]["d_ratio_condition"]
        row["d_qualified_changed"] = row["d_qualified"] != rows[0]["d_qualified"]
    return rows


def window_profiles(window_id, cohort, cells, *, observation_sufficient):
    """Preserve cohort and symbol-window identity; no pooling across windows."""
    if cohort not in ("CALIBRATION", "CLEAN_TEST") or not isinstance(window_id, str) or not window_id:
        raise ValueError("explicit window identity and cohort required")
    expected = {f"{side}:{h}s" for side in empirical.SIDES for h in gate.GATE_CONFIG["horizons_seconds"]}
    if set(cells) != expected:
        raise empirical.AuditError("EXACT_SIDE_HORIZON_CELLS_REQUIRED")
    return {"window_id": window_id, "cohort": cohort,
            "cells": {label: band_profile(cells[label], observation_sufficient=observation_sufficient)
                      for label in sorted(cells)}}


def read_reference_values(path, symbols, configuration, *, expected_rows, expected_fills):
    """Reuse the earlier strict journal checks; retain only reference FILL values."""
    gate.verify_campaign(configuration)
    baseline = empirical.stream_fill_metrics(path, symbols, configuration,
                                            expected_rows=expected_rows, expected_fills=expected_fills)
    cells = {label: [] for label in baseline["cells"]}
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            row = strict_json(line)
            symbol = row.get("symbol")
            if (row["event_type"] != "FILL" or symbol not in symbols or
                    not all(row.get(k) == v for k, v in configuration["gate"]["reference_cell"].items())):
                continue
            for horizon in configuration["gate"]["horizons_seconds"]:
                cells[f'{symbol}|{row["side"]}|{horizon}s'].append(row[f"post_fill_move_{horizon}s_bps"])
    for label, values in cells.items():
        if empirical.sign_distribution(values) != baseline["cells"][label]:
            raise empirical.AuditError("EPSILON_ZERO_BASELINE_MISMATCH")
    return {"values": cells, "baseline": baseline}


def independent_arithmetic(fill_price, entry_mid, future_mid, side):
    """Exact rational reference on the same binary64 operands, not new prices.

    Algebraically, gross markout minus entry edge equals signed (future-entry)
    times 10000/fill. This isolates final arithmetic; it does not validate how
    the original mids/prices were constructed or prove economic significance.
    """
    operands = (fill_price, entry_mid, future_mid)
    if side not in empirical.SIDES or any(gate.number(x, minimum=0) is None or x <= 0 for x in operands):
        raise ValueError("valid original positive price operands and side required")
    fill, entry, future = (Fraction(x) for x in operands)
    exact = (future-entry if side == "BID" else entry-future)*10000/fill
    original = post_fill_move_bps(fill_price, entry_mid, future_mid, side)
    difference = Fraction(original)-exact
    return {"original_float_bps": original, "exact_reference_bps": float(exact),
            "exact_reference_numerator": exact.numerator, "exact_reference_denominator": exact.denominator,
            "exact_reference_is_zero": exact == 0,
            "absolute_arithmetic_difference_bps": float(abs(difference)),
            "nonzero_from_final_arithmetic_on_zero_reference": exact == 0 and original != 0}
