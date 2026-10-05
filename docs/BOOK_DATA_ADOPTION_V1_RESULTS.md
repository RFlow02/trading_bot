# Book data mitigation / adoption v1 â€” implementation report

BOOK DATA MITIGATION / ADOPTION v1:
IMPLEMENTED â€” LIVE ACCEPTANCE PENDING USER-RUN SOAK

Implementation and offline validation completed 2026-10-05. No long or short live
campaign was executed. Previous research was reused, not re-investigated. All
recovery defaults remain FAIL_STOP. The user runs the manual acceptance commands
in BOOK_DATA_ADOPTION_V1_MANUAL_POWERSHELL.md and returns compact results.

## Required answers

1. **Verified starting HEAD:** 92143ea282964dd83c9fe3a872f44bd096c8b3b2.
2. **Verified starting suite:** 1266/1266, 18.100 seconds. Actual environment:
   Python 3.14.7, CCXT 4.5.78, Windows 11.
3. **Files changed:** listed below; only adoption files were staged. Unrelated
   market_universe_updated.py/run_tests.py edits and three untracked public-session
   timing reports were preserved. Synced ChatGPT sources were not modified.
4. **Architecture:** caller-owned Exchange; one CCXT Client per public spot URL,
   shared across symbols and ticker/trades/depth; symbol-owned maintained books,
   caches and five caller-owned stream tasks. The frozen contract contains the
   source audit and message/future/subscription ownership.
5. **Fault scope:** TRANSPORT invalidates all registered symbols and all three
   channels on the shared Client. BOOK_GAP, BOOK_CROSSED, BOOK_STRUCTURAL,
   BOOTSTRAP and EXPLICIT_INVALIDATION invalidate only affected book/depth.
6. **Deep bootstrap:** repository-owned ValidatedMexc requests limit=2000 once per
   authoritative bootstrap, with rate limiting and timeout. Fewer actual venue
   levels are reported honestly; request depth is not a promise of 2000 live levels.
7. **toVersion:** common.mexc_book_protocol owns the previously validated cache
   selection and tail application. Local nonce becomes push tail/toVersion.
   Research patch delegates to the same helpers; installed CCXT stays untouched.
8. **First push:** snapshot S allows tail>S and head<=S+1, including a range
   straddling S. Stale buffered ranges at the seed are skipped.
9. **Active continuity:** from the second applied post-seed push, require
   head=previous_tail+1. GAP/OVERLAP/BACKWARDS/UNKNOWN invalidate before trusting
   further data. Later deltas cannot rehabilitate an invalid lineage.
10. **State:** BOOTSTRAPPING â†’ VALIDATING â†’ ACTIVE; fault â†’ INVALID â†’ RESEEDING
    â†’ VALIDATING â†’ ACTIVE, or FAIL_STOP. Status tracks symbol, kind, nonce,
    book/transport identities, source, seed depth, monotonic times and attempts.
11. **Gate:** adapter watch returns, depth_loop, is_state_ready/is_state_fresh and
    build_market_state enforce ACTIVE. Invalidation clears published depth
    synchronously. Quote Engine owns no exchange/book/recovery logic.
12. **Freshness:** existing receive-age thresholds are reused. No second freshness
    system or silence watchdog; a quiet feed does not imply a native version gap.
13. **calculate_depth:** algorithm/default unchanged. Source SHA-256 remains
    0e0e99a97542feb0bc66dadd8d8d3a326e5e742fb4e6fd17de195d647f88f5be.
    Same synthetic input gives the same output; deeper input legitimately changes
    quote-notional depth. All current runtime consumers use 50 bps per-side touch.
14. **Pair Selector:** formulas unchanged. Quote/sizing/OMS/paper/risk/capital
    unchanged. Existing F2 state is preserved; no markout change in this task.
15. **Default:** FAIL_STOP for both fault scopes. Stock ccxt.pro.mexc objects are
    rejected at ingestion; this prevents silently falling back to unvalidated books.
16. **Shared recovery:** optional SHARED_EXCHANGE_RESEED stops all affected streams,
    closes/discards the failed context, creates one fresh Exchange, loads markets,
    resubscribes all wanted symbols, deep-seeds and gates every new lineage.
17. **Local recovery:** optional SYMBOL_INVALIDATE_RESEED on a healthy shared
    transport cancels only failed symbol depth/bootstrap; clears its book/cache,
    orderbook:S future/rejection/subscription; re-watches, reseeds and gates it.
    Other symbol books/hashes/futures and healthy ticker/trade tasks remain intact.
    No unwatch ACK is allowed to race the new seed. Retired callbacks/REST failures
    cannot poison a fresh context.
18. **Breaker:** configurable 2 attempts/600-second window, backoff 1 then 2 seconds;
    shared transport breaker or per-symbol local breaker. Exhaustion or a failed
    bounded attempt escalates to FAIL_STOP; no retry-until-success. Defaults are
    operational choices, not empirically optimal tuning.
19. **Isolation:** deterministic two-symbol tests prove shared invalidation and
    two new lineages, versus local reset preserving the healthy lineage, book,
    tasks, hashes and transport. Genuine multi-symbol live acceptance is pending.
20. **Previous recorder:** schema 1 copied whatever full CCXT ladder was returned;
    continuity UNKNOWN, stream generation described caller bundle restart.
21. **New recorder:** direct SIDE_TOUCH_BAND copy, 100 bps per side by default;
    maintained ladder is never storage-capped. Cap 5000 levels/side rejects the
    entire record explicitly; it never truncates silently. Bounded queue/off-loop
    writer retained; backlog, drops, rejections, bytes/rate and blocked data reported.
22. **Required band:** proven current minimum 50 bps from each side's touch;
    optional completeness diagnostics are not production consumers.
23. **Margin:** 50 bps above the minimum, giving 100 bps each side. Frozen before
    changing capture semantics. Defensible operational margin, not a universal
    future analysis guarantee or an empirically optimum band.
24. **Schema:** honest schema 2 for bounded validated ladders/lineages/scoped gaps.
    Strict schema 1 decoding remains; relabeling an old contract as schema 2 is rejected.
25. **Source metadata:** ccxt_mexc_toversion_deep_v1; toVersion_v1; depth request
    2000; CCXT/source pins, band/margin/cap/truncated=false, policies and lineage
    semantics. Compact summary fingerprints adopted repository code and config.
26. **Data gaps:** INVALID emits DATA_INVALID_GAP with channels, kind, lineage and
    transport. DATA_VALID only on integrity gate completion. Shared blackout
    covers ticker/trades/depth; local gaps cover depth. Replay helpers reject
    recorder-loss captures and filter invalid intervals. Missing public trades
    cannot be reconstructed exactly.
27. **Compatibility:** old captures unchanged and strictly readable. Legacy
    UNKNOWN continuity is not upgraded. The historical schema-1 capture factory
    remains historical; stock-MEXC live callers must migrate to ValidatedMexc.
    The new adopted harness supplies the complete schema-2 path.
28. **Deterministic tests:** 67 new tests since baseline: core 30, recorder 13,
    recovery 11, harness/analyzer 13. Final focused run 67/67, 4.34 seconds.
29. **Full suite:** 1333/1333, 22.616 seconds; 0 failures. Stage gates 1296, 1309,
    1320, 1333. All changed Python files compiled; both CLI --help validated
    offline, invalid CLI values reject before constructing a connection.
30. **Commits:** see below. No history rewrite or manual push; normal post-commit
    synchronization hook used.
31. **Exact commands:** BOOK_DATA_ADOPTION_V1_MANUAL_POWERSHELL.md provides offline
    suite; A/B and analyzers; 30/60-minute mixed runs; compact-result inspection.
32. **Outputs:** PREFIX.summary.json, PREFIX.analysis.json, PREFIX.report.md;
    raw capture separate as PREFIX.raw.jsonl. PREFIX.running marks unfinished work.
    Summary target <1 MB, retained check/timeline detail explicitly bounded;
    aggregate counters cover all observations/checks. Analyzer needs only summary.
33. **Return for review:** summary/analysis/report from A, B and C; retain raw
    locally. Analyzer cannot turn a mock, unaligned check or incomplete recovery
    into passing live evidence, and never changes production policy.
34. **Unresolved:** genuine two-symbol local/shared recovery, REST fidelity,
    performance, record throughput and operational defaults require user-run
    acceptance. No implementation blocker. If performance fails thresholds, next
    task is HOT-PATH PROFILING / SIMPLIFICATION v1; otherwise, after live acceptance,
    VALIDATED HISTORICAL REPLAY v1. No economic selection or replay execution now.

## Implementation files

Core/supervision:

- common/mexc_book_protocol.py
- market_data/market_files/book_integrity.py
- market_data/market_files/validated_mexc.py
- market_data/market_files/mexc_stream_supervisor.py
- market_data/market_files/mexc_client.py (gates only)
- market_data/market_files/market_state.py (gate only)
- research/mexc_book_patch.py (shared protocol delegation)

Recorder/gap helpers:

- replay/replay_files/raw_market_models.py
- replay/replay_files/raw_market_recorder.py
- replay/replay_files/validated_market_models.py
- replay/replay_files/validated_market_recorder.py
- replay/replay_files/market_data_gaps.py

User-run harness/analyzer:

- research/mexc_adoption_probe.py
- research/run_mexc_book_adoption_soak.py
- research/analyze_mexc_book_adoption_soak.py

Tests and documents:

- market_data/market_tests/test_book_adoption.py
- market_data/market_tests/test_mexc_scoped_recovery.py
- replay/replay_tests/test_validated_market_recorder.py
- research/research_tests/test_mexc_adoption_soak.py
- docs/BOOK_DATA_ADOPTION_V1_CONTRACT.md
- docs/BOOK_DATA_ADOPTION_V1_MANUAL_POWERSHELL.md
- docs/BOOK_DATA_ADOPTION_V1_RESULTS.md

## Source-specific details and interpretation limits

CCXT pinned 4.5.78 source SHA-256:

- MEXC: f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4
- async Exchange: a65c5c2fd4091a28317da3c7608af6731f6d60c8901a90f68405f6582875e49a
- WS Client: 338bba38c5f506be26dc68b056408147f7aa40e72c0cd800038e7edb020c9e5c

The real 100ms subscription ACK/spurious auxiliary key is observed but not used
for symbol ownership, validity or depth. An ACK replacing an ACTIVE symbol book
fails closed. Library updates require a new source review; mismatched pins refuse
the adapter.

REST analysis passively observes the actual adopted book. Six full anchors per
symbol stay in analysis RAM; native ranges are bounded. A separate scratch CCXT
book reconstructs only complete validated tail pushes. It never mutates the live
book or independently invents maintenance semantics. A reference must be bracketed
by native versions in the same lineage/transport. Prices touched by the straddling
next push are explained/excluded. Other mismatches remain unexplained. Quiet/no
bracket/changed-lineage/invalid reference is UNALIGNED and excluded from passing
fidelity evidence. At least one aligned fully comparable check per affected symbol
is required after each recovery.

REST comparison band is frozen per check at the authoritative REST midpoint,
Â±50 bps, with a Â±10 bps near-touch region; 1% relative quantity tolerance is
explicit. Both sides need eligible near levels after exclusions. This check band
is distinct from the schema-2 per-side touch recording band and from strategy
formulas. It can move between checks as prices move; it does not drift within one
comparison. Periodic, initial, first-after-recovery and stabilized checks are labeled.

Callback timing includes the native adopted callback and passive probe overhead;
loop lag runs independently. Ladder counts are sampled at ~1 second with initial/
final forced samples and maxima observed on pushes. Receiveâ†’update includes the
original cached native receive stamp. Sample-retention completeness is explicit.
Hard acceptance thresholds remain callback p95<=20 ms and loop p95<=100 ms.
Faultâ†’INVALID and recovery p50/p95 are descriptive, with no invented target.
All public HTTP attempts, 429/throttler errors, book reference/seed counts,
recovery attempts and breaker trips are reported.

Planned faults deliberately make raw footer complete=false: the public missing
interval cannot be rebuilt. That does not excuse recorder loss. Captures with
drops/rejections/writer failure are rejected for future replay. Unaligned checks
and UNKNOWN historical continuity never count as clean proof.

## Commits and gate history

- 6281a4d â€” frozen architecture/fault/recording contract.
- 4db3a40 â€” validated book semantics, validity gate, FAIL_STOP foundations.
- 0472424 â€” schema-2 bounded recorder and gap helpers.
- 0b48c24 â€” explicit relabeled-schema rejection; suite 1309/1309.
- c01b8b6 â€” scoped bounded recovery candidates; suite 1320/1320.
- Stage 4 commit: `feat(research): add manual MEXC adoption acceptance soak`;
  verified full suite 1333/1333 before commit. The exact hash is in the final handoff.

Process note: the initial stage-2 commit was created before its full-suite failure
was noticed (one legacy error-message assertion). The next corrective commit
restored strict compatibility and green validation; no test was weakened and no
history rewritten. Subsequent recovery/harness commits were gated after a green
full suite. Final code has 0 failing tests.
