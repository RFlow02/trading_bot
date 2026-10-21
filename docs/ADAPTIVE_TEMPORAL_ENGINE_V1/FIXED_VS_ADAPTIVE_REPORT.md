# Fixed vs first-observed vs adaptive — exploratory comparison

Input:11 fixed windows from five conserved public studies, source-pinned archive/database/plan hashes listed in `EVIDENCE/SAVED_COMPARISON.json`. Original headers/receipts/SQLite are unchanged. This is explicit forensic reanalysis, not native requalification under new code. Archives remain in the prior audit directories of this repository. Four example temporal configurations were committed before inspecting this comparison; no tolerance or economic outcome was fitted on these data.

Exact legacy comparison:678 outcomes, zero differences for side, horizon, gross, post-fill, lag and censoring on identical normalized input. Streaming vs batch:5,085 results, zero differences in every observation field and policy histories. Different original studies use their original source profile (legacy BBO or explicit L2/BBO observations); inputs are not silently pooled as a single homogeneous stream.

| Profile | Total outcomes | VALID | MISSING | UNAVAILABLE | CENSORED |
|---|---:|---:|---:|---:|---:|
| temporal_adaptive_v1 | 1017 | 294 | 103 | 332 | 288 |
| temporal_first_observed_v1 | 1017 | 418 | 311 | 0 | 288 |
| temporal_fixed_multihorizon_v1 | 2373 | 537 | 856 | 0 | 980 |
| temporal_legacy_equivalent_v1 | 678 | 230 | 389 | 0 | 59 |

Totals across profiles are not directly comparable: horizon families differ. The per-horizon view is the correct denominator; windows with target beyond acquisition end are censored, not missing. UNAVAILABLE (including adaptive warm-up) counts against the uncensored missingness budget and remains separately identified.

| Profile | Horizon ns | Outcomes | VALID | Missing + unavailable | CENSORED |
|---|---:|---:|---:|---:|---:|
| temporal_adaptive_v1 | 1000000000 | 339 | 158 | 168 | 13 |
| temporal_adaptive_v1 | 5000000000 | 339 | 99 | 194 | 46 |
| temporal_adaptive_v1 | 30000000000 | 339 | 37 | 73 | 229 |
| temporal_first_observed_v1 | 1000000000 | 339 | 181 | 145 | 13 |
| temporal_first_observed_v1 | 5000000000 | 339 | 160 | 133 | 46 |
| temporal_first_observed_v1 | 30000000000 | 339 | 77 | 33 | 229 |
| temporal_fixed_multihorizon_v1 | 250000000 | 339 | 125 | 208 | 6 |
| temporal_fixed_multihorizon_v1 | 500000000 | 339 | 136 | 195 | 8 |
| temporal_fixed_multihorizon_v1 | 1000000000 | 339 | 133 | 193 | 13 |
| temporal_fixed_multihorizon_v1 | 5000000000 | 339 | 97 | 196 | 46 |
| temporal_fixed_multihorizon_v1 | 30000000000 | 339 | 46 | 64 | 229 |
| temporal_fixed_multihorizon_v1 | 60000000000 | 339 | 0 | 0 | 339 |
| temporal_fixed_multihorizon_v1 | 300000000000 | 339 | 0 | 0 | 339 |
| temporal_legacy_equivalent_v1 | 1000000000 | 339 | 133 | 193 | 13 |
| temporal_legacy_equivalent_v1 | 5000000000 | 339 | 97 | 196 | 46 |

All rows retain lag distributions, entry-age distributions, effective tolerances and reason breakdown per window/instrument. Campaigns retain separate side/horizon/block intervals, lag bands, regime counts, dependence falsification and insufficiency reasons. Shadow states:{"INSUFFICIENT_OR_UNQUALIFIED": 72}. Native selection does not acquire authority from these counts.

Adaptive warm-up leaves a material portion unavailable; first-observed can recover a later actual price under a different estimand. Neither fact proves superiority, lack of selection bias or an economic edge. Variable actual horizons are explicitly recorded and never relabelled as exact1s/5s observations. Long horizons in short captures are often unobservable by design. Streams with few BBO observations are not automatically faulty; actual L2 projection follows each archive's original profile.

The12-second newly preregistered public smoke completed native acquisition and exact replay with no failures, no ranking, no Paper or orders. Both temporal shadows remained INSUFFICIENT_OR_UNQUALIFIED. It was recorded at pre-stream source0320541/e01a5024..., retained as historical technical evidence; it does not qualify the later final-source streaming path. The latter is verified offline against conserved real inputs and synthetic tests. No multihour campaign or post-hoc source/header rewrite was performed.

Further preregistered acquisition: explicitly select estimand/config before data, declare real regimes and missingness assumptions, keep a bounded public budget and an independent out-of-sample follow-up. Longer acquisition/operational qualification requires a new human decision. No predicted returns or automated tolerance search is inferred here.
