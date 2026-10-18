"""Pure observation-budget allocation. Coordinates describe a cohort, never edge.

No exchange, clock, selector, qualification, execution or economic gates here.
Quantile ties stay together; no spread interval is declared economically optimal.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import hashlib
import json
import math

LEGACY = "LEGACY_SPREAD_V1"
BALANCED = "BALANCED_DISCOVERY_V1"
PARETO = "PARETO_LAYERS_V1"
# Research acquisition policy (research/research_files/probed_discovery.py): BALANCED order plus a probe.
PROBED = "PROBED_DISCOVERY_V1"


def number(value, *, positive=False):
    try:
        return (type(value) in (int, float) and math.isfinite(value)
                and (value > 0 if positive else value >= 0))
    except OverflowError:
        return False


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class DiscoveryConfig:
    spread_bins: int = 3
    volume_bins: int = 3
    max_windows: int = 2
    max_candidate_observations: int = 10
    min_recorded_fraction: float = 0.5

    def __post_init__(self):
        for name in ("spread_bins", "volume_bins", "max_windows", "max_candidate_observations"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(name + " must be a positive integer")
        if max(self.spread_bins, self.volume_bins) > 10 or self.max_windows > 10:
            raise ValueError("at most 10 bins per axis and 10 observation windows")
        if not number(self.min_recorded_fraction, positive=True) or self.min_recorded_fraction > 1:
            raise ValueError("min_recorded_fraction must be in (0, 1]")


def prepare(rows, config):
    """Reject ambiguous identities; collapse exact duplicates without input-order bias."""
    grouped, rejected, ambiguous = defaultdict(list), [], set()
    for row in rows:
        if (type(row) is not dict or type(row.get("symbol")) is not str or not row["symbol"].strip()
                or row["symbol"] != row["symbol"].strip()):
            rejected.append(dict(symbol=None, reason="INVALID_SYMBOL_OR_ROW"))
            continue
        if not number(row.get("spread_bps")) or not number(row.get("quote_volume"), positive=True):
            rejected.append(dict(symbol=row["symbol"], reason="MISSING_INVALID_SPREAD_OR_VOLUME"))
            ambiguous.add(row["symbol"])
            continue
        if row.get("market_id") is not None and (type(row["market_id"]) is not str or not row["market_id"]):
            rejected.append(dict(symbol=row["symbol"], reason="INVALID_MARKET_ID"))
            ambiguous.add(row["symbol"])
            continue
        grouped[row["symbol"]].append({k: row.get(k) for k in ("symbol", "spread_bps", "quote_volume", "market_id")})
    clean = []
    for symbol, group in sorted(grouped.items()):
        if symbol in ambiguous or any(digest(r) != digest(group[0]) for r in group[1:]):
            rejected.append(dict(symbol=symbol, reason="CONFLICTING_DUPLICATE_SYMBOL", count=len(group)))
        else:
            clean.append(group[0])
            if len(group) > 1:
                rejected.append(dict(symbol=symbol, reason="EXACT_DUPLICATE_COLLAPSED", count=len(group)-1))
    identities = Counter(r["market_id"] for r in clean if r["market_id"] is not None)
    for row in clean[:]:
        if row["market_id"] is not None and identities[row["market_id"]] > 1:
            clean.remove(row)
            rejected.append(dict(symbol=row["symbol"], reason="SHARED_MARKET_ID"))
    spreads = sorted(r["spread_bps"] for r in clean)
    logs = sorted(math.log1p(r["quote_volume"]) for r in clean)
    for row in clean:
        row["log_quote_volume"] = math.log1p(row["quote_volume"])
        # Empirical midranks are robust to magnitude outliers. They are not a utility score.
        for name, values, value, bins in (("spread", spreads, row["spread_bps"], config.spread_bins),
                                         ("volume", logs, row["log_quote_volume"], config.volume_bins)):
            rank = (bisect_left(values, value) + bisect_right(values, value)) / (2 * len(values))
            row[name + "_quantile"] = rank
            row[name + "_bin"] = min(bins-1, int(rank*bins))
    return clean, sorted(rejected, key=lambda r: (r["symbol"] or "", r["reason"]))


def _grid_order(rows, config):
    cells = defaultdict(list)
    for row in rows:
        cells[(row["spread_bin"], row["volume_bin"])].append(row)
    for (s, v), members in cells.items():
        # Within a region choose its most central representative, then symbol.
        def central(row):
            ds = abs(row["spread_quantile"]-(s+.5)/config.spread_bins)
            dv = abs(row["volume_quantile"]-(v+.5)/config.volume_bins)
            return max(ds, dv), ds+dv, row["symbol"]
        members.sort(key=central, reverse=True)
    sc, vc, cc, ordered = Counter(), Counter(), Counter(), []
    while cells:
        # Lexicographic budget balance, not a weighted spread/volume utility.
        cell = min(cells, key=lambda c: (max(sc[c[0]], vc[c[1]]), sc[c[0]]+vc[c[1]], cc[c], c))
        ordered.append(cells[cell].pop())
        sc[cell[0]] += 1
        vc[cell[1]] += 1
        cc[cell] += 1
        if not cells[cell]:
            del cells[cell]
    return ordered


def _pareto_order(rows):
    """Two-objective maximizing comparator; it intentionally exposes its upper-tail bias."""
    ranked = []
    for row in sorted(rows, key=lambda r: (-r["spread_bps"], -r["quote_volume"], r["symbol"])):
        predecessors = [layer for other, layer in ranked if other["quote_volume"] >= row["quote_volume"]
                        and (other["spread_bps"] > row["spread_bps"] or other["quote_volume"] > row["quote_volume"])]
        ranked.append((row, 1 + max(predecessors, default=0)))
    return [dict(row, pareto_layer=layer) for row, layer in sorted(ranked, key=lambda item: (
        item[1], -min(item[0]["spread_quantile"], item[0]["volume_quantile"]), item[0]["symbol"]))]


def coverage(all_rows, selected):
    cells = {(r["spread_bin"], r["volume_bin"]) for r in all_rows}
    chosen = {(r["spread_bin"], r["volume_bin"]) for r in selected}
    return dict(selected_count=len(selected), occupied_cells=len(cells), selected_cells=len(chosen),
                occupied_cell_coverage=len(chosen)/len(cells) if cells else None,
                spread_bins=dict(sorted(Counter(str(r["spread_bin"]) for r in selected).items())),
                volume_bins=dict(sorted(Counter(str(r["volume_bin"]) for r in selected).items())))


def allocate(rows, budget, config=None, *, algorithm=BALANCED):
    if type(budget) is not int or budget < 0:
        raise ValueError("observation budget must be a nonnegative integer")
    config = config or DiscoveryConfig()
    clean, rejected = prepare(rows, config)
    if algorithm == BALANCED:
        ordered = _grid_order(clean, config)
    elif algorithm == PARETO:
        ordered = _pareto_order(clean)
    elif algorithm == LEGACY:
        ordered = sorted(clean, key=lambda r: (-r["spread_bps"], -r["quote_volume"], r["symbol"]))
    else:
        raise ValueError("unknown discovery algorithm")
    selected = ordered[:budget]
    selected_symbols = {r["symbol"] for r in selected}
    for rank, row in enumerate(ordered, 1):
        row.update(discovery_rank=rank, selected=row["symbol"] in selected_symbols,
                   selection_reason=("REGION_BUDGET_ALLOCATION" if algorithm == BALANCED else algorithm)
                   if row["symbol"] in selected_symbols else "OBSERVATION_BUDGET_CUTOFF")
    result = dict(schema="STARK_DISCOVERY_ALLOCATION_V1", policy=algorithm, parameters=asdict(config),
                  budget=budget, semantics="OBSERVATION_PRIORITY_NOT_EDGE_OR_PROFIT", candidates=ordered,
                  rejected=rejected, selected_symbols=[r["symbol"] for r in selected],
                  coverage=coverage(ordered, selected))
    result["allocation_sha256"] = digest(result)
    return result
