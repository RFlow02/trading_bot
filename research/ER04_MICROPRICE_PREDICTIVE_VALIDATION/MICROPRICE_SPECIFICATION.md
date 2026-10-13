# ER04 — Microprice Specification

This is the simple imbalance-weighted top-of-book microprice. It is **not** a calibrated Stoikov
microprice and it has no fitted parameters. The implementation is in `scripts/er04_core.py`:
`mid_price`, `microprice`, `imbalance` and `identity_residual_exact`.

## Definitions

With best bid `b`, best ask `a`, best-level quantities `q_b`, `q_a`, spread `s = a − b`, and all inputs
taken from one validated `MARKET_BOOK` observation (`bids[0]`, `asks[0]`):

```
mid        = (a + b) / 2
microprice = (a·q_b + b·q_a) / (q_b + q_a)
imbalance  I = (q_b − q_a) / (q_b + q_a)          ∈ (−1, 1) for positive quantities
```

## Identity

```
microprice − mid = [2a·q_b + 2b·q_a − (a+b)(q_b+q_a)] / (2(q_b+q_a))
                 = (a − b)(q_b − q_a) / (2(q_b+q_a))
                 = (s/2) · I
```

Consequences:

- A bid-heavy book (I > 0) moves the microprice toward the ask. An ask-heavy book (I < 0) moves it
  toward the bid. A balanced book (I = 0) gives exactly the mid.
- `|microprice − mid| < s/2`, so the microprice lies strictly inside (b, a) for positive quantities.
- The forecast errors differ by a deterministic amount:
  `e_micro − e_mid = 1e4 · (s/2) · I / mid` bps.
  The microprice can never move the forecast by more than the half-spread. At one tick that bound is
  about 0.23 bps for ENA (price about 0.22), 0.07 bps for BNB (about 745) and 0.65 bps for INJ
  (about 7.7).

## Verification

| Check | Scope | Result |
|---|---|---|
| Exact identity in rationals (`Fraction(repr(x))` of the JSON decimals) | 2,000 random synthetic books (test 04) | residual exactly 0 |
| Exact identity | **all 59,003 valid observations** of both sessions (Phase 0) | 0 non-zero residuals |
| Exact identity per evaluated decision row | every feature-valid decision (causality audit) | see `CAUSALITY_TESTS.md` |
| Microprice within [bid, ask] | synthetic (test 04, including 1e−9 vs 1e9 quantities) and all real observations | 0 violations |
| Imbalance in [−1, 1] | all real observations | 0 violations |
| Balanced / bid-heavy / ask-heavy direction | tests 01–03 | PASS |
| Spread on the original tick grid | all real observations (ENA 0.00001, BNB 0.01, INJ 0.001) | 0 off-grid |

## Rejections

`microprice` and `imbalance` raise an error for any of these inputs: zero, negative, NaN, infinite or
boolean quantities; non-positive prices; crossed books (b ≥ a). Test 05 covers these cases.

At the record level, invalid observations are flagged and never repaired. The reasons are:

- `EMPTY_SIDE`, `INVALID_LEVEL`, `UNSORTED_SIDE`;
- `CROSSED_OR_LOCKED`, `TOUCH_MISMATCH`;
- `NOT_ACTIVE`, `CONTINUITY_STATUS`, `BOOK_CONTRACT`, `TRUNCATED`;
- `LINEAGE_CHANGE`, `NONCE_NONINCREASING`, `RECEIVE_REGRESSION`, `MISSING_RECEIVE_TIME`.

A missing quantity is never replaced with zero. Simulated queue-ahead quantities from the execution
harness are never used: the inputs are the recorded L2 best-level quantities only.

## What the microprice is and is not here

- It is a parameter-free point forecast of the future mid, compared with the no-change (mid)
  forecast on identical rows.
- It does not model queue depletion probabilities, deeper levels, trade flow, hidden liquidity or
  latency.
- It is not a quote price. Translating it into quotes would require a separate, preregistered policy
  experiment.
