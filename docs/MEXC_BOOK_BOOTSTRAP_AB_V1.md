# CCXT/MEXC Spot Book Bootstrap A/B Validation v1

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
today; patch head `9533a295e18f90302d879450c863d18b4a89a99a`. This is a plausible
upstream bug hypothesis, not yet causally verified in this repository.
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
