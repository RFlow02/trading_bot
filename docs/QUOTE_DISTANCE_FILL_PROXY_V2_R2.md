# Quote-distance fill-proxy v2-R2: spot inventory feasibility

R1 is unconstrained synthetic two-sided fill research plus DECISION_HOLDOFF.
R2 is the same causal quote/fill model plus finite spot quote capital, owned-base
ASK constraints, an average-cost inventory cap, and diagnostic fill evidence.
It is an inventory feasibility experiment, not Paper execution or profitability.
All v1/R0/R1 sources, tests and production components remain separate and frozen.

## Offline invocation

```text
python -B -m research.analyze_quote_distance_fill_proxy_v2_r2 --input CAPTURE.jsonl --summary SUMMARY.json --symbols DOT/USDT --capital-budget-usdt 30 --journal-mode fills --output-json research/outputs/quote_distance_fill_proxy_v2_r2/report.json --output-md research/outputs/quote_distance_fill_proxy_v2_r2/report.md
```

`--capital-budget-usdt` is required, finite, Decimal-compatible and positive;
there is no default. Zero, negative, NaN, infinity and malformed values are
rejected. The example 30 USDT is user choice, not a software constant. Each
symbol **and each counterfactual scenario** owns a separate copy of its budget.
Three symbols with budget 30 mean three independent 30 USDT experiments per
grid case, not one shared pool. This is not a budget optimization grid.

All R1 axes stay fixed: 10 USDT per new logical order, distances 1/3/5/10 bps,
rearm 0/250/500/1000/2000 ms, decision holdoff H=0/100/250/500/1000 ms.
CONTINUOUS remains separate from USER_SUPPLIED ticks. Repeat
`--tick-size SYMBOL=VALUE` only with authoritative supplied ticks; BID rounds
down, ASK up, and no tick is inferred. There is no inventory skew or resizing.

The unchanged v1 loader enforces complete, loss-free schema-2 FAIL_STOP evidence,
counts and SHA-256 provenance. Strict recorder file order breaks timestamp ties;
events are never sorted. Invalid books clear the causal mid and cannot place or
activate quotes. Compatible trades can still fill an existing quote, exactly
as in R1. Generation/lineage handling and markout lookup are unchanged.

## Spot balances and reservations

Each scenario begins with total quote equal to the configured budget, zero base
and zero cost basis. Total quote/base are owned balances, and reservations are
subsets committed to the single active BID/ASK. Free = total minus reserved;
free + reserved reconciles to total. No borrowing, leverage, shorting, fees or
synthetic balances are available.

BID placement reserves the full current remaining base times its active quote.
It must fit both available owned quote and remaining inventory capacity. A BID
fill spends the active-price notional, creates free owned base and increases
cost basis by that notional. A reprice conceptually releases the old reservation
and funds the **same exact residual** at the new price. Downward repricing frees
quote; upward repricing can require additional funding.

If a replacement cannot be funded, the stale BID is disabled and its reservation
released. It is no longer fillable. The logical ID, original target and residual
are retained. On the first later eligible valid book it resumes immediately at
that book's desired price without replenishing base or starting a new cycle.
Subsequent replacements use the unchanged R1 holdoff. A disable occurring BEFORE
a book cannot resume on that same recorder event.

A new ASK needs the entire frozen 10 USDT target quantity as **free owned base**.
Zero initial base blocks it even with a very large quote budget; R2 is therefore
intentionally not completely equivalent to R1 under infinite capital. ASK
placement reserves base. Partial fills consume reserved base and credit quote
proceeds; ASK repricing changes price only and preserves its exact residual.
No smaller synthetic ASK is created when inventory is insufficient.

Cost basis is research exposure accounting only. On an ASK fill:

```text
released_cost_basis = cost_basis * (sold_base / total_owned_base_before_fill)
cost_basis -= released_cost_basis
inventory_capacity = configured_budget - cost_basis
```

The denominator includes free and reserved owned base, not just the ASK reserve.
The hard cap uses cost basis, never mid valuation. Inventory notional at a valid
causal mid is descriptive only and does not change any capacity decision.

Quote/fill arithmetic preserves R1's isolated 50-digit Decimal context. The
user-authorized numerical tolerance is relative 1e-45, additionally bounded by
1e-40 USDT absolute quote value. Base tolerance uses base magnitude and its
quote value; zero base cannot fund a whole target just because an asset price
is large. These limits are many orders smaller than the 1e-9 order-completion
tolerance and never justify a significant deficit or order resizing.

At a boundary, a reserve exceeding available owned funds by arithmetic dust is
reconciled to those funds. The same strict bound reconciles a tiny negative
terminal balance or cost-basis bound caused by rounding frozen R1 cash flows.
Every adjustment has a signed Decimal cumulative total and count in the report;
FULL/FILLS rows retain the cumulative adjustment state. Prices, filled quantities
and reported fill notionals are untouched. No significant deficit is accepted;
outside these explicit numerical bounds the analyzer raises ArithmeticError.
For exact cash-flow reconstruction include the reported numerical reconciliations;
do not interpret them as fills, borrowed capital or economic proceeds.
Configuration/CLI Decimal parsing is isolated as well, including invalid input,
so caller precision, traps and flags are preserved.

R1 completion tolerance remains residual <= target * 1e-9. A completed order's
unfilled tiny residual reservation is released to free quote/base; it is never
booked as a fill or removed from owned inventory. Fills preserve R1's active
quote execution price, matching taker direction, finite residual and discarded
excess trade volume. Public prints are not own fills guaranteed in live trading.

## Funding recovery, cooldown and decision holdoff

Funding/ownership status and cooldown are independent. Blocks are evaluated at
observed books and balance-changing fills using the last observed desired quote.
Recovery on a fill can close a blocked interval but **cannot place a new order**
on that trade. A later valid book and the independent R1 rearm eligibility are
both required. Leaving cooldown does not waive funding, and recovering funding
does not waive cooldown. No artificial timer events or retrospective orders.

Stable reasons are BID_BLOCKED_QUOTE_FUNDING, BID_BLOCKED_INVENTORY_CAP,
ASK_BLOCKED_INSUFFICIENT_BASE, BID_REENABLED_CAPACITY_AVAILABLE and
ASK_REENABLED_BASE_AVAILABLE. Both BID reasons can coexist. Counts record entries
into each reason; blocked duration measures their union once, without double
counting. All durations use local monotonic receive time; open intervals are
right-censored at the final analyzed event for that symbol. Denominator is the
symbol's first-to-last analyzed monotonic observation window; zero length yields
a null duration fraction.

The compatible `requote_latency_ms` field still means DECISION_HOLDOFF, not a
submitted exchange request. Deadline = first request monotonic_ns + H*1,000,000;
latest desired target wins without resetting it. The old funded quote remains
fillable until effective activation. Strictly overdue eligible events activate
BEFORE; the first exact-deadline eligible event is market-first, activation AFTER.
Subsequent tied events see the new quote. INVALID_BOOK never activates pending
replacement. Execution latency remains zero; wall receive time still owns rearm
and first-valid-book 1s/5s markouts with <=250 ms lookup lag. Exchange timestamps
remain evidence, with no conversion between clock domains.

## Fill evidence: diagnostics only

Every fill uses the most recent causally valid **pre-trade** displayed book:

| Class | Meaning |
|---|---|
| AT_OR_THROUGH_DISPLAYED_TOUCH | SELL price <= displayed bid for BID; BUY price >= displayed ask for ASK |
| STRICTLY_INSIDE_DISPLAYED_SPREAD | Displayed bid < trade price < displayed ask |
| UNAVAILABLE | No compatible causal valid pre-trade book |
| OTHER_DISPLAYED_BOOK_RELATION | Valid causal book, but neither primary relation (possible with a stale quote) |

The class never changes eligibility, quantities, quote geometry or markouts.
Inside-spread historical fills remain counterfactual evidence. Displayed-touch
supported fills are more execution-plausible, still not guaranteed executions:
queue ahead and the effect of our quote on public trades are unmodelled.

Per-side class strata contain fill counts/base/notional/percentages, markout and
post-fill-move distributions at 1s/5s, negative post-fill ratios and valid sample
counts. The per-side touch-supported ratio uses all actual R2 fills as denominator.
Missing diagnostics stay null; OTHER and UNAVAILABLE remain separate.

## Report, inventory path and journal modes

Each scenario reports ending free/reserved/total quote and base with exact Decimal
strings; initial balances, cost basis/max/capacity, max owned base and causal-mid
notional; BID/ASK fill counts and ratio, acquired/released base, spent/received
quote; effectively-flat returns and funding block counts, durations, fractions
and censoring. Flat-return counting uses the selling order's R1 relative
completion tolerance without zeroing any tiny remaining owned base.

`inventory_effectively_flat_returns` keeps its exact existing semantics: count
an ASK fill when total owned base before the fill is greater than the selling
order's target base times `1e-9`, and total owned base after the fill is at or
below that same bound. It is an exact/near-exact flatness diagnostic
(`EXACT_INVENTORY_FLATNESS_DIAGNOSTIC`), not a recycling measure. It can remain
zero because fixed-notional BID and ASK quantities (`10 / p_bid` and
`10 / p_ask`) differ when prices differ, leaving residual base dust. This rule
is preserved, including its existing order-completion tolerance; no numerical
reconciliation tolerance is repurposed as an economic flatness threshold.

Each scenario's JSON inventory aggregate and the Markdown inventory-release
table additionally expose:

- `completed_ask_logical_orders`: count an ASK logical order on its existing
  `COMPLETE` fill, using frozen R2 completion semantics (remaining base <=
  target base times `1e-9`). This is an inventory release completion
  (`INVENTORY_RELEASE_COMPLETIONS`); total owned base need not be zero.
- `completed_ask_released_base`: sum the actual base sold by **all** fills of
  completed ASK logical orders, including earlier partial fills.
- `completed_ask_released_cost_basis_usdt`: sum the existing average-cost
  `released_cost_basis` calculated on each of those fills, using total owned
  base before that fill. These are accounting releases before separately
  audited numerical reconciliations, not proceeds or a new accounting rule.

The two release quantities include authoritative `_decimal` strings alongside
numeric presentation. An ASK still partial at observation end contributes to
none of these three completed-order metrics, even though its actual fills still
contribute to the existing `ask_released_base` and balance accounting. The
unfilled completion-tolerance residual is never counted as sold base or released
cost basis. Two Decimal scalars track the current ASK's releases and reset upon
completion; per-scenario counters accumulate completed totals in every journal
mode. No extra order dictionaries or lifecycle histories are retained.

These metrics are **not P&L**, **not a matched round trip**, and **not evidence
of profitability**. Owned base is fungible and can accumulate through several
BID fills; one completed ASK does not identify one preceding BID. Residual base
dust may remain after a completed ASK. No sizing behavior was changed to create
these metrics, and no arbitrary quasi-flat threshold was added. Fill eligibility,
reservations, balances, cost basis, blocking, rearm, holdoff and evidence classes
are unchanged.

Numeric fields are float presentation. A finite Decimal outside float range
keeps its authoritative string and has null numeric presentation, never Infinity
in JSON. Economic arithmetic retains R1's 50-digit precision, not unlimited digits.

Unconstrained R1 is independently executed with the same data/grid. Paired
public trade **file indices** report R1/R2/shared/R1-only/R2-only counts per side.
The suppressed-opportunity count is R1-only indices including later path
divergence caused by constraints; it is not matched logical orders, directly
filtered identical fills, profitability or matched economic cycles. R2-only
events remain visible: the two execution paths need not be subsets.

`--journal-mode full` is compatibility default and forensic mode. R1's temporary
disk spool streams PLACE, holdoff events, FILL, spot blocks/recovery, BID disable/
resume and INVENTORY_END snapshots. Fills are substituted after markouts and
paired-index diagnostics finish. Full lifecycle ordering is recorder/scenario/
side order, followed by explicit end-of-observation snapshots. No full lifecycle
or inventory-history dictionary list is materialized by the CLI.

`--journal-mode fills` is recommended for large measurement runs. Only FILL rows
are persisted, with before/after spot balances, cost basis/capacity, evidence,
blocking context, released tolerance reserve and unchanged R1 diagnostics. The
report still contains complete aggregate block/recovery and end inventory metrics.
Full block-transition reconstruction requires FULL; FILLS reconstructs fill
balance transitions only.

`--journal-mode none` produces the complete aggregate JSON/Markdown reports with
no JSONL or spool. An existing configured journal file is left untouched. Counts
of every lifecycle type remain available; persisted-row count is zero and journal
path/SHA null. Economic metrics are identical across the three modes.

Default journal is the JSON output's sibling `.ledger.jsonl`; use
`--output-ledger-jsonl` to override. Outputs must be distinct and cannot overwrite
input/summary evidence. Generated analysis outputs remain local.

Loaded capture events, fill rows, compact current-order histories/numeric samples,
paired indices and the report remain in RAM. Memory is not constant in capture
length. R2 adds current balance/counter state and fill snapshots, not giant
per-book inventory histories. FULL bounds lifecycle RAM, not journal disk size;
the private spool temporarily requires additional disk space.

Synthetic stress profile: 150 drifting books per symbol, 3 symbols, 450 books +
9 partial SELL trades = 459 events, 300 scenarios, budget 30 per R2 scenario.
The following measurements and report hash predate the added inventory-release
reporting fields; they describe the original R2 measurement workload.
Each analyzer/mode ran in a fresh process; tracemalloc included loaded events,
execution and output. No real capture was measured or economic parameter tuned.

| Mode | R1 peak MiB / seconds | R2 peak MiB / seconds | R2 persisted rows / JSONL bytes |
|---|---:|---:|---:|
| FULL | 50.728 / 18.042 | 50.722 / 22.333 | 58,560 / 146,651,310 |
| FILLS | 50.593 / 8.982 | 50.594 / 15.959 | 900 / 3,964,800 |
| NONE | 50.593 / 8.666 | 50.594 / 15.773 | 0 / 0 |

R2 economic-report SHA-256 is identical across FULL/FILLS/NONE:
`6dce248129ebcb8f1da33a1aaa9bf40940f44232688ce8b79f104e08a4f2f17a`.
No material RAM increase appeared in this workload. R2's runtime increases
because the paired comparison executes the frozen R1 baseline first and retains
only compact indices/audits before R2 executes. R1's baseline/report peak remains
part of R2's measured peak. R2 keeps 900 enriched fill rows in every mode and
counts 58,560 lifecycle events; its initial ASK blocks suppress synthetic ASK
placements/requotes. These are workload measurements, not a constant-memory
guarantee for larger captures or a live execution-performance claim.

## Interpretation and boundaries

Recent DOT research motivated this slice through BID/ASK asymmetry: many
BID-qualifying SELL prints reached the historical displayed bid, while fewer
ASK-qualifying BUY prints reached the displayed ask. This motivates testing
whether finite capital can recycle BID -> inventory -> ASK. It is not hardcoded
as a rule; there is no DOT-specific behavior or pair ranking.

No forced flattening, market exit, synthetic proceeds, inventory skew, dynamic
holdoff, queue-ahead model, ACK/cancel/execution latency, slippage, impact, fees,
P&L, profitability, optimization or ML. Quote received minus quote spent is not
P&L. Remaining inventory and active reservations are reported as they stand.
