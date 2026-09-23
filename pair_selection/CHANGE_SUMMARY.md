# Conservative refactor

The original source files were left untouched. Replace them with the two
refactored copies after reviewing the changes below. The libraries have no
third-party dependencies; the optional live demo requires CCXT. Use Python 3.10+
for the type annotations.

## Bugs fixed

- `entry_edge_bps()` now returns its calculated edge. Its formula and BID/ASK
  sign conventions are unchanged.
- `full_volatility_profile()` no longer unpacks `None` or calls `len(None)` for
  missing input. Empty/None volatility data produces the existing six
  distribution keys with `None` values and a zero volatility count. Empty/None
  returns produce a zero return count and `None` tail probabilities. Available
  return tails still work when volatility is unavailable.
- `edge_retention(None, entry_edge)` returns `None` instead of raising.
- `percentile()` validates the quantile range consistently with
  `time_weighted_percentile()`.
- Importing `market_universe` no longer imports CCXT, makes network requests,
  prints results, or indexes the first eligible market. The latter also fixes
  the empty-universe indexing failure in the old demo.
- Missing/None market limit metadata no longer raises `KeyError`/`TypeError`;
  known limits still participate in the same maximum calculation. Missing/None
  order-type metadata fails the eligibility gate instead of raising.

## Refactor and style changes

- Removed the duplicate `spread_persistence()` definition; its behavior is
  unchanged for valid samples.
- Added `instantaneous_depth_profile()`. The old misspelling
  `istantaneous_depth_profile` remains an alias for existing callers.
- Added input/output assumptions, useful type hints and architectural section
  comments; expanded abbreviated local names and formatted the code.
- Kept straightforward functions and loops, with no new classes or scoring.
- Moved the exchange demo to `demo_market_universe.py`, guarded by `main()`.
  Executing the library itself now does nothing. Old demo-only globals such as
  `exchange_mexc`, `markets`, `tickers`, `eligible_markets`, `stats`, and
  `first_market` are no longer created on import.

## Complete additional input-handling changes

These changes concern invalid/missing inputs rather than strategy formulas:

| Functions | New behavior |
| --- | --- |
| `percentile`, `time_weighted_percentile` | Missing, nonnumeric, nonfinite or out-of-range `p` returns `None`. Previously the ordinary percentile could extrapolate or raise, and the weighted percentile did not consistently reject nonfinite values. |
| `spread_bps`, `estimated_fill_time`, `queue_consumption_rate`, `depth_participation`, `flow_participation`, `replenishment_ratio`, `log_return_bps`, `markout_bps`, `entry_edge_bps`, `edge_retention`, `flow_to_depth_ratio`, `price_impact_per_flow`, `signed_flow` | Missing, nonnumeric or nonfinite scalar measurements return `None` instead of raising or propagating invalid values. Existing zero/negative domain rules stay intact, including allowing negative entry edges. Composite profiles and horizon functions inherit these results. |
| `weighted_intervals` and its callers | Skip nonfinite/nonnumeric values and nonfinite time differences, in addition to existing missing-value, nonpositive-delta and excessive-gap skips. |
| `depth_changes` and its callers | Skip nonfinite/nonnumeric depths and nonfinite time differences. Adjacent snapshot pairing is unchanged. |
| `inter_trade_times`, `inter_trade_time_cv` | Skip nonfinite time differences as well as nonpositive ones. |
| `flow_direction_consistency` | Exclude nonfinite/nonnumeric observations from both numerator and denominator, as already done for missing/zero observations. |
| `trade_size_concentration` | Missing, nonnumeric or nonfinite elements return `None` for the whole metric; observations are not silently removed. |
| `tail_probability` and its callers | Missing, nonnumeric or nonfinite thresholds return `None`, in addition to the existing negative-threshold check. |
| `rolling_volatility` | Noninteger windows now return `[]` instead of raising. Existing empty, nonpositive and oversized-window behavior remains `[]`. |
| `probe_prices` | Raises `ValueError` unless mid is positive and finite and distance is finite in `[0, 10000)`. This bound follows directly from requiring positive probe prices; it is not a strategy threshold. Zero distance remains valid. |
| `detect_cycles_dynamic` and its caller | Validates distance even for empty events; requires a finite nonnegative timeout. Raises `ValueError` for decreasing/nonfinite timestamps, invalid/nonpositive prices or mids, or sides other than `BUY`/`SELL`. Equal timestamps and zero timeout remain valid. |
| `minimum_order_notional`, `is_budget_compatible` | Invalid/nonpositive prices or negative/nonfinite/nonnumeric provided limits give no usable minimum. Invalid/negative/nonfinite budgets are incompatible. A zero known minimum or budget remains valid. |
| `filter_budget_compatible` | Skips nonfinite, nonnumeric, nonpositive and crossed bid/ask quotes, in addition to missing quotes. |

No other intended numerical behavior changes. New scalar guards use
`math.isfinite` without coercing strings. Inputs outside the documented numeric
contracts are not universally normalized.

## Preserved behavior and unresolved assumptions

- Population standard deviation still uses divisor **N**. Linear percentiles,
  duration-weighted step quantiles, strict tail comparisons (`>`), and all
  economic formulas are unchanged.
- Frequency still counts completed cycles. Probes follow current mid while
  waiting and freeze after entry. Timeout is strictly `elapsed > maximum`;
  the timeout event can start a new cycle. Final open cycles are not implicitly
  timed out. BID and ASK markouts remain separate and favorable is positive
  on both sides.
- `fixed_horizon_returns()` and `markout_curve()` retain exact **timestamp
  difference** equality, including first-match behavior with duplicate
  timestamps. Invalid first matches do not fall through to later duplicates.
  No tolerance, interpolation or nearest-sample policy was guessed. Floating
  point rounding can still prevent a match. Missing markout horizons remain
  omitted, not filled with `None`.
- Scalar/distribution summaries still return `None` when unavailable; sequence
  builders return `[]`. No blanket conversion between them was introduced.
- Snapshot depth changes cannot distinguish aggressive consumption from
  cancellations. Flow-quality outputs remain diagnostics only.
- Distribution summaries still require already-cleaned, finite numeric
  observations. They do not silently drop invalid members. Negative depth,
  inconsistent supplied cycle counts, malformed record shapes, missing
  timestamps and invalid gap/persistence thresholds remain caller contract
  issues. A broader cleaning policy would need an explicit design decision.
- Except for the cycle detector's new ordering validation, temporal helpers
  preserve supplied order and existing adjacent-interval skipping. They do not
  sort data. Horizon sign/range policies are unchanged.
- Budget compatibility still uses `max(cost_min, amount_min * mid)`. It does
  not model fees, precision/lot-size rounding, maximum-order constraints or
  actual execution. Those would change the requested scope.
- The live demo preserves the original MEXC endpoint call. It was not run and
  current endpoint/schema compatibility was not verified. No live trading or
  network activity is needed to test the libraries.

## Verification

Run from this folder:

```console
python -m unittest -v test_refactor
```

**26 deterministic offline tests passed on Python 3.14.7**, including import
isolation with CCXT blocked, bug fixes, input validation, probe freezing,
timeout boundaries, exact timestamp matching, population volatility and
side-specific markout signs.

An additional local differential check passed **455 exact output comparisons**
against the original function definitions: a representative valid-input case
for every original public function except the deliberately fixed
`entry_edge_bps`, plus 400 seeded cycle-sequence comparisons. Original module
demo statements were excluded from execution. This is regression evidence,
not proof for every possible input.
