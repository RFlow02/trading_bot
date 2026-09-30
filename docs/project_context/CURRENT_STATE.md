# Current state

Verified: **2026-10-01**. Code HEAD: `5ef7712a28f5d1b0ee5c8060b8f6b7cd5574e656`.
Branch: `refactor/quote-engine-orchestration`. Offline suite: **732 passed**, 0 failures/errors.

## Relevant checkpoints

| Commit | Milestone |
| --- | --- |
| `5ef7712` | Exact fill completion/conversion guards; resting TOP/LEVEL fixes; mandatory symbol grids. |
| `e808617` | Lot-grid inputs and LEVEL/EMPTY/UNKNOWN recency; corrected by `5ef7712`. |
| `1775b70` | Volume ledger, direct-trade causality, symbol-scoped trade dedup and prior quantity fixes. |
| `9ac0294` | PaperExchange v0 simulator added. |
| `d00567c` | Mandatory fill price in OMS responses/FillEvent. |
| `84990b9` | OMS hardening; historical review in `docs/OMS_CHANGE_SUMMARY.md`. |

## Implemented versus incomplete

| Area | Current state |
| --- | --- |
| Market data / selection | Stream lifecycle, snapshots, freshness/supervision, profiles, proxy markout decomposition, eligibility/gates/ranking implemented and tested offline. Live reports exist; transport/calibration not certified by unit tests. |
| Quote Engine v1 | Pure ladders, tick/minimum-notional handling, inventory capacity/ratio/skew, symmetric volatility and depth sizing implemented; tested contract baseline. |
| OMS v1 | In-memory diff/planner/preparer/store, lifecycle, audit, early fills, cancel races, cooldown, fill price and exact fill application implemented. Network execution/recovery/durability absent. |
| Paper Execution v0 | Exchange-time venue, caller-supplied latency, queue proxy, partial/crossing fills, dedup, conservation and global processing fail-stop implemented; 178 tests. Not calibrated to an exchange matching engine. |
| Replay / research | Quote-frame JSONL/session capture and directional validation implemented. Raw-market execution replay and integrated OMS/Paper driver absent. |
| Inventory / accounting | `InventoryState`/`InventoryConfig` and policy helpers exist. Fill-driven balances/reservations/fees/cost basis/realized-unrealized P&L not implemented. |
| Risk / operations | Independent risk engine/kill switch, live order adapter, reconciliation/restart and operational telemetry service not found. Quote capture and OMS audit provide only partial infrastructure. |

## Phase and next milestones

Current objective from the project discussion: **OMS → Paper → inventory/P&L integration**, preserving strategy and deterministic contracts. Last architectural milestone: simulated fill prices/quantities consumed by OMS with exact application and precision fail-stop guards.

Planned next steps, not existing capabilities:

1. Build OMS/Paper adapter: shared constraints, monotonic local reports, stable IDs/retries and deterministic routing.
2. Verify full market → quote → normalization → OMS → Paper → OMS scenarios, failures and numeric boundaries.
3. Specify unique-fill accounting, balances/reservations, explicit fee/cost-basis policy and `InventoryState` feedback.
4. Add deterministic P&L/markout reconciliation on executed fills and valid replay runs.
5. Capture/replay execution events for calibration; proceed toward independent risk/recovery gates in the roadmap.

## Stability, blockers and uncertainty

- No freeze/release tag exists. Quote/OMS/Paper are tested component baselines; formal freeze acceptance, calibrated fills and live readiness are not code facts.
- No failing offline test found. Adapter/accounting remain prerequisites; integration is the active development boundary.
- **Open numeric gap:** `OrderState.remaining_quantity` still uses default-context Decimal subtraction followed by unchecked float conversion. Original `1.0`, filled `1e-17` → remaining `1.0`, exact `0.99999999999999999`. Diff/coverage consume that property: review before arbitrary-precision integration/accounting. This documentation task does not fix it.
- Constraint provenance, report-clock mapping, cross-session fill-ID uniqueness and single-writer ownership are caller contracts; see [INTERFACES.md](INTERFACES.md).
- Roadmap OMS/Paper "NEXT" labels and historical test counts are superseded. Future roadmap goals remain future goals.
- Working tree was initially clean; this task adds only seven `docs/project_context/*.md` files. No production/tests changed; no commit created.

Update this checkpoint after material phase, HEAD, contract or test changes.
