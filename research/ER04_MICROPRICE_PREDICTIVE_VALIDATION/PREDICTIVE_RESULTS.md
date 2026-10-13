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

### Primary: 1 s, ALL_VALID, Bonferroni 98.33% (3 symbols) and nominal 95%

| Symbol | Session | Decisions | Feature-valid | n rows (coverage) | 60 s blocks | MAE mid bps | MAE micro bps | ΔMAE bps | ΔMAE CI98.33 | ΔMAE CI95 | rel ΔMAE | rel CI98.33 | Valid draws |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---|---:|
| ENA/USDT | ER02E | 8950 | 7500 | 6627 (88.4%) | 31 | 0.655 | 1.687 | +1.031 | [+0.871; +1.181] | [+0.900; +1.155] | +157.3% | [+117.5%; +216.8%] | 2000/2000 |
| ENA/USDT | ER03 | 8952 | 8588 | 8294 (96.6%) | 31 | 1.115 | 1.962 | +0.848 | [+0.773; +0.943] | [+0.785; +0.920] | +76.1% | [+62.7%; +94.0%] | 2000/2000 |
| BNB/USDT | ER02E | 8974 | 8950 | 8926 (99.7%) | 31 | 0.124 | 0.441 | +0.316 | [+0.247; +0.383] | [+0.259; +0.371] | +254.1% | [+203.2%; +319.2%] | 2000/2000 |
| BNB/USDT | ER03 | 8950 | 8946 | 8942 (100.0%) | 31 | 0.233 | 0.405 | +0.172 | [+0.130; +0.217] | [+0.138; +0.210] | +73.8% | [+55.3%; +97.7%] | 2000/2000 |
| INJ/USDT | ER02E | 8962 | 8379 | 7952 (94.9%) | 31 | 0.769 | 3.492 | +2.722 | [+2.404; +3.061] | [+2.472; +3.013] | +354.0% | [+265.1%; +499.6%] | 2000/2000 |
| INJ/USDT | ER03 | 8951 | 8806 | 8666 (98.4%) | 31 | 1.178 | 3.300 | +2.122 | [+1.703; +2.567] | [+1.759; +2.497] | +180.1% | [+131.7%; +244.7%] | 2000/2000 |

### Classification (preregistered rules)

| Symbol | Label | Flags | ER02E better / worse / excludes 5% gain | ER03 better / worse / excludes 5% gain |
|---|---|---|---|---|
| BNB/USDT | `NO_DEMONSTRATED_ADVANTAGE` | SYSTEMATIC_DEGRADATION | False / True / True | False / True / True |
| ENA/USDT | `NO_DEMONSTRATED_ADVANTAGE` | SYSTEMATIC_DEGRADATION | False / True / True | False / True / True |
| INJ/USDT | `NO_DEMONSTRATED_ADVANTAGE` | SYSTEMATIC_DEGRADATION | False / True / True | False / True / True |

**Overall: `NO_DEMONSTRATED_ADVANTAGE`**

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

### All horizons (nominal 95% paired block bootstrap, 60 s blocks)

At 1 s and 5 s, `NEW_OBSERVATION` equals `ALL_VALID` by construction: the 1000 ms target-age rule leaves no `NO_NEW_UPDATE` row. It is therefore shown only at 100 ms.

| Symbol | Session | Horizon | Subset | n | Coverage | MAE mid | MAE micro | ΔMAE [CI95] | RMSE mid | RMSE micro | ΔMSE [CI95] | Bias mid | Bias micro | Mid moved | Hit rate sign(I) [CI95] (n directional) |
|---|---|---|---|---:|---:|---:|---:|---|---:|---:|---|---:|---:|---:|---|
| ENA/USDT | ER02E | 100ms | ALL_VALID | 7371 | 98.3% | 0.086 | 1.496 | +1.410 [+1.282; +1.527] | 0.412 | 1.706 | +2.740 [+2.395; +3.068] | +0.002 | -0.393 | 12.5% | 0.597 [+0.560; +0.634] (918) |
| ENA/USDT | ER02E | 100ms | NEW_OBSERVATION | 3087 | 41.2% | 0.206 | 1.490 | +1.284 [+1.168; +1.392] | 0.636 | 1.759 | +2.691 [+2.359; +3.014] | +0.004 | -0.359 | 29.7% | 0.597 [+0.560; +0.634] (918) |
| ENA/USDT | ER02E | 1s | ALL_VALID | 6627 | 88.4% | 0.655 | 1.687 | +1.031 [+0.900; +1.155] | 1.772 | 2.386 | +2.554 [+2.048; +3.079] | +0.035 | -0.355 | 49.9% | 0.545 [+0.497; +0.596] (3310) |
| ENA/USDT | ER02E | 5s | ALL_VALID | 6364 | 84.9% | 2.165 | 2.599 | +0.434 [+0.266; +0.615] | 3.908 | 4.190 | +2.278 [+0.789; +4.071] | +0.102 | -0.268 | 86.7% | 0.546 [+0.477; +0.614] (5520) |
| ENA/USDT | ER03 | 100ms | ALL_VALID | 8519 | 99.2% | 0.179 | 1.564 | +1.384 [+1.301; +1.475] | 0.553 | 1.776 | +2.846 [+2.577; +3.144] | +0.003 | +0.282 | 23.8% | 0.583 [+0.560; +0.606] (2030) |
| ENA/USDT | ER03 | 100ms | NEW_OBSERVATION | 4838 | 56.3% | 0.316 | 1.624 | +1.308 [+1.232; +1.390] | 0.734 | 1.867 | +2.947 [+2.695; +3.236] | +0.006 | +0.332 | 42.0% | 0.583 [+0.560; +0.606] (2030) |
| ENA/USDT | ER03 | 1s | ALL_VALID | 8294 | 96.6% | 1.115 | 1.962 | +0.848 [+0.785; +0.920] | 1.940 | 2.539 | +2.686 [+2.380; +3.020] | -0.017 | +0.268 | 71.5% | 0.527 [+0.507; +0.549] (5926) |
| ENA/USDT | ER03 | 5s | ALL_VALID | 8256 | 96.1% | 3.107 | 3.436 | +0.329 [+0.214; +0.445] | 4.369 | 4.577 | +1.860 [+0.568; +3.059] | -0.081 | +0.204 | 94.9% | 0.507 [+0.467; +0.544] (7837) |
| BNB/USDT | ER02E | 100ms | ALL_VALID | 8927 | 99.7% | 0.023 | 0.390 | +0.367 [+0.301; +0.429] | 0.100 | 0.489 | +0.229 [+0.175; +0.285] | -0.000 | -0.126 | 13.4% | 0.636 [+0.562; +0.698] (1169) |
| BNB/USDT | ER02E | 100ms | NEW_OBSERVATION | 4754 | 53.1% | 0.044 | 0.430 | +0.387 [+0.323; +0.447] | 0.136 | 0.527 | +0.259 [+0.200; +0.318] | -0.000 | -0.151 | 25.1% | 0.636 [+0.562; +0.698] (1169) |
| BNB/USDT | ER02E | 1s | ALL_VALID | 8926 | 99.7% | 0.124 | 0.441 | +0.316 [+0.259; +0.371] | 0.356 | 0.600 | +0.234 [+0.176; +0.293] | -0.004 | -0.129 | 38.2% | 0.506 [+0.464; +0.549] (3361) |
| BNB/USDT | ER02E | 5s | ALL_VALID | 8926 | 99.7% | 0.442 | 0.654 | +0.213 [+0.161; +0.265] | 0.841 | 0.971 | +0.236 [+0.143; +0.333] | -0.019 | -0.144 | 67.4% | 0.521 [+0.462; +0.581] (5944) |
| BNB/USDT | ER03 | 100ms | ALL_VALID | 8942 | 100.0% | 0.051 | 0.293 | +0.242 [+0.203; +0.284] | 0.157 | 0.399 | +0.135 [+0.105; +0.168] | -0.002 | -0.114 | 27.9% | 0.603 [+0.560; +0.645] (2482) |
| BNB/USDT | ER03 | 100ms | NEW_OBSERVATION | 6730 | 75.2% | 0.067 | 0.309 | +0.242 [+0.204; +0.282] | 0.181 | 0.420 | +0.144 [+0.113; +0.178] | -0.002 | -0.124 | 37.0% | 0.603 [+0.560; +0.645] (2482) |
| BNB/USDT | ER03 | 1s | ALL_VALID | 8942 | 100.0% | 0.233 | 0.405 | +0.172 [+0.138; +0.210] | 0.519 | 0.643 | +0.144 [+0.107; +0.186] | -0.008 | -0.120 | 58.6% | 0.497 [+0.469; +0.529] (5219) |
| BNB/USDT | ER03 | 5s | ALL_VALID | 8942 | 100.0% | 0.681 | 0.805 | +0.124 [+0.093; +0.157] | 1.181 | 1.267 | +0.211 [+0.125; +0.307] | -0.038 | -0.150 | 79.9% | 0.482 [+0.443; +0.522] (7124) |
| INJ/USDT | ER02E | 100ms | ALL_VALID | 8294 | 99.0% | 0.140 | 3.383 | +3.242 [+2.981; +3.520] | 0.587 | 3.816 | +14.221 [+12.282; +16.466] | +0.011 | -2.310 | 11.7% | 0.683 [+0.641; +0.720] (973) |
| INJ/USDT | ER02E | 100ms | NEW_OBSERVATION | 3943 | 47.1% | 0.295 | 3.201 | +2.906 [+2.702; +3.140] | 0.851 | 3.665 | +12.707 [+11.250; +14.385] | +0.023 | -1.637 | 24.7% | 0.683 [+0.641; +0.720] (973) |
| INJ/USDT | ER02E | 1s | ALL_VALID | 7952 | 94.9% | 0.769 | 3.492 | +2.722 [+2.472; +3.013] | 1.938 | 4.147 | +13.441 [+11.584; +15.552] | +0.044 | -2.210 | 42.1% | 0.560 [+0.534; +0.587] (3349) |
| INJ/USDT | ER02E | 5s | ALL_VALID | 7854 | 93.7% | 2.345 | 4.175 | +1.830 [+1.557; +2.130] | 4.331 | 5.478 | +11.248 [+8.358; +13.847] | +0.258 | -2.027 | 72.1% | 0.532 [+0.484; +0.583] (5659) |
| INJ/USDT | ER03 | 100ms | ALL_VALID | 8774 | 99.6% | 0.222 | 2.996 | +2.773 [+2.419; +3.134] | 0.752 | 3.561 | +12.116 [+9.462; +14.865] | +0.006 | +0.053 | 17.3% | 0.619 [+0.591; +0.647] (1493) |
| INJ/USDT | ER03 | 100ms | NEW_OBSERVATION | 4988 | 56.6% | 0.391 | 2.985 | +2.593 [+2.279; +2.923] | 0.997 | 3.567 | +11.731 [+9.520; +14.032] | +0.010 | +0.115 | 30.4% | 0.619 [+0.591; +0.647] (1493) |
| INJ/USDT | ER03 | 1s | ALL_VALID | 8666 | 98.4% | 1.178 | 3.300 | +2.122 [+1.759; +2.497] | 2.321 | 4.097 | +11.402 [+8.686; +14.182] | -0.016 | +0.032 | 54.8% | 0.560 [+0.537; +0.581] (4714) |
| INJ/USDT | ER03 | 5s | ALL_VALID | 8661 | 98.4% | 3.314 | 4.516 | +1.201 [+0.909; +1.515] | 5.098 | 5.938 | +9.275 [+6.262; +12.559] | -0.063 | -0.015 | 84.1% | 0.545 [+0.514; +0.576] (7257) |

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

### Feature and target availability (counts)

| Symbol | Session | Decisions | Feature OK | STALE_FEATURE | Horizon | NEW_BEST_CHANGED | NEW_UNCHANGED_BEST | NO_NEW_UPDATE | TARGET_STALE | Other unavailable |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| ENA/USDT | ER02E | 8950 | 7500 | 1450 | 100ms | 936 | 2151 | 4284 | 129 | 0 |
| ENA/USDT | ER02E | 8950 | 7500 | 1450 | 1s | 3335 | 3292 | 0 | 873 | 0 |
| ENA/USDT | ER02E | 8950 | 7500 | 1450 | 5s | 5563 | 801 | 0 | 1136 | 0 |
| ENA/USDT | ER02E | 8950 | 7500 | 1450 | 1s_age2000 | 3335 | 3292 | 873 | 0 | 0 |
| ENA/USDT | ER03 | 8952 | 8588 | 364 | 100ms | 2059 | 2779 | 3681 | 69 | 0 |
| ENA/USDT | ER03 | 8952 | 8588 | 364 | 1s | 5975 | 2319 | 0 | 294 | 0 |
| ENA/USDT | ER03 | 8952 | 8588 | 364 | 5s | 7909 | 347 | 0 | 332 | 0 |
| ENA/USDT | ER03 | 8952 | 8588 | 364 | 1s_age2000 | 5975 | 2319 | 294 | 0 | 0 |
| BNB/USDT | ER02E | 8974 | 8950 | 24 | 100ms | 1213 | 3541 | 4173 | 23 | 0 |
| BNB/USDT | ER02E | 8974 | 8950 | 24 | 1s | 3456 | 5470 | 0 | 24 | 0 |
| BNB/USDT | ER02E | 8974 | 8950 | 24 | 5s | 6100 | 2826 | 0 | 24 | 0 |
| BNB/USDT | ER02E | 8974 | 8950 | 24 | 1s_age2000 | 3456 | 5470 | 24 | 0 | 0 |
| BNB/USDT | ER03 | 8950 | 8946 | 4 | 100ms | 2585 | 4145 | 2212 | 4 | 0 |
| BNB/USDT | ER03 | 8950 | 8946 | 4 | 1s | 5355 | 3587 | 0 | 4 | 0 |
| BNB/USDT | ER03 | 8950 | 8946 | 4 | 5s | 7267 | 1675 | 0 | 4 | 0 |
| BNB/USDT | ER03 | 8950 | 8946 | 4 | 1s_age2000 | 5355 | 3587 | 4 | 0 | 0 |
| INJ/USDT | ER02E | 8962 | 8379 | 583 | 100ms | 1008 | 2935 | 4351 | 85 | 0 |
| INJ/USDT | ER02E | 8962 | 8379 | 583 | 1s | 3430 | 4522 | 0 | 427 | 0 |
| INJ/USDT | ER02E | 8962 | 8379 | 583 | 5s | 5760 | 2094 | 0 | 525 | 0 |
| INJ/USDT | ER02E | 8962 | 8379 | 583 | 1s_age2000 | 3430 | 4522 | 427 | 0 | 0 |
| INJ/USDT | ER03 | 8951 | 8806 | 145 | 100ms | 1559 | 3429 | 3786 | 32 | 0 |
| INJ/USDT | ER03 | 8951 | 8806 | 145 | 1s | 4851 | 3815 | 0 | 140 | 0 |
| INJ/USDT | ER03 | 8951 | 8806 | 145 | 5s | 7357 | 1304 | 0 | 145 | 0 |
| INJ/USDT | ER03 | 8951 | 8806 | 145 | 1s_age2000 | 4851 | 3815 | 140 | 0 | 0 |

- Unavailable targets were never converted to unchanged prices. They are excluded from **both**
  predictors' rows. No other unavailable category occurred: there was no continuity break and no
  invalid record.
- At 1 s and 5 s the 1000 ms target-age rule admits only targets with a new observation in the final
  second of the horizon.
- `1s_age2000` is the preregistered sensitivity that re-admits the `TARGET_STALE` rows as
  `NO_NEW_UPDATE`. It does not change the result (see `STATISTICAL_VALIDATION.md`).

## 4. Spread, imbalance and depth distributions

### Feature distributions (feature-valid decisions)

| Symbol | Session | Spread ticks 1 / 2 / 3 / 4 / ≥5 | Spread bps p50 (mean) | Imbalance p5 / p50 / p95 (mean) | Mean abs(I) | abs(micro − mid) bps p50 / mean / p95 | Top depth notional p50 | Past 5 s vol bps p50 | Feature age ms p50 / p95 |
|---|---|---|---|---|---:|---|---:|---:|---|
| ENA/USDT | ER02E | 308 / 97 / 211 / 237 / 6647 | 5.511 (5.150) | -0.98 / -0.43 / +0.99 (-0.17) | 0.63 | 1.502 / 1.487 / 2.676 | 448 | 1.484 | 117.8 / 738.9 |
| ENA/USDT | ER03 | 8 / 16 / 59 / 136 / 8369 | 5.975 (5.696) | -0.98 / +0.27 / +0.99 (+0.10) | 0.58 | 1.511 / 1.540 / 2.806 | 967 | 2.785 | 94.0 / 614.3 |
| BNB/USDT | ER02E | 1996 / 193 / 325 / 214 / 6222 | 1.075 (1.053) | -0.99 / -0.69 / +0.99 (-0.31) | 0.76 | 0.397 / 0.386 / 0.904 | 3749 | 0.293 | 98.1 / 593.2 |
| BNB/USDT | ER03 | 1704 / 311 / 386 / 544 / 6001 | 0.939 (0.974) | -0.96 / -0.42 / +1.00 (-0.17) | 0.62 | 0.213 / 0.276 / 0.741 | 524 | 0.799 | 49.2 / 348.0 |
| INJ/USDT | ER02E | 45 / 61 / 227 / 321 / 7725 | 10.553 (10.473) | -0.98 / -0.67 / +0.77 (-0.45) | 0.66 | 3.367 / 3.409 / 6.195 | 340 | 2.784 | 100.7 / 698.5 |
| INJ/USDT | ER03 | 32 / 31 / 88 / 180 / 8475 | 12.399 (11.776) | -0.92 / +0.04 / +0.94 (+0.01) | 0.53 | 2.718 / 2.986 / 6.737 | 114 | 3.975 | 56.5 / 553.5 |

**These are multi-tick-spread books.** The spread is ≥5 ticks in 67–97% of decisions, with medians
of 7–8 ticks for BNB, 12–13 for ENA and 8–10 for INJ. The visible touch is thin: the median
top-of-book notional is 114–3749 USDT. The imbalance is extreme much of the time (mean |I| of
0.53–0.76, with p5 and p95 near ±1).

As a result, |microprice − mid| is typically a large fraction of the half-spread, for example
3.4 bps for INJ in ER02E. That is 1.2–4.4 times the typical 1 s mid change. The simple microprice was
motivated for large-tick books, where the spread is about 1 tick and the touch queues are deep. That
regime is rare in these captures.

## 5. Preregistered conditional bins at 1 s (descriptive)

### Preregistered conditional bins at 1 s (descriptive; nominal 95%)

| Symbol | Session | Dimension | Bin | n | Blocks | MAE mid | MAE micro | ΔMAE [CI95] | rel ΔMAE | Mid moved | Hit rate |
|---|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| ENA/USDT | ER02E | spread_ticks | 1 | 281 | 10 | 1.493 | 1.628 | +0.135 [+0.063; +0.181] | +9.0% | 31.7% | 0.562 |
| ENA/USDT | ER02E | spread_ticks | 2 | 97 | 12 | 0.977 | 1.160 | +0.184 [-0.048; +0.295] | +18.8% | 47.4% | 0.717 |
| ENA/USDT | ER02E | spread_ticks | >=3 | 6249 | 31 | 0.613 | 1.698 | +1.085 [+0.959; +1.201] | +177.0% | 50.8% | 0.542 |
| ENA/USDT | ER02E | abs_imbalance | [0,1/3) | 1175 | 28 | 0.560 | 0.847 | +0.287 [+0.193; +0.402] | +51.3% | 51.8% | 0.532 |
| ENA/USDT | ER02E | abs_imbalance | [1/3,2/3) | 2248 | 28 | 0.712 | 1.822 | +1.110 [+0.960; +1.250] | +155.8% | 50.6% | 0.525 |
| ENA/USDT | ER02E | abs_imbalance | [2/3,1] | 3204 | 30 | 0.651 | 1.900 | +1.249 [+1.096; +1.406] | +192.0% | 48.8% | 0.564 |
| ENA/USDT | ER02E | signed_imbalance | ASK_HEAVY | 1524 | 25 | 0.695 | 1.547 | +0.852 [+0.683; +1.004] | +122.5% | 51.4% | 0.434 |
| ENA/USDT | ER02E | signed_imbalance | ASK_HEAVY_STRONG | 2454 | 28 | 0.606 | 1.873 | +1.267 [+1.086; +1.443] | +209.0% | 46.8% | 0.543 |
| ENA/USDT | ER02E | signed_imbalance | BALANCED | 642 | 25 | 0.575 | 0.743 | +0.168 [+0.128; +0.220] | +29.2% | 53.3% | 0.535 |
| ENA/USDT | ER02E | signed_imbalance | BID_HEAVY | 390 | 19 | 0.800 | 1.646 | +0.846 [+0.564; +1.071] | +105.8% | 54.9% | 0.668 |
| ENA/USDT | ER02E | signed_imbalance | BID_HEAVY_STRONG | 1617 | 26 | 0.690 | 1.920 | +1.230 [+1.021; +1.470] | +178.3% | 50.8% | 0.624 |
| ENA/USDT | ER02E | top_depth_tercile | HIGH | 2243 | 31 | 0.744 | 1.896 | +1.152 [+0.992; +1.337] | +154.9% | 56.5% | 0.668 |
| ENA/USDT | ER02E | top_depth_tercile | LOW | 2199 | 29 | 0.645 | 1.545 | +0.900 [+0.722; +1.079] | +139.6% | 44.7% | 0.463 |
| ENA/USDT | ER02E | top_depth_tercile | MID | 2185 | 28 | 0.575 | 1.614 | +1.039 [+0.814; +1.245] | +180.6% | 48.4% | 0.473 |
| ENA/USDT | ER02E | past_vol_tercile | HIGH | 2343 | 31 | 0.770 | 1.817 | +1.047 [+0.895; +1.216] | +136.0% | 59.6% | 0.549 |
| ENA/USDT | ER02E | past_vol_tercile | LOW | 2062 | 30 | 0.563 | 1.526 | +0.963 [+0.798; +1.107] | +171.1% | 41.9% | 0.543 |
| ENA/USDT | ER02E | past_vol_tercile | MID | 2222 | 31 | 0.621 | 1.699 | +1.078 [+0.925; +1.233] | +173.6% | 47.2% | 0.540 |
| ENA/USDT | ER03 | spread_ticks | 1 | 8 | 5 | 2.346 | 2.410 | +0.064 [-0.077; +0.173] | +2.7% | 100.0% | 0.250 |
| ENA/USDT | ER03 | spread_ticks | 2 | 16 | 8 | 1.664 | 1.642 | -0.022 [-0.247; +0.280] | -1.3% | 93.8% | 0.600 |
| ENA/USDT | ER03 | spread_ticks | >=3 | 8270 | 31 | 1.112 | 1.963 | +0.850 [+0.787; +0.924] | +76.5% | 71.4% | 0.527 |
| ENA/USDT | ER03 | abs_imbalance | [0,1/3) | 1743 | 30 | 1.246 | 1.519 | +0.273 [+0.213; +0.345] | +21.9% | 74.6% | 0.475 |
| ENA/USDT | ER03 | abs_imbalance | [1/3,2/3) | 3452 | 30 | 1.066 | 1.879 | +0.813 [+0.731; +0.895] | +76.2% | 70.5% | 0.525 |
| ENA/USDT | ER03 | abs_imbalance | [2/3,1] | 3099 | 31 | 1.095 | 2.305 | +1.210 [+1.113; +1.318] | +110.6% | 70.8% | 0.560 |
| ENA/USDT | ER03 | signed_imbalance | ASK_HEAVY | 1936 | 30 | 1.167 | 1.774 | +0.608 [+0.505; +0.710] | +52.1% | 73.5% | 0.540 |
| ENA/USDT | ER03 | signed_imbalance | ASK_HEAVY_STRONG | 1321 | 30 | 1.040 | 2.237 | +1.198 [+1.042; +1.349] | +115.2% | 66.6% | 0.594 |
| ENA/USDT | ER03 | signed_imbalance | BALANCED | 721 | 30 | 1.126 | 1.165 | +0.039 [+0.010; +0.077] | +3.4% | 72.3% | 0.538 |
| ENA/USDT | ER03 | signed_imbalance | BID_HEAVY | 1888 | 30 | 1.061 | 1.787 | +0.726 [+0.587; +0.879] | +68.4% | 69.3% | 0.445 |
| ENA/USDT | ER03 | signed_imbalance | BID_HEAVY_STRONG | 2428 | 28 | 1.152 | 2.336 | +1.184 [+1.082; +1.323] | +102.8% | 73.9% | 0.542 |
| ENA/USDT | ER03 | top_depth_tercile | HIGH | 2789 | 31 | 1.269 | 1.971 | +0.703 [+0.590; +0.816] | +55.4% | 78.4% | 0.577 |
| ENA/USDT | ER03 | top_depth_tercile | LOW | 2756 | 31 | 0.997 | 1.949 | +0.952 [+0.831; +1.101] | +95.5% | 66.1% | 0.507 |
| ENA/USDT | ER03 | top_depth_tercile | MID | 2749 | 30 | 1.076 | 1.967 | +0.891 [+0.731; +1.059] | +82.8% | 69.9% | 0.489 |
| ENA/USDT | ER03 | past_vol_tercile | HIGH | 2813 | 31 | 1.220 | 2.064 | +0.844 [+0.757; +0.943] | +69.2% | 76.1% | 0.523 |
| ENA/USDT | ER03 | past_vol_tercile | LOW | 2687 | 31 | 0.946 | 1.762 | +0.816 [+0.696; +0.944] | +86.3% | 63.8% | 0.530 |
| ENA/USDT | ER03 | past_vol_tercile | MID | 2794 | 30 | 1.171 | 2.053 | +0.882 [+0.783; +0.993] | +75.4% | 74.2% | 0.529 |
| BNB/USDT | ER02E | spread_ticks | 1 | 1988 | 17 | 0.093 | 0.141 | +0.048 [+0.043; +0.052] | +52.2% | 7.6% | 0.625 |
| BNB/USDT | ER02E | spread_ticks | 2 | 193 | 14 | 0.141 | 0.228 | +0.087 [+0.049; +0.103] | +62.1% | 32.6% | 0.540 |
| BNB/USDT | ER02E | spread_ticks | >=3 | 6745 | 30 | 0.133 | 0.535 | +0.402 [+0.359; +0.444] | +301.2% | 47.4% | 0.500 |
| BNB/USDT | ER02E | abs_imbalance | [0,1/3) | 671 | 28 | 0.133 | 0.182 | +0.049 [+0.023; +0.086] | +36.9% | 42.9% | 0.576 |
| BNB/USDT | ER02E | abs_imbalance | [1/3,2/3) | 1637 | 29 | 0.122 | 0.389 | +0.267 [+0.207; +0.319] | +219.5% | 46.7% | 0.418 |
| BNB/USDT | ER02E | abs_imbalance | [2/3,1] | 6618 | 31 | 0.124 | 0.480 | +0.355 [+0.288; +0.420] | +286.0% | 35.7% | 0.528 |
| BNB/USDT | ER02E | signed_imbalance | ASK_HEAVY | 1084 | 25 | 0.121 | 0.349 | +0.228 [+0.159; +0.293] | +188.6% | 47.6% | 0.378 |
| BNB/USDT | ER02E | signed_imbalance | ASK_HEAVY_STRONG | 5017 | 31 | 0.125 | 0.438 | +0.313 [+0.246; +0.382] | +251.4% | 36.8% | 0.477 |
| BNB/USDT | ER02E | signed_imbalance | BALANCED | 448 | 26 | 0.153 | 0.170 | +0.017 [+0.002; +0.037] | +11.3% | 46.2% | 0.632 |
| BNB/USDT | ER02E | signed_imbalance | BID_HEAVY | 238 | 20 | 0.113 | 0.274 | +0.162 [+0.088; +0.241] | +143.1% | 45.4% | 0.583 |
| BNB/USDT | ER02E | signed_imbalance | BID_HEAVY_STRONG | 2139 | 28 | 0.121 | 0.568 | +0.447 [+0.373; +0.517] | +369.6% | 34.3% | 0.632 |
| BNB/USDT | ER02E | top_depth_tercile | HIGH | 2981 | 29 | 0.091 | 0.394 | +0.303 [+0.224; +0.399] | +331.9% | 23.6% | 0.641 |
| BNB/USDT | ER02E | top_depth_tercile | LOW | 2974 | 28 | 0.137 | 0.416 | +0.278 [+0.204; +0.350] | +202.8% | 48.0% | 0.446 |
| BNB/USDT | ER02E | top_depth_tercile | MID | 2971 | 30 | 0.145 | 0.512 | +0.367 [+0.300; +0.432] | +253.6% | 43.1% | 0.497 |
| BNB/USDT | ER02E | past_vol_tercile | HIGH | 2981 | 28 | 0.170 | 0.569 | +0.398 [+0.340; +0.454] | +233.6% | 62.2% | 0.490 |
| BNB/USDT | ER02E | past_vol_tercile | LOW | 2961 | 31 | 0.084 | 0.296 | +0.212 [+0.150; +0.288] | +250.8% | 16.2% | 0.581 |
| BNB/USDT | ER02E | past_vol_tercile | MID | 2984 | 30 | 0.118 | 0.456 | +0.338 [+0.280; +0.393] | +286.0% | 36.1% | 0.500 |
| BNB/USDT | ER03 | spread_ticks | 1 | 1703 | 25 | 0.169 | 0.213 | +0.045 [+0.037; +0.052] | +26.3% | 19.1% | 0.509 |
| BNB/USDT | ER03 | spread_ticks | 2 | 311 | 24 | 0.207 | 0.239 | +0.032 [+0.007; +0.054] | +15.3% | 61.4% | 0.518 |
| BNB/USDT | ER03 | spread_ticks | >=3 | 6928 | 31 | 0.250 | 0.459 | +0.209 [+0.169; +0.250] | +83.8% | 68.2% | 0.495 |
| BNB/USDT | ER03 | abs_imbalance | [0,1/3) | 1865 | 30 | 0.236 | 0.259 | +0.023 [+0.015; +0.032] | +9.7% | 71.6% | 0.517 |
| BNB/USDT | ER03 | abs_imbalance | [1/3,2/3) | 2707 | 31 | 0.252 | 0.427 | +0.175 [+0.137; +0.217] | +69.5% | 61.5% | 0.414 |
| BNB/USDT | ER03 | abs_imbalance | [2/3,1] | 4370 | 30 | 0.220 | 0.454 | +0.233 [+0.182; +0.282] | +106.0% | 51.2% | 0.547 |
| BNB/USDT | ER03 | signed_imbalance | ASK_HEAVY | 1466 | 30 | 0.254 | 0.373 | +0.119 [+0.078; +0.162] | +46.8% | 61.9% | 0.456 |
| BNB/USDT | ER03 | signed_imbalance | ASK_HEAVY_STRONG | 3426 | 30 | 0.243 | 0.504 | +0.261 [+0.207; +0.312] | +107.4% | 59.0% | 0.484 |
| BNB/USDT | ER03 | signed_imbalance | BALANCED | 1420 | 29 | 0.224 | 0.240 | +0.016 [+0.010; +0.023] | +7.1% | 72.1% | 0.530 |
| BNB/USDT | ER03 | signed_imbalance | BID_HEAVY | 926 | 21 | 0.270 | 0.441 | +0.170 [+0.099; +0.233] | +63.1% | 68.1% | 0.398 |
| BNB/USDT | ER03 | signed_imbalance | BID_HEAVY_STRONG | 1704 | 29 | 0.182 | 0.350 | +0.169 [+0.100; +0.248] | +92.9% | 38.4% | 0.640 |
| BNB/USDT | ER03 | top_depth_tercile | HIGH | 2980 | 30 | 0.235 | 0.385 | +0.150 [+0.113; +0.192] | +64.1% | 50.5% | 0.623 |
| BNB/USDT | ER03 | top_depth_tercile | LOW | 2980 | 31 | 0.224 | 0.374 | +0.151 [+0.114; +0.193] | +67.3% | 56.2% | 0.427 |
| BNB/USDT | ER03 | top_depth_tercile | MID | 2982 | 30 | 0.240 | 0.455 | +0.214 [+0.156; +0.275] | +89.2% | 69.1% | 0.462 |
| BNB/USDT | ER03 | past_vol_tercile | HIGH | 2982 | 29 | 0.323 | 0.512 | +0.190 [+0.145; +0.230] | +58.8% | 77.0% | 0.483 |
| BNB/USDT | ER03 | past_vol_tercile | LOW | 2976 | 29 | 0.129 | 0.287 | +0.158 [+0.112; +0.209] | +122.6% | 29.6% | 0.555 |
| BNB/USDT | ER03 | past_vol_tercile | MID | 2984 | 30 | 0.247 | 0.415 | +0.168 [+0.119; +0.224] | +67.8% | 69.1% | 0.488 |
| INJ/USDT | ER02E | spread_ticks | 1 | 45 | 4 | 1.648 | 1.779 | +0.131 [+0.063; +0.469] | +8.0% | 62.2% | 0.464 |
| INJ/USDT | ER02E | spread_ticks | 2 | 58 | 8 | 1.370 | 1.737 | +0.367 [-0.084; +0.809] | +26.8% | 55.2% | 0.656 |
| INJ/USDT | ER02E | spread_ticks | >=3 | 7849 | 31 | 0.760 | 3.514 | +2.755 [+2.503; +3.044] | +362.6% | 41.9% | 0.560 |
| INJ/USDT | ER02E | abs_imbalance | [0,1/3) | 1393 | 28 | 0.678 | 1.349 | +0.671 [+0.498; +0.831] | +98.8% | 45.7% | 0.529 |
| INJ/USDT | ER02E | abs_imbalance | [1/3,2/3) | 1855 | 29 | 0.791 | 2.961 | +2.170 [+2.010; +2.319] | +274.2% | 50.2% | 0.541 |
| INJ/USDT | ER02E | abs_imbalance | [2/3,1] | 4704 | 31 | 0.787 | 4.335 | +3.548 [+3.223; +3.921] | +450.7% | 37.9% | 0.582 |
| INJ/USDT | ER02E | signed_imbalance | ASK_HEAVY | 1339 | 28 | 0.668 | 2.282 | +1.614 [+1.420; +1.844] | +241.6% | 46.2% | 0.495 |
| INJ/USDT | ER02E | signed_imbalance | ASK_HEAVY_STRONG | 4607 | 31 | 0.729 | 4.249 | +3.520 [+3.193; +3.906] | +482.8% | 34.8% | 0.581 |
| INJ/USDT | ER02E | signed_imbalance | BALANCED | 754 | 25 | 0.690 | 1.052 | +0.363 [+0.215; +0.483] | +52.6% | 48.8% | 0.533 |
| INJ/USDT | ER02E | signed_imbalance | BID_HEAVY | 483 | 24 | 1.025 | 2.410 | +1.385 [+1.095; +1.668] | +135.2% | 62.5% | 0.629 |
| INJ/USDT | ER02E | signed_imbalance | BID_HEAVY_STRONG | 769 | 23 | 1.101 | 4.128 | +3.027 [+2.620; +3.399] | +274.9% | 59.8% | 0.552 |
| INJ/USDT | ER02E | top_depth_tercile | HIGH | 2581 | 30 | 0.692 | 4.484 | +3.791 [+3.424; +4.111] | +547.5% | 37.2% | 0.594 |
| INJ/USDT | ER02E | top_depth_tercile | LOW | 2716 | 28 | 0.723 | 2.538 | +1.815 [+1.519; +2.156] | +251.0% | 44.9% | 0.515 |
| INJ/USDT | ER02E | top_depth_tercile | MID | 2655 | 30 | 0.891 | 3.503 | +2.612 [+2.382; +2.906] | +293.2% | 44.1% | 0.580 |
| INJ/USDT | ER02E | past_vol_tercile | HIGH | 2751 | 29 | 1.112 | 3.473 | +2.361 [+2.124; +2.624] | +212.3% | 56.5% | 0.599 |
| INJ/USDT | ER02E | past_vol_tercile | LOW | 2535 | 30 | 0.418 | 3.567 | +3.149 [+2.666; +3.608] | +753.6% | 23.0% | 0.551 |
| INJ/USDT | ER02E | past_vol_tercile | MID | 2666 | 31 | 0.749 | 3.439 | +2.690 [+2.412; +2.969] | +359.1% | 45.5% | 0.516 |
| INJ/USDT | ER03 | spread_ticks | 1 | 32 | 6 | 1.197 | 1.422 | +0.225 [-0.498; +0.304] | +18.8% | 31.2% | 0.800 |
| INJ/USDT | ER03 | spread_ticks | 2 | 31 | 7 | 1.976 | 2.459 | +0.483 [-0.228; +0.932] | +24.4% | 90.3% | 0.250 |
| INJ/USDT | ER03 | spread_ticks | >=3 | 8603 | 31 | 1.175 | 3.310 | +2.135 [+1.771; +2.513] | +181.7% | 54.7% | 0.561 |
| INJ/USDT | ER03 | abs_imbalance | [0,1/3) | 3007 | 30 | 1.269 | 1.878 | +0.609 [+0.447; +0.794] | +48.0% | 58.1% | 0.540 |
| INJ/USDT | ER03 | abs_imbalance | [1/3,2/3) | 2440 | 31 | 1.177 | 3.268 | +2.091 [+1.734; +2.486] | +177.7% | 55.4% | 0.567 |
| INJ/USDT | ER03 | abs_imbalance | [2/3,1] | 3219 | 31 | 1.095 | 4.653 | +3.558 [+3.100; +4.029] | +325.1% | 51.2% | 0.574 |
| INJ/USDT | ER03 | signed_imbalance | ASK_HEAVY | 1641 | 30 | 1.273 | 2.760 | +1.487 [+1.267; +1.762] | +116.8% | 58.5% | 0.548 |
| INJ/USDT | ER03 | signed_imbalance | ASK_HEAVY_STRONG | 1835 | 28 | 1.072 | 4.570 | +3.498 [+2.790; +4.252] | +326.4% | 54.0% | 0.579 |
| INJ/USDT | ER03 | signed_imbalance | BALANCED | 1702 | 30 | 1.259 | 1.532 | +0.273 [+0.193; +0.374] | +21.6% | 60.6% | 0.522 |
| INJ/USDT | ER03 | signed_imbalance | BID_HEAVY | 1468 | 29 | 1.313 | 2.679 | +1.367 [+1.087; +1.637] | +104.1% | 58.2% | 0.622 |
| INJ/USDT | ER03 | signed_imbalance | BID_HEAVY_STRONG | 2020 | 28 | 1.031 | 4.526 | +3.495 [+3.050; +4.002] | +338.9% | 45.0% | 0.533 |
| INJ/USDT | ER03 | top_depth_tercile | HIGH | 2886 | 31 | 1.265 | 4.229 | +2.964 [+2.309; +3.573] | +234.4% | 54.8% | 0.615 |
| INJ/USDT | ER03 | top_depth_tercile | LOW | 2884 | 31 | 1.037 | 2.760 | +1.723 [+1.436; +1.994] | +166.2% | 50.5% | 0.485 |
| INJ/USDT | ER03 | top_depth_tercile | MID | 2896 | 31 | 1.232 | 2.912 | +1.680 [+1.299; +2.157] | +136.4% | 59.0% | 0.573 |
| INJ/USDT | ER03 | past_vol_tercile | HIGH | 2911 | 31 | 1.418 | 3.209 | +1.791 [+1.490; +2.162] | +126.3% | 64.4% | 0.560 |
| INJ/USDT | ER03 | past_vol_tercile | LOW | 2863 | 30 | 1.014 | 3.492 | +2.478 [+2.015; +2.976] | +244.4% | 44.8% | 0.549 |
| INJ/USDT | ER03 | past_vol_tercile | MID | 2892 | 31 | 1.099 | 3.202 | +2.103 [+1.720; +2.522] | +191.4% | 54.9% | 0.568 |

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

### POST-FREEZE exploratory diagnostics at 1 s (not preregistered; they change no label)

| Symbol-session | n | Unchanged-mid rows / moved rows | ΔMAE contribution unchanged / moved | MAE mid / micro on moved rows | MAE micro on unchanged rows | Projection slope | Correlation | In-sample linear MSE-reduction bound | Mean abs offset / mean abs 1 s change bps | Raw spot checks (mismatches) |
|---|---:|---|---|---|---:|---:|---:|---:|---|---|
| ER02E_BNBUSDT | 8926 | 5513 / 3413 | +0.194 / +0.122 | 0.325 / 0.645 | 0.314 | -0.004 | -0.005 | 0.00% | 0.387 / 0.124 | 41 (0) |
| ER02E_ENAUSDT | 6627 | 3317 / 3310 | +0.702 / +0.329 | 1.312 / 1.972 | 1.402 | +0.046 | +0.044 | 0.19% | 1.484 / 0.655 | 41 (0) |
| ER02E_INJUSDT | 7952 | 4601 / 3351 | +2.000 / +0.722 | 1.825 / 3.539 | 3.457 | +0.036 | +0.071 | 0.51% | 3.387 / 0.769 | 41 (0) |
| ER03_BNBUSDT | 8942 | 3702 / 5240 | +0.087 / +0.084 | 0.398 / 0.542 | 0.211 | -0.028 | -0.020 | 0.04% | 0.276 / 0.233 | 41 (0) |
| ER03_ENAUSDT | 8294 | 2366 / 5928 | +0.413 / +0.435 | 1.559 / 2.169 | 1.446 | +0.043 | +0.038 | 0.14% | 1.542 / 1.115 | 41 (0) |
| ER03_INJUSDT | 8666 | 3920 / 4746 | +1.396 / +0.726 | 2.151 / 3.477 | 3.086 | +0.043 | +0.066 | 0.43% | 2.987 / 1.178 | 41 (0) |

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
