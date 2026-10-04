# Raw Market Recorder v1 + timing telemetry

Format ID `RAW_MARKET_RECORDER_V1`, schema version **1**, public MEXC spot data
through `CCXT_PRO`. This complements the existing aggregated `ReplayFrame` and
`ReplaySession`; neither contract is changed. Strategy, Quote Engine, OMS, Paper,
Accounting and Synthetic Baseline v1 are unchanged. No calibration is performed.

## Meaning of raw and the inspected source

Raw means the normalized object delivered when our existing CCXT Pro `watch_*`
call returns, before reduction into MarketState. It is not an untouched native
WebSocket frame. The recorder saves the consumed ticker fields, each individual
public trade, and the entire returned book ladder, including extra numeric level
fields, ordering and empty sides. It copies the mutable CCXT book immediately;
later CCXT updates cannot rewrite queued evidence. It never truncates the ladder.
It does not persist arbitrary `info` blobs or credentials.

Inspected installed stack: CCXT **4.5.78**, Python **3.14.7**. In that version,
MEXC spot `watch_order_book` returns `storedOrderBook.limit()`: a maintained CCXT
state assembled from snapshot/deltas. `handle_delta` exposes `nonce` from
`r`/`version`/`fromVersion`; nonce availability still depends on the returned
object. The adapter persists `nonce`, `sequence`, `checksum` only when actually
supplied, otherwise null. It does not manufacture an exchange identifier or
sequence. The [CCXT MEXC implementation](https://github.com/ccxt/ccxt/blob/master/python/ccxt/pro/mexc.py)
also shows this maintained-state contract; installed source is authoritative
for the inspected version, since upstream master can change.

`book_contract = CCXT_NORMALIZED_ORDER_BOOK_STATE`,
`book_continuity_verifiable = false` in session metadata and
`continuity_status = UNKNOWN` in book/lifecycle records. A sequence in a sampled
maintained state does not prove reception of every native delta. Neither jumps
nor repetitions are assigned invented continuity guarantees. Internal CCXT
reconnects are not observable here and are never reported as application events.

The current ingestion calls `watch_order_book(symbol)` without a limit. Session
`book_subscription_limit` is null (no application-configured limit), which does
not assert unlimited native exchange depth. The installed spot method accepts
a `limit` argument but does not propagate it cleanly into its subscription path;
therefore the research CLI deliberately has no misleading `--book-limit` option.
All levels actually returned by CCXT are saved.

## Immutable JSONL schema

Each UTF-8 JSON line has its own `schema_version`, `record_type`, `session_id`,
`symbol`, `stream_generation`, `timing`, and typed `payload`. Serialization uses
sorted keys, compact separators, Unicode UTF-8 and no NaN/Infinity. Dataclasses
are frozen, with tuple ladders and deterministic `to_dict`/`from_dict` helpers.
Unsupported versions, malformed structure and inconsistent fixed contracts are
rejected. Market values are not economically repaired: finite crossed/zero
quotes and empty books remain observable; structurally invalid/nonfinite values
are rejected and counted as recorder data loss without killing ingestion.

| Record | Payload |
| --- | --- |
| SESSION_START | symbols, wall start, queue capacity, Python/CCXT versions, actual `newUpdates` mode, configured book limit, fixed venue/source/format/book contract, continuity and public-only declarations |
| MARKET_TICKER | best bid/ask, bid/ask quantities, public event ID if supplied |
| MARKET_BOOK | full bids/asks, available nonce/sequence/checksum, book contract and UNKNOWN continuity |
| MARKET_TRADE | exact upstream side, price, quantity and public ID if supplied; one record per returned trade |
| STREAM_EVENT | observed STREAM_START / STREAM_FAILURE / STREAM_STOP, wall and monotonic observation times, failure reason and UNKNOWN continuity |
| CLOCK_SAMPLE | local wall/monotonic request and response times, public server time, observed RTT, approximate server-minus-local midpoint offset and half-RTT uncertainty |
| SESSION_END | ticker/book/trade/lifecycle/clock counts, dropped/rejected counts, upstream failures, clock-probe failures, writer failure if available, complete flag, close reason, incomplete reasons and wall end |

Symbols/generations belong to market and stream records; session/clock records
have null symbol/generation. Generation increments only when the caller starts
a new application stream for that symbol. Explicit restart creates another
STREAM_START in generation 2 etc.; it does not claim that CCXT reconnected.
Market records are ordered by local enqueue/delivery, not sorted by exchange
timestamp. Batch trades keep their delivered order and share one receive boundary;
each has its own enqueue/dequeue times. Trade side is never mapped to maker side.
No trade deduplication or aggregation is added. CLI `newUpdates=True` follows
the existing public construction and avoids repeated cached `watch_trades` batches.

## Timing and interpretation

Every market record carries:

- `exchange_timestamp_ms`: supplied by CCXT, null if unavailable.
- `local_received_wall_clock_ms`: existing epoch wall-clock sample immediately
  after `await watch_*` returns, before aggregation.
- `local_received_monotonic_ns`: monotonic sample at the same receive boundary.
- `recorder_enqueued_monotonic_ns`: after immutable snapshot construction,
  immediately before the non-blocking queue handoff.
- `writer_dequeued_monotonic_ns`: when the single writer removes that record,
  before serialization and file writing. No invented writer-completed timestamp.

`observed_exchange_to_local_delay_ms = received_wall_ms - exchange_timestamp_ms`.
This can include publication delay, transport, CCXT processing, scheduling and
local/exchange clock offset or error. It is **not ping, RTT, pure network latency,
order latency or execution latency**. Negative values are retained and counted.
Different CCXT families may expose different exchange timestamp meanings.

`receive_to_enqueue_us = (enqueue_ns - receive_ns) / 1000` measures local ingestion
and immutable-copy overhead. `enqueue_to_writer_dequeue_us = (dequeue_ns - enqueue_ns)
/ 1000` measures recorder queue delay; it excludes subsequent serialization/write.
These monotonic differences are independent of epoch wall-clock offset.

The offline helper streams records and reports count/min/p50/p90/p95/p99/max and
negative count per market family, plus both local monotonic distributions and
missing timestamp counts. It uses the existing linearly interpolated percentile
helper. Exact quantiles retain O(events) numeric samples, never book/trade histories.
A missing footer is incomplete; persisted footer counts are cross-checked.

```text
python -B -m replay.replay_files.raw_market_timing PATH_TO_CAPTURE.jsonl
```

Optional public `fetch_time()` is supported by the installed MEXC adapter via
spot `/api/v3/time`. The probe records both clock domains around the request and
uses `server_ms - (before_wall_ms + after_wall_ms)/2` as an **approximate** offset.
RTT is the monotonic request duration; uncertainty is approximately RTT/2, not
a guarantee against asymmetric paths/publication delay or wall-clock jumps.
No clock is set, corrected, or rewritten; receive delays stay uncorrected.
Network errors, invalid time responses and probe timeouts are counted separately
and do not invalidate market recording. Probe cancellation is ordinary shutdown.

These measurements concern **public feed/ingestion timing**. They do not calibrate
PLACE arrival/ACK or CANCEL arrival/effective timing, which need separate later
authenticated execution experiments.

## Optional integration, health and shutdown

`ticker_loop`, `depth_loop`, `trade_loop`, `start_market_stream(s)` and
`observe_pair_profiles` accept an optional recorder. With None the original
receive/state/flow/history/freshness behavior and task ownership remain intact.
Multi-stream handles store recorder/symbol/generation ownership so the existing
`stop_market_streams` can persist lifecycle evidence. Failure reasons come from
the existing `get_stream_failure`; `remove_failed_streams` still isolates only
failed symbols and cleans all their sibling tasks. No second supervisor exists.
Direct single-stream callers must supply the same recording ownership metadata
when composing their cleanup handle, or emit the explicit stop themselves.

The recorder is owned by one asyncio loop, must be started before capture, and
uses `put_nowait` on a bounded queue. No receive-path disk operation or await is
performed. Immutable validation/copying still costs local CPU, measured by the
ingestion metric. A single writer serializes and writes through `asyncio.to_thread`,
so even slow disk operations do not block the market event loop.

Health snapshots distinguish `healthy`, `data_loss_detected`, `writer_failed`,
and expose accepting, complete, dropped/rejected counts, last rejection and writer
failure. Queue overflow returns False immediately, increments loss, and makes the
dataset incomplete. Writer failure stores the original inspectable exception,
counts the in-flight and queued unwritten records as lost, and makes subsequent
attempts fail fast/count as lost. Ingestion remains independent. No usable footer
is promised when the disk/writer fails; missing/torn records cannot be complete.
Known upstream stream failures also make the dataset incomplete even when recorder
health is healthy and every observed failure was successfully persisted.
Complete means the observed application receive prefix was recorded without known
loss and closed normally; it never means every native exchange event was received
or exchange book continuity was verified.

Close stops acceptance, drains all accepted queued records, writes SESSION_END,
flushes and closes the buffered file. Repeated close is idempotent; cancellation
of the close waiter still completes drain/cleanup. Planned STREAM_STOP is emitted
after stream cancellation/await, while failure evidence is collected before
cancelling healthy siblings. Queue loss of a lifecycle event is also counted.
Calls outside the started capture window return False and are excluded from the
completed session; streams should always be stopped before recorder close.

One session uses one exclusively created file. Existing files are never overwritten
or mixed with a new session. Lines are appended without seeking/rewriting; there
is no per-event fsync. Normal close flushes Python buffers; power-loss durability
is not guaranteed. The iterator reads one line at a time, rejects malformed/torn
lines with line numbers, and never loads the whole file.

## Research-only capture entry point

```text
python -B -m research.run_mexc_market_capture --symbols BTC/USDT ETH/USDT --duration-seconds 60 --output research/outputs/mexc_public_session_001.jsonl --queue-capacity 10000
python -B -m research.run_mexc_market_capture --symbols BTC/USDT --duration-seconds 60 --output research/outputs/mexc_public_session_002.jsonl --clock-probe-interval 10
```

This is a bounded public spot capture runner, not production startup. It constructs
CCXT Pro MEXC with `newUpdates=True`, public spot defaults and rate limiting, loads
public market metadata, starts existing ingestion/supervision, and closes stream
tasks, optional probe, recorder and exchange after duration or Ctrl+C. It never
loads credentials or invokes auth/order APIs. It prints health, counters, failures,
duration and completion; exit 0 is complete, exit 2 is incomplete/error. Writer
failure terminates this research capture deliberately. No received market records
or any known stream gap yields an incomplete capture. The caller owns the returned
file; raw sessions may be large and must not be committed as test output.

## Future replay and limitations

This dataset can later supply market dynamics, top-of-book, ladders, aggressive
flow, regimes and public receive timing to Historical Paper Replay. That adapter
is a **future task**, not implemented here. No calibration, Baseline v2 or strategy
parameter changes are included.

Public books and trades do not reveal our hypothetical order's real queue position
or counterfactual fills. Historical Paper replay still needs modeled queue/fill
assumptions. This recorder does not create fill truth, prove economic edge, or test
live profitability. Unobservable native message gaps and internal reconnections
remain unknown. Queue capacity bounds record count rather than bytes; large ladders
require a measured storage/memory budget. An abrupt process crash may omit SESSION_END
and lose buffered output. Clock quality and exchange timestamp definitions limit
delay interpretation.

## Offline validation

Deterministic tests use fake exchanges and the actual JSONL recorder, including
full ladders, batch boundary timing, lifecycle failures/segments, slow writer,
overflow, disk failure, cancellation/drain, footer counts, streaming iteration,
negative delays/quantiles, optional probe failure and public-only runner cleanup.
Existing ReplayFrame and stream supervision tests are preserved unchanged.
No live capture is required or performed by the offline suite.

## Completion evidence

Added files (11):

- `replay/replay_files/raw_market_models.py`
- `replay/replay_files/raw_market_recorder.py`
- `replay/replay_files/raw_market_timing.py`
- `replay/replay_tests/raw_market_fixtures.py`
- `replay/replay_tests/test_raw_market_models.py`
- `replay/replay_tests/test_raw_market_recorder.py`
- `replay/replay_tests/test_raw_market_timing.py`
- `market_data/market_tests/test_raw_market_ingestion.py`
- `research/run_mexc_market_capture.py`
- `research/research_tests/test_mexc_market_capture.py`
- `docs/RAW_MARKET_RECORDER_V1.md`

Modified files (2): `market_data/market_files/mexc_client.py` (optional boundary
capture and lifecycle ownership), `market_data/market_files/market_observer.py`
(optional recorder passed into existing multi-stream startup). No existing test
file was modified. No existing strategy/domain/freshness/formula semantics changed.

Validation after the final code changes: **12 Python files compiled**;
**101 focused tests passed in 1.04 s**; full repository suite
**1059/1059 passed in 2.025 s**, zero failures/errors. The 43 new tests cover the
schema, recorder, timing, actual ingestion integration and public capture runner.
The Synthetic Baseline pilot's six source hashes still match its frozen manifest.
Both research CLI help entry points were verified without network construction.

No live public capture was run. No credentials, authenticated APIs or order calls
were used. Tests simulate failure/pressure as adversarial evidence; they do not
calibrate any timing/fill/strategy parameter. No implementation blocker remains
before a first bounded real public MEXC spot session; actual network reachability,
exchange subscription availability and clock quality still have to be observed
in that session. Complete capture always retains the UNKNOWN native continuity
limitation described above. Existing `market_universe_updated.py` and `run_tests.py`
local modifications are excluded from this work. The focused commit uses the
existing post-commit synchronization hook; no manual push is performed.

**RAW MARKET RECORDER v1 + TIMING TELEMETRY: READY FOR REAL MEXC CAPTURE**
