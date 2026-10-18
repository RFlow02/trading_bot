# Stark Trading Bot

## Architecture

System architecture: Pair Selection → Market Data → Research → Validation →
Quote Engine → OMS → Paper Execution → Risk → Capital.

Above them, the Session Orchestrator (orchestration/) is a serial, finite control plane:
Discovery → Pair Selector → Ranking → Eligibility → Planning → Preflight → Shadow/Paper →
Monitoring → HALT → Verification → Portfolio Reconciliation → Reevaluation.

Current development phase: Execution Architecture / Quote Engine v1.
This describes layer responsibilities, not a claim that every layer is implemented.

## Engineering Rules

- Preserve modular architecture and prefer simple, cohesive functions.
- Structural refactors must not change strategy behavior, formulas, defaults,
  public contracts or reason strings. Change behavior only when explicitly requested.
- Avoid unnecessary abstractions, frameworks and speculative optimization.

## Quote Engine Boundaries

- Quote Engine is a pure, exchange-agnostic policy layer.
- No MEXC/ccxt calls, WebSockets or persistent historical state.
- No order placement/cancellation, order lifecycle management or OMS behavior.
- No fill/partial-fill, queue or latency simulation.
- No market-data freshness supervision, P&L accounting or risk-engine duties.

## Capital Boundaries

- Total inventory controls strategic inventory state: base ratio, skew and strategic side limits.
- Executable capacity controls only physical desired-book capacity.
- Available balance controls only feasibility of new PLACE actions in the OMS.
- Existing reservations must not remove already-funded active orders from the desired book.
- Do not substitute available balance for total inventory or executable capacity.
- An orchestration cycle should derive these views from one coherent capital/order snapshot.

## Layer Responsibilities

- OMS owns desired-vs-live order reconciliation and order lifecycle.
- Paper Execution owns simulated fills, partial fills, queue assumptions and latency.
- Risk remains separate from Quote Engine.
- Freshness and stream-health supervision belong outside Quote Engine; callers
  must check state usability before generating quotes.

## Session Orchestrator Boundaries

- The orchestrator decides and supervises; it never places/cancels orders, calls private
  endpoints, generates or edits consents, or weakens Risk, Health, Clock, venue, OMS, Paper,
  Accounting or Recovery. It may only add vetoes.
- Ranking (Pair Selector score), operational eligibility and economic evaluation stay separate.
  A rank is relative to one cohort, never expected profit. The economic evaluator is replaceable
  (orchestration/economic.py); the frozen baseline never claims an edge.
- Instruments are deny-by-default: only config/instrument_qualifications_v1.json grants a mode,
  bound to the exact sources it was qualified with. Accepting a symbol in code is not support.
- The causal path receives one Instrument (common/instrument.py); ETH_USDT stays the default and
  legacy plans/consents stay ETH-only. Never derive a market id from the symbol spelling.
- Activity eligibility measures candidates against the frozen freshness limits of the plan;
  never relax Health/Risk/venue limits to admit a quiet market.
- One persistent domain per campaign history: no new Recovery root to escape a predecessor,
  no balance reset, no automatic liquidation. Residual inventory or an ambiguous launch holds
  the domain (BLOCKED_INVENTORY / QUARANTINED) until an explicit operator decision.
- Cross-symbol (flat USDT) and inventory-carry successions are prepared but not approved
  (orchestration/succession_extensions.py): keep them fail-closed until approved and qualified.

## Research Signals

- Flow Imbalance and Order Book Imbalance are research-only in Quote Engine v1.
- Do not integrate Flow/OBI without new empirical evidence and an explicit task.
- Do not add directional skew, predictive models or directional position bias
  without an explicit request backed by validation. Preserve existing inventory skew.

## Adaptive Quote Policy

- Volatility changes quote distance parameters symmetrically.
- Inventory may change quote distance and side target capacity.
- Depth-aware sizing may reduce target notional, never increase it.
- Preserve gate precedence and adaptation order: volatility → inventory → depth sizing,
  unless a task explicitly requests a behavioral change.

## Testing

- New strategy features require deterministic tests.
- Structural refactors must leave existing tests green.
- Run `python -B run_tests.py` after relevant changes. Faster, same collection, verified by test identity:
  `python -B -s -m tools.run_suite FULL` (also INTEGRATION and FAST; see docs/ENGINEERING_OPTIMIZATION_V1).
  Do not edit the tree while a suite runs: in-suite discovery tests re-collect it.
- Never weaken, delete, skip or bypass tests merely to obtain a green suite;
  do not change tests to accommodate unintended behavior changes.
- Keep network/live tests opt-in.
- Historical baseline before the orchestration refactor: 343/343 deterministic tests.
- run_tests.py collects orchestration/orchestration_tests; the offline orchestrator workflow is
  `python -E -s -B -m orchestration.offline_demo --output DIR` (DIR outside the repository).
- Orchestrator mutation matrix: `python -B -s -m orchestration.mutations --checkout CLEAN_CHECKOUT --output DIR`.

## Repository Layout

- Code packages: market_data/, pair_selection/, quote_engine/, research/, common/, integration/,
  oms/, paper_execution/, accounting/, risk/, recovery/, orchestration/.
- Versioned configuration (instrument registry): config/.
- Project documents (roadmap, fix notes, issues): docs/.
- Research run outputs (UTF-8 text): research/outputs/.

## Repository Safety

- Never commit secrets, API keys, credentials or local environment files containing them.
- Do not rewrite Git history unless explicitly requested.
- Preserve unrelated user changes and untracked files.

## Scoped Changes

- Report unrelated bugs, technical debt or architectural issues separately;
  do not silently change their behavior during a scoped task.
