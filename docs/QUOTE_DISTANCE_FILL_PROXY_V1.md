# Offline quote-distance / fill-proxy analyzer v1

Run `python -B -m research.analyze_quote_distance_fill_proxy` from the repository
root. Required arguments: `--input`, `--summary`, `--symbols`, `--output-json`,
`--output-md`. Default ledger: the JSON output's sibling `.ledger.jsonl`.
`--output-ledger-jsonl` overrides it. No network, credentials or production engine.

The fixed grid is 1/3/5/10 bps and 0/250/500/1000/2000 ms. Default target is
10 quote units (`--order-notional`); rearm values are sensitivity cases, not
calibrated order latency. Neither distance nor rearm is selected or optimized.

Canonical schema-2 parsing and complete, loss-free FAIL_STOP evidence are
required. Raw counts reconcile with the summary and footer. Invalid books are
counted and invalidate the current reference; they never place quotes. Recovery
captures and receive-clock regressions are refused rather than given an invented
lifecycle policy. File order breaks timestamp ties; quote/fill causality also
checks local monotonic and wall receive times. Exchange time remains evidence.

Three separate measurements:

- Original-proxy audit: every SELL/BUY versus the causal recorded bid/ask.
- A: floating-mid crossing opportunities, reported as traded flow only.
- B: one independent fixed resting order per side, partial quantities capped
  at remaining base. Only full completion starts cooldown. A new book strictly
  after the fill and at/after cooldown expiry must place a new order.

Decimal arithmetic uses 50 digits. Completion tolerates residual <= 1e-9 of
target base, without inventing filled quantity; unfilled tolerance residual is
reported separately. Fill execution price is the resting quote, never the print.
Ledger Decimal strings preserve exact economic quantities; numeric JSON fields
are float presentation values and may differ by a final rounding bit.
Each scenario is an independent counterfactual. Excess trade volume is never
carried forward to a later order; sides use only their matching taker direction.
Waiting/cooldown counts include only the relevant taker direction; waits before
initial placement have no placement relation and belong only to ALL.

No tick is inferred. Repeat `--tick-size SYMBOL=VALUE` only with authoritative
user-supplied values. It adds a separate USER_SUPPLIED result for mapped symbols,
rounding BID down and ASK up. CONTINUOUS always remains separate. Placement
relations are classified after rounding and stay attached to the order.

Markouts reuse the existing pure `markout_curve`, `entry_edge_bps` and
`post_fill_move_bps`. The first valid book at/after local receive + 1/5 seconds
is accepted with at most 0.25 seconds lag, without interpolation. Missing
samples are null. Entry edge uses the causal pre-fill mid, so it may differ from
placement distance. BID and ASK are reported separately; favorable is positive.

JSON includes full distributions, SHA-256 provenance and ledger reference.
Markdown shows the 500 ms baseline by placement relation, the full rearm grid,
and identical economic/placement histories. No per-hour extrapolation or ranking.
Generated capture/analysis/ledger outputs remain local under `research/outputs/`.

Queue-free fills are optimistic mechanical diagnostics, never actual fills.
AT_OR_BEHIND_TOUCH has unmodelled queue ahead and is not comparable to inside
quotes. Fixed quotes can go stale; our quote's effect on the touch is omitted.
ASK assumes base we may not own. No inventory, fees, P&L or profitability claim.
One ~15-minute window at one time of day is insufficient validation. CT volume
is outside the intended capital class; continuous 1/3 bps on CT/CRV must not be
treated as executable without authoritative tick sizes.
