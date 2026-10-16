# D-LR-9: Bounded trade-ID dedup in `MexcCausalDriver` (proposal)

**Status:** analysis and proposal only, 2026-10-16. Nothing in this branch changes behavior.

> **Decision update (2026-10-16):** the time-window deviations D0/D1/D2 (§4.4) are **not
> approved**. Option A4, the on-disk ledger, is the main solution. Its design and qualification
> plan are in `D_LR_9_A4_TRADE_ID_STORE_DESIGN.md`. §2 (measurements) and §3 (why the ledger
> exists) stay valid. §4 is kept as archived analysis only.

**Scope:** `market_data/market_files/mexc_causal_driver.py` (the `_trade_ids` / `_trade_id_bytes`
ledger), its wiring in `research/run_mexc_supervised_paper.py`, and the offline verifier
`recovery/recovery_files/execution_evidence.py`. It does not touch frozen profiles, Risk, OMS,
E3B-4, or Paper semantics (`_check_new_trade_id` and D-LR-6 stay as they are).

**Reproduction:** `research/ER05_LONG_RUN_BOUNDED_MEMORY/lr_trade_id_rates.py` (offline, reads
archived frames only). The output is in `research/ER05_LONG_RUN_BOUNDED_MEMORY/results/TRADE_ID_RATES.json`.

---

## 1. Problem

The driver keeps an append-only ledger `trade_id → identity(price, quantity, side,
exchange_ts, opaque deal fields)`. It fail-stops with `TRADE_ID_CAPACITY_EXCEEDED` after
`max_trade_ids` (default 10 000) distinct IDs, or with `TRADE_ID_BYTE_CAPACITY_EXCEEDED` after
8 MiB of accounted identity bytes. D1.2 documents this as intentional for short supervised
sessions: no eviction, no TTL, no rollover (`docs/D1_2_VERIFIED_BOOK_CAUSAL_DRIVER.md` §
"Limiti e invalidazione"). `validate_paper_plan` caps `trade_retention_limit` at 10 000, so the
driver limit cannot be raised through the plan.

The 100k-cycle offline soak (`stark_evidence/mec_20261016/c_soak_flat_100k.log`) stopped on
`TRADE_ID_CAPACITY_EXCEEDED` at one trade per cycle. Per the soak's tracemalloc attribution, the
ledger grew by about 7.5 MiB per 18k IDs, about 437 B per ID. The driver's own accounting gives
about 570 B per ID (§2.3).

## 2. Measured live ETH/USDT trade rates (archived evidence, no network)

### 2.1 Corpus

The corpus has 25 live ETH/USDT captures under `stark_evidence`, recorded 2026-10-11 to
2026-10-14. Together they hold **33 739 distinct trade IDs over 3.54 h** of receipt time. A
capture counts as live when every ID has the native `<n>X<k>_<n>X<k>` form. Excluded:

- Byte-identical copies: `d1_4b3/d14a_original`, `trial*/analysis/copy`, `first_paper_lasttrade_forensics/copy`.
- Synthetic fixtures (`fwd*`, `mec*`, `long_run_timed`, `halt_progressive`), whose IDs look like `t0`.

The two `er05_e2a` captures are the only long ones. They are multi-symbol raw captures, decoded
offline with the pinned `MexcD1Decoder`, and only ETHUSDT frames are kept.

| Capture | UTC window | Duration | Distinct IDs | IDs/h | 10 000th ID reached |
|---|---|---|---|---|---|
| `er05_e2a/run_20261014_102759` | 10-14 08:28–10:28 | 7 206 s | 18 314 | 9 149 | **4 241 s (70.7 min)** |
| `er05_e2a/run_20261014_091824` | 10-14 07:18–08:14 | 3 379 s | 9 315 | 9 925 | not reached |
| 23 short sessions (trial2–5, d1_4b4–10, preflights, stress) | 10-11 to 10-12 | 4–352 s each | 12–1 345 | 3 931–16 900 | – |
| **Pooled** | | 12 731 s | 33 739 | **9 541** | |

New IDs per 10 minutes in the 2-hour capture: 1 325, 1 896, 1 326, 1 325, 966, 1 405, 1 666,
1 528, 1 295, **2 546**, 1 719, 1 306. That is 5.8k to 15.3k per hour. Bursts:

- Busiest 60 s: 616 new IDs.
- Busiest 600 s: 2 759 new IDs.
- Busiest exchange-time minute: 572 trades.
- Largest single frame: 65 deals.

### 2.2 Session length before the cap (count cap = 10 000 binds first)

| Rate assumption | IDs/h | Time to 10 000 IDs |
|---|---|---|
| Measured directly (2 h capture, from first frame) | – | **70.7 min** |
| Pooled mean | 9 541 | 63 min |
| Busiest 10-min bucket, sustained | 15 276 | 39 min |
| Busiest short session, sustained | 16 900 | 36 min |
| Busiest 60 s, sustained (upper bound, unrealistic) | 36 960 | 16 min |

**Conclusion:** at today's ETH/USDT activity, a supervised session that gets past bootstrap
lasts **about 35–70 minutes** before the driver fail-stops. A 2-hour session cannot complete:
the one 2-hour capture would have stopped at 70.7 min. The sample is two days in October 2026,
mostly European morning hours. Busier regimes would shorten this further.

### 2.3 Byte cap

The driver's formula (`512 + len(id) + len(price) + len(quantity)` plus opaque fields) gives
**567–573 accounted bytes per ID**. 8 MiB therefore holds about 14 700 IDs, so the count cap is
reached first. The soak's tracemalloc measured about 437 B per ID. Either way, about 4–5 MiB per
hour at the pooled rate.

### 2.4 Re-delivery and ordering in the corpus

- **0 identical duplicates and 0 conflicting duplicates** among 33 739 IDs.
- **0 exchange-timestamp regressions**: every deal, in receipt order, within and across frames,
  had `exchange_timestamp_ms` ≥ the running maximum.
- All captures were a single transport generation. Today's driver fail-stops on any new
  generation or reseed, so reconnect re-delivery cannot reach one driver.

None of this is a guarantee. D1.1 already notes that MEXC documents trade IDs and timestamps but
promises no uniqueness, completeness or dedup policy (`docs/D1_1_FEED_VALIDATION_CAUSAL_EVIDENCE.md`).

### 2.5 Trade IDs are not a usable clock (negative result)

Each ID looks like `A X i _ B X j`. A and B behave like 64-bit snowflake order IDs: `A >> 22`
plus an epoch of about 1 615 782 235 800 ms gives a millisecond time. The `X` suffixes count
fills on each order.

- For 33 717 of 33 739 trades, the newer of A and B encodes a time less than 1 s before the trade
  timestamp (min 40 ms, p50 63 ms, p99 at most 83 ms in every capture).
- For **22 trades**, all in one burst of `run_20261014_102759`, **both components are hours
  old**, up to 10.8 h. One order, `738836399226048512X1..X9`, matched other old resting orders.
- In the 2-hour capture, the first component decreases 786 times across 18 314 IDs.

So the ID neither bounds the trade time nor orders trades. A design that infers "old ID ⇒ old
trade" would fail-stop about once per 1 500 trades, and the structure is undocumented. IDs stay
opaque, as `journal_index.py` already assumes.

## 3. Why dedup needs a ledger, and what D-LR-6 already covers

1. **Exactly-once contract downstream.** `PaperExchange._check_new_trade_id` raises "duplicate
   trade_id: each trade must be delivered exactly once". `MarketEventAdapter` treats
   `accepted_trade_indices` as "the driver's authoritative deduplication", and it is the only
   trade deduplicator before Paper. Without the driver ledger, a single benign identical
   re-delivery would terminate the Paper session.
2. **MEXC re-delivery semantics are not specified.** The 100 ms aggregated deals channel
   (`spot@public.aggre.deals.v3.api.pb@100ms`) has no documented exactly-once, ordering or
   replay contract. Re-delivery could come from batch-boundary repetition, server replay on the
   same subscription, or (if a future driver allowed it) resubscription. Only the first two can
   reach today's single-generation driver, and neither has been seen. The ledger is a defensive,
   evidence-level control.
3. **Conflict detection.** The identity includes the opaque deal fields (tag 6). The same ID
   with different content is `TRADE_ID_CONFLICT`, terminal before the CCXT trade cache mutates
   (D1.2 conservative policy). An exact conflict check over all history needs all history.
4. **Evidence contract.** `accepted_trade_indices` is part of the semantic `prefix_sha256`
   chain. `execution_evidence.py` re-derives acceptance offline with an unbounded identity map
   and fails with "captured admission differs from native trade identity" on any mismatch.
5. **What D-LR-6 covers and what it does not.** In checkpoint v4, Paper writes a `TRADE` index
   row `[symbol, trade_id]` in the same transaction as each `PAPER_FEEDBACK_OBSERVED` that
   processed a `MARKET_TRADE`. Paper keeps only non-durable IDs in RAM, and checks RAM or index.
   v2/v3 keep every ID in RAM. The index therefore contains **exactly the trades Paper
   processed**. It does **not** contain:
   - pre-session trades (exchange time ≤ the start frontier and available before
     `session_start`), which the adapter counts and never offers;
   - any trade in shadow, probe or recovery-shadow runners, which have no Paper;
   - the driver's job of turning identical re-deliveries into non-events rather than fail-stops.

   The correction recorded for D-LR-6 applies here as well: *no bounded RAM structure can give
   exact dedup on opaque IDs*. A bounded driver ledger must therefore fail closed on what it can
   no longer certify, and rely on a durable backstop for the rest.

## 4. Proposed design: horizon-bounded ledger with a pre-session pin (opt-in)

### 4.1 State and parameters

- `trade_id_horizon_ms` (H): a new optional plan key. If absent, behavior is exactly today's
  append-only ledger, so frozen profiles and every existing runner are unchanged. Proposed
  default when enabled: **60 000 ms**, valid range [5 000, 600 000].
- Activation call: `MexcCausalDriver.window_trade_ids(horizon_ms, retain_through_ms)`, made once
  by the supervised Paper runner where it creates `MarketEventAdapter`, with
  `retain_through_ms = snapshot.paper_time_ms`, the same value passed as `start_frontier_ms`.
  Before activation the ledger is append-only exactly as today, so bootstrap is unchanged.
- `_trade_ids` keeps its type. Two new pieces of state:
  - `_trade_id_order`, a deque of `(exchange_ts, trade_id, accounted_bytes)` in insertion order,
    holding only evictable entries;
  - the set of **pinned** IDs, those with `exchange_ts ≤ retain_through_ms`. Pinned IDs are
    never evicted. They are bounded by bootstrap plus Q0 time (≤ 300 s + Q0; the busiest 300 s
    in the corpus had 1 684 IDs).
- `floor = max_exchange_ts_seen − H`. The maximum already exists as `_max_event_ms`, so the
  floor never decreases.

### 4.2 Rules for each frame (the batch stays atomic, as today)

| # | Condition | Action |
|---|---|---|
| R1 | Window active and some deal has `ts < floor`, with the floor computed from the maximum **before** this frame | fail-stop `TRADE_BEFORE_DEDUP_HORIZON`; no ledger or cache mutation, no output |
| R2 | ID in ledger (window or pinned), identical identity | not accepted, `duplicate_trades += 1` (unchanged) |
| R3 | ID in ledger, different identity | `TRADE_ID_CONFLICT` (unchanged) |
| R4 | ID absent, `ts ≥ floor` | accepted; inserted (pinned if `ts ≤ retain_through_ms`) |
| R5 | Count or bytes of the live ledger over the limit | `TRADE_ID_CAPACITY_EXCEEDED` / `TRADE_ID_BYTE_CAPACITY_EXCEEDED` (unchanged strings; they now bound bursts) |
| R6 | After the commit | update the maximum; pop from the front of `_trade_id_order` while `front.ts < floor`; subtract bytes; `metrics["evicted_trade_ids"] += n` |

Eviction stops at the first entry still inside the window. A late but in-horizon entry behind a
newer head is therefore kept longer, never shorter. Keeping an entry longer is always safe.

### 4.3 Invariants

- **I1:** every accepted ID with `ts ≥ floor` or `ts ≤ retain_through_ms` is in the ledger.
  Only entries with `ts < floor` are evicted, and the floor never decreases, so an evicted ID
  stays outside the window forever.
- **I2:** the ledger holds at most `pinned + |{accepted: ts ≥ floor}| + reorder slack`. With the
  0 regressions measured, the slack is 0. The measured peak of the window part at H = 60 s is
  **616 IDs** (388 at 10 s, 1 684 at 300 s). The existing 10 000 cap then becomes a burst limit
  with about 16× headroom.

### 4.4 Safety argument, against today's driver

Take the same input stream into today's driver (T) and the windowed driver (W). The two produce
identical `accepted_trade_indices`, and therefore identical `prefix_sha256`, until the first
frame where they diverge. By I1, a divergence is possible only for a deal whose ID is unknown to
W's ledger while T would have deduplicated it or rejected it as a conflict, or for a deal older
than the floor. Every such case:

| Case | Today (T) | Proposed (W) | Downstream effect | Corpus frequency |
|---|---|---|---|---|
| **D0**: new ID arriving with `ts < floor` (more than H late) | accepted, counted in `out_of_order_trade_times` | fail-stop `TRADE_BEFORE_DEDUP_HORIZON` | Paper would usually stop it anyway (CycleClock `LATE` when `ts ≤` frontier) | 0 (0 regressions) |
| **D1**: identical re-delivery of an evicted ID (same ts, so `ts < floor`) | silently not accepted | fail-stop `TRADE_BEFORE_DEDUP_HORIZON` (R1) | availability loss, never double counting | 0 |
| **D2**: evicted ID re-delivered with a **new** `ts ≥ floor` | `TRADE_ID_CONFLICT` | passes the driver | see below | 0 |

**Why D2 can never be matched by Paper as a new trade.** The evicted original had
`retain_through_ms < ts_o < floor`, because pinned IDs are never evicted. So it was not
pre-session. Every accepted trade goes through the adapter, including the bootstrap backlog via
`convert_backlog`. A post-frontier trade is either offered to Paper or terminal
(`LATE_FOR_SESSION_START_FRONTIER`, CycleClock `LATE`). Once offered, the original was either:

- **processed**: then its ID is in Paper's `_seen_trade_ids` (v2/v3, or v4 before COMMIT) or in
  the durable `TRADE` index (v4 after `settle_trade_ids`); or
- **still pending/deferred**: Paper processes in `(exchange_ts, priority)` order and
  `ts_o < ts_r`, so the original is processed before the re-delivery.

In both cases the re-delivery reaches `_check_new_trade_id` and raises "duplicate trade_id",
which terminates the session. **The set of trades Paper matches is identical to today's or a
prefix of it.** Only the fail-stop reason and the layer that raises it change.

The pin exists precisely for D2. Without it, a pre-session ID re-delivered with a new timestamp
would pass both the driver and Paper, because pre-session trades never reach the index. That
would be silent double counting. Test T8 includes this negative control.

**Residual exposures, to be accepted explicitly:**

1. **D2 before Paper's check.** The adapter calls `LastTradeTracker.observe` at conversion, so a
   D2 re-delivery can appear as the venue's last trade. This lasts until Paper processes it,
   which is no later than the cycle whose target reaches `ts_r`. A readiness or venue-freshness
   decision could use it in that interval. No fill or OMS state can result from it.
2. **Runners without Paper** (shadow, probe, recovery-shadow) have no backstop, so D2 would be
   silently accepted there. **Proposal: keep the window disabled for these runners.** The key
   is only accepted by `validate_paper_plan`.
3. **D0 and D1 trade availability for memory.** Neither has been seen in 33 739 IDs. H = 60 s is
   about 60× the largest receive-versus-exchange gap observed (≤ 1.05 s, which includes host
   clock offset).
4. **Across sessions** nothing changes: each session builds a new driver with an empty ledger,
   as today (D1.2: reseed requires a new session).

### 4.5 Offline verifier

`execution_evidence.py` must re-derive acceptance with the same rules (R1–R6), using H and
`retain_through_ms` from the plan and the trial header. These values must be recorded in the
evidence. Without this mirror, any D-case would fail verification, which is fail-closed but not
equivalent. With no duplicates and no regressions, as in the whole corpus, both verifiers produce
identical acceptance.

### 4.6 Files that would change (after approval)

- `market_data/market_files/mexc_causal_driver.py`: the activation method, R1/R6, the pin set,
  and the new metric. No change while the window is inactive.
- `research/run_mexc_supervised_paper.py`: the optional plan key `trade_id_horizon_ms`, its range
  check, and one activation call next to `MarketEventAdapter(...)`.
- `recovery/recovery_files/execution_evidence.py`: mirror the window when the header records it.
- Unchanged: Paper, the journal and its index, D-LR-6, OMS, Risk, Quote Engine, frozen profiles,
  E3B-4, and the other runners.

## 5. Alternatives considered

| Option | Bounded? | Exact? | Verdict |
|---|---|---|---|
| **A1** Raise `max_trade_ids` / bytes (plan cap > 10 000) | no: about 4–5 MiB/h, about 95–125 MiB/day | yes | Acceptable **interim** for sessions of a known length (for example 50 000 IDs ≈ 5 h ≈ 21–27 MiB). Needs a validator change. Does not fix long runs. |
| **A2** Plain time window, no R1 and no pin | yes | **no** | Rejected. Silently accepts a pre-session ID re-delivered with a new timestamp, and passes old identical re-deliveries to Paper. |
| **A3** Infer trade time from the snowflake ID | yes | no | Rejected (§2.5): 22 of 33 739 real trades violate it, IDs are non-monotone, and the format is undocumented. |
| **A4** Driver-side durable ledger (SQLite) | RAM yes | yes | Fallback if D2 is not acceptable. Adds a new durable component and I/O on the feed thread inside market_data, with a lifecycle separate from the journal, which does not exist during bootstrap. |
| **A5** Keep the full identity in the window, and only a 64-bit keyed digest of every older ID (hit ⇒ fail-stop) | no (about 60–70 B/ID in a set, 7–9× denser) | fail-closed (a collision is a false stop, never an acceptance) | Possible add-on for shadow runners that want longer sessions without the D2 exposure. |
| **A6** Operational session rollover | – | yes | Status quo. Each rollover means a reseed and a new session; nothing to implement, but the 35–70 min limit stays. |

## 6. Tests the implementation would need (deterministic, offline)

All tests use the synthetic wire helpers already in
`market_data/market_tests/test_mexc_causal_driver.py` (`wrapper`, `deal`, `field`) and the timed
fixtures of `recovery_tests`. **Every existing test stays unchanged**, including
`test_id_capacity_is_terminal_without_eviction`, because the default stays append-only.

**Driver unit tests**

- **T1 Default unchanged.** Without activation, a long stream gives the same `_trade_ids`,
  metrics, `accepted_trade_indices` and `prefix_sha256` as `HEAD`.
- **T2 Activation contract.** Allowed once, only with integer arguments in range, refused after
  a failure; append-only before activation.
- **T3 Bounded growth.** 200 000 synthetic trades at 1 per 10 ms with H = 60 s: the ledger stays
  at or below `H/10 + 1 + pinned`; `trade_identity_bytes` equals a recomputation over the live
  entries; no capacity error.
- **T4 Floor boundary.** `ts == floor` is accepted, `ts == floor − 1` gives
  `TRADE_BEFORE_DEDUP_HORIZON`. The floor uses the maximum from before the frame, so a frame
  cannot raise its own floor.
- **T5** Identical re-delivery inside the window is not accepted, `duplicate_trades += 1`
  (today's semantics).
- **T6** Conflict inside the window gives `TRADE_ID_CONFLICT`, atomic, with no CCXT cache
  mutation and no output (mirrors the existing conflict tests).
- **T7 D1.** Identical re-delivery after eviction gives `TRADE_BEFORE_DEDUP_HORIZON`, atomic.
- **T8 Pin.** A pre-session ID re-delivered later with a new `ts ≥ floor` gives
  `TRADE_ID_CONFLICT`. **Negative control:** the same stream with `retain_through_ms` below the
  ID's timestamp is accepted. This shows the pin is what blocks it.
- **T9 Reordering within H.** Accepted, counted in `out_of_order_trade_times`. I1 is checked
  after every frame against a brute-force oracle (all accepted IDs with `ts ≥ floor` or pinned
  are present).
- **T10 Differential property test.** Seeded random streams mixing new, duplicate, conflicting,
  late, and re-delivered-with-new-ts deals. W must match an unbounded reference model up to the
  first divergence, and every divergence must be exactly one of D0, D1 or D2 as classified by the
  model.
- **T11** A frame with one deal below the floor rejects the whole frame (atomic).
- **T12** Capacity errors keep their reason strings, apply to live size, and are reported in
  `evicted_trade_ids`.
- **T13 Equivalence.** On a stream with no duplicates and no regressions, `prefix_sha256` and
  `accepted_trade_indices` are identical with and without the window.

**Integration (session) tests**

- **T14 D2 end to end, v4 and v3.** A post-frontier ID is evicted and then re-delivered with a
  later timestamp. The adapter offers it, Paper raises "duplicate trade_id", and the session is
  terminal. No fill, no second `TRADE` row, OMS unchanged. Negative control: a fresh Paper with
  no history accepts it, which shows the backstop is load-bearing.
- **T15** The original is deferred (`ts > target`) and the re-delivery arrives in a later frame.
  The original is processed first and the re-delivery is rejected.
- **T16 Wiring.** The runner passes the same value to `retain_through_ms` and to the adapter's
  `start_frontier_ms`. Activation before the adapter exists, or a second activation, is refused.
- **T17 Verifier.** Evidence from a windowed run verifies. Tampered `accepted_trade_indices`
  fail. Verifying with a different H fails.
- **T18 Plan.** The key is optional and range-checked. Frozen and current plans (without it)
  validate unchanged and build the driver with identical arguments. Shadow and probe runners
  refuse the key.

**Qualification (offline)**

- **T19** Re-run the 100k-cycle offline soak with the window. It must reach 100k cycles with no
  `TRADE_ID_CAPACITY_EXCEEDED`, a flat ledger, and about 0 driver growth under tracemalloc.
- **T20** Replay the archived `er05_e2a` raw captures through the windowed acceptance rule.
  Acceptance must equal append-only, the peak ledger must be about 616 at H = 60 s, and there
  must be no R1 hits.

`python -B run_tests.py` must stay green throughout.

## 7. Decisions requested

1. Approve D0, D1 and D2 (§4.4), or choose A4 (exact, durable) instead.
2. Approve the default H of 60 s and the range [5 s, 600 s].
3. Confirm the window is limited to the supervised Paper runner (residual exposure 2).
4. Optionally, approve A1 as a stop-gap (raise the plan cap) for 2–4 h sessions before D-LR-9
   lands.
