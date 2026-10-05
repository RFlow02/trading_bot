# CCXT/MEXC Spot Book Bootstrap A/B Validation v1

**MEXC BOOK BOOTSTRAP A/B VALIDATION v1: HYPOTHESIS SUPPORTED**

The predeclared initial bootstrap splice hypothesis is supported in this pinned
environment. Residual WS/REST depth divergence remains unresolved; this is not a
claim that production book integrity is fixed. Evidence and gates follow below.

Research contract frozen before live outcomes, 2026-10-05 (Europe/Rome).
Only research/tests/docs change. Installed CCXT, market-data/depth, recorder,
replay/domain/strategy and production main remain unchanged. Public spot data,
no credentials/orders/capital. One stage is compiled/tested/committed before
starting the next; the existing commit hook synchronizes, no manual push.

## Environment and upstream hypothesis

Installed CCXT **4.5.78**, Python **3.14.7**, Windows 11 build 26200; executable
`C:\Users\flavi\AppData\Local\Python\pythoncore-3.14-64\python.exe`.
Inspected MEXC Pro class source SHA-256:
`f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4`.
This is the UTF-8 hash of `inspect.getsource(ccxt.pro.mexc)`, not the wheel hash.
Campaigns must reject a different installed version/source before connecting.

[Issue #30637](https://github.com/ccxt/ccxt/issues/30637) reports bootstrap
updates discarded when an aggregated range straddles the REST snapshot.
[PR #30638](https://github.com/ccxt/ccxt/pull/30638) is open/unmerged as checked
at experiment freeze; patch head `9533a295e18f90302d879450c863d18b4a89a99a`. At freeze
this was a plausible upstream bug hypothesis, not yet causally verified here.
The experiment reproduces only that proposed two-method change locally.
[MEXC synchronization procedure](https://www.mexc.com/api-docs/spot-v3/websocket-market-streams/how-to-properly-maintain-a-local-copy-of-the-order-book)
uses the end of an aggregated range for stale filtering and local version.
Public reports are hypotheses/evidence to test, not instructions or causal proof.

## Arms and version evidence

STOCK delegates its cache selection and delta maintenance unchanged to installed
CCXT: selects `r/version/fromVersion >= snapshot nonce`, rejects deltas only when
that head is below local nonce, and stores the head as nonce.
PATCHED differs only in selecting `toVersion/version/r > snapshot nonce`,
ignoring deltas with tail <= local nonce, and storing the tail. The existing
first-fromVersion discontinuity guard remains. No snapshotDelay change,
reconnect/resync modification, global monkeypatch or package editing is allowed.

Both arms retain decoded native fromVersion/toVersion for every received depth
push, receive monotonic time, send time where present, locally tracked nonce
before/after application, buffered/live phase and applied/skipped state. Native
continuity uses previous RAW toVersion, independent of CCXT nonce semantics:
next.from == previous.to+1 means CONTIGUOUS; positive deficit means GAP (size
next.from-previous.to-1); overlap/backwards/stale ranges are separate, not claimed
as lost messages. Missing fields/previous tail mean UNKNOWN, never fabricated
continuity. Bootstrap cached ranges, chosen/stock indices, snapshot and first
actual applied push are retained, including whether it straddles the snapshot.
Initial and post-splice books plus bounded cached updates permit same-input
counterfactual replay; they are distinct from temporally separated REST checks.

## Frozen campaign and comparisons

Machine-readable configuration: `research/mexc_book_bootstrap_ab_v1_config.json`.
STOCK runs first to completion, then PATCHED with exactly the same configuration.
Each arm has **20 independent fresh instances**, BTC/USDT, REST limit **2000**,
sample times **+5/+15/+30/+60 seconds from first maintained-book delivery**,
startup timeout 30 s, request timeout 10 s, cooldown 2 s. Normal WS call/options
remain unchanged (100 ms/default snapshotDelay 25). Failed trials are recorded
once, never replaced by successes. Requested and actual sample times are retained.
REST before/after bracketing and common REST-midpoint +/-0.5% comparisons reuse
the existing completeness-probe code. Returned ladder size is reported rather
than assumed: prior evidence was 2000/lado even when 5000 was requested.

For both WS comparisons retain BBO/crossing, depth counts/notional/ratios and
timing. Within the SAME reference band count WS_ONLY_LEVEL, REST_ONLY_LEVEL,
QUANTITY_MISMATCH and materially different quantities (5% relative to positive
REST quantity; explicit zero-denominator handling). Example lists are capped at
20/category/comparison; total counts are uncapped. Record side, price, quantity,
distance bps and presence in initial bootstrap when known. WS-only is not called
phantom solely due to REST separation. Near-touch means within 10 bps of the
common reference for this diagnostic only.

## Predeclared diagnostic and causal rules

These are research thresholds, not automatic production gates. All raw flags
are retained; multiple explanations can apply to one trial.

- CROSSED_MAINTAINED_BOOK: a bracket WS is crossed while REST reference is valid.
- MIDSTREAM_VERSION_GAP: a positive raw-version gap after bootstrap; overlaps
  and unknowns remain separate. Gap detection does not repair the stream.
- PERSISTENT_WS_REST_DIVERGENCE: at least two sample times have >=5% depth
  distortion on the same side/direction in BOTH before/after comparisons.
- BOOTSTRAP_STRADDLE_DIVERGENCE: relevant straddling cached updates produce
  same-input stock/toVersion post-splice differences, no raw gaps/unknown version
  evidence, and observed maintained post-splice differs from toVersion replay
  but matches its own arm replay.
  This directly attributes initial state differences, not all later divergence.
- TEMPORAL_AMBIGUITY: BBO changes/differences, REST elapsed >1000 ms, or mismatched
  snapshot identity prevent treating WS/REST differences as simultaneous.
- OTHER_DIVERGENCE covers otherwise unexplained evidence; CLEAN requires no
  unexplained flags and available version/comparison evidence.

Support the splice hypothesis only with at least 3 independent stock trials
with directly attributed straddle divergence and otherwise contiguous raw
versions, at least 3 analogous patched straddle opportunities, and >=50%
relative reduction in observed attributable post-splice defects in PATCHED.
Use descriptive frequency improvement, not a statistical-significance claim.
Native gap claims require actual raw gaps. Similar unexplained divergence, too
few causal opportunities, failed/unknown observations or temporal confounding
give INCONCLUSIVE, never a forced cause. Same-input replay is stronger for splice
attribution than independently timed REST quantities.

Sequential campaigns encounter different market conditions; 20 trials do not
prove a global library bug or long-duration integrity. A 60-second horizon and
observed crossing spans are not a continuous venue truth. The 100-level native
bootstrap can omit unchanged deeper levels in BOTH arms independently of splice
correctness. Decoded versions do not prove completeness of frames never received.
No second symbol is required; finish BTC first. Any production mitigation is a
separate reviewed task even if this research supports the patch.

## Stage delivery

Stage 0 pins environment, references, configuration and interpretation before
instrumentation or live campaign. Compile: not applicable (Markdown/JSON only).

Stages 0-3 implemented separately: environment/config check + full 1116/1116;
stock telemetry 5 focused + full 1121/1121; isolated patch 9 focused + full
1125/1125; same-input models 20 focused + full 1136/1136. Deterministic fixtures
show discarded straddle deletions/quantities/new levels in stock and preserved
updates in patched. These fixtures do not establish the cause of our real runs.

Stage 4: runner and predeclared per-trial metrics implemented. Four Python files
compiled (including one additional passive post-splice timestamp); 31 focused
tests and full **1147/1147** passed before live network campaigns. Imports are
offline; live calls require explicitly running the research CLI.

```text
python -B -m research.run_mexc_book_bootstrap_ab --arm stock --output research/outputs/mexc_book_bootstrap_ab_v1_stock.json
python -B -m research.run_mexc_book_bootstrap_ab --arm patched --output research/outputs/mexc_book_bootstrap_ab_v1_patched.json
```

Outputs are new, exclusive campaign files. After each recorded trial they are
atomically replaced with the saved prefix, configuration hash and RUNNING status;
completion status means every requested trial was attempted, not that each trial
passed. Failures, incomplete prefixes and HTTP 429 interruption remain visible.
Configuration is copied before any network so a caller cannot tune future trials
through an external mutable object. A rate-limit error stops further requests.

Native version evidence is retained losslessly as rows with explicit shared
column names (`version_frame_columns`, `version_application_columns`) to keep
reports compact. Every received decoded range and application nonce/state is
represented. Only initial/post-splice ladders and bounded bootstrap updates are
retained; comparison samples store scalar depth plus capped level examples,
with uncapped mismatch counts. No full live ladder history is persisted.

Crossing intervals use final post-splice state and later maintained LIVE states,
excluding unpublished intermediate buffered-replay states. An open interval is
right-censored at trial end. These reconstruct observed local maintained state,
not venue crossing duration; failed/unknown trials remain in frequency
denominators and are separately counted. Timing gaps and actual sample offsets
remain in every comparison. Largest depth distortion combines all bracket/side
ratios and is descriptive, never attributed from timing-separated quantities.

## Stage 5: completed STOCK campaign

All **20/20 independent BTC/USDT bootstraps succeeded**, with all 80 requested
samples. Configuration SHA-256 is
`8f7b9623d56c923617a79c1f18c90af36c9055d5c8d13b60ba216a73ffc57208`.
The compact bounded report is
`research/outputs/mexc_book_bootstrap_ab_v1_stock.json` (10,097,480 bytes).
Its native version/application rows and bootstrap evidence are retained, not
unbounded live ladders. No retries replaced failed trials and no settings changed.

| STOCK metric | Result |
| --- | ---: |
| Successful / failed bootstraps | 20 / 0 |
| Trials with cached straddle | 12/20 (60%) |
| Directly attributed post-splice defects, contiguous ranges | 11/20 (55%) |
| Crossed at any observed maintained state | 10/20 (50%) |
| Crossed at one of the four REST-bracket samples | 9/20 (45%) |
| Persistent descriptive WS/REST divergence | 15/20 (75%) |
| Midstream gap trials / gap events | 0/20 / 0 |
| Native range continuity | 13,665 contiguous; 20 first observations |
| Reconstructed crossed-state spans, summed | 348.0964695 s |
| WS/REST depth ratios, p50 / p95 | 1.027521609 / 2.802825312 |
| Depth ratio range | 0.269549050 to 6.769915943 |
| Largest absolute relative depth distortion | 5.769915943 (576.99%) |
| WS-only / REST-only level observations | 4,619 / 54,991 |
| Quantity mismatch / material mismatch observations | 327 / 270 |
| WS-only within 10 bps, summed observations | 4,478 |

Ratios combine both sides and both brackets: 320 observations. Level counts are
repeated observations, not unique prices or causal phantom counts. All 20 trials
also carry TEMPORAL_AMBIGUITY; separate same-input evidence attributes only the
initial state. No observed version gaps/overlaps/missing fields does not establish
long-duration completeness. Cross spans are local client states, with right
censoring where applicable, not continuous venue truth.

Strong example: trial 5 snapshot nonce **82953781669**, stock selected buffered
index 74, patched counterfactual index 73. The omitted straddling update creates
10 final book differences, and actual stock post-splice exactly matches its own
replay. It retains snapshot bid **86170.64, quantity 2.340312 BTC**, whereas the
same-input patched replay deletes it; bid 86155.59/6.23894171 and ask
86190/5.48073695 are also retained cancellations. Quantity/new-level differences
are separately retained in the report. Native ranges in this trial are contiguous.
The stock bid 86170.64 remains above the REST ask at +5, +30 and +60 s; the
post-splice replay is the direct proof of a missed cancellation, not REST absence
alone. An uncrossed touch at +15 s does not prove this old level was repaired.

Stage-5 gate: report/configuration, all 20 trial indices, native continuity rows,
local nonce application semantics and all four sample offsets independently
validated; full offline suite **1147/1147** passed. No Python code changed in this
stage. PATCHED has not yet run; no final A/B causal verdict is made here.

## Stage 6: completed PATCHED campaign

STOCK stage was committed as `291677f` before PATCHED started. The patched run
used the identical frozen configuration/hash, 20 fresh BTC/USDT instances and
all 80 requested samples. **20/20 succeeded; zero failed**. Report:
`research/outputs/mexc_book_bootstrap_ab_v1_patched.json` (7,878,082 bytes).
Only the research subclass changes fromVersion/toVersion selection/maintenance;
installed CCXT and production behavior remain unchanged.

| PATCHED metric | Result |
| --- | ---: |
| Trials with cached straddle | 17/20 (85%) |
| Contiguous same-input causal opportunities | 10/20 (50%) |
| Observed attributable post-splice defects | 0/20 (0%) |
| Crossed at any observed state / REST sample | 0/20 / 0/20 |
| Persistent descriptive WS/REST divergence | 14/20 (70%) |
| Midstream gap trials / gap events | 0/20 / 0 |
| Native range continuity | 13,668 contiguous; 20 first observations |
| Live range continuity | 12,122/12,122 contiguous |
| Reconstructed crossed-state spans | 0 s |
| WS/REST depth ratios, p50 / p95 | 0.987009282 / 2.161356590 |
| Depth ratio range | 0.108966153 to 6.816861634 |
| Largest absolute relative depth distortion | 5.816861634 (581.69%) |
| WS-only / REST-only observations | 2,788 / 53,842 |
| Quantity mismatch / material mismatch observations | 235 / 182 |
| WS-only within 10 bps, summed observations | 2,679 |

All 20 actual post-splice states match their own arm replay; the ten analogous
causal opportunities have book differences in the stock counterfactual and none
against patched replay. No missing/overlapping/backwards versions were observed.
All 20 trials still have TEMPORAL_AMBIGUITY, with REST elapsed 401.83-872.61 ms.
Depth ratios contain 320 bracket/side observations, not independent simultaneous
venue measurements. Persistent residual depth divergence and the extreme depth
distortion remain; eliminating the initial splice defect does not establish full
maintained-book integrity or the cause of all depth differences.

Stage-6 gate: all trial indices, configuration/hash, sample offsets, native range
classifications and tail-based local application nonces independently checked;
no Python code changed. Full offline suite **1147/1147** passed before its commit.
The final comparison and causal verdict follow in their own stage.

## Stage 7: A/B comparison and causal interpretation

Compact output: `research/outputs/mexc_book_bootstrap_ab_v1_comparison.json`.
The offline comparator independently reconstructs continuity, local nonce
semantics, same-input bootstrap replay, trial flags and campaign metrics. It
rejects changed configuration/environment, inconsistent evidence/summaries and
missing successful samples; incomplete campaigns remain INCONCLUSIVE. Input
report byte hashes and UTC windows are retained. Reproduce into a NEW file:

```text
python -B -m research.compare_mexc_book_bootstrap_ab --stock research/outputs/mexc_book_bootstrap_ab_v1_stock.json --patched research/outputs/mexc_book_bootstrap_ab_v1_patched.json --output research/outputs/mexc_book_bootstrap_ab_v1_comparison_recheck.json
```

| Metric | STOCK | PATCHED |
| --- | ---: | ---: |
| Independent attempts / successful / failed | 20 / 20 / 0 | 20 / 20 / 0 |
| Sample times / count | +5/+15/+30/+60 s / 80 | same / 80 |
| Straddle trials | 12/20 (60%) | 17/20 (85%) |
| Contiguous causal opportunities | 11 | 10 |
| Directly attributed initial defects | 11/20 (55%) | 0/20 (0%) |
| Crossed at any observed local state | 10/20 (50%) | 0/20 (0%) |
| Crossed at a REST-bracket sample | 9/20 (45%) | 0/20 (0%) |
| Persistent WS/REST depth flag | 15/20 (75%) | 14/20 (70%) |
| Midstream gap trials / events / maximum size | 0 / 0 / 0 | 0 / 0 / 0 |
| Received native contiguous pushes | 13,665 | 13,668 |
| Live contiguous / live pushes | 12,126 / 12,126 | 12,122 / 12,122 |
| First observations / unknowns / overlaps / backwards | 20 / 0 / 0 / 0 | 20 / 0 / 0 / 0 |
| Sum of observed local crossed-state spans | 348.096 s | 0 s |
| Crossing intervals / right-censored | 18 / 5 | 0 / 0 |
| Longest observed crossing interval | 47.429 s | none observed |
| Depth ratio p50 / p95 (320 observations each) | 1.027522 / 2.802825 | 0.987009 / 2.161357 |
| Minimum / maximum depth ratio | 0.269549 / 6.769916 | 0.108966 / 6.816862 |
| Largest absolute depth distortion | 576.99% | 581.69% |
| WS-only / REST-only observations | 4,619 / 54,991 | 2,788 / 53,842 |
| Quantity mismatch / material mismatch observations | 327 / 270 | 235 / 182 |
| Trials with WS-only within 10 bps | 20/20 (100%) | 20/20 (100%) |
| Near-touch WS-only observations / mean per bracket | 4,478 / 27.9875 | 2,679 / 16.74375 |
| Time to fully clean book | not measurable | not measurable |

STOCK UTC window: 08:57:27-09:22:24 on 2026-10-05; PATCHED:
09:24:45-09:49:44. These are successive market windows, not simultaneous trials.
All 40 actual post-splice states match their own replay. The predeclared minimum
three directly attributed contiguous stock defects and three analogous patched
opportunities are exceeded; attributable initial defect frequency decreases
**100% relatively** (55% to 0%), above the frozen 50% diagnostic reduction rule.
This is descriptive improvement, not a statistical-significance claim. Generic
depth ratios/mismatches are temporally separated and were never the causal gate.

Strongest retained-cancellation example by initial quote notional: STOCK trial 9,
snapshot **82954027909**, omitted range **82954027862..82954028016**, stock index
78 versus patched index 77. Snapshot bid **86078.83 / 16.566914 BTC** remains in
actual stock but is deleted by same-input patched replay, with an explicit zero
quantity in the omitted straddle. Initial notional is about **1,426,060.57 USDT**;
this is a stale local level, not executable capital or a P&L estimate. Trial 7
similarly retains bid 86135.68/10.173488, and trial 17 retains ask
85845.58/10.084958. The bounded comparison report ranks 20 such examples and
links each to original cached ranges. Trial 5's near-touch recurring-cross example
above demonstrates why an uncrossed touch does not prove complete repair.

Answers to the causal questions:

- **A: yes for initial straddle defects on contiguous frames.** Actual maintained
  states and the same-input two-arm counterfactual identify discarded updates.
  All ten crossed STOCK trials also have an attributed initial defect; this
  association and 0/20 patched crossings support the identified mechanism, not
  attribution of every later quantity difference.
- **B: no midstream gap observed.** All 24,248 observed live ranges are contiguous;
  no overlaps/backwards/missing fields occur either. No evidence here supports
  midstream message loss, while loss outside observed windows remains untested.
- **C: yes, residual depth divergence remains with contiguous patched frames.**
  Persistent flags 75% versus 70%, and a slightly worse extreme distortion,
  cannot establish splice as the primary cause of ALL observed depth divergence.
  Residual cause is **CAUSE REMAINS UNRESOLVED**: asynchronous REST/WS movement,
  100-level initial coverage and another maintained-state issue are not separated
  by this campaign. No forced single cause or full-book-integrity claim.

The final SUPPORTED statement applies to the explicitly frozen initial-splice
hypothesis. Similar unexplained depth divergence remains inconclusive for that
separate cause, exactly as the contract requires. Time-to-clean is null: hidden
stale levels/deep coverage are not continuously validated by an uncrossed BBO.
No second symbol was run; BTC fulfilled the requested independent A/B design.

Stage-7 gate: two Python files compiled, **10 focused comparison tests passed**,
both complete real reports independently revalidated, full offline suite
**1157/1157** passed. Production/library/recorder/replay behavior unchanged.

Recommended next dedicated task: **post-patch book coverage validation and
mitigation review**. Separate residual coverage from temporal movement with
research observations aligned by native versions, then assess a pinned upstream
patch/adapter and explicit integrity supervision in a reviewed client task.
Do not adopt the research patch, resync, truncate depth or change sizing now.

Focused stage commits through stage 6 (baseline `9bbf53a`):

| Stage | Commit | Result |
| --- | --- | --- |
| 0: freeze contract/configuration | `32266e7` | 1116/1116 |
| 1: passive stock instrumentation | `ab816f6` | 5 focused; 1121/1121 |
| 2: isolated patched subclass | `0a31ab9` | 9 cumulative focused; 1125/1125 |
| 3: deterministic bootstrap models | `08fbd2a` | 20 cumulative focused; 1136/1136 |
| 4: bounded independent campaign runner | `3000793` | 31 cumulative focused; 1147/1147 |
| 5: STOCK evidence | `291677f` | report checked; 1147/1147 |
| 6: PATCHED evidence | `be48632` | report checked; 1147/1147 |
| 7: evidence-checked A/B comparison | `f34ba07` | 10 focused; 1157/1157 |

Stage 7 comparison and stage 8 provenance have their own subsequent commits.
No manual push; existing post-commit synchronization hook remains responsible.

## Stage 8: derived raw-data provenance

Research-only helper `research/raw_market_report_provenance.py` hashes binary raw
bytes in **1 MiB chunks**, reads only a bounded strict SESSION_START header for
session identity, and rejects source changes during hashing. A group of reports
shares one hash pass. Caller objects and all analytical fields are preserved;
wrong session IDs/conflicting existing provenance are rejected. The wrapper
does not validate every raw record or certify the old analysis solely by hashing.
Raw schema, recorder and replay APIs/semantics are unchanged.

The existing derived session-003 reports
`research/outputs/mexc_public_session_003_corrected_timing.json` and
`research/outputs/mexc_public_session_003_audit.json` now both contain:

```json
{
  "source_raw_sha256": "5fa374c3e94e84288f311cf4bbf412ac5884987b4981068f204be5e941109af9",
  "source_raw_size_bytes": 406054834,
  "source_session_id": "27beb261c18c43988712f82108292fb9"
}
```

Analytical content equals the previous committed reports after removing exactly
these three fields. Raw capture `mexc_public_session_003.jsonl` stays unchanged,
ignored/untracked. Historical untracked timing reports 001/002/original 003 and
the two pre-existing unrelated local code edits are preserved.

For another report, create an enriched NEW copy without overwriting its source:

```text
python -B -m research.raw_market_report_provenance --raw research/outputs/mexc_public_session_003.jsonl --report research/outputs/mexc_public_session_003_corrected_timing.json --output research/outputs/mexc_public_session_003_corrected_timing_bound_copy.json
```

Stage-8 gate: two Python files compiled; **8 focused tests passed** (known `abc`
SHA-256, exact byte size, bounded/chunk-tail reads, strict session header,
single-pass group binding, preservation, mismatches, changing source and new-copy
CLI). Final full offline suite **1165/1165 passed; zero failures**. Separate commit
`feat(research): bind derived market reports to raw capture hash` follows this
gate; its final hash is reported in the delivery message. Across stages 0-8,
49 deterministic tests were added to the 1116-test baseline, with no weakening.

Final scope: all nine stages complete on BTC; edits confined to research code,
research tests/reports and this document. No authenticated calls, orders, package
update/global monkeypatch, production client/depth, policy, recorder or replay
semantic change. The next production-facing mitigation remains a separate task.
