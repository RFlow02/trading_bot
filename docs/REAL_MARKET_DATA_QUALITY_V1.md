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
