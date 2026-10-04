"""Research-only compact pilot. Run with python -B -m research.run_synthetic_baseline."""

import argparse
from dataclasses import asdict
from decimal import Decimal, localcontext
from enum import Enum
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import time
import tracemalloc

from common.quantities import add_quantities
from research.research_files.simulation_baselines import SYNTHETIC_BASELINE_V1
from research.research_files.simulation_campaign import run_simulation_campaign
from research.research_files.simulation_scenarios import ScenarioRegime


def _json_value(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"unsupported research output value: {type(value).__name__}")


def compact_run_report(report, duration_seconds, peak_traced_bytes=None):
    inventory = report.inventory_summary
    fractions = tuple(s.inventory_fraction for s in inventory.samples if s.inventory_fraction is not None) if inventory else ()
    return dict(
        regime=report.regime.value, seed=report.seed, technical_success=report.success,
        interpretable=report.interpretable, completed_steps=report.completed_step_count,
        placed_orders=report.total_placed_order_count, applied_fills=report.total_applied_fill_count,
        order_fill_ratio=report.order_fill_summary.order_fill_ratio if report.order_fill_summary else None,
        quantity_fill_ratio=report.order_fill_summary.quantity_fill_ratio if report.order_fill_summary else None,
        realized_pnl=report.final_realized_pnl, fees_paid_quote=report.fees_paid_quote,
        min_inventory_fraction=min(fractions) if fractions else None,
        max_inventory_fraction=inventory.max_inventory_fraction if inventory else None,
        final_inventory_fraction=inventory.samples[-1].inventory_fraction if inventory and inventory.samples else None,
        final_base_quantity=report.final_accounting_state.base_quantity if report.final_accounting_state else None,
        final_quote_quantity=report.final_accounting_state.quote_quantity if report.final_accounting_state else None,
        reconciliation=asdict(report.balance_reconciliation) if report.balance_reconciliation else None,
        quality_issues=report.quality_issues, failure_type=report.failure_type, failure_message=report.failure_message,
        duration_seconds=round(duration_seconds, 6), peak_traced_bytes=peak_traced_bytes,
        horizon_reports=tuple(dict(
            side=h.side, horizon_ms=h.horizon_ms, markout=dict(p50=h.markout.p50),
            post_fill_movement=dict(p50=h.post_fill_movement.p50),
            adverse_selection=dict(adverse_ratio=h.adverse_selection.adverse_ratio),
            markout_coverage=asdict(h.markout_coverage), post_fill_coverage=asdict(h.post_fill_coverage),
        ) for h in report.horizon_reports),
    )


def _range_summary(values):
    available = sorted(v for v in values if v is not None)
    if not available:
        return dict(count=0, minimum=None, median=None, maximum=None)
    middle = len(available) // 2
    median = available[middle]
    if len(available) % 2 == 0:
        if isinstance(median, Decimal):
            total = add_quantities(available[middle - 1], median)
            with localcontext() as context:
                context.prec = max(context.prec, len(total.as_tuple().digits) + 1)
                median = total / 2
        else:
            median = (available[middle - 1] + median) / 2
    return dict(count=len(available), minimum=available[0], median=median, maximum=available[-1])


def summarize_regimes(rows):
    """Transparent per-run medians/ranges; never pool fills or hide raw seeds."""
    summaries = []
    for regime in ScenarioRegime:
        group = [r for r in rows if r["regime"] == regime.value]
        if not group:
            continue
        successful = [r for r in group if r["technical_success"]]
        scalar_fields = ("applied_fills", "order_fill_ratio", "quantity_fill_ratio", "realized_pnl",
                         "max_inventory_fraction", "final_inventory_fraction")
        summary = dict(regime=regime.value, seeds=tuple(r["seed"] for r in group),
                       scalar_summaries={name: _range_summary(r[name] for r in successful) for name in scalar_fields},
                       horizon_summaries=[])
        if successful:
            for horizon in successful[0]["horizon_reports"]:
                side, at = horizon["side"], horizon["horizon_ms"]
                values = [h for r in successful for h in r["horizon_reports"] if h["side"] == side and h["horizon_ms"] == at]
                summary["horizon_summaries"].append(dict(
                    side=side, horizon_ms=at,
                    markout_p50=_range_summary(h["markout"]["p50"] for h in values),
                    post_fill_p50=_range_summary(h["post_fill_movement"]["p50"] for h in values),
                    adverse_ratio=_range_summary(h["adverse_selection"]["adverse_ratio"] for h in values),
                    markout_coverage=_range_summary(h["markout_coverage"]["coverage_ratio"] for h in values),
                    post_fill_coverage=_range_summary(h["post_fill_coverage"]["coverage_ratio"] for h in values)))
        summaries.append(summary)
    return summaries


def _display(value):
    if value is None:
        return "None"
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def _bounds(summary):
    return " / ".join(_display(summary[k]) for k in ("minimum", "median", "maximum"))


def render_pilot_markdown(artifact):
    rows, summaries = artifact["runs"], artifact["regime_summaries"]
    text = ["# Synthetic Baseline v1 pilot", "", f"**SYNTHETIC BASELINE v1 PILOT: {artifact['status']}**", "",
            "Evidence: **SYNTHETIC_STRESS**. This is not live or historical-replay economic evidence and does not establish MEXC edge.", "",
            f"Baseline: `{artifact['baseline_id']}`. Source parent commit: `{artifact['source_commit']}`.",
            "The exact implementation SHA256 snapshot (LF-normalized) is in the companion JSON; baseline settings were frozen before pilot results were inspected.",
            f"Python {artifact['python_version']}; elapsed {artifact['total_duration_seconds']:.3f} seconds.", "",
            f"Episodes: {artifact['total_episodes']}; successful: {artifact['successful_episodes']}; failed: {artifact['failed_episodes']}; interpretable: {artifact['interpretable_episodes']}; successful but uninterpretable: {artifact['uninterpretable_episodes']}.",
            f"Matrix: regimes {', '.join(artifact['regimes'])}; seeds {artifact['seeds']}; {artifact['steps_per_episode']} cycles each; {artifact['requested_decision_cycles']} requested cycles.", "",
            "## Fixed configuration", "",
            "Maker fee zero is a research hypothesis. The 5/10 ms latency reference is synthetic and unmeasured. No economic parameters were tuned from this pilot.", "",
            "```json", json.dumps(artifact["baseline_configuration"], indent=2, default=_json_value), "```", "",
            "## Raw run evidence", "",
            "Monetary values are exact Decimal strings; displayed ratios are rounded to six places here, with the full values in JSON. Realized P&L excludes a fresh market mark of unsold inventory and must be read with inventory exposure.", "",
            "| Regime | Seed | Success | Interpretable | Steps | Orders | Fills | Order ratio | Quantity ratio | Realized P&L | Fees | Max inventory fraction | Reconciled | Seconds |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        text.append("| " + " | ".join(_display(v) for v in (
            r["regime"], r["seed"], r["technical_success"], r["interpretable"], r["completed_steps"],
            r["placed_orders"], r["applied_fills"], r["order_fill_ratio"], r["quantity_fill_ratio"],
            r["realized_pnl"], r["fees_paid_quote"], r["max_inventory_fraction"],
            r["reconciliation"]["matches"] if r["reconciliation"] else None, r["duration_seconds"])) + " |")
    text += ["", "Quality/integrity issues (every seed retained):", ""]
    text += [f"- {r['regime']} seed {r['seed']}: {r['quality_issues'] or 'none'}; failure={r['failure_type'] or 'none'} {r['failure_message'] or ''}" for r in rows]
    text += ["", "## Across-seed scalar summaries", "",
             "Each cell is minimum / median / maximum of run-level values; these are descriptive comparisons, not statistical significance.", "",
             "| Regime | Fills | Order ratio | Quantity ratio | Realized P&L | Max inventory fraction | Final inventory fraction |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for summary in summaries:
        text.append("| " + summary["regime"] + " | " + " | ".join(_bounds(summary["scalar_summaries"][k])
            for k in ("applied_fills", "order_fill_ratio", "quantity_fill_ratio", "realized_pnl", "max_inventory_fraction", "final_inventory_fraction")) + " |")
    text += ["", "## Every run and horizon", "",
             "Markout and post-fill movement in bps; adverse-selection ratio uses the existing negative post-fill movement statistic. Coverage is sampled / eligible fills, preserving None.", "",
             "| Regime | Seed | Horizon ms | BID markout P50 | ASK markout P50 | BID post-fill P50 | ASK post-fill P50 | BID adverse ratio | ASK adverse ratio | BID markout coverage | ASK markout coverage | BID post-fill coverage | ASK post-fill coverage |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        bid = {h["horizon_ms"]: h for h in r["horizon_reports"] if h["side"] == "BID"}
        ask = {h["horizon_ms"]: h for h in r["horizon_reports"] if h["side"] == "ASK"}
        for horizon in bid:
            b, a = bid[horizon], ask[horizon]
            text.append("| " + " | ".join(_display(v) for v in (r["regime"], r["seed"], horizon,
                b["markout"]["p50"], a["markout"]["p50"], b["post_fill_movement"]["p50"], a["post_fill_movement"]["p50"],
                b["adverse_selection"]["adverse_ratio"], a["adverse_selection"]["adverse_ratio"],
                b["markout_coverage"]["coverage_ratio"], a["markout_coverage"]["coverage_ratio"],
                b["post_fill_coverage"]["coverage_ratio"], a["post_fill_coverage"]["coverage_ratio"])) + " |")
    text += ["", "## Performance and limits", ""]
    traced = [r for r in rows if r["peak_traced_bytes"] is not None]
    text += [f"- {r['regime']} seed {r['seed']}: peak traced allocations {r['peak_traced_bytes'] / (1024 * 1024):.3f} MiB. This episode includes tracemalloc overhead; memory is not process RSS." for r in traced]
    text += ["- Other episode durations are untraced; do not treat these timing differences as strict scaling measurements.",
             "- Cumulative fill-ID snapshots retained inside long episodes still have approximately quadratic memory growth; Paper order scanning also grows with history. Neither contract was modified.",
             "- TOXIC_FLOW depends on sufficient aggressive prints; intensity 2.0 is frozen here. Low-intensity episodes can dilute the conditional adverse mechanism.",
             "- Larger campaigns should continue to use independent shorter episodes and measured memory budgets. No giant episode or parameter search was run.", ""]
    return "\n".join(text)


def run_baseline_pilot(steps=2000, seeds=(41, 42, 43), regimes=tuple(ScenarioRegime), output_path=None):
    baseline = SYNTHETIC_BASELINE_V1
    matrix = baseline.campaign_matrix(steps, seeds, regimes)
    root = Path(__file__).resolve().parents[1]
    path = Path(output_path) if output_path is not None else root / "research/outputs/synthetic_baseline_v1_pilot.md"
    if path.suffix != ".md":
        raise ValueError("pilot output must be a .md file with a companion .json")
    path.parent.mkdir(parents=True, exist_ok=True)
    source_paths = ("research/research_files/simulation_baselines.py", "research/research_files/simulation_reconciliation.py",
                    "research/research_files/simulation_report.py", "research/research_files/simulation_campaign.py",
                    "integration/integration_files/paper_simulation_runner.py", "research/run_synthetic_baseline.py")
    snapshot = {p: hashlib.sha256((root / p).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in source_paths}
    artifact = dict(baseline_id=baseline.baseline_id, evidence_kind=baseline.evidence_kind,
                    source_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                    implementation_lf_sha256=snapshot, baseline_frozen_before_pilot=True,
                    python_version=platform.python_version(), baseline_configuration=asdict(baseline),
                    regimes=tuple(r.value for r in regimes), seeds=seeds, steps_per_episode=steps,
                    requested_decision_cycles=sum(s.step_count for s in matrix), runs=[], status="IN_PROGRESS")
    started = time.perf_counter()
    for index, scenario in enumerate(matrix):
        # One public campaign invocation per measured episode. The campaign
        # library still constructs every mutable runtime; no execution is duplicated.
        if index == 0:
            tracemalloc.start()
        episode_start = time.perf_counter()
        try:
            result = run_simulation_campaign((scenario,), baseline.runtime_config,
                                             baseline.quality_policy, baseline.analytics_config)
            duration = time.perf_counter() - episode_start
            peak = tracemalloc.get_traced_memory()[1] if index == 0 else None
        finally:
            if index == 0:
                tracemalloc.stop()
        row = compact_run_report(result.run_reports[0], duration, peak)
        artifact["runs"].append(row)
        path.with_suffix(".json").write_text(json.dumps(artifact, indent=2, default=_json_value), encoding="utf-8")
        print(f"{index + 1}/{len(matrix)} {scenario.regime.value} seed={scenario.seed}: "
              f"success={row['technical_success']} interpretable={row['interpretable']} "
              f"steps={row['completed_steps']} seconds={duration:.3f}", flush=True)
        del result
    for source, expected in snapshot.items():
        if hashlib.sha256((root / source).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
            raise RuntimeError("implementation changed during pilot")
    rows = artifact["runs"]
    artifact.update(total_duration_seconds=time.perf_counter() - started, total_episodes=len(rows),
                    successful_episodes=sum(r["technical_success"] for r in rows),
                    failed_episodes=sum(not r["technical_success"] for r in rows),
                    interpretable_episodes=sum(r["interpretable"] for r in rows),
                    uninterpretable_episodes=sum(r["technical_success"] and not r["interpretable"] for r in rows),
                    regime_summaries=summarize_regimes(rows))
    artifact["status"] = "PASS" if all(r["technical_success"] and r["interpretable"] and r["reconciliation"]
                                       and r["reconciliation"]["matches"] for r in rows) else "BLOCKED"
    path.with_suffix(".json").write_text(json.dumps(artifact, indent=2, default=_json_value), encoding="utf-8")
    path.write_text(render_pilot_markdown(artifact), encoding="utf-8")
    print(f"SYNTHETIC BASELINE v1 PILOT: {artifact['status']}; total_seconds={artifact['total_duration_seconds']:.3f}", flush=True)
    return artifact


def main():
    parser = argparse.ArgumentParser(description="SYNTHETIC_BASELINE_V1 research-only pilot")
    parser.add_argument("--steps", type=int, default=2000)
    parser.add_argument("--seeds", type=int, nargs="+", default=[41, 42, 43])
    parser.add_argument("--regimes", nargs="+", choices=[r.value for r in ScenarioRegime], default=[r.value for r in ScenarioRegime])
    args = parser.parse_args()
    artifact = run_baseline_pilot(args.steps, tuple(args.seeds), tuple(ScenarioRegime(r) for r in args.regimes))
    return 0 if artifact["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
