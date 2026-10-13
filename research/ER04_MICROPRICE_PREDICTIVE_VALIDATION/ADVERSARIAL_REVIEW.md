# ER04 — Adversarial Review

The result is unusually one-sided: the microprice is worse in 18 of 18 horizon × cell comparisons.
A one-sided result deserves suspicion, so this review tries to break it. Each attack below is
followed by the evidence and the verdict.

## A. Could a bug produce the result?

| Attack | Check | Verdict |
|---|---|---|
| Sign error in the microprice (bid/ask quantities swapped) | Tests 02/03 fix the direction. On real data, sign(I) predicts the realised direction with hit rates of 0.58–0.68 at 100 ms, all intervals above 0.5. A swapped sign would push them below 0.5. | Rejected |
| Error-sign or denominator error | Both errors use (prediction − target)/mid_D. MAE uses absolute values, so the sign cannot matter. An independent recomputation from stored prices matches to < 1e−12. | Rejected |
| Wrong record or level parsed | 246 independent raw-line checks: 0 mismatches. The recorded touch equals `bids[0]`/`asks[0]` on all 59,003 observations. | Rejected |
| Identity or implementation inconsistency | The exact rational identity micro − mid = (s/2)·I holds on every observation and every evaluated row. | Rejected |
| Rows differ between predictors | Single row set by construction (test 11). Unavailable targets are excluded for both. | Rejected |
| Non-reproducible pipeline | Two full runs are byte-identical. | Rejected |

## B. Is the evaluation design unfair to the microprice?

**1. Sticky discrete mid.** The future observed mid is often unchanged at 1 s (28–62% of rows), and
there the no-change forecast is exactly right. This is a property of the forecasting target the
study was asked to evaluate, not a defect.

The post-hoc decomposition shows the microprice **also loses on rows where the mid moved**, in all
six cells. The disadvantage is therefore not only the cost of predicting change when none occurs.

**2. The microprice estimates an efficient price, not the next quoted mid.** True. A target
conditioned on the next mid change, as in Stoikov's definition, was not preregistered. It also
conditions on a future event. The hindsight in-sample bound shows the imbalance offset explains at
most 0.51% of the squared 1 s mid change, so no linear rescaling would rescue it at 1 s.

**3. Multi-tick spreads.** The simple microprice is motivated for large-tick, one-tick-spread books,
and these books mostly are not (spread ≥5 ticks in 67–97% of decisions). This is the most important
**interpretive** caveat: the study tests the simple microprice on the markets Stark actually trades,
where it is misspecified. It does not falsify microprice theory in large-tick markets.

Even in the 1-tick bins, which are small, the microprice is not better. For BNB those bins give
+0.048 and +0.045 bps, with intervals above 0.

**4. Thin, noisy touch quantities.** The median touch notional is 114–3749 USDT and |I| is often
close to 1. A small resting order can swing the microprice by nearly a half-spread. This is the
mechanism behind the overshoot. It is a real property of the observable touch in these markets, not
an artefact.

**5. The freshness rule conditions on activity.** Feature-stale rows (up to 16% for ENA in ER02E)
and target-stale rows are excluded for both predictors. Re-admitting stale targets in the
preregistered 2 s sensitivity changes ΔMAE by at most +0.056 bps.

**6. Receive-clock targets include network jitter.** Both predictors face the same target, and the
jitter is symmetric with respect to them.

**7. Choice of book feed rather than ticker for the target.** This was preregistered, to avoid mixing
timelines with different update processes. A ticker-based target was not run. It is a residual
uncertainty, not a hidden analysis.

## C. Selection and garden of forking paths

- **Selection.** Both eligible sessions and all three symbols are reported. No session, symbol,
  horizon or regime was removed or chosen after results.
- **Freeze timing.** The protocol was frozen at 11:19:03 UTC, before any forecast error was computed.
  `manifests/PROTOCOL_FREEZE.json` hashes the protocol, specification, configuration, scripts, tests,
  pre-freeze outputs and inputs.
- **Pre-freeze looks.** These were outcome-blind: the Phase 0 feed statistics and the dry-run
  availability and causality audits.
- **Pre-freeze configuration change.** One change was made before the freeze: the falsification
  sampling went from every 250th to every 100th decision. It concerns audit density, not outcomes.
- **Post-freeze code.** The scripts added after the freeze are `posthoc_verification.py`,
  `make_tables.py` and `assemble_docs.py`. They are verification and presentation only and alter no
  confirmatory quantity. The frozen scripts were not edited. The output manifest records their hashes
  against the freeze manifest.
- **Exploratory labelling.** The decomposition, the projection slope and the R² bound are explicitly
  post hoc, and no label depends on them.
- **Prior exposure.** The analyst knew the ER03 markouts and an earlier near-null live OBI check. The
  sessions are not untouched holdouts (disclosed in `PROTOCOL.md` §2). This would matter more for a
  positive claim than for this negative one.

## D. Statistics

- **Pseudoreplication.** About 9000 overlapping decisions per cell are treated as 31 blocks. The
  point estimates are still about 9–25 bootstrap standard errors from zero (approximated from the
  nominal interval half-widths).
- **Multiplicity.** Bonferroni is applied to the primary family. Secondary nominal intervals are not
  used for any label.
- **Block length.** The 120 s and 300 s sensitivities leave every conclusion unchanged.
- **Equivalence.** Not claimed. The decision is driven by intervals entirely above zero and above the
  materiality margin, not by intervals that include zero.

## E. Is the null on profitability overclaimed, or is a gain overclaimed?

Neither.

- Prediction quality is not profitability. A better forecaster would not have implied an edge.
- A worse simple microprice does not imply that order-book information is useless. The secondary
  directional hit rates (0.53–0.68 at 100 ms–1 s) show a weak, short-lived sign signal. Its magnitude
  cannot be captured by the parameter-free half-spread × I offset, and at 1 s its explained variance
  is at most 0.51% even in hindsight.

## F. Surviving uncertainties

- Two 30-minute sessions only. The effect size differs significantly between them.
- Multi-tick markets only, so large-tick behaviour is untested.
- The ticker target and other book-derived signals (multi-level depth, flow) were not tested, by
  design.
- The latency convention is optimistic. Because the result is negative, this cannot reverse it.

**Verdict.** The negative result survives every attack attempted here. Its scope is limited to the
simple top-of-book microprice, a 100 ms–5 s observed-mid target, these three multi-tick MEXC books,
and two sessions.
