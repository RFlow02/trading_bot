# ER04 — Final Decision

## Classification (frozen rules, primary 1 s endpoint)

| Symbol | ER02E ΔMAE bps [CI98.33] | ER03 ΔMAE bps [CI98.33] | Label |
|---|---|---|---|
| ENA/USDT | +1.031 [+0.871; +1.181] | +0.848 [+0.773; +0.943] | `NO_DEMONSTRATED_ADVANTAGE` — `SYSTEMATIC_DEGRADATION` |
| BNB/USDT | +0.316 [+0.247; +0.383] | +0.172 [+0.130; +0.217] | `NO_DEMONSTRATED_ADVANTAGE` — `SYSTEMATIC_DEGRADATION` |
| INJ/USDT | +2.722 [+2.404; +3.061] | +2.122 [+1.703; +2.567] | `NO_DEMONSTRATED_ADVANTAGE` — `SYSTEMATIC_DEGRADATION` |
| **Overall** | | | **`NO_DEMONSTRATED_ADVANTAGE`** |

- **Sign convention.** ΔMAE = MAE_micro − MAE_mid, so positive means the microprice is worse.
- **Gates.** All gates passed: 31 blocks, 2000/2000 valid draws and 88–100% coverage in every cell.
- **No blocker.** No `METHODOLOGICAL_BLOCKER` condition occurred:
  - input hashes match the original manifests;
  - every causality audit passed;
  - 540/540 future-mutation falsifications held;
  - 246/246 independent raw reconstructions matched;
  - the two runs are byte-identical.
- **Scope of the label.** The label is the strongest negative available: an informative study that
  excludes any material advantage. It applies to the simple parameter-free top-of-book microprice on
  these three multi-tick MEXC books in two 30-minute sessions.

## Final questions

**A. Does the microprice predict the future mid more accurately than the mid itself?**

No. It is less accurate in all 6 session × symbol cells at 1 s, by +74% to +354% in MAE. It is also
less accurate at 5 s (+11% to +78%) and at 100 ms, and RMSE gives the same verdict everywhere. The
cause is mechanical. In these multi-tick books (median spread 7–13 ticks) with thin touch quantities
(|I| often near 1), the offset (s/2)·I is 1.2–4.4 times the typical 1 s mid change. Even where the
imbalance sign is right, the offset overshoots the realised move by about an order of magnitude: the
post-hoc projection slope is about 0.04.

**B. Does any advantage replicate between ER02E and ER03?**

There is no advantage to replicate. The **disadvantage** replicates in sign for all three symbols.
Its size differs significantly between sessions: the degradation is smaller in the more active ER03
session, and the ER03 − ER02E intervals exclude zero. Because of that regime dependence of
magnitude, no point estimate should be treated as stable.

**C. At which horizons is the evidence reliable, given the actual L2 update frequency?**

- **1 s (primary):** reliable. The feed arrives at about 100 ms aggregation. A fresh target exists in
  88–100% of feature-valid decisions, and every evaluated 1 s target is a new observation.
- **5 s (secondary):** reliable, with heavily overlapping labels absorbed by 60 s blocks.
- **100 ms (exploratory):** **not** a valid accuracy test. 25–58% of its targets are the very record
  used for the features, and only 12–28% of its rows show a mid change. Only its directional hit rates
  (0.58–0.68) are informative, and that horizon is below the feed's effective resolution and the
  unverified exchange-to-local latency (Q0 width 380–740 ms).

**D. Is an advantage statistically detectable and large enough to justify another economic
experiment?**

No. No advantage was detected; a disadvantage was, with every lower bound above +55% relative.

- **Calibration bound.** Post hoc and in sample, even a hindsight-optimal linear rescaling of the
  imbalance offset could reduce the 1 s MSE by at most 0.51%. That is an order of magnitude below the
  preregistered 5% materiality threshold, so calibrating this signal on top-of-book quantities does
  not look worth an economic experiment.
- **Directional signal.** The weak directional signal is real but small: hit rates of 0.53–0.56 at
  1 s for ENA (ER03) and INJ, and about 0.50 for BNB.

**E. Are there markets or regimes where the microprice systematically degrades prediction?**

Yes, everywhere tested. The degradation is largest in these conditions:

- for INJ (wide spreads);
- at high |imbalance| (monotonic in all six cells);
- with spreads of ≥3 ticks;
- in the quieter ER02E session;
- relative to the mid error, in low-volatility periods, where the mid rarely moves.

It is smallest, but still not an improvement, in balanced books and in the rare 1-tick-spread
states.

In thin books (low top-depth tercile) the imbalance sign is uninformative or reversed (hit rates
0.43–0.52). In deep books the sign is more informative (0.58–0.67), but the offset still overshoots.
No preregistered bin shows a detectable improvement.

**F. What uncertainty prevents translating prediction quality into market-making profitability?**

The following would block that translation even for a positive forecaster:

- non-identifiable real FIFO, cancellations, hidden liquidity and fills (ER03-INJ);
- adverse selection, which is defined on execution prices rather than on mid forecasts (ER03
  negative markouts for ENA/BNB);
- tick discreteness of quotes;
- the optimistic zero post-receive latency, and unidentified exchange-to-local latency;
- fees, inventory, capital and liquidation;
- only two 30-minute sessions in multi-tick markets.

ER04 does not reduce any of these. It removes the premise that the simple microprice is a better
reference price for these markets.

**G. Should Stark proceed to a quote-policy comparison, gather new validation data, or stop
microprice development?**

Stop simple-microprice development:

- **Quote-policy comparison:** not justified, because the predictor failed the predictive gate it
  was meant to pass.
- **New validation data:** not warranted for this predictor. A replicated degradation of 74–354%
  cannot plausibly flip sign in new data, and calibration on these sessions is prohibited, with an
  in-sample ceiling of 0.51% in any case.
- **Other book signals:** any future order-book signal work (calibrated, multi-level or flow-based)
  would be a new hypothesis. It would need its own explicit task, new preregistration and genuinely
  untouched data, as `AGENTS.md` requires for Flow/OBI.
- **Quote Engine:** keep v1 as is, with no microprice and no OBI integration.

## Single prioritised next action

**`STOP_MICROPRICE_DEVELOPMENT`:** close the simple top-of-book microprice line as a replicated
negative predictive result. Do not open a microprice quote-policy comparison, and do not fit or
recalibrate imbalance coefficients on the ER02E/ER03 sessions.

## Verification and separation

- **ER04 tests.** 18/18 PASS, both before the freeze and after the run. The tests cover all 14
  required properties plus the classification rules.
- **Existing regression suite.** The suite was run before any ER04 file existed and again after the run. Both times: 3437 tests, 2 FAIL and 6 ERROR, 0 skipped. The 8 failing test names are identical across the two ER04 runs. They also match, name for name, the Audit 04 `full_suite.log` and the ER03-INJ `production_suite.log`: two `FAIL`s on source-pin configuration tests and six `ERROR`s on campaign/round-rule research tests. **There are no new regressions, and the suite is not green.** The logs are `suite_pre.log`, `suite_post.log` and `suite_*_failures.txt`.
- **Preservation.** SHA256 snapshots of all 584 git-tracked and pre-existing untracked files outside the package are identical before and after (`manifests/PRESERVATION_BEFORE.json` and `PRESERVATION_AFTER.json`). HEAD is unchanged at `7154be5f`, and `git status` is unchanged apart from the new untracked package.
- **What was not touched:** Quote Engine, PaperExchange, OMS, Risk, Accounting, Recovery, the
  strategies, the frozen historical reports and outputs, and the markout definitions.
- **What was added:** only the new untracked package `research/ER04_MICROPRICE_PREDICTIVE_VALIDATION/`
  and the external evidence directory `stark_evidence/econ_research_04/`.
- **Pre-existing local changes, kept untouched:** `market_universe_updated.py`, `run_tests.py`, and
  the untracked `Claude outputs/`.
- **Not done:** no commit, no push, no orders, no capture, and no live requests.
