# MEXC book data adoption v1 — acceptance frozen

BOOK DATA MITIGATION / ADOPTION v1:
LIVE ACCEPTED FOR RESEARCH / REPLAY

Production/default behavior remains **FAIL_STOP** for both local book and shared
transport faults. Automatic recovery remains an explicit research/runtime opt-in:
SYMBOL_INVALIDATE_RESEED for a local book fault on a healthy connection;
SHARED_EXCHANGE_RESEED for a transport fault. Failed/exhausted recovery → FAIL_STOP.
Acceptance does not automatically promote either policy to production defaults.

Frozen 2026-10-05 from the user-run campaign. Starting implementation HEAD for
this finalization: cc3f9cf7d8ebd49a492e53ea22535ff3ecf87823. Verified offline baseline:
1333/1333, 19.916 s. No new live campaign or capture was run during finalization.

## Verified evidence

BTC/USDT + PYTH/USDT, CCXT 4.5.78, schema 2; 100 bps per-side touch recording band,
5000-level per-side rejection guard. PYTH was an activity/architecture probe,
not an economic pair-selection recommendation.

The original compact summary/analysis/report files are preserved byte-for-byte
under research/outputs/adoption_v1/phase_a, phase_b and phase_c. Original analysis
source-summary hashes match. Recomputing the existing analyzer in memory gives
PASS_RECORDED_CRITERIA_REVIEW_REQUIRED for all three, without failures or insufficient
evidence. The human task authorizes freezing the research/replay acceptance.
Raw footers were inspected without reading/replaying entire captures: schema 2,
zero drops/rejections/writer failures; actual raw byte sizes match the summaries.

| Campaign | Scope proved | Planned recoveries | Aligned REST checks | Callback p95 | Loop lag p95 |
| --- | --- | --- | --- | --- | --- |
| A, 15 min | Local isolation; BTC lineage 1→3, PYTH unchanged at 1 | 2/2 | 19/20 | 3.481 ms | 13.652 ms |
| B, 15 min | Genuine writer transport.abort(); both symbols/channels invalidated; both lineages 1→3 | 2/2 | 21/24 | 3.771 ms | 13.109 ms |
| C, 30 min | Mixed local/shared faults, both scopes CHECKED, mixed_30min_coverage=true; BTC 1→6, PYTH 1→3 | 5/5 | 39/44 | 3.265 ms | 12.909 ms |

Unaligned checks (1/3/5 respectively) are excluded from clean fidelity evidence.
All aligned near-touch checks had zero unexplained failures; structural failures,
known gaps while ACTIVE, exposed invalid depth and exposed stale lineage were zero.
Recorder was healthy with zero drops/rejections/writer failures in A/B/C; maximum
backlog was 44/12/28 of 10000. Breaker trips were zero; recovery attempts were bounded
in these tested scenarios. Recovery durations include imposed holds and are
descriptive, not an optimized latency promise.

Summary files and SHA-256:

- phase_a/adoption_phase_a_20261005_211513.summary.json:
  b98149590ccfb13e9ab50586ad044e26fa51a78f6abba6db09b71ec26c6f240a
- phase_b/adoption_phase_b_20261005_211513.summary.json:
  20c78c5def49fcd663795ca78475a2d9d278c3a52fd4cc2f7d1d55dd84234ec4
- phase_c/adoption_soak_30m_20261005_211513.summary.json:
  46d00acad937ba57321e9579248ea06fed6fb77dc15bf08b5ffe54d916ee5dac

The adjacent .analysis.json and .report.md are the original analyzer artifacts.
Historical paths inside summaries still name their original output prefixes;
current evidence locations are the phase folders above. They were not rewritten.
The separate probe_pyth_2min result is preserved locally and is not part of A/B/C
acceptance. Raw files (257792565/255748380/516036283 bytes) stay local and ignored;
compact evidence remains trackable. No giant raw JSONL is committed.

Scoped .gitattributes rules disable line-ending normalization only for the A/B/C
compact artifacts, preserving their original bytes and SHA-256 across checkouts.

## What was proved

- Local book fault isolation on a healthy shared transport, preserving the other
  book lineage; local injected faults are explicitly synthetic supervisor events.
- Connection-scoped transport invalidation across ticker/trades/depth and both
  symbols, using actual transport.abort(), followed by fresh authoritative lineages.
- REST fidelity within version-aligned, comparable checks after recovery.
- Fail-closed invalid data handling and integrity gate completion before ACTIVE.
- Bounded schema-2 recording under tested traffic, with explicit gap semantics.
- Callback p95<=20 ms and event-loop lag p95<=100 ms under the tested load.
- Bounded recovery attempts in tested scenarios; failure/exhaustion behavior is
  also covered deterministically offline.

## What was not proved

- Native MEXC gap occurrence/detection during a natural live incident beyond
  existing deterministic coverage; local live faults were supervisor injections.
- Server-side close behavior under all conditions; transport.abort() is one scenario.
- Network outage during recovery.
- Multi-hour / 24-hour behavior or memory growth over very long sessions.
- Scale beyond the two tested symbols or subscription limits per connection.
- Economic profitability or suitability of PYTH for trading.

## Capture and replay contract

One Exchange/spot Client is shared across subscribed symbols. Maintained books
use authoritative REST bootstrap limit=2000 and reviewed toVersion/continuity
semantics. Only ACTIVE books pass the market-data gate; freshness reuses existing
receive-age checks. The recorder directly copies the configured band, rejects a
whole record on cap exceedance, and never caps the maintained ladder for storage.

DATA_INVALID_GAP covers all channels on transport failure, or only depth on a
local book fault. DATA_VALID is emitted after the authoritative integrity gate.
The campaign raw footers intentionally have complete=false because missing data
cannot be reconstructed. This is distinct from recorder loss: future replay must
skip explicit invalid intervals and reject captures with recorder loss. Acceptance
does not claim that outage trades can be recovered or that replay has been executed.

Normal collection uses research.run_mexc_validated_capture, reusing the existing
ValidatedMexc / MexcStreamSupervisor / ValidatedMarketRecorder. No injected faults,
periodic fidelity checks or artificial holds. Default remains FAIL_STOP; schema-2
source/version/patch/band/policy/lineage metadata remain recorded. See the capture
module's --help and docs/MEXC_VALIDATED_CAPTURE_V1.md for manual commands.

Quote Engine, selection/ranking formulas, sizing and production defaults are
unchanged. No recovery optimization, CCXT cleanup, broad refactor or manual push.
