"""Audited snapshot boundaries and finite, successive research windows.

The observer owns streams and readiness. A technical failure stops acquisition.
Only the last, predeclared window is ranked; previous windows remain evidence.
"""
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict
from common.instrument import Instrument, InstrumentError

from pair_selection.selector_files.discovery_policy import BALANCED, allocate, digest, number
from pair_selection.selector_files.listing_risk import evaluate_listing
from pair_selection.selector_files.market_universe_updated import (
    filter_gate0, filter_budget_compatible, minimum_order_notional,
)


def audit_universe(markets, api_symbols, tickers, args):
    """Safe inputs plus a row for every original universe member; legacy gates unchanged."""
    if not isinstance(markets, Mapping) or not isinstance(tickers, Mapping):
        raise ValueError("universe and tickers must be mappings")
    safe, audit = {}, []
    ids = Counter(m.get("id") for m in markets.values() if isinstance(m, Mapping)
                  and type(m.get("id")) is str)
    for symbol, market in sorted(markets.items(), key=lambda item: str(item[0])):
        reason, listing, metrics = None, evaluate_listing(market), {}
        gate_counts, budget_pass = {}, False
        if type(symbol) is not str or not symbol or not isinstance(market, Mapping):
            reason = "INVALID_MARKET_RECORD"
        elif (type(market.get("id")) is not str or not market["id"]
              or market.get("symbol", symbol) != symbol or ids[market["id"]] > 1
              or (isinstance(market.get("info"), Mapping) and market["info"].get("symbol", market["id"]) != market["id"])):
            reason = "MISSING_OR_INCONSISTENT_MARKET_IDENTITY"
        elif (not isinstance(market.get("info", {}), Mapping)
              or type(market.get("spot")) is not bool or type(market.get("active")) is not bool
              or not isinstance((market.get("info") or {}).get("orderTypes", []), (list, tuple))):
            reason = "INVALID_MARKET_INFO"
        else:
            eligible, gate_counts = filter_gate0({symbol: market}, api_symbols)
            if not eligible:
                reason = ("NOT_USDT_SPOT" if market.get("quote") != "USDT" or not market.get("spot") else
                          "INACTIVE_OR_UNKNOWN" if not market.get("active") else
                          "API_UNAVAILABLE" if market["id"] not in api_symbols else "LIMIT_MAKER_UNSUPPORTED")
            else:
                try:
                    Instrument.from_market(dict(market))
                except InstrumentError:
                    reason = "UNSUPPORTED_OR_INCONSISTENT_INSTRUMENT"
        ticker = tickers.get(symbol)
        if reason is None:
            if not isinstance(ticker, Mapping):
                reason = "TICKER_MISSING_OR_INVALID"
            elif (not number(ticker.get("bid"), positive=True) or not number(ticker.get("ask"), positive=True)
                  or ticker["ask"] < ticker["bid"]):
                reason = "QUOTE_MISSING_INVALID_OR_CROSSED"
            else:
                # Match the frozen primitive's mid and spread arithmetic exactly.
                mid = (ticker["bid"] + ticker["ask"]) / 2
                spread = (ticker["ask"]-ticker["bid"]) * 10000 / mid
                metrics = dict(spread_bps=spread, quote_volume=ticker.get("quoteVolume"))
                try:
                    compatible = filter_budget_compatible({symbol: market}, {symbol: ticker}, args.budget)
                    minimum = minimum_order_notional(market, mid)
                except (TypeError, AttributeError, OverflowError):
                    compatible, minimum = {}, None
                if not number(mid, positive=True) or not number(spread):
                    reason = "QUOTE_ARITHMETIC_NONFINITE"
                elif not compatible:
                    reason = "MINIMUM_UNKNOWN_OR_INVALID" if minimum is None else "BUDGET_BELOW_MINIMUM"
                elif not number(ticker.get("quoteVolume"), positive=True):
                    reason = "QUOTE_VOLUME_MISSING_OR_INVALID"
                elif ticker["quoteVolume"] < args.min_quote_volume:
                    reason = "QUOTE_VOLUME_BELOW_MINIMUM"
                elif spread < args.min_spread_bps or spread > args.max_spread_bps:
                    reason = "SPREAD_OUTSIDE_DECLARED_FILTER"
                budget_pass = bool(compatible) and number(mid, positive=True)
        if reason is None and not listing["observation_allowed"]:
            reason = "LISTING_RISK_VETO"
        if reason is None:
            safe[symbol] = market
        audit.append(dict(symbol=symbol, market_id=market.get("id") if isinstance(market, Mapping) else None,
                          stage="PRESCREEN_ELIGIBLE" if reason is None else "EXCLUDED",
                          reason=reason, listing_risk=listing, metrics=metrics,
                          gate_counts=gate_counts, budget_compatible=budget_pass))
    return safe, audit


def observation_failure(symbol, diagnostics, returned, min_fraction):
    row = diagnostics.get(symbol, {})
    if row.get("runtime_stream_failure_reason"):
        return "TECHNICAL_STREAM_FAILURE"
    if row.get("warmup_status") == "FAILED":
        if row.get("warmup_failure_reason") not in (None, "not ready and fresh within warm-up attempts"):
            return "TECHNICAL_WARMUP_FAILURE"
        return "WARMUP_NOT_READY_OR_FRESH"
    attempts, recorded = row.get("sample_attempts"), row.get("recorded_samples")
    if (type(attempts) is not int or type(recorded) is not int or attempts < 0 or recorded < 0 or recorded > attempts):
        return "TECHNICAL_OBSERVATION_DIAGNOSTICS_INVALID"
    if attempts == 0 or recorded/attempts < min_fraction:
        return "INSUFFICIENT_READY_FRESH_OBSERVATION"
    if symbol not in returned:
        return "PROFILE_UNAVAILABLE"
    return None


async def observe_windows(*, exchange, candidates, args, config, report, observation,
                          observer, history_fetch, history_fields, on_market_state, on_observation_window=None):
    evidence = report["discovery"]
    pool = candidates[:args.prescreen_count]
    pending = [r["symbol"] for r in pool]
    by_symbol = {r["symbol"]: r for r in report["prescreen_candidates"]}
    cohort, profiles, diagnostics, spent = [], [], {}, 0
    evidence.update(observation_windows=[], replacements=[], candidate_observations=0,
                    final_cohort_frozen=False, unfilled_slots=0)
    for window in range(config.max_windows):
        target = min(args.live_candidate_count, config.max_candidate_observations-spent)
        if not target:
            break
        cohort = cohort[:target]
        while len(cohort) < target and pending:
            symbol = pending.pop(0)
            row = by_symbol[symbol]
            if getattr(args, "min_market_history_days", None) is not None:
                history = report["configuration"]["market_history"]
                row.update({**history_fields(history), **(await history_fetch(exchange, symbol, history))})
                report["pipeline_counts"]["history_candidates_checked"] += 1
                if row["history_gate_status"] != "PASS_HISTORY_PROVEN":
                    report["pipeline_counts"]["history_unavailable_count"] += 1
                    row.update(status="MARKET_HISTORY_EXCLUDED", exclusion_reason=row["failure_reason"])
                    continue
                report["pipeline_counts"]["history_pass_count"] += 1
            cohort.append(symbol)
        if window and cohort == evidence["replacements"][-1]["retained"]:
            evidence["replacements"][-1]["outcome"] = "NO_USABLE_ALTERNATIVE"
            break
        if not cohort:
            break
        # Both members and remaining acquisition budget are fixed before observing.
        frozen = list(cohort)
        current, profiles = {}, []
        event = dict(window=window+1, members=frozen, cohort_sha256=digest(frozen),
                     candidate_observations=len(frozen), status="STARTED", diagnostics=current)
        evidence["observation_windows"].append(event)
        report["live_observation_symbols"] = frozen
        if on_observation_window is not None:
            on_observation_window(frozen)
        spent += len(frozen)
        evidence["candidate_observations"] = spent
        try:
            profiles = await observer(exchange, frozen, diagnostics=current,
                                      on_market_state=on_market_state, **observation)
        except TimeoutError:
            if not current or any(observation_failure(s, current, set(), config.min_recorded_fraction)
                                  != "WARMUP_NOT_READY_OR_FRESH" for s in frozen):
                diagnostics.update(current)
                report["observation_diagnostics"] = diagnostics
                event["status"] = "TECHNICAL_FAILURE"
                raise
            event["status"] = "ALL_WARMUPS_UNAVAILABLE"
        except Exception:
            diagnostics.update(current)
            report["observation_diagnostics"] = diagnostics
            event["status"] = "TECHNICAL_FAILURE"
            raise
        returned = {p.symbol for p in profiles}
        if len(returned) != len(profiles) or returned-set(frozen):
            raise ValueError("observer returned duplicate or unrequested profiles")
        failures = {s: observation_failure(s, current, returned, config.min_recorded_fraction) for s in frozen}
        event.update(status="OBSERVED" if event["status"] == "STARTED" else event["status"],
                     diagnostics=current, profiles=[asdict(p) for p in profiles], failures=failures)
        diagnostics.update(current)
        report["observation_diagnostics"] = diagnostics
        report["live_observation_symbols"] = frozen
        evidence["unfilled_slots"] = args.live_candidate_count-len(frozen)
        if any((reason or "").startswith("TECHNICAL_") for reason in failures.values()):
            event["status"] = "TECHNICAL_FAILURE"
            raise RuntimeError("technical acquisition failure; replacement must not hide it")
        failed = [s for s in frozen if failures[s] is not None]
        survivors = [s for s in frozen if failures[s] is None]
        # Never replace based on selector scores, markout or P&L; never splice old profiles.
        if not failed or not pending or window+1 == config.max_windows or spent >= config.max_candidate_observations:
            break
        next_target = min(args.live_candidate_count, config.max_candidate_observations-spent)
        if next_target <= len(survivors):
            break  # do not evict healthy members just to create a smaller, easier cohort
        event["next_window_requested"] = dict(retained=survivors, failed=failed,
                                                reasons={s: failures[s] for s in failed})
        # The mapping is completed after history checks at the start of the next window.
        evidence["replacements"].append(dict(after_window=window+1, removed=failed,
            reasons={s: failures[s] for s in failed}, retained=survivors, added=[]))
        cohort = survivors
    windows = evidence["observation_windows"]
    for replacement, event in zip(evidence["replacements"], windows[1:]):
        replacement["added"] = [s for s in event["members"] if s not in replacement["retained"]]
        replacement["outcome"] = "NEXT_WINDOW_OBSERVED"
    if windows:
        evidence["final_cohort_frozen"] = True
        evidence["final_cohort_sha256"] = windows[-1]["cohort_sha256"]
    for row in report["prescreen_candidates"]:
        final = row["symbol"] in report["live_observation_symbols"]
        attempted = [w["window"] for w in windows if row["symbol"] in w["members"]]
        row.update(selected_for_live_observation=final,
                   observed_in_windows=attempted,
                   status="SELECTED_FOR_OBSERVATION" if final else
                   "OBSERVATION_ATTEMPTED_PREVIOUS_WINDOW" if attempted else row["status"],
                   exclusion_reason=None if final else "REPLACED_BEFORE_FINAL_COHORT" if attempted else row["exclusion_reason"])
    return profiles
