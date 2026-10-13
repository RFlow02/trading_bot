# ER04 — Predictive Results

**The simple top-of-book microprice predicts the future observed mid-price *less* accurately than the
current mid.** This holds in every session × symbol cell at every horizon. Under the frozen protocol
(ER04-1.0), all three symbols are `NO_DEMONSTRATED_ADVANTAGE` with flag `SYSTEMATIC_DEGRADATION`, and
the overall result is **`NO_DEMONSTRATED_ADVANTAGE`**.

The degradation replicates in sign between ER02E and ER03 for every symbol, and it is large:

- **Absolute.** The 1 s MAE increases by 0.17–2.72 bps.
- **Relative.** The 1 s MAE increases by 74–354%.
- **Precision.** Every 98.33% Bonferroni interval excludes zero by a wide margin.

This is a predictive statement about these two 30-minute sessions. It is not a statement about
profitability.

**Provenance**

- Machine-readable results: `PREDICTIVE_RESULTS.json` (SHA256 in `manifests/OUTPUT_MANIFEST.sha256`).
- The full run was executed twice, with byte-identical results and row files.
- All tables below are rendered by `scripts/make_tables.py` from the JSON files. None were transcribed
  by hand.
- Units: bps of mid_D. ΔMAE = MAE_micro − MAE_mid, so **positive means the microprice is worse**.
- Intervals come from the paired 60 s block bootstrap (2000 draws, seed 9).

## 1. Primary endpoint — 1 s, all rows with a valid target

{{Primary}}

{{Classification}}

How to read the classification flags:

- **better:** the Bonferroni ΔMAE upper bound is < 0.
- **worse:** the lower bound is > 0.
- **excludes 5% gain:** the rel ΔMAE lower bound is > −5%.

Every session gate passed:

- n ≥ 300;
- 31 blocks;
- 2000/2000 valid draws;
- coverage 88–100%.

The result is therefore informative, not imprecise.

## 2. All horizons, RMSE, bias and direction

{{All horizons}}

Reading:

- **5 s (secondary).** The microprice is still worse in all six cells, by +0.12 to +1.83 bps
  (+11% to +78% relative). The gap narrows as the horizon lengthens and the mid moves more, but it
  never closes.
- **100 ms (exploratory).** The target is mostly the same or an unchanged book: 25–58% of rows are
  `NO_NEW_UPDATE`, and only 12–28% of rows show a mid change. Mid errors are therefore close to zero
  by construction. The `NEW_OBSERVATION` subset removes the identical-record rows and leaves the
  conclusion unchanged. This horizon is reported, not interpreted as accuracy evidence.
- **RMSE.** ΔMSE is positive with an interval above zero in all 18 primary, secondary and exploratory
  ALL_VALID cells. The squared-error metric does not reverse the conclusion.
- **Bias.** The mean signed error of the mid is near zero (|bias| ≤ 0.26 bps). The microprice
  inherits the persistent mean imbalance of the session, for example a mean I of −0.45 for INJ in
  ER02E, which gives a microprice bias of −2.2 bps. The sessions differ: ER03 ENA and INJ are roughly
  balanced on average.
- **Direction (secondary).** Among rows where the mid moved and I ≠ 0, sign(I) predicts the direction
  of the move as follows:

  | Horizon | Hit rate | Notes |
  |---|---|---|
  | 100 ms | 0.58–0.68 | All intervals above 0.5 |
  | 1 s, INJ | 0.56 in both sessions | Intervals above 0.5 |
  | 1 s, ENA ER03 | 0.53 | Interval above 0.5 |
  | 1 s, ENA ER02E | 0.55 | Interval includes 0.5 |
  | 1 s, BNB | 0.50 | |
  | 5 s | 0.48–0.55 | |

  The sign of the imbalance carries a weak, short-lived directional signal. The **size** of the
  microprice adjustment, the full half-spread × I, is far larger than the movement it anticipates.
  Section 5 makes this explicit.

## 3. Coverage, missingness and target classes

{{Feature and target availability}}

- Unavailable targets were never converted to unchanged prices. They are excluded from **both**
  predictors' rows. No other unavailable category occurred: there was no continuity break and no
  invalid record.
- At 1 s and 5 s the 1000 ms target-age rule admits only targets with a new observation in the final
  second of the horizon.
- `1s_age2000` is the preregistered sensitivity that re-admits the `TARGET_STALE` rows as
  `NO_NEW_UPDATE`. It does not change the result (see `STATISTICAL_VALIDATION.md`).

## 4. Spread, imbalance and depth distributions

{{Feature distributions}}

**These are multi-tick-spread books.** The spread is ≥5 ticks in 67–97% of decisions, with medians
of 7–8 ticks for BNB, 12–13 for ENA and 8–10 for INJ. The visible touch is thin: the median
top-of-book notional is 114–3749 USDT. The imbalance is extreme much of the time (mean |I| of
0.53–0.76, with p5 and p95 near ±1).

As a result, |microprice − mid| is typically a large fraction of the half-spread, for example
3.4 bps for INJ in ER02E. That is 1.2–4.4 times the typical 1 s mid change. The simple microprice was
motivated for large-tick books, where the spread is about 1 tick and the touch queues are deep. That
regime is rare in these captures.

## 5. Preregistered conditional bins at 1 s (descriptive)

{{Preregistered conditional bins}}

**No preregistered bin shows a detectable microprice improvement.** The only intervals that reach
below zero belong to tiny 1–2-tick spread cells: n = 8–97 and 4–12 blocks, below the 10-block gate.
Those cells are imprecise, not favourable.

The degradation grows monotonically with |imbalance|, and with spread ≥3 ticks against 1 tick. It is
smallest, though still positive, for BALANCED books and for 1-tick spreads. At 1 tick the advantage
of the mid comes from rows where the mid did not move, which are 8–19% moved for BNB.

**Thin or unstable books.** The low top-depth tercile does **not** systematically show a larger ΔMAE.
It is the largest only for ENA in ER03 (+0.95 against +0.70 bps in the high tercile). For INJ, the
high-depth tercile is the worst: +3.79 and +2.96 bps. However, the directional
hit rate falls in thin books: 0.43–0.52 in the low-depth tercile against 0.58–0.67 in the high one.
So in thin books the imbalance sign is uninformative or even reversed. In deep books the sign is
somewhat informative, but the offset still overshoots.

**Volatility.** The relative degradation is lowest in the high past-volatility tercile in all six
cells. It is largest in the low tercile in four of six cells (up to +754% for INJ in ER02E), where
the mid rarely moves. In absolute bps the pattern is mixed. These
conditional results are diagnostic only. They authorise no regime filter on these data.

## 6. POST-FREEZE exploratory diagnostics (not preregistered; no label depends on them)

Script: `scripts/posthoc_verification.py`, output `outputs/POSTHOC_VERIFICATION.json`. It does not
import the core library. It re-parses the raw captures, rebuilds the as-of states independently, and
recomputes the errors.

{{POST-FREEZE}}

- **Verification.** 246 raw-line spot checks (41 per cell) independently reproduce the feature line,
  the receive times, the top-of-book values, the target line, the target age, the target mid and the
  errors, with 0 mismatches. The MAE recomputed from the stored prices equals the JSON values to
  < 1e−12.
- **Decomposition** (an accounting identity, conditional on the realised label, so not a forecast
  evaluation). The microprice loses on unchanged-mid rows, where it pays |s/2·I|. It **also loses on
  rows where the mid moved**: MAE_micro exceeds MAE_mid in all six cells. The disadvantage is not just
  an artefact of a sticky mid.
- **Scale.** The descriptive projection slope of the realised 1 s change on the microprice offset is
  +0.036 to +0.046 for ENA and INJ, and about 0 (−0.028 to −0.004) for BNB. The correlation is at most
  0.071. Even a hindsight-optimal linear rescaling of the offset, fitted in-sample and therefore
  optimistic, could reduce the 1 s MSE by at most **0.51%**. That is an order of magnitude below the
  preregistered 5% materiality threshold. This bound is descriptive. It was not tuned or evaluated
  out of sample, and it must not be used to fit a predictor on these sessions.
