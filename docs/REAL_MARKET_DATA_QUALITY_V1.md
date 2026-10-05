# Real Market Data Quality Hardening v1

Each stage is implemented, compiled, tested and committed separately. Raw JSONL
is read-only and excluded by the narrow `research/outputs/mexc_public_session_*.jsonl`
rule (stage 0, commit `720cbdb`; ignore checks and full suite 1059/1059 passed).
No raw timestamp, domain behavior, depth function or baseline is changed.

## Stage 1: clock-corrected public-feed estimate

The original raw wall-clock delay and all original timing/None fields remain
available unchanged. A second estimate adds an interpolated **server-minus-local**
offset: `corrected = received_wall - exchange_timestamp + offset`. For instance,
578 ms raw plus -422 ms offset yields 156 ms. This is public-feed timing with
publication/CCXT/scheduling/clock uncertainty, never private execution or pure
network latency. Raw and corrected interpretations are explicitly separate.

Probe location is the midpoint of the recorded request/response local wall times.
Interpolation uses local receive wall time between at least two strictly ordered
valid probe midpoints. Endpoints are included; before/after the first/last valid
probe no estimate is produced. There is no extrapolation or arbitrary nearest
probe substitution. Negative raw/corrected values remain in statistics.

`max_clock_probe_rtt_ms=None` rejects no samples by RTT. A caller-supplied finite
nonnegative threshold excludes only RTTs strictly above it (equality is valid).
Probe wall rollback during a request and duplicate/reversed delivered midpoints
are explicitly rejected and counted by reason; sorting must not conceal them.
Large forward wall jumps remain an interpretation limitation. No gap threshold
or clock correction is silently applied to stored data.

Quality evidence includes all/valid probe RTT statistics, valid/rejected counts,
reasons, valid uncertainty (RTT/2) statistics, first/last midpoint/offset, and
per-family/per-symbol raw count, corrected count and coverage. Coverage denominator
is market records with an exchange timestamp; with fewer than two valid probes
it is None, with sufficient probes and raw samples but none bracketed it is zero.
Missing exchange timestamps are counted separately. No samples means distribution
None; exact existing linear quantiles retain only compact scalar timing rows and
clock probes, never ladders or a full raw file.

```text
python -B -m replay.replay_files.raw_market_timing PATH --max-clock-probe-rtt-ms 330
```

330 ms is an explicit session-003 research choice, not a universal default.
Offline analysis fetches no new clock data. REST midpoint offsets remain approximate
because request asymmetry, server time publication and local wall jumps can affect
them; uncertainty summaries do not provide strict corrected-delay error bounds.

Stage-1 gate: 2 files compiled, 17 focused tests passed, full suite **1069/1069**
passed. Session 003 was streamed read-only with threshold 330 ms: 174 probes,
170 valid, 4 rejected by RTT; no extrapolation. Valid midpoint offsets move
from -479.5 to -329.5 ms. Valid RTT p50 292.17 ms; uncertainty p50 146.09 ms.

| Symbol/family | Raw p50 ms | Corrected p50 ms | Corrected p95 ms | Coverage |
| --- | --- | --- | --- | --- |
| BTC ticker | 575 | 152.00 | 159.69 | 98.53% |
| BTC book | 574 | 151.52 | 159.13 | 98.75% |
| BTC trade | 617 | 191.73 | 202.80 | 98.42% |
| PYTH ticker | 581 | 157.50 | 165.00 | 98.54% |
| PYTH book | 579 | 157.26 | 164.93 | 99.50% |
| PYTH trade | 586 | 177.81 | 187.56 | 100% |

These observations support the approximate 150 ms ticker/book region, with
substantial midpoint-probe uncertainty. Exact compact evidence is in
`research/outputs/mexc_public_session_003_corrected_timing.json`; raw capture and
the user's previous timing reports are preserved and excluded from this commit.

## Stage 2: streaming raw capture audit

`raw_market_audit.py` reads strict JSONL one physical UTF-8 line at a time, keeping
only compact per-symbol scalar rows. Actual original line bytes (including LF/CRLF)
give exact storage attribution, rather than a guessed reserialization. No recorder
behavior changes. Declared inactive symbols remain visible with zero activity.

Activity/storage rates divide counts/bytes by each symbol's observed first-to-last
market receive monotonic window, not drifting wall time. Zero duration gives None.
Missing trade IDs mean null or empty string, without trade deduplication.
Level/byte/gap quantiles use existing linear percentiles. Ladder growth selects
the latest book at or before elapsed book-time fractions 0/10/25/50/75/90/100%.
It is a sampled time-series summary, not fitted or extrapolated growth.

Crossed means `best_bid >= best_ask`, including locked touch. A burst comprises
consecutive crossed book observations within one stream generation. Reported span
is last-crossed minus first-crossed monotonic receive time: one crossed observation
has zero observed span. It is not proven continuous crossed duration between
observations. Interarrival spacing excludes generation boundaries and never proves
message loss. Empty-sided books are counted separately.

For every book, concordance finds the latest ticker with receive monotonic time
<= book receive, for the same symbol **and generation**, with age <= the explicit
`max_ticker_age_ms` (default research diagnostic 1000 ms, not runtime freshness).
Missing/stale/future tickers and unavailable BBO are unmatched with reasons. Tied
ticker times select the last delivered ticker. Exact agreement and bid/ask/both
mismatches are separate; magnitude statistics include only mismatching sides,
as absolute price difference and bps relative to the positive ticker-side price.
No tick size is inferred. Captured exchange/queue ordering is not array-index
concordance; only compact ticker rows are indexed by monotonic receive time.

```text
python -B -m replay.replay_files.raw_market_audit PATH --max-ticker-age-ms 1000
python -B -m replay.replay_files.raw_market_audit PATH --max-ticker-age-ms 1000 --json
```

The audit validates session boundaries/IDs/symbols and footer counts. Missing
SESSION_END is explicitly incomplete; malformed data is rejected. Diagnostics
do not prove real fills, native book continuity or strategy economics.

Stage-2 gate: 2 Python files compiled; 16 focused tests passed; full suite
**1085/1085** passed. Session 003 streamed read-only: 406,054,834 physical bytes,
complete footer, compact audit report 10,258 bytes.

| Evidence | BTC/USDT | PYTH/USDT |
| --- | --- | --- |
| Ticker/book/trade counts | 17987/17943/9516 | 17985/5193/180 |
| Trades/minute, observed window | 317.43 | 6.00 |
| Public trade ID missing | 100% | 100% |
| Ladder start -> end (bid/ask) | 100/100 -> 701/737 | 100/100 -> 98/100 |
| Ladder at 10/25/50/75/90% (bid/ask) | 188/222; 307/338; 555/494; 623/636; 668/701 | 98/100; 99/100; 98/99; 100/100; 98/101 |
| Bid levels p50/p95/max | 545/680/703 | 99/100/104 |
| Ask levels p50/p95/max | 497/725/738 | 100/101/105 |
| Book bytes total | 363,556,069 | 19,943,851 |
| Book record bytes p50/p95/max | 22328/29835.9/30599 | 3845/3887/3937 |
| All symbol bytes / observed minute | 12,575,864.51 | 964,990.25 |
| Crossed observations/bursts | 0/0 | 0/0 |
| Book spacing p50/p95/p99/max ms | 99.98/102.67/105.90/310.23 | 199.33/1101.80/2299.73/7000.21 |
| Matched/unmatched (1000 ms ticker age) | 17943/0 | 5193/0 |
| Exact bid+ask agreement | 16603/17943 | 4415/5193 |
| Bid/ask/both mismatches | 991/984/635 | 525/466/213 |
| Mismatching bid/ask p50 magnitude bps | 0.07793/0.08488 | 1.28156/1.28230 |

BTC books alone represent 89.53% of the file; PYTH books 4.91%. BTC ladder
growth is observed, but its relation to economically useful depth requires the
separate WS/REST probe. PYTH is a useful infrastructure contrast; 180 public trades
cannot support strong fill/markout conclusions. Missing public IDs prevent an
ID-based deduplication claim. Temporal concordance is diagnostic, never proof
of simultaneous quotes. Exact evidence: `research/outputs/mexc_public_session_003_audit.json`.

## Stage 3: public WS/REST book completeness probe

Installed CCXT inspected first: **4.5.78**. Its MEXC spot `fetch_order_book`
passes the requested limit to `/api/v3/depth`, parses sorted price/quantity
ladders, retains exchange timestamp when provided and maps lastUpdateId to nonce.
The normal `watch_order_book(symbol)` call is unchanged: CCXT bootstraps by REST
with no explicit limit (default 100) after its normal delta cache threshold.
No runtime options, bootstrap size, depth formula or recorder size is changed.

MEXC documents default 100 and maximum 5000:
[official Order Book endpoint](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/order-book).
Actual public BTC reads returned 500/500 for limit 500, 1000/1000 for limit 1000,
and **2000/2000 for requested 5000**. A separate limit-2000 request returned
2000/2000, and a second limit-5000 request again returned 2000/2000. Largest useful
ladder verified here: 2000 per side; 5000 requested does not imply 5000 delivered.
This observation is not a guarantee for every symbol or future server response.

`research/run_mexc_book_completeness_probe.py` owns a public spot exchange and
maintains its normal WS book in a supervised task. Immutable copies detach the
ladders before any await. Each REST request retains WS-before and WS-after,
their last receive times and sampling times, REST start/completion/elapsed times,
available exchange timestamps and nonce. The after sample is the latest delivered
WS state at completion; it need not be a new post-completion message. Its age is
explicit. There is no silent choice of the better-looking comparison.

Every common-band comparison uses the **REST midpoint** and inclusive bounds
`reference +/- reference * depth_band_percent / 100` (default explicit research
band 0.5%). For each of the three books: side level counts and summed price*quantity
quote notional within those SAME bounds. Ratios divide WS by positive REST side
depth; zero denominator gives None. Absolute WS-minus-REST depth/BBO differences
and exchange/local timing separations remain alongside ratios. The existing
touch-based `calculate_depth()` is called unchanged on all three books as secondary
evidence; its window is different and is not substituted for the common band.

Invalid/nonfinite/negative-quantity/unsorted ladders remain explicit diagnostics;
their depth is unavailable rather than filtering them into apparently good data.
Empty and crossed/locked books retain shape evidence. A crossed REST reference
has no usable common band. Counts describe delivered ladders, never invented depth.
Unsupported REST limits report the exception and partial sample count, with no
fallback or claim that a requested limit was honored. Credentials are rejected
before requests; network/live use is opt-in, with no private/order endpoints.

Classifications are descriptive exact direction: CONSISTENT for equal common-band
notionals, WS_DEPTH_LOWER/REST_DEPTH_LOWER when both comparisons' sides have the
same direction, MIXED_DEPTH_DIFFERENCE otherwise. **Any** BBO difference in either
comparison gives TEMPORAL_MISMATCH, without deciding what is economically material.
Invalid/empty/crossed observations are explicit. No production threshold exists.
Top agreement still cannot remove quantity updates or non-simultaneity uncertainty.

```text
python -B -m research.run_mexc_book_completeness_probe --symbol BTC/USDT --samples 3 --interval-seconds 15 --rest-limit 5000 --depth-band-percent 0.5
```

Stage-3 gate: 2 files compiled; **17 focused tests** passed; full suite
**1102/1102** passed before the optional public smoke.

Public smoke: **3/3 samples completed**, BTC, 15 seconds apart, requested REST
5000, all responses 2000/2000. Exact compact evidence (13,337 bytes) includes the
earlier independent REST-limit checks in
`research/outputs/mexc_book_completeness_smoke_v1.json`.

| Sample | REST elapsed ms | REST band levels bid/ask | WS-before band levels bid/ask | WS-before bid/ask ratios | WS-after bid/ask ratios | Diagnostic |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 863.42 | 225/294 | 100/100 | 0.98941/0.98264 | 1.02063/1.62520 | MIXED_DEPTH_DIFFERENCE |
| 2 | 701.89 | 241/277 | 100/106 | 0.98947/0.99623 | 1.00035/0.97923 | CROSSED_BOOK |
| 3 | 696.81 | 241/274 | 101/110 | 0.48104/2.08582 | 0.48462/0.96962 | CROSSED_BOOK |

**BOOK COMPLETENESS ISSUE CONFIRMED**, with a deliberately limited claim:
sample 1's WS-before and REST have identical exchange timestamp, BBO and nonce
82948782269. In the common band the initial WS ladder lacks 125 bid and 194 ask
levels. Missing quote notional is 16,279.13 bid / 14,638.21 ask USDT, or 1.06% /
1.74% of that REST snapshot. Existing unchanged `calculate_depth()` also returns
the same lower WS values. This is direct evidence of an early-session depth
underestimate at the observed bootstrap state, not proof of universal economic
materiality or a reason to patch the formula.

WS-after in sample 1 is 976 ms later in exchange time and has substantially
changed quantities even though the BBO agrees; both comparisons are preserved.
Samples 2 and 3 show crossed maintained WS in BOTH before/after observations,
while REST is uncrossed: bid overstates REST touch by 27.67 and 27.71 USDT.
Sample 3 has approximately 48% of REST bid depth, but quantity movement, different
nonces and invalid WS touch prevent attributing that entire gap to bootstrap
incompleteness. These are observed book-validity/continuity concerns requiring a
dedicated investigation, not a measured continuous failure rate. REST request
elapsed times include CCXT/rate-limit/network/server overhead, not pure RTT.

Session 003's zero crossed books remains true; this is a separate short live run.
Across its REST samples only 225-241 bid / 274-294 ask levels fall in the research
band, versus 2000 per side delivered. Levels outside this band are not declared
economically irrelevant for future queue replay. No top-K, band truncation,
bootstrap option, continuity fix, strategy change or depth patch was applied.

## Stage 4: explicit streaming crash-tail recovery

The original strict iterator is untouched. A separate `CrashTailCaptureReader`
is a single-pass context-managed iterator with an inspectable immutable status.
PENDING/READING are never complete; final completion requires exhausting to EOF,
valid session boundaries/symbols/IDs/counts and a complete SESSION_END. Early
close gives INCOMPLETE; semantic corruption always gives ERROR and raises.

Only invalid JSON/UTF-8 or an unterminated **last physical line** can be ignored,
at most one, after a valid session prefix. A one-line lookahead on failure makes
malformed middle lines and two corrupt trailing lines hard failures. Valid JSON
without final newline is still considered torn; schema/record/count failures on
a newline-terminated final record are never treated as crash tails. Missing end
with entirely valid lines is INCOMPLETE without tail recovery. A recovered tail
always makes INCOMPLETE, even after a preceding complete footer; status exposes
tail line number, ignored physical byte count and reason. No later records are
read after corruption, no strict consumer opts into recovery automatically, and
Historical Replay is not implemented.

```python
with CrashTailCaptureReader(path) as reader:
    for record in reader:
        consume(record)
    status = reader.status  # final COMPLETE / INCOMPLETE; ERROR raises
```

Stage-4 gate: 2 files compiled, **9 focused tests** passed; full suite
**1111/1111** passed. Strict-reader regression checks still reject torn tails.
