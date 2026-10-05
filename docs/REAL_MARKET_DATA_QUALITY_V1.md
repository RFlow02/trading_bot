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
