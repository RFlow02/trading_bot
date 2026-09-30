# PaperExchange v0: fixes following the e808617 audit

## Correctness changes

- A TOP/LEVEL contradiction at the same exchange millisecond makes an existing
  resting queue UNKNOWN in either insertion order, on BID and ASK. Unknown queues
  do not produce fills at their exact price.
- A fresh, authoritative zero-size level can restore an unknown resting queue.
  Positive snapshots alone still cannot reconstruct an unknown FIFO position;
  activity at another price does not erase an established queue.
- Paper and OMS require exact quantity completion. A remaining lot is never
  manufactured by relative tolerance or by rounding a Decimal sum to float.
- Quantity addition/subtraction uses sufficient Decimal precision even when lot
  sizes and order sizes have widely separated exponents. All Paper quantities
  stored or emitted after arithmetic are checked for exact float round-trip and
  lot-grid membership. The existing 15-significant-digit Paper limit remains.
- OMS also rejects an unrepresentable cumulative fill instead of silently losing
  quantity. No lifecycle transition, fill-ID rule, price rule, or clock rule was
  otherwise changed.

## Construction and integration contract

`amount_steps` is now mandatory at runtime: a missing, empty or invalid mapping
raises `ValueError`. Each submitted order and market event (including TOP) must
have a configured symbol. The integration caller must build this mapping from
the same `ExecutionConstraints.amount_step` used by the OMS for each symbol:

```python
amount_steps = {
    symbol: constraints.amount_step
    for symbol, constraints in execution_constraints_by_symbol.items()
}
exchange = PaperExchange(clock, queue, amount_steps=amount_steps)
```

Paper cannot verify the upstream provenance of a numeric mapping. The caller is
responsible for supplying the actual instrument constraints, rather than an
invented step. No integration adapter or accounting component is added here.

The public quantity fields remain floats. An on-grid input does not guarantee
that every subsequent sum or remainder is representable by those fields. For
example, after filling `1e-17` of a `1.0` order, the exact remainder cannot be
reported as a float. Paper rejects that completion and invalidates the replay
instead of emitting `1.0` and causing an OMS overfill. A failed replay must not
be continued or treated as a valid P&L run; already-returned fills are not undone.
Supporting those precision combinations would require a separate change to the
public quantity representation, not a rounding workaround.

## Existing tests intentionally updated

- All venue constructors now supply explicit symbol steps.
- Two old clamp tests now assert the actual partial quantity and agreement with
  OMS PARTIAL. Their former FILLED expectation encoded the audited volume bug.
- The long-decimal completion test uses exact on-grid, 15-digit partials. A new
  test retains the original 17-digit input and asserts explicit pre-fill rejection.
- The OMS float-rounded-completion test now asserts rejection of an exact sum
  that the float representation would otherwise turn into a false completion.

The new freeze regression module covers both sides and both TOP/LEVEL insertion
orders, zero-level recovery, exact lot conservation, unrepresentable sums and
remainders, global fail-stop, tiny quantities, supported Paper-to-OMS completion,
and required per-symbol constraints. Existing causality, deduplication, queue
depletion, ACK and cancel-race regressions remain active.

## Validation

- Baseline: 717 tests passed on e808617.
- After fixes: 732 tests passed with `python -B run_tests.py`.
- Paper suite: 178 passed. OMS suite: 166 passed.
- Targeted Paper-to-OMS quantity checks: 6 passed.
- New freeze regression module: 15 passed. Against an isolated e808617 snapshot,
  11 fail and 4 pass. One of the 11 failures is the absence of the new shared
  arithmetic helpers; the end-to-end precision and fill regressions independently
  expose the economic defects. The remaining passing tests guard supported
  sequences, conservative unknown FIFO behavior, constraint sourcing and the
  pre-existing input precision limit.
