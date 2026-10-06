# Pair Selector Run 1 exclusion audit v1

PAIR SELECTOR RUN 1 EXCLUSION AUDIT v1: MECHANICAL EXCLUSIONS VERIFIED —
ECONOMIC ASSUMPTION REVIEW SEPARATED

Starting HEAD: `768f9cc8d19cfc6510d934d295111833a8d69f02`.
Scope: saved Run 1 `research/outputs/pair_selection_v1/run1_utf8_20261006_083823`.
No market rerun, network/exchange connection, order, credential or manual push.

## Verdict

**28/28 hard gates MATCH; 357 consistency comparisons MATCH; zero mismatches.**
Full SelectionResult reconstruction (eligibility, rankability, feature availability,
gate fields/margins, relative scores and ordering) also matches the recorded JSON.
No unintended exclusion was demonstrated within the saved-input/code scope.
Inherited assumptions were found; economic assumptions are **NOT_FULLY_VALIDATED**.
No rejected pair is reclassified as selector-eligible or promoted.

The audit computes from saved PairProfile values with current pure selector
functions; it does not copy serialized gate outcomes as its expected result.
Separate arithmetic verifies required depth, weaker-side aggregation, window
duration, coverage and volatility/spread ratio. Neither raw market observations
nor per-channel freshness histories were recorded, so this is not independent
reconstruction of the raw feed or every upstream profile statistic.

## Evidence preservation and freeze

Run 1 exit code =0, metadata.status=PARTIAL, requested live count=5, returned
profiles=4, selector eligible/rankable=0/0. Original five files remained unchanged.

| Input | SHA-256 |
| --- | --- |
| pair_selection.json | `85b6029f62ca0bd29de44de5be8fcdf03679f7234e8da4e007238996e4164649` |
| selector_config.json | `33404eecbb6a734f4c4f74865f5e2fccab8aa89af25781be899dfb97f14f6305` |
| selection_criteria.txt | `1fac69b57cba59ca65b57b2868449566cfdee2ec5d63202f26e0005bd0fa7772` |

Config byte hash and contents match saved provenance. Config and criteria also
match both prior failed-attempt folders byte-for-byte. Those artifacts record
end times 2026-10-06 00:07:45 and 00:13:00 Europe/Rome, before the completed Run 1
started at 08:39:31 Europe/Rome. This supports continuity with the pre-completion
protocol. The pre-result freeze is also explicitly user-attested; file hashes
alone are not independent cryptographic creation-time attestation.

## Exclusion results

All four pass window >=600 s, coverage >=0.6, mean spread >=5 bps, spread
persistence >=0.8, and volatility/spread <=1000000. All ranking features are
present; rankability is false because eligibility is false, not because missing
features were silently substituted or ranking happened before gate evaluation.

| Symbol | Minimum side depth persistence (>=0.8) | Post-fill BID/ASK count at 1s (minimum >=5) | Selector | Frozen manual protocol |
| --- | --- | --- | --- | --- |
| AIN/USDT | 0.7177127160543157: FAIL | 40 / 4 ->4: FAIL | REJECTED | NOT_EVALUABLE |
| ZANO/USDT | 0.0: FAIL | 23 / 25 ->23: PASS | REJECTED | PASS; remains selector-rejected |
| RUNE/USDT | 0.02749305444578037: FAIL | 18 / 2 ->2: FAIL | REJECTED | NOT_EVALUABLE |
| FOXSY/USDT | 0.0: FAIL | 328 / 371 ->328: PASS | REJECTED | FAIL |
| UPC/USDT | unavailable | unavailable | No SelectionResult exists | NOT_EVALUABLE |

Complete per-symbol/per-gate observed values, thresholds, min/max rules,
expected/actual statuses and MATCH results are in the generated Markdown/JSON.

## Depth chain and inherited assumptions

Code proof: `pair_selector.build_pair_profile` derives
`required_depth = order_notional / max_depth_participation_ratio`.
Runner `observation_parameters` passes CLI budget as order_notional. Thus frozen
budget10 -> observed notional10 / inherited participation0.01 = **1000 USDT**.
The depth sum is quote-notional within the default **0.5% / 50 bps** of each
side's own best price. Deep bootstrap 2000 levels does not make this whole-book
depth. Persistence is the fraction of valid duration at or above required depth;
two-sided persistence is the minimum side, not an average or simultaneous-depth
fraction. Raw time series are absent, so side persistences cannot be recalculated
from individual levels/time intervals, but their aggregation and gate are checked.

AIN weaker side is ASK (0.7177); RUNE weaker side is BID (0.02749). ZANO and
FOXSY have minimum0. Neither percentile depth nor only the stronger side is
substituted for persistence.

The complete provenance table has **53 items**, with value, source, class and
selection effect. Important distinctions:

| Class | Key values | Effect/source |
| --- | --- | --- |
| USER_FROZEN_RUN1 | SelectorConfig: 600, 0.6, 5, 0.8, 0.8, 1000000, horizon1, samples5 | Explicit frozen JSON thresholds; not economic validation |
| USER_FROZEN_RUN1 | duration900, interval0.5, pool10/live5, budget10, volume500000, spread5–50 | Explicit frozen CLI inputs and unchanged prescreen order |
| INHERITED_EXPLORATORY | participation0.01; spread threshold1; max gap1 s; ticker/depth/flow ages2000 ms; warm-up60 | Old exploratory observer plumbing shapes eligibility/availability |
| INHERITED_EXPLORATORY | volatility horizon1/window5/thresholds[0.5,1,2]; return lag0.25 s; markout horizons[1,5]/lag0.25 s | Original metric construction, not tuned here |
| INHERITED_EXPLORATORY | depth band50 bps; entry-mid age250 ms/history1000; flow5 s/update0.1 s; taker-trade fill proxies | Can shape depth/post-fill statistics and sample sufficiency |
| INHERITED_EXPLORATORY | feature categories/directions/equal category means | Rankability/relative ranking; unchanged |
| VALIDATED_INFRASTRUCTURE | ValidatedMexc/source pins, public spot, FAIL_STOP, bootstrap2000, ACTIVE book consumption | Bounded data-correctness validation, not economic threshold calibration |
| DERIVED | attempts1800, required_depth1000, window911.3340001106262 s, weaker-side persistence, coverage, volatility ratio and minimum side count | Computed from frozen inputs, inherited settings and recorded data |

An additional concrete distinction: spread persistence uses the observer's
**1 bps** threshold; the mean spread gate and manual p25 floor use **5 bps**.
These are separate code-supported contracts. No assumption is changed because
it is questioned.

## Warm-up, freshness and manual protocol

Freshness requires a consumable validated book, present ticker/depth receive
clocks and flow-updated clock, and each age in [0,2000] ms. These are local
receive/update times. Flow is refreshed every0.1 s even without a trade; last
trade clocks are required for initial readiness, not used as flow freshness age.
Quiet ticker/book silence can therefore fail freshness without demonstrating
corruption. The failing channel/cause cannot be recovered from aggregate counters.

RUNE: 1800 attempts, 1608 recorded, 192 not-fresh, zero not-ready/record-rejected.
Sample fraction=0.8933333333333333; duration-weighted coverage=0.868197608780849,
which passes0.6. This freshness loss did not itself fail the coverage gate;
RUNE failed depth and post-fill count. UPC: warm-up60, last ready=false and
fresh=false, zero sampling attempts, no profile. It is **NOT OBSERVABLE UNDER
CURRENT OBSERVER CONTRACT**, not SELECTOR_REJECTED. Exact underlying cause is
unavailable; the saved output clearly distinguishes these lifecycle cases.

Manual criteria are assessed independently at both1 s and5 s. Missing metrics
or fewer than10 samples per side gives NOT_EVALUABLE, retaining known numerical
failures rather than discarding them:

- AIN: ASK1s count4 ->NOT_EVALUABLE; 5s weaker median -44.80441151128663 fails
  floor -10.337698139214511, and negative ratio0.8 fails0.5.
- ZANO: spread, both medians, both worst negative ratios and both-side counts
  pass; manual PASS does not cancel selector depth rejection.
- RUNE: ASK counts2/5 ->NOT_EVALUABLE; worst post-fill negative ratio1.0 at
  both horizons also exceeds0.5. Both medians pass their -5.864720448325374 floor.
- FOXSY: sufficient counts and both medians pass; worst negative ratios
  0.6036585365853658 and0.6595744680851063 fail0.5 ->FAIL.

No new acceptance rule, fee assumption, threshold or market recommendation was
introduced. Post-fill medians are not replaced with gross markout medians.

## Offline utility and reproduction

`research.audit_pair_selection_run1` is specialized to the frozen Run 1 protocol,
but does not hardcode symbols. It imports only the pure selector/metrics, not
CCXT, the live runner or any exchange connector. Altered criterion text is a
blocker (only newline differences/BOM are normalized); inputs/provenance/output
discrepancies produce a mismatch report and exit1. Argument/malformed-file errors
exit2. It refuses to overwrite an evidence file. No timestamp is added, so fixed
inputs/source files give deterministic JSON/Markdown.

```powershell
Set-Location 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$runDir = '.\research\outputs\pair_selection_v1\run1_utf8_20261006_083823'
python -B -m research.audit_pair_selection_run1 `
  --input "$runDir\pair_selection.json" `
  --selector-config "$runDir\selector_config.json" `
  --selection-criteria "$runDir\selection_criteria.txt" `
  --output '.\research\outputs\pair_selection_audits\run1_exclusion_audit_v1.json'
```

Audit artifacts: `research/outputs/pair_selection_audits/run1_exclusion_audit_v1.json`
and `run1_exclusion_audit_v1.md`. Both contain original artifact hashes, full gate
reconstruction, per-symbol manual evidence, observation classification, parameter
provenance and scope limits. Original Run 1 files are excluded from the commit;
the test fixture is a separate copy of the frozen protocol.

No SelectorConfig, criteria, prescreen, freshness, market-data behavior, ranking,
Quote Engine, OMS, PaperExchange or strategy file was changed. Baseline1391/1391;
targeted audit tests21/21 passed (0.202s), and the complete offline suite passed
1412/1412 (25.301s). All five original Run 1 evidence files retain their SHA-256.
