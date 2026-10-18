"""Opt-in discovery enrichment between the frozen prescreen and the region allocation.

Active only for PROBED_DISCOVERY_V1 or when an enrichment option is given; BALANCED without options is untouched.
Adds descriptive features (spread in ticks, venue sector tags, venue listing age), optional extra ticker
snapshots (allocation coordinates become per-symbol medians; a candidate that leaves the declared spread/volume
filters in any snapshot is excluded as unstable) and optional declared vetoes (sector tags, venue listing age).
Everything here can only describe or exclude a candidate: no threshold of the prescreen or the Pair Selector
changes, and nothing is an edge or profit estimate.
"""
import asyncio

from pair_selection.selector_files.discovery_features import describe, snapshot_medians

OPTIONS = ("prescreen_snapshots", "exclude_concept_plates", "min_venue_listing_age_days", "listing_announcements")


def requested(args, policy):
    from pair_selection.selector_files.discovery_policy import PROBED
    return policy == PROBED or (getattr(args, "prescreen_snapshots", 1) or 1) > 1 or any(
        getattr(args, name, None) is not None for name in OPTIONS[1:])


async def extra_snapshots(exchange, args):
    """Snapshots 2..K of the public tickers, one declared interval apart."""
    result = []
    for _ in range(args.prescreen_snapshots - 1):
        await asyncio.sleep(args.snapshot_interval_seconds)
        result.append(await exchange.fetch_tickers())
    return result


def enrich(candidates, markets, snapshots, args, snapshot_ms):
    """(kept rows with features and allocation coordinates, excluded rows with reasons)."""
    kept, excluded = [], []
    plates_veto = set(getattr(args, "exclude_concept_plates", None) or ())
    min_age = getattr(args, "min_venue_listing_age_days", None)
    for row in candidates:
        symbol = row["symbol"]
        features = describe(markets[symbol], snapshots[0].get(symbol), snapshot_ms)
        row = dict(row, discovery_features=features, allocation_spread_bps=row["spread_bps"],
                   allocation_quote_volume=row["quote_volume"])
        reason = None
        if len(snapshots) > 1:
            medians = snapshot_medians(symbol, snapshots)
            row["snapshot_stability"] = medians
            if medians is None:
                reason = "SNAPSHOT_TICKER_MISSING_OR_INVALID"
            else:
                row.update(allocation_spread_bps=medians["spread_bps_median"],
                           allocation_quote_volume=medians["quote_volume_median"])
                for tickers in snapshots[1:]:
                    single = snapshot_medians(symbol, [tickers])
                    if (single["spread_bps_median"] < args.min_spread_bps
                            or single["spread_bps_median"] > args.max_spread_bps
                            or single["quote_volume_median"] < args.min_quote_volume):
                        reason = "UNSTABLE_ACROSS_SNAPSHOTS"
                        break
        if reason is None and plates_veto:
            plates = features["concept_plates"]
            if plates == "UNKNOWN":
                reason = "CONCEPT_PLATES_UNKNOWN"  # an exclusion list cannot be honoured without the tags
            elif plates_veto & set(plates):
                reason = "EXCLUDED_CONCEPT_PLATE"
        if reason is None and min_age is not None:
            age = features["venue_listing_age_days"]
            reason = ("VENUE_LISTING_AGE_UNKNOWN" if age is None else
                      "VENUE_LISTING_AGE_BELOW_MINIMUM" if age < min_age else None)
        if reason is None:
            kept.append(row)
        else:
            excluded.append(dict(row, enrichment_exclusion=reason))
    return kept, excluded
