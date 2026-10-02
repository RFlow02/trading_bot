# Stark Trading Bot

## Architecture

System architecture: Pair Selection → Market Data → Research → Validation →
Quote Engine → OMS → Paper Execution → Risk → Capital.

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
- Run `python -B run_tests.py` after relevant changes.
- Never weaken, delete, skip or bypass tests merely to obtain a green suite;
  do not change tests to accommodate unintended behavior changes.
- Keep network/live tests opt-in.
- Historical baseline before the orchestration refactor: 343/343 deterministic tests.

## Repository Layout

- Code packages: market_data/, pair_selection/, quote_engine/, research/, common/.
- Project documents (roadmap, fix notes, issues): docs/.
- Research run outputs (UTF-8 text): research/outputs/.

## Repository Safety

- Never commit secrets, API keys, credentials or local environment files containing them.
- Do not rewrite Git history unless explicitly requested.
- Preserve unrelated user changes and untracked files.

## Scoped Changes

- Report unrelated bugs, technical debt or architectural issues separately;
  do not silently change their behavior during a scoped task.
