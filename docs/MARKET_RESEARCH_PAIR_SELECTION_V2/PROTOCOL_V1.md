# Market Research & Pair Selection V2 — frozen protocol 1

Date: 2026-10-18. Implementation base: `d76e24e` (remote master verified before work).
Audit reference: `1069dd2`; reference only, not cherry-picked. All work is offline.
This document must be committed before operational source changes. Subsequent results
do not change its criteria; any amendment is a separately versioned protocol.

## Demonstrated mechanisms and unproven claims

The pinned CCXT 4.5.78 handler requests the snapshot when **the pre-append cache
length equals 25**, i.e. on the 26th depth callback, not exactly after the 25th.
ValidatedMexc still requests 2,000 levels, validates cache compatibility and needs
two admissible post-seed pushes before ACTIVE. The V1 readiness requires a trade.
The runner has an unused recorder integration point. V1 samples discard the fresh
ticker along with an unusable depth. Discovery already has an exact venue-tag veto.

The audit's inference that quiet ACTIVE books are necessarily valid is unproven.
ACTIVE is a state, not freshness. Even a later contiguous nonce does not by itself
prove the complete economic book in a bounded recording was unchanged. No
retrospective extension of validity will be implemented in this protocol.
The reported 500/200 ms campaigns are different periods, not a paired experiment.
Full wire replay, heartbeat scheduling and queue position are not identifiable
from schema-2 watch-return records alone.

## Preserved contracts

All OFF paths, seven V1 gates, thresholds, reason strings, V1 profiles, ranking,
sampling default 500 ms, markout lag 250 ms, strict pre-trade entry-mid alignment,
BookSupervisor continuity, FAIL_STOP, source pins and snapshot depth remain intact.
No edits to Quote Engine, OMS, Risk, Health, Recovery, Accounting, orchestrator,
instrument qualifications or E3B-4. No trading, Paper or live acquisition.
Legacy and Balanced defaults must have identical semantic results OFF.
Historical evidence must remain byte-identical. Extended datasets stay external.

## Milestones and new contracts

M0: freeze protocol, baseline FULL and adversarial expected results.

M1: Research-only bootstrap observability and capability readiness. A separate
Research adapter may observe callback/cache/REST/transition timings, with bounded
loss reporting and no new authorization. An optional FIRST_DELTA experiment may
schedule the **same** authoritative seed after the first cached delta, with a
single-flight guard, original compatibility/nonce checks and no silent retry.
Do not change snapshotDelay. Qualify only deterministic correctness and scenario
latency; no claim of live improvement. If this cannot meet the protocol, deliver
observability alone and mark bootstrap acceleration NOT_QUALIFIED.
Commit bootstrap and readiness separately.

Capabilities are Research only. BOOK_READY requires ACTIVE, positive finite depth,
present source timestamp and receive age within the unchanged depth limit.
TICKER_READY requires positive noncrossed finite quotes, valid quantities and
source timestamp, receive age within the unchanged ticker limit. TRADE_READY
requires an actual timestamped trade with nonfuture receive age within the existing
flow age limit. MARKOUT_READY is a *channel capability*: valid ticker and actual
trade, not proof of a matched horizon. A valid markout additionally requires the
existing causal entry-mid and first mid at/after target, within 250 ms.
Quotes/depth may be studied without trades; no trade/flow/proxy is synthesized.
Capability sampling and V1 results are separate and explicitly labeled.

M2: bounded Research subclass of recorder schema 2, opt-in runner wiring, SHA-256
manifest and offline Evidence Builder. Recorder/setup/queue/disk/copy/close failures
make evidence UNAVAILABLE without changing the native outcome. Resource defaults:
queue 256, 64 MiB event file, at most 4,096 capability checkpoints per symbol,
bounded bootstrap trace. An overflow is failure, never a silent ring eviction.
Use exclusive fresh output directories; never overwrite old evidence.

The builder validates digest, schema, session envelope/counts/end completeness,
declared symbols/generations, receipt order, source clocks, IDs and lineage.
Duplicate trades with identical IDs/content are counted once; conflicting IDs
invalidate evidence. Repeated book nonces do not create new information/freshness.
A same-lineage nonce reversal, generation change, missing interval, torn record,
nonmonotonic clock or incompatible bounds makes the relevant replay unqualified.
No sorting can conceal a rollback. Bounded book records do not independently prove
wire-level nonce adjacency; continuity provenance remains the native supervisor.

Outputs distinguish validated normalized raw event, reconstructed state, observed
checkpoint, LIVE_VALID channel sample, proxy, matched markout and aggregate.
Retrospective evidence is NOT_IMPLEMENTED and never enters the causal path.
Observed replay uses atomic checkpoints (including actual flow/volatility values
and pending native trade events) to reconcile native buffers where complete inputs
exist. A checkpoint is a separate layer, not a wire event. Alternate 500/200 ms
grids use only receipt times <= deadline, per-channel freshness and actual events.
No fabricated heartbeat, interpolation or native V1-equivalence claim for an
alternate grid. Missing prerequisites produce explicit UNAVAILABLE reconciliation.
Every output records builder version, exact parameters, SHA-256 inputs and window.
Fill and horizon target must both lie within one window and one lineage/generation.

M3: pure offline V2 shadow decision contract. Four separate dimensions:
instrument eligibility, data quality, statistical sufficiency, opportunity research.
No combined score and no operational integration. Preserve a copy/digest of all
seven original V1 gate results. State precedence: DATA_INVALID; ACQUISITION_FAILURE;
INSUFFICIENT_EVIDENCE (or BUDGET_EXHAUSTED at the preregistered terminal budget);
OBSERVED_UNSUITABLE when an assessable property violates V1; RESEARCH_CANDIDATE only
with all dimensions sufficient and all V1 gates PASS/rankable. Excluded instruments
are explicitly unsuitable with an instrument reason; unknown categories insufficient.
UNAVAILABLE never becomes PASS. Economic status remains NOT_DEMONSTRATED.

Statistical exploratory protocol: fixed windows planned before seeing outcomes;
all planned windows including failures retained; no adaptive extension. Minimum
three nonoverlapping declared windows, two declared regimes, twenty populated
10-second temporal blocks **per side per horizon**, maximum missing markout ratio
20%, minimum causal simultaneous coverage 80%. These are conservative research
design checks, not empirically validated economic thresholds or V1 replacements.
Report raw count, nonoverlapping block count, block occupancy/Kish concentration,
lag-1 block correlation, window/regime medians, missingness by window, raw/block
median, leave-one-block-out range, range after removing extremes, negative ratio.
An effective *independent* sample size is UNKNOWN without a defensible dependence
model; block counts must never be relabeled independent observations.

Report exact binomial order-statistic median intervals for block medians only
conditionally on independent, representative block draws; require an explicit
pre-registered independence assumption for sufficiency. This is an interval for
the distribution of block medians, not the trade-weighted raw median. No fitted
autocorrelation correction presented as a guaranteed effective N. Under unknown
dependence/missingness or incomplete fixed design return INSUFFICIENT_EVIDENCE.
Report prefix sample sensitivity descriptively, never choose a favorable prefix.
Source: PNNL VSP, https://vsp.pnnl.gov/help/vsample/Design_CI_Median.htm ; NIST
https://itl.nist.gov/div898/handbook/eda/section4/eda4243.htm .

Instrument typing uses exact venue concept tags and existing identity/listing
admission, never ticker spelling. Tokenized Stocks is unsupported; absent, empty,
ambiguous or conflicting tags are UNKNOWN, not crypto by default. A narrow declared
allowlist of venue crypto categories is research metadata, not an asset guarantee.
Preserve the existing Discovery exclusion and its fail-closed unknown behavior.

Microstructure outputs describe tick spread, persistence, relevant depth, trades
and aggressor side, markouts at 1/5 seconds and both maker sides. Queue position,
real fill probability, fee tier, unwind/slippage, inventory P&L and profitability
remain unidentified unless supplied by a separately verified execution/economic
model. Show these missing assumptions, never infer capture from quoted spread.
Ranking perturbation diagnostics describe V1 sensitivity, never replace ranking.

M4: adversarial/differential/fault/causality/replay tests, per-milestone FULL identity
comparison, bounded resource measurements and final before/after report.

## Frozen adversarial matrix

| ID | Known construction | Expected behavior | Identifiable limits |
|---|---|---|---|
| 01 | high spread, tiny depth | observed depth inadequacy when sufficient | executable quantity/queue unknown |
| 02 | liquid, spread below V1 threshold | OBSERVED_UNSUITABLE after sufficiency | net profitability unknown |
| 03 | static ACTIVE book, healthy ticker | depth expires; no false freshness | unchanged full book unproven |
| 04 | disconnected transport, old good book | ACQUISITION_FAILURE / invalid interval | no carry-forward |
| 05 | slow valid bootstrap | original two-push rule; trace latency | live latency unproven |
| 06 | incompatible seed or gap | FAIL_STOP, no usable depth | no recovery experiment |
| 07 | no warm-up trade | quote/depth capability only; no proxy | no fill/markout claim |
| 08 | trades, few matched proxies | INSUFFICIENT_EVIDENCE | no market rejection from count alone |
| 09 | many positive trades in one block | INSUFFICIENT_EVIDENCE | raw N not independent N |
| 10 | favorable future ticker | prefix unchanged; no pre-target markout | no look-ahead promotion |
| 11 | negative post-fill moves | adverse-selection description retained | gross moves not net P&L |
| 12 | good spread, unknown/costly unwind | economic model UNAVAILABLE | cannot claim capture |
| 13 | benefit confined to one regime | regime heterogeneity visible; no broad claim | regime forecasts unknown |
| 14 | stock token or unknown metadata | excluded/unknown instrument dimension | ticker name irrelevant |
| 15 | selective missing outcomes/windows | INSUFFICIENT_EVIDENCE | MNAR cannot be repaired |
| 16 | duplicated books/trades | no inflated distinct evidence | quote duration != information count |
| 17 | incomplete/tampered recorder | DATA_INVALID/UNAVAILABLE | no partial success label |
| 18 | small ranking perturbation | report rank displacement | no economic ranking guarantee |

Each final row must include observed result, detecting component, residual unknown,
error and severity. Passing software scenarios is not economic/predictive validation.

## Qualification and rollback

Before declaring each implemented milestone qualified: targeted tests; official
parallel FULL; no removed/changed previous IDs/outcomes/new skips; Legacy/Balanced
OFF semantic differential; injected failure containment; causal prefix tests where
relevant; manifest digests; CPU/RSS/disk when relevant; exact modified paths.
Freeze each checkout during its FULL. No code changes during collection.
No qualified claim for missing experiments. Same-byte deterministic builder outputs
must repeat. Exact observed V1 replay must match native samples numerically/bytes
where canonical encoding permits. Unknown fidelity is reported UNAVAILABLE.

Rollback: flags OFF returns preserved V1. Each isolated implementation commit is
revertible in reverse dependency order; never rewrite/delete historical datasets.
No live/controller/default/promotional behavior introduced. Any mismatch in OFF,
look-ahead, silent evidence loss, lineage, resource cap or prior test outcome blocks
qualification and requires correction followed by affected tests and FULL.

Metrics: baseline and candidate FULL identity/outcome/time; bootstrap callback
count/seed/ACTIVE latency and errors on identical deterministic scenarios; readiness
with/without trades; per-channel rejection/coverage/distinct states and matched
markouts per proxy/minute on identical streams; deterministic replay fidelity;
adversarial confusion/errors; CPU/process RSS/output bytes measured separately.
Real acquisition yield, live cost/freshness, cross-period stability, forecasting and
economic returns remain NOT_MEASURED without a separately authorized experiment.
