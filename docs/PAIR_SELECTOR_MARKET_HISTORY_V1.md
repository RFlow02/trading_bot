# Pair Selector minimum market history gate v1

`--min-market-history-days` defaults to **None / DISABLED**. Omission preserves
Run 1/Run 2 candidate order/set and observation parameters and makes zero OHLCV
history calls. Historical results/configurations are not reinterpreted.

When enabled, the pipeline is technical/budget filters → spread/volume prescreen
→ market-history hard gate → live observation → unchanged selector. Scan the
first `prescreen_count` candidates sequentially in the existing spread/volume/
symbol order. A failure consumes no live slot. Stop requests immediately after
`live_candidate_count` proofs; retain unqueried candidates and original ranks.

Freeze one UTC millisecond reference at prescreen start. Cutoff is reference
minus N × 86,400,000 ms. A valid canonical CCXT daily OHLCV candle with positive,
integer-like open timestamp **<= cutoff** proves history existed at least N days
earlier. Require valid finite OHLCV fields throughout the returned batch. Empty,
malformed, insufficient or failed public requests mean **AGE_UNAVAILABLE** and
exclusion, not **PAIR_TOO_NEW**. Programming/adapter invariant failures stop the
run visibly. No fallback, retry or alternate source is added.

Source: **public MEXC spot 1d klines**, using the runner-owned exchange/rate
limiter. One request starts at the preceding UTC day and returns at most two
candles, with explicit exclusive endTime cutoff + 1 ms and pagination disabled.
Installed CCXT 4.5.78 sorts and applies since/limit; endpoint construction and
parsing are checked with a mocked public endpoint, without network access.

This is a **market-history existence lower-bound proof**, never an exact listing
timestamp. Exact MEXC spot trading start requires an **official MEXC Spot listing
announcement**. The runner does **not scrape announcements** or use HTML/vendor/
private APIs. Missing history cannot prove a new listing. No symbol-specific rule.

JSON exports reference/cutoff UTC and milliseconds, request settings, evidence
method, per-candidate proof/failure/request status, selection and pipeline counts.
Unqueried rows are `HISTORY_NOT_CHECKED_TARGET_REACHED` or
`PRESCREEN_COUNT_CUTOFF`. Terminal output shows rank, spread, volume and evidence.

Next campaign prior: **30 days**, frozen before the next user run. This is an
exploratory conservative v1 requirement, not validated, optimal or production
ready. Add `--min-market-history-days 30` to the existing 900-second/0.5-second,
20-prescreen/5-live, 10-USDT, volume-500000, spread-8–25 research command with
depth participation `0.06666666666666667` and the unchanged SelectorConfig.
The user performs the public run; implementation/testing is entirely offline.

Selector formulas/ranking, freshness, warm-up, Quote Engine, OMS, PaperExchange,
market-data integrity/recovery and the quote-distance analyzer are unchanged.
