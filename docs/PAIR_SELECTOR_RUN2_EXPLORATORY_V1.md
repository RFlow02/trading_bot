# Pair Selector Run 2 — EXPLORATORY / UNVALIDATED — INFORMED BY RUN 1

Frozen before viewing Run 2 results. Run 2 is a new cohort/session, not a
re-grading of Run 1. Run 1 artifacts and conclusions remain unchanged; its
mechanical audit did not validate the economic assumptions.

## Liquidity contract

- Research maximum inventory per pair: 30 USDT.
- Maximum unwind participation: 20% of the existing 50 bps depth band.
- Required depth: `30 / 0.20 = 150 USDT`.
- With budget/order notional 10 USDT, the existing formula
  `order_notional / max_depth_participation_ratio` uses the numerical adapter
  `0.06666666666666667`. Its justification is the inventory/unwind assumption,
  not permission for a quote to occupy 6.67% of the book.

The 50 bps band bounds footprint inside that band, not slippage or expected
unwind cost, which may reach the band edge beyond the quoted spread. The
30 USDT inventory assumption is not enforced or read by execution code; reconcile
it with actual Quote Engine / InventoryState limits before quoting or paper.
The depth gate is a liquidity sanity filter, not an edge filter.

## Prescreen and observation

Run 2 uses minimum quote volume 500000 USDT, spread 8–25 bps,
prescreen count 20 and live candidate count 5. Ordering stays widest spread first.
The pipeline is `candidates[:prescreen_count][:live_candidate_count]`: with live
count 5, any prescreen count >= 5 chooses the same five symbols and only changes
reported cutoff labels. These are the widest spreads in the slice and may again
be its thinnest books. This is intentional for Run 2.

Observe for 900 seconds at 0.5-second intervals, budget/order notional 10 USDT.
Warm-up remains 60 attempts (about 30 seconds): at least one received public
trade, a consumable validated book and fresh channels must arrive in that window.
WARMUP_FAILED means NOT OBSERVABLE, not SELECTOR_REJECTED; retain field diagnostics.

SelectorConfig remains byte-identical to Run 1, SHA-256
`33404eecbb6a734f4c4f74865f5e2fccab8aa89af25781be899dfb97f14f6305`.
Manual criteria are the unchanged Run 1 text plus
`research/pair_selector_run2_selection_criteria_v1.txt`'s labeled addendum:
`sigma_q95_bps <= 0` is DEGENERATE and cannot be a finalist. This is an unvalidated
judgment prior, not a new selector gate. Fees remain unverified. Do not revise
criteria after viewing results or label these thresholds production-ready.

Implementation and tests are offline only. The user runs the new public MEXC
spot session manually; no orders or credentials are involved.
