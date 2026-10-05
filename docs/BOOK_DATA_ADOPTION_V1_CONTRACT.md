# Book data mitigation / adoption v1 — frozen contract

Starting HEAD: 92143ea282964dd83c9fe3a872f44bd096c8b3b2. Verified offline
baseline: 1266/1266 (18.100 s). Preserve the unrelated market_universe_updated.py
and run_tests.py changes and three untracked session timing reports.
CCXT 4.5.78 MEXC class SHA-256:
f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4.
Previous research is closed; no repeat campaign and no long live execution by Codex.

## Actual ownership and fault scope

Caller owns one Exchange passed to start_market_streams. Each symbol owns ticker,
depth, trade, flow and volatility tasks. CCXT client(url) owns one public spot
Client per URL; ticker/depth/trades for all spot symbols share that connection.
CCXT watch_spot_public uses ticker:S, orderbook:S and trades:S message/subscription
hashes. Book cache is owned by exchange.orderbooks[S], not by the transport.
The native callback updates this book before depth_loop receives it. MarketState
copies raw depth, Pair Selector uses its observed samples, sizing consumes the
same depth. No lifecycle logic belongs in Quote Engine.

Current remove_failed_streams cancels all tasks of each failed symbol; no
automatic restart is implemented. Production therefore FAIL_STOPs; the previous
research same-Exchange re-watch defect is not an active production recovery bug.
New supervision must invalidate shared transport scope synchronously, before
per-symbol polling/removal, and distinguish it from a local book fault.

Transport failure invalidates all registered symbols and ticker/trades/depth on
that public spot connection. Local gap/cross/structural/explicit invalidation
invalidates only the affected book/depth. A healthy other symbol keeps its book,
subscription and lineage. Ordinary FAIL_STOP retains existing task isolation;
opt-in local recovery only replaces the failed depth task. Shared recovery closes
the old context and recreates all its streams on one fresh Exchange.

For local recovery, mere orderbooks.pop(S) is insufficient: reject/remove only
orderbook:S future and rejection, cancel its owned bootstrap task, discard its
book/cache, clear its orderbook:S subscription entry, then re-watch using the
existing live Client. No unwatch ACK is allowed to race a fresh seed. Native
callback may continue caching after explicit reset; the newly authoritative seed
and integrity gate prove the new lineage. Other hashes remain untouched.
This is source-justified, not yet accepted by a multi-symbol live soak.

## Adopted semantics and gate

Repository-owned, pinned spot adapter requests one REST bootstrap with limit=2000;
no installed-library modification or global monkeypatch. Reuse the research
tail-selection and tail-application helper as shared protocol functions.
Snapshot S may splice a first range with tail>S and head<=S+1. After that first
applied range strict head=previous_tail+1 is required. Unknown, overlap, backwards,
gap, empty/invalid/crossed ladders fail closed; future deltas cannot restore trust.

States: BOOTSTRAPPING, VALIDATING, ACTIVE, INVALID, RESEEDING, FAIL_STOP.
Only ACTIVE book data may reach depth_loop, readiness/freshness checks or
build_market_state. Authoritative valid seed plus the special first push and
one subsequent contiguous push establish ACTIVE, without an arbitrary wait.
Lineage changes only on explicit fresh authoritative bootstrap; transport identity
is separate. Transition events include monotonic times, scope, channels, versions,
lineage, transport and recovery attempts.

Reuse existing is_state_fresh receive-age checks; no new silence watchdog. Quiet
aggregated feeds may become stale under existing caller thresholds, but silence
does not become a version gap or automatic recovery trigger.
calculate_depth algorithm, default 0.5% per-side touch band, Pair Selector formulas
and Quote Engine stay unchanged. Wider input intentionally changes depth values.

## Recording decision frozen before implementation

Proven consumer minimum: 50 bps from each side's touch. All runtime calculate_depth
calls use that default; the optional completeness diagnostic accepts an explicit
band and is not a production consumer. Selector/sizing consume scalar depth;
current replay records do not reconstruct an arbitrary full book.
Use SIDE_TOUCH_BAND, 100 bps per side, 50 bps margin above the proven minimum,
and max 5000 recorded levels per side. This doubles the required band and avoids
the spread-dependent coverage ambiguity of a fixed midpoint band. It is an
operational safety margin, not an empirically optimal universal analysis horizon.

Copy only levels within the band directly from the live representation. Never cap
the maintained ladder. Cap exceedance rejects the whole record and marks capture
loss; it never silently drops levels. Metadata includes actual requested band,
margin, cap, record_truncated=false, book_source=ccxt_mexc_toversion_deep_v1,
CCXT/source/patch/depth pins, recovery policies and lineage/generation meanings.
Schema 2 honestly describes this new representation and DATA_INVALID_GAP/DATA_VALID;
schema 1 remains strictly readable and is never rewritten. Legacy continuity
UNKNOWN cannot silently become validated continuity. Replay helpers identify and
skip invalid intervals without implementing economic replay.

## Bounded recovery and manual acceptance

Default policies are FAIL_STOP. Opt-in SHARED_EXCHANGE_RESEED handles transport;
SYMBOL_INVALIDATE_RESEED handles local book faults on a healthy transport.
Per-scope breaker: maximum 2 attempts in 600 seconds, backoff 1 second then 2,
then FAIL_STOP. Operational defaults only, configurable and not latency targets.
Failed recovery is retained, not retried until success. Rate-limited Exchange;
each actual bootstrap is one bounded REST attempt with a timeout.

Codex compiles and runs deterministic/focused/full gates per code stage, then
creates a focused commit. No manual push. User runs Phase A local recovery,
Phase B shared transport recovery, and 30/60-minute mixed-scope recorder soak.
Harness uses actual adopted streams and separate offline analyzer. Compact
summary target under 1 MB; raw capture separate. Two symbols are selected only
after runtime public market availability validation; BTC/USDT and PYTH/USDT are
architecture probes, not economic pair recommendations.

Required acceptance: no knowingly invalid ACTIVE exposure, correct shared/local
lineages, bracketed REST near-touch fidelity, loop lag p95<=100 ms, callback
p95<=20 ms, no silent recorder drops/truncation, bounded recovery. Report recovery
p50/p95 descriptively. Until user acceptance, status remains IMPLEMENTED — LIVE
ACCEPTANCE PENDING USER-RUN SOAK. No orders, keys or capital.
