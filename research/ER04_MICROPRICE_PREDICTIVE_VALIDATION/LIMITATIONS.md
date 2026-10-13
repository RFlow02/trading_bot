# ER04 — Limitations

## Data and scope

- **Sessions.** Two 30-minute public captures (12 Oct 20:10–20:41 and 13 Oct 09:20–09:50 Europe/Rome)
  on consecutive days at different times of day. They differ markedly in activity, and the effect size
  differs significantly between them. Two sessions do not span regimes such as news, trends, the Asian
  session or weekends.
- **Holdout status.** Both sessions were used earlier for execution and markout research
  (ER02E–ER03-INJ). They are temporal replications, not untouched holdouts.
- **Markets.** Three MEXC spot books, all **multi-tick-spread** (median 7–13 ticks), with thin touch
  quantities. These findings do not transfer to large-tick, one-tick-spread markets, where the simple
  microprice has its theoretical motivation.
- **Book feed.**
  - The book is the venue's 100 ms aggregated depth stream (`ccxt_mexc_toversion_deep_v1`), recorded as
    full validated states within a 100 bps band.
  - Intra-aggregation dynamics, the raw wire delta chain, L3 order identities and hidden liquidity are
    not observed.
  - `VALIDATED_CONTIGUOUS_LINEAGE` is a producer attestation, not an independent re-derivation of every
    delta.
- **Target.** The book mid on the receive clock. A ticker (bookTicker) target was deliberately not
    used, to avoid mixing timelines, so results under that alternative are unknown.

## Methodological

- **Latency.** Records count as usable at their receive instant, with zero processing delay after
  receipt. That is optimistic for production. Exchange-to-local latency is not identifiable: the Q0
  width was about 380–740 ms. Wall-receive minus exchange time (about 220–280 ms) is a clock
  difference, not a latency.
- **Freshness.** The 1000 ms feature and target freshness rules exclude quiet periods for both
  predictors (up to 16% of decisions for ENA in ER02E). A 2 s sensitivity shows no material effect,
  but the evaluation remains conditional on observable book activity.
- **100 ms.** This horizon is not a valid accuracy test on this feed: 25–58% of its targets are the
  feature record itself. Only its directional hit rates are informative, and they are secondary.
- **Overlap and blocks.** Overlapping labels and fixed 60 s blocks leave about 31 effective units
  per cell. Dependence across block boundaries is ignored, which the 120/300 s sensitivities address.
- **Multiplicity.** Bonferroni covers the three primary symbol comparisons only. The many secondary
  intervals are nominal.
- **Exploratory diagnostics.** The post-hoc decomposition, projection slope and in-sample R² bound
  were not preregistered. They are descriptive and must not be used to fit a predictor on these
  sessions.

## Not tested, by design

- **Other predictors.** Calibrated or shrunk microprices (Stoikov-type), multi-level depth imbalance,
  trade-flow imbalance, queue-depletion models, and any fitted coefficients.
- **Economics.** Quote placement, fills, adverse selection, fees, inventory and P&L. A better (or
  worse) mid forecast says nothing directly about realised market-making profitability.

## Why prediction quality would not translate directly into profitability

This applies even if the result had been positive.

- **Execution.** Real FIFO position, cancellations ahead, hidden liquidity and fills remain
  NOT_IDENTIFIABLE from these sources (ER03-INJ).
- **Quote discreteness.** Quotes move in whole ticks. A sub-tick forecast improvement may not change
  any quote.
- **Adverse selection.** It is measured on executions (execution-price markouts), not on the mid at
  fixed times.
- **Costs and risk.** Fees, inventory risk, capital and liquidation are excluded.

## Operational

- The full regression suite is not green: 2 historical FAILs and 6 historical ERRORs, unchanged and
  outside ER04 (see `FINAL_DECISION.md`).
- Row-level outputs live outside the repository (`stark_evidence/econ_research_04/`). Reproducing
  them requires the two raw captures at the paths recorded in `config/ER04_INPUTS.json`.
