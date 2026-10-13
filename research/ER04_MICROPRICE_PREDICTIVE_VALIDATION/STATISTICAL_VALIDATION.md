# ER04 — Statistical Validation

**The primary conclusion is far from any decision boundary.** Every 1 s Bonferroni interval for ΔMAE
has a lower bound of +0.130 bps or more, against a decision boundary at 0. Every relative interval
lies above +55%, against a materiality boundary at −5%. Block length, target-age rule and resampling
choices do not move any interval across zero.

## 1. Procedure (as frozen)

- **Bootstrap.** Paired block bootstrap on the receive-monotonic decision time:
  - block key `D_ms // 60000`;
  - sorted keys, `random.Random(9)`, and `rng.choices(keys, k=B)`;
  - 2000 draws;
  - percentile indices `[int(q_lo·n), min(n−1, int(q_hi·n)−1)]`.

  This is the historical `unk02.boot` convention. Test 12b checks it against a direct
  reimplementation.
- **Pairing.** Each draw sums the same drawn blocks for every statistic: MAE of both predictors,
  ΔMAE, rel ΔMAE, ΔMSE, ΔRMSE, both biases and the hit rate. The mid and microprice errors of a
  decision row are never separated.

  Test 12 shows the effect. When e_micro = e_mid + 1 row by row, the ΔMAE interval collapses to
  exactly [1, 1] while the marginal MAE interval stays wide. An unpaired procedure could not produce
  that collapse.
- **Multiplicity.** The primary family is {ENA, BNB, INJ}.
  - Per session, a Bonferroni interval at 1 − 0.05/3 (q_lo = 0.05/6 = 0.00833) is used.
  - A per-symbol claim of advantage requires both sessions (intersection–union), so no additional
    correction is applied.
  - The nominal 95% intervals are reported alongside.
  - Secondary horizons, subsets, bins and sensitivities are nominal and non-confirmatory. There are
    many of them, so isolated nominal exclusions of zero should not be over-read. None of them
    altered a label.
- **Gates.** All six primary cells pass:
  - n is 6627–8942 (≥ 300);
  - 31 blocks each (≥ 10);
  - 2000/2000 valid draws (≥ 95%);
  - coverage is 88.4–100% (≥ 50%).

## 2. Dependence, overlap and effective sample size

- **Grid and overlap.** The 200 ms grid gives about 9000 decisions per cell. These are **not**
  independent:
  - consecutive decisions often share the same feature record (median feature age 49–118 ms);
  - 1 s labels overlap 5-fold and 5 s labels 25-fold.
- **Effective sample.** The inferential unit is the 60-second block: 31 per cell, about 30 effective
  observations per session × symbol. That supports the precision of the primary contrasts here, where
  the effect is many times its standard error. It would not support fine regime claims.
- **Blocks.** These are fixed calendar-like blocks, not moving blocks. Dependence across a block
  boundary is ignored. Because the horizon is at most 5 s, this affects at most about 8% of the rows
  in each 60 s block. The 120 s and 300 s sensitivities address it directly.
- **Draw count.** 2000 draws do not increase the effective number of blocks.

## 3. Sensitivity to block length and to the target-age rule

### Sensitivities at 1 s

| Symbol | Session | Variant | n | Blocks | ΔMAE bps | CI95 | CI98.33 | rel ΔMAE |
|---|---|---|---:|---:|---:|---|---|---:|
| ENA/USDT | ER02E | primary (60 s blocks, age 1000 ms) | 6627 | 31 | +1.031 | [+0.900; +1.155] | [+0.871; +1.181] | +157.3% |
| ENA/USDT | ER02E | block_120000ms | 6627 | 16 | +1.031 | [+0.876; +1.177] | [+0.847; +1.214] | +157.3% |
| ENA/USDT | ER02E | block_300000ms | 6627 | 7 | +1.031 | [+0.852; +1.215] | [+0.796; +1.249] | +157.3% |
| ENA/USDT | ER02E | target_age_2000ms | 7500 | 31 | +1.087 | [+0.951; +1.212] | [+0.920; +1.239] | +187.7% |
| ENA/USDT | ER03 | primary (60 s blocks, age 1000 ms) | 8294 | 31 | +0.848 | [+0.785; +0.920] | [+0.773; +0.943] | +76.1% |
| ENA/USDT | ER03 | block_120000ms | 8294 | 16 | +0.848 | [+0.787; +0.916] | [+0.769; +0.930] | +76.1% |
| ENA/USDT | ER03 | block_300000ms | 8294 | 7 | +0.848 | [+0.767; +0.939] | [+0.753; +0.959] | +76.1% |
| ENA/USDT | ER03 | target_age_2000ms | 8588 | 31 | +0.870 | [+0.803; +0.947] | [+0.788; +0.971] | +80.8% |
| BNB/USDT | ER02E | primary (60 s blocks, age 1000 ms) | 8926 | 31 | +0.316 | [+0.259; +0.371] | [+0.247; +0.383] | +254.1% |
| BNB/USDT | ER02E | block_120000ms | 8926 | 16 | +0.316 | [+0.252; +0.376] | [+0.236; +0.388] | +254.1% |
| BNB/USDT | ER02E | block_300000ms | 8926 | 7 | +0.316 | [+0.239; +0.388] | [+0.223; +0.402] | +254.1% |
| BNB/USDT | ER02E | target_age_2000ms | 8950 | 31 | +0.316 | [+0.259; +0.371] | [+0.247; +0.383] | +254.7% |
| BNB/USDT | ER03 | primary (60 s blocks, age 1000 ms) | 8942 | 31 | +0.172 | [+0.138; +0.210] | [+0.130; +0.217] | +73.8% |
| BNB/USDT | ER03 | block_120000ms | 8942 | 16 | +0.172 | [+0.135; +0.209] | [+0.127; +0.220] | +73.8% |
| BNB/USDT | ER03 | block_300000ms | 8942 | 7 | +0.172 | [+0.138; +0.203] | [+0.131; +0.209] | +73.8% |
| BNB/USDT | ER03 | target_age_2000ms | 8946 | 31 | +0.172 | [+0.138; +0.210] | [+0.130; +0.217] | +73.8% |
| INJ/USDT | ER02E | primary (60 s blocks, age 1000 ms) | 7952 | 31 | +2.722 | [+2.472; +3.013] | [+2.404; +3.061] | +354.0% |
| INJ/USDT | ER02E | block_120000ms | 7952 | 16 | +2.722 | [+2.440; +3.065] | [+2.382; +3.148] | +354.0% |
| INJ/USDT | ER02E | block_300000ms | 7952 | 7 | +2.722 | [+2.330; +3.241] | [+2.285; +3.365] | +354.0% |
| INJ/USDT | ER02E | target_age_2000ms | 8379 | 31 | +2.778 | [+2.517; +3.079] | [+2.443; +3.125] | +380.6% |
| INJ/USDT | ER03 | primary (60 s blocks, age 1000 ms) | 8666 | 31 | +2.122 | [+1.759; +2.497] | [+1.703; +2.567] | +180.1% |
| INJ/USDT | ER03 | block_120000ms | 8666 | 16 | +2.122 | [+1.679; +2.640] | [+1.611; +2.745] | +180.1% |
| INJ/USDT | ER03 | block_300000ms | 8666 | 7 | +2.122 | [+1.559; +2.824] | [+1.476; +3.021] | +180.1% |
| INJ/USDT | ER03 | target_age_2000ms | 8806 | 31 | +2.135 | [+1.770; +2.509] | [+1.712; +2.578] | +184.2% |

- **Block length.** Doubling the block to 120 s (16 blocks) changes the nominal interval widths by
  −5% to +30%. Using 300 s blocks (7 blocks, below the 10-block gate and so descriptive only) widens
  them by up to about 70%. No interval approaches zero and no conclusion changes.
- **Target age 2000 ms.** This re-admits 4–873 rows per cell whose last observation is 1–2 s old,
  as `NO_NEW_UPDATE`, with target = mid_D. ΔMAE changes by −0.0001 to +0.056 bps. The rule that
  excludes stale targets therefore does not drive the result. Where the change is not negligible,
  re-admitting stale rows slightly increases the microprice disadvantage, as the mechanics predict.

## 4. Replication between sessions

### Between-session contrast (ER03 − ER02E), independent resampling with seeds 9 and 10, nominal 95%

| Symbol | ΔMAE ER02E | ΔMAE ER03 | Difference [CI95] | rel ΔMAE ER02E | rel ΔMAE ER03 | Difference [CI95] |
|---|---:|---:|---|---:|---:|---|
| BNB/USDT | +0.316 | +0.172 | -0.144 [-0.208; -0.075] | +2.541 | +0.738 | -1.803 [-2.350; -1.339] |
| ENA/USDT | +1.031 | +0.848 | -0.183 [-0.327; -0.029] | +1.573 | +0.761 | -0.813 [-1.294; -0.441] |
| INJ/USDT | +2.722 | +2.122 | -0.600 [-1.068; -0.122] | +3.540 | +1.801 | -1.739 [-2.979; -0.781] |

- **Sign.** The direction (microprice worse) is identical in both sessions for all symbols.
- **Magnitude.** The magnitude differs significantly between sessions. Absolute and relative
  degradation are smaller in ER03. The ER03 − ER02E intervals exclude zero for all three symbols,
  under independent resampling with seeds 9 and 10.
- **Interpretation.** ER03 is the more active session: 1.2–1.6× the update rate and 1.5–2.2× the
  mid changes per minute. Its larger mid moves dilute the fixed half-spread offset. This is a regime
  difference in size, not a reversal.
- **Comparison method.** Absolute times and rows are never paired across sessions, and marginal
  intervals are not intersected.

## 5. Detectable versus material

The preregistered materiality criterion is a relative MAE **reduction** of at least 5%.

- **Observed.** The microprice shows a relative **increase** of 74–354% at 1 s, with Bonferroni lower
  bounds of +55% to +265%. A material gain is excluded in every cell.
- **Classification.** Detection of an advantage would have required an upper bound below 0, so the
  classification needs no equivalence margin.
- **Statement.** The evidence establishes a detectable and economically relevant **disadvantage** of
  the simple microprice as a 1 s mid forecaster on these data. It does not establish that imbalance
  carries no information, since secondary hit rates of 0.53–0.68 exist at 100 ms–1 s.
- **Post-hoc bound.** The exploratory in-sample bound shows that a hindsight-optimal linear rescaling
  of the offset could reduce the 1 s MSE by at most 0.51%. That is not a material improvement either.
  The bound is post hoc and must not be used to fit anything on these sessions.

## 6. What the statistics do not cover

- Only two 30-minute windows exist, on consecutive days at different times of day. Session-to-session
  heterogeneity is already visible in effect size.
- The bootstrap captures within-session temporal dependence. It does not capture sampling over
  days, regimes or market states.
- The 100 ms horizon is not a valid accuracy test on this feed (see `DATA_QUALIFICATION.md` §4).
