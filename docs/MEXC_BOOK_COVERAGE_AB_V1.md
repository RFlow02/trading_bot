# Post-patch MEXC book coverage A/B validation v1

Research contract pre-registered 2026-10-05, before smoke/evidence. Baseline HEAD
`695d6908174fae08a1a67b71a800864332c835e5`, full offline **1165/1165 passed**.
The accepted toVersion splice result is not re-tested. Production client/depth,
policy, recorder, economic replay and installed CCXT remain unchanged. Public
BTC/USDT only; no credentials/orders/capital, mitigation or second symbol.
Unrelated local edits/untracked historical timing reports are preserved.

## Verified depth facts and environment

Installed CCXT **4.5.78**, Python **3.14.7**, Windows 11 build 26200; inspected
MEXC Pro class source SHA-256
`f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4`.
`watch_order_book(symbol, limit=N)` does not forward/store N in the spot
subscription. `handle_order_book()` obtains the absent subscription limit and
passes None to `load_order_book()`, then `fetch_order_book()` omits REST limit.
The limit argument also does not alter the spot return call `orderbook.limit()`.
Explicit `load_order_book(..., limit=2000)` forwards 2000 to REST.

Two public depth fact checks, not smoke/evidence, returned **100/100** without a
limit and **2000/2000** with limit 2000. Both returned nonce 82958789064 and BBO
86043.54/86043.55; elapsed 5272.88/414.75 ms. Compact measurement record:
`research/outputs/mexc_book_coverage_v1_depth_facts.json`.

The research capture subclass will override only bootstrap depth forwarding:
`super().load_order_book(client, message_hash, symbol, 2000, params)` using the
existing `PatchedInstrumentedMexc`. Instance-only `watchOrderBook.maxRetries=1`
prevents both CCXT snapshot-fetch and splice retry loops; every actual request
is counted. Normal 100 ms WS / snapshotDelay 25 remain. No global monkeypatch,
site-packages edit, production patch, reconnect change or automatic resync.

## Primary paired experiment and frozen price regions

Each independent trial uses one fresh runtime and ONE initial deep REST snapshot.
DEEP is its full returned ladder. SHALLOW is exact top **100 per side** of that
same snapshot: identical nonce/source/BBO/overlap quantities. Both consume the
same complete decoded native pushes with the previously validated toVersion
selection/stale filtering. Only initial depth differs. Do not reconstruct an
intermediate version inside an aggregated [fromVersion..toVersion] push.

M0 is the shared initial midpoint. Full band = M0 +/-0.5%, fixed absolute prices.
Bid INNER = [max(full_low, shallow_worst_bid), M0]; ask INNER =
[M0, min(full_high, shallow_worst_ask)]. OUTER bid is [full_low, shallow_worst_bid)
and OUTER ask (shallow_worst_ask, full_high], clipped to the band. An already
covered side has EMPTY OUTER and None ratios, never a fabricated denominator.
New bid prices above initial M0 / ask prices below it are reported as movement
outside the original side regions; they remain in full-band external fidelity.

Observe initial seed, final published post-splice state and every applied LIVE
push; exclude unpublished intermediate buffered-replay states from crossing
intervals/curves. Store scalar rows, not repeated full ladders. Maintain compact
native range rows plus a canonical decoded-push hash; bounded in-memory payloads
permit secondary PRE_STATE replay. Maximum 1500 received pushes per trial;
overflow is a recorded failure, never silently dropped input.

Coverage curves report INNER set/quantity equality and bid/ask notional ratios;
OUTER level counts/coverage/notional/missing counts, change times and first
50/90/95/99% hits with censoring. Zero denominators are None. Initial missing
prices touched with positive quantity recover in SHALLOW; deleted missing prices
remove deficits in both models, counted separately. Do not interpret all ratio
improvement as newly discovered liquidity or extrapolate beyond 35 seconds.

## Secondary external fidelity and straddle filter

Core horizon **35 s**, primary points **0/5/15/30 s**. t0 uses the exact shared
seed snapshot and is labeled a construction check; it is excluded from independent
closure/fidelity acceptance. +5/+15/+30 use per-trial REST 2000, not shared WS.
Actual request/receive offsets and elapsed times are retained.

For reference nonce V, PRE_STATE is seed plus complete applied pushes with
toVersion <= V; NEXT_PUSH is the first range ending >V received no later than
response completion + **2 s**. Surrounding native ranges must be valid. If V lies
inside NEXT_PUSH, differences at that exact side/price touched by it are
EXPLAINED_BY_STRADDLE_PUSH; untouched prices are UNEXPLAINED. At an exact tail
boundary PRE_STATE is observable and later touches do not excuse errors.
Missing bracket / V older than the seed = UNALIGNED, never interpolated.

The comparable price region is the frozen +/-0.5% band intersected with the
REST returned depth frontier: bids >= worst REST bid, asks <= worst REST ask.
Above-best bids/below-best asks remain comparable so near-touch WS-only failures
are not hidden. Prices beyond REST's known frontier cannot be called phantom.
Presence/deletion/quantity differences have separate counts and bounded examples;
only UNEXPLAINED differences count against fidelity. All straddle-touched prices
are removed from normalized denominators, not just from mismatch numerators.

OUTER closure denominator = SHALLOW REST_ONLY UNEXPLAINED prices. Presence
closure asks whether DEEP contains the exact price. Quantity closure additionally
requires <=5% relative error against positive REST quantity; REST zero requires
exact zero, missing is never treated as zero. Report each side separately.
DEEP presence error = (WS_ONLY + REST_ONLY)/eligible union prices; material
quantity error = material mismatches/eligible shared positive REST-quantity
prices. Empty denominators stay None. Normalized counts pool checkpoints WITHIN
each trial; trials remain the independent unit, not individual prices.

Both books continuously check order, finite positive levels, empty sides, BBO
and crossed/locked state (bid >= ask). Intervals use observed local states and
are right-censored at end. Native continuity reuses the previous raw-tail helper:
first/contiguous/positive gap/overlap/backwards/unknown recorded independently of
model nonces. No repair; gap/overlap/unknown/failure trials remain visible and are
excluded from the clean causal subset. Approximate observed mid movement, spread,
UTC window, cohort/instance IDs are descriptive; no trade subscription is added.

## Frozen smoke, round stop rule and causal interpretation

Machine-readable plan: `research/mexc_book_coverage_v1_config.json`. Core
parameters/thresholds freeze now. Only selected concurrency and implementation
commit/source hashes will be filled after the separately labeled smoke, before
any evidence. Main validates pins/configuration hash. Smoke = **two fresh
concurrent instances**, 8 s, points 0/5, same capture/model/checkpoint path.
It does not enter evidence or regime-specific inference.

Smoke healthy requires no 429/throttler/WS failure/native anomaly, no input drop
or queue backlog, heartbeat lag p95 <=100 ms / max <=500 ms, native callback
p95 <=20 ms / max <=100 ms and process CPU <=85% of one core. Reports are written
after runtimes close, so no live writer queue exists. If healthy select **4**;
resource issues select **2**; network/WS/429 failure selects **1**. Start stagger
0.25 s, cooldown 2 s between cohorts. Never change concurrency during evidence.

Round 1 = exactly **10 attempted** independent bootstraps; failed attempts are
not replaced. Stop only when all predeclared gates hold:

- >=8 clean interpretable trials, each with all three independent aligned
  external checkpoints; actual maintained DEEP matches paired DEEP checks.
- >=6 such trials have non-empty material initial OUTER deficit (>=5% missing
  level fraction on at least one side) and unexplained REST outer opportunities.
- Zero same-input INNER set/quantity divergence, DEEP structural/crossing error
  or native gaps within the clean evidence subset.
- >=8 clean trials with non-empty OUTER closure denominator and >=95%
  quantity-aware closure on EVERY side with a non-empty denominator.
- Every clean interpretable trial has DEEP unexplained presence and material
  quantity error <=1% on every comparable side, with no near-touch unexplained
  failure at two or more independent checkpoints (10 bps of each REST midpoint).

Any ambiguous/failing gate triggers exactly **10 additional attempted trials**;
maximum 20. Thresholds are research diagnostics, not production acceptance.
No p-values or statistical-significance claims; report trial distributions.

Final INITIAL COVERAGE HYPOTHESIS SUPPORTED requires >=8 clean trials and >=80%
of attempts clean/interpretable, >=6 material outer opportunities, >=80% of clean
trials passing closure/fidelity, exact inner equality and repeated touch-driven
recovery, without competing repeated correctness failure. RESIDUAL CORRECTNESS
ISSUE SUPPORTED takes precedence for any inner divergence or DEEP structure
failure on otherwise clean contiguous input, or repeated DEEP external error
(>1% or repeated near touch) in >=3 otherwise contiguous trials.
PREVIOUS RESIDUAL PRIMARILY
TEMPORAL requires material outer opportunities in <20% of clean trials, both
arms' <=1% fidelity, and >=95% of external differences explained by straddles
in >=80% of clean trials.
Otherwise MIXED / INCONCLUSIVE. Initial construction matches never prove external
fidelity. Separate coverage and residual-correctness evidence can coexist.

## Stage gates

Stage 0: source inspection + depth checks + frozen contract/config; baseline
1165/1165, JSON validated, no production edit. Stage 1: paired models/bands/curves
and offline tests. Stage 2: bracketing/metrics/runner/stop/concurrency tests.
Stage 3: excluded concurrency smoke and final config pins. Stage 4: Round 1,
frozen stop decision, Round 2 only if needed, compact final report/curves.
Each code stage compiles, runs focused tests and full `python -B run_tests.py`
before one focused commit. No manual push; existing synchronization hook handles it.

## Stage 2 implementation decisions frozen before live data

- Per-trial REST references; shared REST is unnecessary for the short campaign.
- Replay only complete native pushes through the previously validated patch.
  An unaligned comparison stores an explicitly named observed-state hash;
  it never labels that state PRE_STATE.
- Remove every straddle-touched price from fidelity denominators, including
  touched prices without differences. Exact-boundary NEXT touches do not excuse
  a difference at PRE_STATE. A gap/overlap/unknown range invalidates a bracket.
- Count all secondary observations, with bounded examples; report all attempts
  and clean interpretable subsets separately. Aggregated counts are descriptive;
  stop/causal decisions use trial summaries and require each side to pass.
- Normal subscription frequency is 100 ms. Instance-only watch maxRetries=1
  prevents both REST-safe-fetch and splice retries. Failures stay in the dataset.
- No live disk writer or local input queue exists. Native processing is inline;
  a bounded 1500-push capacity fails explicitly rather than silently dropping.
- HTTP 429/throttler or cancellation interrupts the campaign and preserves the
  completed prefix with MIXED / INCONCLUSIVE status. Ordinary failed trials
  remain attempted trials; the planned rounds continue without replacements.
- Refuse an existing output path before opening any public connection.
- All 61 focused model/fidelity/runner tests passed before smoke. Tiny fake
  transport tests use a 0.3 s core to accommodate Windows timer resolution;
  live evidence remains fixed at 35 s, smoke at 8 s.

## Stage 3 excluded smoke and frozen campaign pins

Smoke: 2 fresh concurrent instances, 8 s core,
0/5 s checkpoints. Evidence included: **false**. Health gates:

- Failed trials / 429 or throttler / WS failures: 0 /
  0 / 0.
- Native anomalies / local drops / input backlog / writer backlog:
  0 / 0 /
  0 / 0.
- Heartbeat lag p95 / maximum: 13.5054 /
  69.9278 ms.
- Native callback p95 / maximum: 4.4182 /
  5.3583 ms.
- Process CPU: 6.6780% of one core.
- Selected main concurrency: **4**, fixed for both rounds.

Implementation commit: `b36d63ce0c238d10b98d6c25b013efd89a1e4326`. Eleven relevant research files
are pinned by actual file-byte SHA-256. Installed CCXT/class, Python and OS
pins remain unchanged. Frozen configuration SHA-256:
`61cd3e3b46302d78df084cab06edb3465018c158a1246746332c4d9ac2215942`.

Stage 2 full offline suite: **1226/1226**, focused **61/61**. No evidence
trial has run when these pins are written. Planned start stagger 0.25 s,
cohort cooldown 2 s, individual references, 35 s core, 10 first-round attempts.
