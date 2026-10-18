"""PROBED_DISCOVERY_V1: Balanced region order plus a short native observability probe before the cohort freezes.

Level A is the unchanged Balanced allocation over the cheap public snapshot.
Level B probes the allocation order in small batches with the existing observer, the plan's own freshness limits
and a short, declared sample budget. A candidate is admitted only on its probe diagnostics: the book became
consumable (ready and fresh) within the warm-up and the recorded fraction reached the declared threshold.
With members_per_cell > 1 up to that many members of each Balanced region are probed and the region is
represented by its most observable passing member (highest recorded fraction, then allocation order).
An optional trade-feasibility veto (one public recent-trades request per candidate) skips candidates whose
recent trade rate makes the selector's post-fill sample minimum nearly impossible within the declared window.
The probe measures observability, never edge: probe samples are not profiled for ranking, not spliced into the
final window and not given to on_market_state. The admitted cohort is then observed in one Balanced window.
A technical failure stops acquisition, exactly as in Balanced Discovery. Every budget is finite and recorded.
"""
from argparse import Namespace
from dataclasses import asdict, dataclass, replace
import time

from pair_selection.selector_files.discovery_features import post_fill_feasibility, trade_rates
from pair_selection.selector_files.discovery_policy import PROBED, digest, number
from research.research_files.balanced_discovery import observation_failure, observe_windows


@dataclass(frozen=True)
class ProbeConfig:
    probe_sample_attempts: int = 60          # 30 s at the default 0.5 s interval, after the warm-up
    probe_batch_size: int = 5                # never more simultaneous symbols than the tested live cohort
    max_probe_candidates: int = 15
    min_probe_recorded_fraction: float = 0.8
    members_per_cell: int = 1                # 1: allocation order; >1: best observable member of each region
    min_post_fill_feasibility: float | None = None  # None: no trade request; else veto below this probability
    trade_sample_limit: int = 200

    def __post_init__(self):
        for name in ("probe_sample_attempts", "probe_batch_size", "max_probe_candidates", "members_per_cell",
                     "trade_sample_limit"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(name + " must be a positive integer")
        if self.probe_batch_size > 10 or self.max_probe_candidates > 50:
            raise ValueError("at most 10 symbols per probe batch and 50 probed candidates")
        if self.members_per_cell > 5 or self.trade_sample_limit > 1000:
            raise ValueError("at most 5 probed members per region and 1000 trades per sample")
        if not number(self.min_probe_recorded_fraction, positive=True) or self.min_probe_recorded_fraction > 1:
            raise ValueError("min_probe_recorded_fraction must be in (0, 1]")
        if self.min_post_fill_feasibility is not None and (
                not number(self.min_post_fill_feasibility, positive=True) or self.min_post_fill_feasibility > 1):
            raise ValueError("min_post_fill_feasibility must be None or in (0, 1]")


def probe_failure(symbol, diagnostics, min_fraction):
    """The Balanced classification, without requiring a profile from the short probe."""
    return observation_failure(symbol, diagnostics, {symbol}, min_fraction)


def probe_queue(pool, allocation, members_per_cell):
    """(queue, group of each symbol): allocation order, or the first members of each region in region order."""
    if members_per_cell == 1:
        return list(pool), {s: s for s in pool}
    cell = {r["symbol"]: (r["spread_bin"], r["volume_bin"]) for r in allocation["candidates"]}
    members = {}
    for symbol in pool:
        members.setdefault(cell[symbol], []).append(symbol)
    queue = [s for region in members for s in members[region][:members_per_cell]]
    return queue, {s: cell[s] for s in queue}


async def probe_and_observe(*, exchange, candidates, args, config, probe, report, observation, observer,
                            history_fetch, history_fields, on_market_state, on_observation_window=None,
                            required_post_fill_samples=None):
    evidence = report["discovery"]
    target = min(args.live_candidate_count, config.max_candidate_observations)
    queue, group = probe_queue([r["symbol"] for r in candidates[:args.prescreen_count]], evidence["allocation"],
                               probe.members_per_cell)
    pending = list(queue)
    by_symbol = {r["symbol"]: r for r in report["prescreen_candidates"]}
    record = dict(policy=PROBED, parameters=asdict(probe), batches=[], admitted=[], rejected={},
                  probed_candidates=0, history_excluded=[], semantics="OBSERVABILITY_PROBE_NOT_EDGE_OR_PROFIT",
                  queue=list(queue), regions={s: list(g) if isinstance(g, tuple) else None for s, g in group.items()},
                  trade_feasibility={}, results={},
                  probe_observation=dict(sample_attempts=probe.probe_sample_attempts,
                                         freshness=dict((k, observation[k]) for k in (
                                             "max_ticker_age_ms", "max_depth_age_ms", "max_flow_age_ms")),
                                         on_market_state="NOT_PROVIDED", profiles="DISCARDED_NOT_RANKED"))
    evidence["probe"] = record
    results, admitted, decided = {}, [], set()   # results[symbol] = (failure or None, recorded fraction)

    def settle(final):
        """Decide regions in queue order once all their queued members have a result (or at the end)."""
        for region in dict.fromkeys(group[s] for s in queue):
            if region in decided:
                continue
            members = [s for s in queue if group[s] == region]
            if not final and any(s not in results for s in members):
                return
            decided.add(region)
            passing = [s for s in members if s in results and results[s][0] is None]
            if passing and len(admitted) < target:
                best = max(passing, key=lambda s: (results[s][1], -queue.index(s)))
                admitted.append(best)
                for other in passing:
                    if other != best:
                        by_symbol[other].update(status="PROBE_PASSED_NOT_CHOSEN",
                                                exclusion_reason="MORE_OBSERVABLE_REGION_MEMBER_CHOSEN")

    def reject(symbol, reason):
        results[symbol] = (reason, 0.0)
        record["rejected"][symbol] = reason
        by_symbol[symbol].update(status="PROBE_REJECTED", exclusion_reason=reason, probe_failure=reason)

    while len(admitted) < target and pending and record["probed_candidates"] < probe.max_probe_candidates:
        size = min(probe.probe_batch_size, probe.max_probe_candidates - record["probed_candidates"])
        batch = []
        while len(batch) < size and pending:
            symbol = pending.pop(0)
            row = by_symbol[symbol]
            if getattr(args, "min_market_history_days", None) is not None:
                history = report["configuration"]["market_history"]
                row.update({**history_fields(history), **(await history_fetch(exchange, symbol, history))})
                report["pipeline_counts"]["history_candidates_checked"] += 1
                if row["history_gate_status"] != "PASS_HISTORY_PROVEN":
                    report["pipeline_counts"]["history_unavailable_count"] += 1
                    row.update(status="MARKET_HISTORY_EXCLUDED", exclusion_reason=row["failure_reason"])
                    record["history_excluded"].append(symbol)
                    results[symbol] = ("MARKET_HISTORY_EXCLUDED", 0.0)
                    continue
                report["pipeline_counts"]["history_pass_count"] += 1
            if probe.min_post_fill_feasibility is not None:
                # A request failure is technical and stops acquisition; it is never read as a quiet market.
                trades = await exchange.fetch_trades(symbol, limit=probe.trade_sample_limit)
                rates = trade_rates(trades)
                feasibility = post_fill_feasibility(rates, args.duration_seconds, required_post_fill_samples)
                record["trade_feasibility"][symbol] = dict(rates=rates, feasibility=feasibility,
                                                           trades_returned=len(trades) if isinstance(trades, list) else None)
                row["trade_feasibility"] = record["trade_feasibility"][symbol]
                if feasibility is None:
                    reject(symbol, "TRADE_RATE_UNAVAILABLE")
                    continue
                if feasibility["both"] < probe.min_post_fill_feasibility:
                    reject(symbol, "POST_FILL_SAMPLES_INFEASIBLE_IN_WINDOW")
                    continue
            batch.append(symbol)
        settle(final=False)
        if not batch:
            continue
        current = {}
        event = dict(batch=len(record["batches"]) + 1, members=batch, members_sha256=digest(batch),
                     status="STARTED", diagnostics=current)
        record["batches"].append(event)
        record["probed_candidates"] += len(batch)
        started = time.monotonic()
        try:
            await observer(exchange, batch, diagnostics=current, on_market_state=None,
                           **dict(observation, sample_attempts=probe.probe_sample_attempts))
        except TimeoutError:
            if not current or any(probe_failure(s, current, probe.min_probe_recorded_fraction)
                                  != "WARMUP_NOT_READY_OR_FRESH" for s in batch):
                event.update(status="TECHNICAL_FAILURE", seconds=time.monotonic() - started)
                raise
            event["status"] = "ALL_WARMUPS_UNAVAILABLE"
        except Exception:
            event.update(status="TECHNICAL_FAILURE", seconds=time.monotonic() - started)
            raise
        failures = {s: probe_failure(s, current, probe.min_probe_recorded_fraction) for s in batch}
        event.update(status="PROBED" if event["status"] == "STARTED" else event["status"], failures=failures,
                     seconds=time.monotonic() - started)
        if any((reason or "").startswith("TECHNICAL_") for reason in failures.values()):
            event["status"] = "TECHNICAL_FAILURE"
            raise RuntimeError("technical acquisition failure during the observability probe")
        for symbol in batch:
            if failures[symbol] is None:
                attempts = current[symbol]["sample_attempts"]
                results[symbol] = (None, current[symbol]["recorded_samples"] / attempts if attempts else 0.0)
            else:
                reject(symbol, failures[symbol])
        settle(final=False)
    settle(final=True)
    record["results"] = {s: dict(failure=f, recorded_fraction=fraction) for s, (f, fraction) in results.items()}
    record.update(admitted=list(admitted), admitted_sha256=digest(admitted),
                  unprobed_remaining=list(pending), target=target,
                  outcome="TARGET_FILLED" if len(admitted) == target else "PROBE_BUDGET_OR_POOL_EXHAUSTED")
    for symbol in admitted:
        by_symbol[symbol]["probe_admitted"] = True
    # History was already proven above; the final window is one frozen Balanced window over the admitted cohort.
    final_args = Namespace(**dict(vars(args), min_market_history_days=None, prescreen_count=max(1, len(admitted))))
    final_config = replace(config, max_windows=1, max_candidate_observations=max(1, len(admitted)))
    rows = [by_symbol[s] for s in admitted]
    return await observe_windows(exchange=exchange, candidates=rows, args=final_args, config=final_config,
                                 report=report, observation=observation, observer=observer,
                                 history_fetch=history_fetch, history_fields=history_fields,
                                 on_market_state=on_market_state, on_observation_window=on_observation_window)
