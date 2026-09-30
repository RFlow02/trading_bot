# Decisions

Verified: 2026-10-01 · code HEAD `5ef7712`.
ACTIVE = enforced behavior; TEMPORARY = provisional current modeling boundary; DEFERRED = absent future capability. "Why" identifies comments/invariants; excluded alternatives describe incompatible behavior, not an invented history of design discussions.

| Decision | Why / evidence | Excluded alternative | Consequence | Status |
| --- | --- | --- | --- | --- |
| Single exchange-time axis | Market schedule equals payload exchange time (`paper_models.py`). | Venue scheduling on feed receive time. | Paper clock/order lifecycle times are exchange ms. | ACTIVE |
| Feed delay outside Paper | Venue/model comments separate occurrence and observation. | Shifting matching events by feed latency. | Strategy observation/report clocks need external handling. | ACTIVE |
| Deterministic event priority | `event_queue.py`: trade 0; BOOK/TOP 1; arrival 2; ACK 3; cancel arrival 4; effective 5; sequence breaks ties. | Insertion order across priorities. | Trade precedes same-ms arrival/cancel effective; BOOK precedes arrival. | ACTIVE |
| Direct-trade causal checks | Clock equality plus last processed priority key. | Past/future trades or same-ms trade after arrival/ACK. | Reject/invalidate; distinct same-ms trades still legal. | ACTIVE |
| Processing errors fail-stop | Advance/direct exceptions set failed; public mutators check it. | Continue partially applied batch. | No rollback or partial AdvanceResult; discard invalid-run economic results. | ACTIVE |
| Separate venue and OMS lifecycles | Paper statuses versus OMS statuses/cancel_pending. | Shared enum or venue existence only after ACK. | Venue can fill/cancel before OMS receives ACK. | ACTIVE |
| Fill before ACK proves acceptance | Handler accepts pending order using fill exchange ID. | Reject authentic early fill. | Apply once; same-ID late ACK is idempotent. | ACTIVE |
| Cancel is asynchronous | OMS flag; Paper arrival/effective events. | Remove exposure at submission. | Partial fills continue; trade wins same-ms effective-cancel race. | ACTIVE |
| Through-price prints exhaust better levels | Crossing matcher/book ledger. | Exact-price touches only or full volume per order. | Better own orders fill best-price first using shared volume; crossing can resolve UNKNOWN. | ACTIVE |
| LEVEL/EMPTY/UNKNOWN distinct | `_level_knowledge()` and queue tests. | Missing/ambiguous level becomes empty. | Exact-price UNKNOWN opportunities are not fills. | ACTIVE |
| Recency wins; same-ms ambiguity stays UNKNOWN | Newer exact level overrides older TOP; newer TOP can empty/invalidate levels; contradictory same-ms inside-spread evidence ambiguous. | Always favor LEVEL or TOP. | Tested BID/ASK insertion invariance; TOP at/behind best alone supplies no size. | ACTIVE |
| Arrival queue uses displayed residual / EMPTY | Snapshot minus intervening external trades. | Touch → full fill or unseen level → 0. | Missing evidence remains UNKNOWN. | ACTIVE |
| Dynamic known queues only decrease from size | Snapshot cap; later activity elsewhere preserves FIFO. | Reset to every snapshot. | Aggregate depletion/cancellations cannot be attributed separately. | ACTIVE |
| Unknown FIFO restored only by proven emptiness | Zero authoritative size or uncontradicted inside-spread TOP; positive size lacks FIFO history. | Initialize existing UNKNOWN from positive snapshot. | New-arrival LEVEL and existing unknown FIFO position differ intentionally. | ACTIVE |
| Record unknown opportunities | `UnmodeledFillOpportunity`: order, trade, available_quantity, reason. | Silent fill/zero assumption or abort on every UNKNOWN. | Coverage diagnostic for volume reaching order; not execution/accounting. | ACTIVE |
| Trade dedup scope is (symbol, trade_id) | `_seen_trade_ids` and tests. | Global ID scope or dedup by identical payload. | Repeat raises; distinct IDs/symbols legal; absent IDs need external exactly-once delivery. | ACTIVE |
| Conserve market volume | Matching shares quantity; book gets unabsorbed remainder. | Subtract full book volume plus our fills; reuse later. | One unit funds only one allocation. | ACTIVE |
| Mandatory per-symbol amount_steps | Runtime constructor/order/trade/BOOK/TOP checks. | Missing-symbol bypass or off-grid rounding. | Copy actual OMS amount_step; Paper cannot verify provenance. | ACTIVE |
| Exact fill completion / checked float boundaries | Shared `common/quantities.py` in Paper/OMS application. | Absolute/relative epsilon or float-rounded completion. | Emit actual delta; unrepresentable values fail; Paper retains 15-digit limit. | ACTIVE |
| Numeric migration not universal | Remaining-quantity property/normalizer retain legacy float boundaries. | Claim all OMS arithmetic is checked/exact. | Explicit open integration gap; broad representation change not settled. | TEMPORARY |
| Configurable book age | Freshness helpers, max_book_age_ms default 1000. | Infinite freshness or new queue initialized from stale book. | Age uses simulation time; established FIFO not erased solely by age. | ACTIVE |
| No same-level shared own queue | Trade target rejects >1 active matching own order. | Independently consume identical queue/volume. | Placements may coexist; exact-price processing fails explicitly. | ACTIVE |
| Empirical fill/latency calibration | Roadmap §5C L2/L3; no fitted driver/model present. | Unit tests imply venue realism. | Calibrate queues, hidden liquidity, delays and fill quality with data/replay. | DEFERRED |
| Preserve separated quote adaptations | generate_quotes(): volatility → inventory → depth; AGENTS research boundary. | Directional Flow/OBI quoting or mixed capacity/ratio/skew roles. | Preserve strategy; cohort ranks do not claim profitability. | ACTIVE |

Sources: `paper_execution/paper_files/{paper_exchange,paper_models,event_queue,book_state}.py`; `oms/oms_files/{order_state_machine,execution_response_handler,order_models,order_normalizer}.py`; `common/quantities.py`; `quote_engine/quote_files/{quote_engine,inventory}.py`; corresponding tests; `AGENTS.md`; roadmap §5C. Brace notation expands filenames.
