# MEXC long-horizon deep book integrity + forced reconnect v1

RESEARCH ONLY. No production/installed library/recorder/replay changes, credentials,
orders or capital. Baseline verified locally: `073a6e4`, 1226/1226 offline tests,
CCXT 4.5.78, Python 3.14.7, Windows 11. Existing two modified files and three
untracked timing reports are preserved. Machine config and source audit are saved
under research; MEXC, base Exchange, WS Client and aiohttp WS source are separately pinned.

## Source audit: facts versus runtime hypotheses

1. `Client.on_error/on_close` rejects watcher futures and calls Exchange callbacks.
   Exchange callbacks remove the failed client from `exchange.clients` and do not
   delete `exchange.orderbooks`. Ordinary client loss does not invalidate a book.
2. The maintained symbol book and its `.cache` belong to the Exchange. Old object,
   nonce and price/quantity levels can survive transport replacement.
3. `watch()` creates/connects a new Client when the old one was removed. Consumer
   must call watch again; there is no autonomous restart of the user watcher.
4. MEXC `handle_order_book` invokes `load_order_book` only for a null nonce when
   cache length reaches snapshotDelay=25. A surviving non-null nonce skips REST
   and skips snapshotDelay. Transport reconnect therefore does not imply reseed.
5. Stock live delta application has a backwards filter, no strict adjacency
   check. The validated research toVersion helper also does not repair gaps.
6. `Client.on_close` normally rejects NetworkError; `on_error` rejects the actual
   error. aiohttp can return ERROR/CLOSED on transport abort; actual watcher type
   must be observed. `Client.close()` cancels futures and is excluded as injection.
7. Explicit `un_watch_order_book` cleanup deletes symbol book; not used in NATURAL.
   Bootstrap failure replaces it with an empty book and rejects the watcher.
8. Production `depth_loop` has no watch-error catch: failure terminates its task;
   supervisor detects failure. The requested NATURAL arm is a research consumer
   that catches the injected error and resumes watch on the SAME Exchange.
9. Source ACK handler splits `msg` on '@' and reads index 2. For the aggregated
   topic index 2 is '100ms'; `safe_symbol` may therefore create that key. This is
   a source-derived candidate defect, not runtime evidence. Log full decoded ACK
   payload, exact msg/topic, chosen key, all key/object/nonce maps before/after.
10. Runtime must confirm client replacement, surviving book/nonce, reseed count,
    first post-outage range, gaps and external state. No causal repair in NATURAL.

## Frozen lifecycle and fidelity contract

- NATURAL: 3 fresh independent trials, 900 s from initial published deep seed.
  Faults around 300 s / 600 s, minimum consumer holds 2 s / 15 s. Abort the actual
  aiohttp writer transport. Record all identities/request/error/remove/resume/
  connected/first-push times. No synthetic watcher rejection or Client.close.
- After expected watcher failure, one natural resume attempt on same Exchange.
  Unexpected error, cancellation, timeout or failed resume stays failed; no
  retry-until-success or replacement trial. Each injected hold is explicit and
  does not claim to reproduce a physical WAN outage for its exact duration.
- Transport generation and book lineage are independent. Actual object creation/
  replacement/invalidation or authoritative snapshot starts a book boundary;
  transport replacement alone never resets raw previous toVersion. A surviving
  book's post-outage jump is GAP, with true missing version count.
- Validate full maintained ladder/nonce on every applied push, retain scalar
  structural rows and crossed intervals. Do not store full ladders continuously.
- REST cadence: 10/120/240/360/480/720/840 s, plus 5 s before each fault, first
  post-reconnect push and 10 s after it. Frozen initial-trial M0 ±0.5% price band
  persists through reseeds; REST frontier and <=10 bps comparability are identical
  to coverage v1. Initial seed is construction, not an independent REST check.
- Reuse validated toVersion application and coverage-v1 bracketing/comparison.
  Keep six in-memory actual-state anchors at 1 Hz plus bounded decoded journal.
  Choose an anchor preceding the REST request; replay complete received pushes
  only. First-post-reconnect checks can anchor at that observed post-gap state.
  Such an anchor is not a new authoritative seed and never clears lineage gaps.
  A local temporal bracket can be valid AFTER an earlier gap: its reconstructed
  stale actual content remains testable against REST. Gaps within the actual
  bracket, missing fields or no NEXT by response+2 s yield UNALIGNED. No fake
  intermediate aggregated-push states. Exact-boundary NEXT touches do not excuse
  errors; straddle-touched prices are excluded from all fidelity denominators.
- PRE_STATE and full reference snapshots are transient. Persist hashes, nonce,
  timings, metrics, bounded differences and stale provenance; pre-outage ±0.5%
  state and near-touch map are retained for causal missed-delete/update evidence.
- Classify preexisting identical WS_ONLY levels absent in REST as stale-survival
  candidates only with pre-disconnect state and post-reconnect touch provenance.
  REST_ONLY absent before outage is blackout-appearance candidate, not proof of
  exact creation time. Quantity changes/deletions are separate from presence.

## Smoke, acceptance, optional Arm B

One excluded smoke: 120 s, one 45 s fault/2 s hold, normal references 10/30/90 s,
same targeted pre/first-post/stabilized checks. Must observe real watcher failure,
new client, coherent book lineage, one resume, valid external comparisons, cleanup,
no 429/runaway subscription/reconnect or local event loss. Natural book defects
are causal observations, not harness breakage. Broken injection/runner/measurement
stops the long campaign. Healthy timing: lag p95<=100/max<=500 ms, callback
p95<=20/max<=100 ms, projected 3-instance CPU <=70% of one core. Then freeze
concurrency 3; otherwise 1. Evidence concurrency never changes mid-campaign.

PASS requires all 3 completed/interpretable NATURAL trials, both outages observed
and resumed, no lineage gap/unknown/overlap/backwards anomaly, crossed state,
rollback/duplicate/silent replacement, stale contamination or unexplained near
touch. Each must have aligned comparable pre-outage and post-each-outage references
and >=2 normal references. Repeated presence/material error = nonzero at >=2
independent checkpoints in a lineage, material quantity threshold >5%. Any such
repeat prevents PASS. Three trials do not establish universal hour/day integrity.

LONG-RUN defect requires material/repeated integrity failure BEFORE the first
forced outage, never contamination before outage 2 caused by outage 1. RECONNECT
defect requires clean pre-first-outage integrity, surviving-book gap/stale/lifecycle
failure plus post-outage unexplained REST error. Otherwise MIXED / INCONCLUSIVE.
Report the exact pinned campaign and do not claim production integrity.

Only after NATURAL completes, run Arm B if surviving-book gap/no-reseed/stale
contamination/persistent REST error/lifecycle defect is observed. Exactly 2 fresh
900 s trials, same two faults/holds, replace with a fresh patched deep Exchange
after injected failure. Label RESEARCH MITIGATION CANDIDATE. No production adoption.
Arm B clean = both completed, correct fresh authoritative reseeds, no within-lineage
gap/structure/near-touch/repeated fidelity errors and valid pre/post comparisons.

Code stage gates: compile + focused tests + full offline suite + one focused
commit before continuing. No manual push; repository sync hook only.

## Stage 1 and excluded Stage 2 smoke

Stage 1 implementation commit `47c165c2a229876d2d46566bd633c779c0cf1f2f`.
Compiled 5 Python files; **37/37** dedicated lifecycle/consumer tests and full
**1263/1263** offline tests. Tests use an explicitly simulated transport; only
the separate smoke uses actual aiohttp TCP/TLS transport abort.

Smoke UTC: 2026-10-05T16:09:48.606078+00:00 → 2026-10-05T16:12:00.789119+00:00.
Core 120.001827 s; evidence included **false**.
Harness ready: **True**.
Actual watcher errors: [{"exception_type": "NetworkError", "exception_text": "Connection closed by remote server, closing code 1006", "monotonic_ns": 18900635144700, "exchange_runtime_id": "fe40735b607e4baf89a158a2157bb894", "injected": true}].
Transport generations / book lineages: 2 /
1; within-lineage gaps: 1;
maximum gap 4789; reseeds after reconnect:
0; NO_RESEED_OBSERVED: 1.
Unexpected ACK keys: ['100ms']. Exact payload/key/object
maps and stale-state evidence remain in the excluded smoke report.

Timing health: loop p95/max 13.4408/
77.9292 ms; callback p95/max
3.5862/62.6689 ms;
single-instance CPU 3.4985% of one core.
All harness/timing decisions are in the report. Causal book defects do not mean
the measurement harness is broken; do not repair NATURAL while observing them.

Freeze main concurrency **3**, conditional Arm B concurrency
**2**, stagger 1 s. No evidence trial started before freeze.
Ten relevant research source files are pinned by actual file-byte SHA-256.
Configuration SHA-256: `290ebef1b7ba5537f80c53a8ff3c6b0c8eeabb5e8ee510e287787094a0399df2`.
