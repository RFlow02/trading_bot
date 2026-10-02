# OMS v1 — conservative review and hardening

Date: 2026-09-28

## Scope and baseline

Reviewed all 11 modules in `oms/oms_files`, all 12 existing OMS test modules,
the Quote Engine input contracts, shared numeric validation and the project test
runner. No Python consumers of OMS were found outside its package. No unrelated
subsystem was modified, and no commit was created.

Before edits, `python -B run_tests.py -q` passed **522 tests** (the repository's
actual baseline, rather than the approximately 503 stated in the request).

## Architecture and strengths

The existing flow remains:

`QuoteDecision → DesiredOrderSet → diff → plan → prepared command → execution response → OrderStore`.

Current capital boundary: total inventory determines the Quote Engine desired
book, skew and ratio; available balance determines pre-trade PLACE feasibility.
Reservations for already-active orders must not remove them from the desired book.

Desired state and actual knowledge are separate. Immutable order snapshots,
explicit enums, Decimal fill arithmetic, deterministic sorting, conservative
replacement, append-only audit entries and reproducible replay are strong parts
of this implementation. No networking, persistence, concurrency, simulation,
risk logic or additional strategy was introduced.

## File-by-file review

| Module | Classification / finding | Disposition |
| --- | --- | --- |
| `order_models.py` | BUG: numeric fields accepted booleans or leaked TypeError/OverflowError; MAINTAINABILITY: repeated pending-state branch | Reuse existing numeric validator; merge duplicate branch; document snapshot contract; format |
| `order_normalizer.py` | BUG: the same numeric boundary defects; existing near-integer snap is deliberate behavior | Harden numeric inputs; document and preserve snap and minimum checks; format |
| `order_state_machine.py` | BUG: duplicate fill bypassed exchange identity validation; invalid dedup IDs accepted; invalid fill quantity errors; MAINTAINABILITY: six local-time checks | Validate identity before dedup; validate ID elements; reuse numeric validator; extract one local-time helper; format |
| `order_store.py` | BUG: stale snapshots could reduce fills, regress clocks/lifecycle or change order terms | Add guards before mutating either index; retain same-millisecond transitions and late fills; format |
| `diff_engine.py` | BUG: duplicate actual identities could be consumed twice; standalone coverage helper ignored symbol and input types | Reject duplicate client/exchange identities; harden coverage helper; retain matching passes and sorting; format |
| `action_planner.py` | CLEANUP: crowded calls and irregular layout; no behavior defect found on validated reconciliation inputs | Formatting only; AST equality with pre-format source checked |
| `command_preparer.py` | BUG: leading whitespace in prefix generated an invalid client ID after consuming a sequence; CORRECTNESS RISK: retry/snapshot contract was implicit | Reject invalid prefix early; document original intent versus prepared snapshot and reuse on retry; format |
| `execution_response.py` | BUG: ID whitespace contract differed from OrderState/FillEvent; oversized integer quantity leaked OverflowError | Reject surrounding whitespace without trimming IDs; reuse numeric validator; format |
| `execution_response_handler.py` | BUG: previously seen fill could accept a different pending order without applying a fill; audited handler accessed invalid response attributes | Reject inconsistent pending/dedup combination before mutation; validate response before audit access; align ID validation; format |
| `audit_trail.py` | Existing chronological append and required payload checks are sound for normal OMS calls; caller supplies decision correlation | Reviewed; unchanged |
| `oms_engine.py` | BUG: empty cycles skipped validation of dependencies, decision ID and required processing time; CLEANUP: duplicate import grouping | Validate at entry, including empty cycles; consolidate import; format |

## Exact behavioral changes

All changes below concern invalid or inconsistent inputs. Existing intended
economic behavior, public function signatures, dataclass fields, enum values,
planner reason strings and strategy constants are unchanged.

1. Numeric fields in OrderState, FillEvent, DesiredOrder, ExecutionConstraints,
   fill transitions and quantity quantization now require finite **built-in
   int/float**, excluding bool. None, strings, containers, NaN, infinities and
   unrepresentably large integers raise ValueError. This deliberately narrows
   incidental support for Decimal, numeric subclasses and third-party scalar
   objects accepted by `math.isfinite`; it follows `common.numbers` already used
   by the project. Internal Decimal calculations remain unchanged.
   ExecutionResponse.fill_quantity uses this validator too; optional None
   remains allowed except where FILL_RECEIVED already requires a quantity.
2. ExecutionResponse client/exchange/fill IDs reject surrounding whitespace
   at construction, matching downstream models. IDs are never silently trimmed.
3. ClientOrderIdGenerator rejects leading whitespace at construction. Trailing
   prefix whitespace remains accepted because the sequence suffix makes it
   internal to the generated ID; no additional ID policy was invented.
4. OrderStore.update rejects changed symbol, side, price, original quantity or
   creation time; older local update time; reduced cumulative fills; cleared or
   reduced last exchange-event time; changes away from FILLED/REJECTED;
   CANCELLED transitions other than CANCELLED/FILLED; accepted states returning
   to PENDING_NEW/REJECTED. Each clock is checked only against its own prior
   value. Existing exchange-ID ownership checks remain in place. Rejection
   leaves both indexes unchanged. Equal timestamps and repeated snapshots remain
   valid. This is snapshot consistency validation, not a second event engine.
5. Fill-event exchange identity is checked even for a previously processed ID.
   Correct duplicates still return the original snapshot and dedup set unchanged.
   Dedup sets must contain non-empty string IDs without surrounding whitespace;
   both direct fill application and response handling enforce that requirement.
6. A FILL_RECEIVED carrying an already processed ID for a PENDING_NEW order now
   raises ValueError without accepting or indexing that order. Consistent fill
   before ACK behavior remains unchanged.
7. diff_orders rejects duplicate client IDs or non-None exchange IDs in actual
   inputs, rather than potentially using one actual identity twice. Multiple
   distinct pending orders with exchange ID None remain permitted.
8. covered_after_fills returns False across symbols and raises ValueError for
   incorrect input object types. Its quantity inequalities are unchanged.
9. The audited handler raises ValueError for an invalid response before reading
   its timestamp or appending anything. A valid response that later fails state
   application still leaves its RECEIVED audit evidence, as before.
10. run_oms_cycle validates generator, audit trail, nonblank decision ID and
    nonnegative built-in integer processing time before planning/audit writes,
    even when no actions exist. Invalid dependencies previously ignored by an
    empty or commandless cycle now fail explicitly. build_oms_plan still permits
    now_ms=None for preview without cooldown.

Error timing and some validation messages consequently change for these invalid
inputs. No inconsistent economic event is silently clamped or discarded by the
new guards.

## Refactors separate from bug fixes

- Reuse the existing `common.numbers.is_finite_number`; do not modify it or add
  a new validation module/class.
- Extract `_validate_local_time` from six identical transition checks, retaining
  their call positions and existing no-op behavior.
- Merge the duplicate PENDING_NEW validation branch and consolidate OMS imports.
- Add short docstrings for order snapshots, store updates, quantity snapping and
  prepared-command retry semantics.
- Format changed production modules and the new test file. AST equality was
  checked for every formatting-only pass. No existing tests were rewritten.

## Tests and results

Added `oms/oms_tests/test_oms_hardening.py` with **24 deterministic tests**:

- Numeric/ID boundaries and controlled exceptions.
- Store staleness, immutable terms, fill/lifecycle/clock regressions, index
  integrity on rejection and successful late-fill transitions at equal times.
- Wrong-order duplicate fills, dedup-state validation and pending-order safety.
- Duplicate actual identities and independent coverage-helper validation.
- Desired and actual tuple permutations, ensuring deterministic actions and no
  identity reuse.
- Empty-cycle validation and cancel-confirm-then-place using the latest desired
  price while replacements are pending.

Before the corresponding fixes, the first batch produced **20 failures and
2 passes**; the added empty-cycle regression then failed before its fix. The
three characterization tests remained green. Thus 21 regression tests exposed
the defects before correction, alongside 3 additional contract checks.

After the first fix batch: **156 OMS tests passed**.

Final validation:

```text
python -B -m pytest -p no:cacheprovider oms/oms_tests -q
158 passed

python -B run_tests.py -q
Ran 546 tests
OK
```

All original 522 tests remain green. The 158 OMS tests are included in the 546,
not additional to them. `git diff --check -- oms` reported no whitespace errors.

## Intentionally preserved behavior

- Exact normalized matching, KEEP priority, deterministic multi-order matching,
  same-side REPLACE and cross-side PLACE plus CANCEL.
- Existing partial-fill coverage rule (`remaining <= desired <= original`)
  after exact-match preference. This was already implemented and tested; it is
  not a newly introduced tolerance.
- Existing 5,000 ms rejection cooldown, inclusive boundary and preview semantics.
- Planner NOOP/WAIT/READY; executable commands only PLACE/CANCEL; all reason strings.
- REPLACE cancels first, waits for confirmation, then places the latest target.
- PENDING_NEW and cancel_pending prevent duplicate commands across OMS cycles.
- Local state is prepared before commands are returned for external execution.
- Decimal-based accumulation and remaining quantities, partial fills during
  cancellation, late authentic fills after cancellation and no lifecycle revival.
- Separate local/exchange clocks, exchange max-seen time, deterministic IDs,
  replay output, audit ordering and caller-provided decision correlation.
- PreparedCommand.command preserves original intent; PreparedCommand.order is
  the latest locally prepared snapshot. No command payload API was redefined.

## Remaining concerns / boundaries

- **CORRECTNESS RISK:** OrderStore dictionaries and the ID generator remain
  publicly mutable for compatibility. Direct mutation can bypass invariants.
  Use store methods and a single serialized owner of store, audit and dedup state.
- **CORRECTNESS RISK:** equal local timestamps must stay legal. An older cancel
  flag with the same timestamp (or a fabricated newer timestamp) cannot be
  distinguished from a legitimate rejection update without revision/expected
  snapshot metadata. New guards do not provide concurrency control.
- **CORRECTNESS RISK:** frozenset fill-ID deduplication assumes unique IDs across
  its scope and synchronized store/dedup state. It cannot detect every conflicting
  duplicate payload or reuse across two already accepted orders. An identity-to-
  payload registry would change the contract and was not introduced.
- **CORRECTNESS RISK:** preparation and multi-action cycles are not transactional.
  A failure can leave earlier local changes/audit entries and consume an ID.
  Retrying external execution must reuse the PreparedCommand/client ID rather
  than call prepare_place_command again. Restart durability and prefix ownership
  remain responsibilities of a later execution/persistence layer.
- **MAINTAINABILITY:** result containers and manually constructed action/audit
  payload combinations are not universally cross-validated. Normal OMS paths
  construct coherent objects; this review does not make every dataclass a full
  independent protocol validator. Store lookup methods also retain their existing
  lightweight dictionary semantics.
- **UNCERTAINTY:** the request emphasizes exact matching, while this checkout
  additionally tests partial-fill coverage and rejection cooldown. Both were
  preserved as existing contracts; changing either requires an explicit policy
  decision.
- The public float representation and existing Decimal precision context remain
  unchanged. Tests cover the required decimal-accumulation cases, not arbitrary
  extreme magnitudes or unlimited-precision economic accounting.
- Existing idempotent no-op paths do not necessarily advance timestamps or
  revalidate every unused argument. Their semantics were preserved.

Passing these tests does not establish production readiness or live-exchange
correctness. No strategy decision was taken and no future execution layer was
implemented.

## Files modified / added

Modified:

- `oms/oms_files/action_planner.py`
- `oms/oms_files/command_preparer.py`
- `oms/oms_files/diff_engine.py`
- `oms/oms_files/execution_response.py`
- `oms/oms_files/execution_response_handler.py`
- `oms/oms_files/oms_engine.py`
- `oms/oms_files/order_models.py`
- `oms/oms_files/order_normalizer.py`
- `oms/oms_files/order_state_machine.py`
- `oms/oms_files/order_store.py`

Added:

- `oms/oms_tests/test_oms_hardening.py`
- `docs/OMS_CHANGE_SUMMARY.md`

Reviewed but unchanged: `oms/oms_files/audit_trail.py`, all existing OMS test
files, Quote Engine contracts, shared numeric validator and project test runner.

## Before live — known gaps (owned by later layers)

1. **In-flight orders without a response**: a PENDING_NEW without ack, or a
   cancel_pending without confirmation/rejection (network loss), stays in WAIT
   forever. Needs a timeout plus reconciliation against the exchange's open
   orders (sync_state UNCERTAIN). Largest remaining gap.
2. **Restart after crash**: the store is in memory; orders live on MEXC are
   unknown after a restart. Simplest policy: cancel all open orders on the
   symbol at startup, then start from an empty store.
3. **Retries** reuse the same PreparedCommand / client_order_id; never prepare
   a new PLACE for a retry.
4. **processed_at_ms** must come from a monotonic local clock (adapter).
5. **Unknown orders**: an event for a client/exchange id not in the store
   (manual order, previous session) raises in the response handler; the
   adapter must filter or log it.
6. **Rate limits / action budget**: cancels before places, cap per cycle.
7. **Memory growth**: processed fill ids and the audit trail grow unbounded;
   prune / flush to JSONL in phase 5E.

Items 1 and 5 can be provoked on purpose in Paper Execution (lost ack,
event for an unknown id) before any real money is involved.
