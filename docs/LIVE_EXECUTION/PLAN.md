# Live execution on Hyperliquid: plan

Written 2026-10-29. Goal: when a pre-registered verdict confirms a strategy (from 2026-11-16: V2, M1, M2, M3; V1 from
2026-11-17), the operator can run it with real money the same week, small first, with limits the code enforces.
No strategy is confirmed today; this plan builds the execution path, not a strategy.

## Where the code stands

- Policy, OMS, Paper, Risk and accounting run end to end on public data. The OMS already produces the exact
  Hyperliquid order actions (`oms/oms_files/hyperliquid_order_terms.py`: canonical price and size, `cloid`, maker
  only `Alo`) and journals them as `wire_action_unsigned`. Nothing signs or sends them.
- No private endpoint, key or account exists anywhere in the project (every config says
  `NO_ORDERS_NO_SIGNING_NO_CREDENTIALS`). The orchestrator may never call private endpoints (AGENTS.md).
- Taker orders (the start purchase, M3's stop and switch) exist only in the lab and in Paper, not as venue actions.
- Runs stop on any host restart and cannot be resumed; the research runtime is Windows-only
  (`stark_runtime\py3.14.7-sqlite3.54.0`). `vps_qualification` is a market-data provider check, not a host.

## Safety rules for every phase

1. **Keys belong to the operator.** A Hyperliquid API (agent) wallet, created and approved by the operator in the
   Hyperliquid app, which can trade but cannot withdraw. Claude never sees, types or stores a key. The key lives only
   on the host that trades, outside Git, logs and journals; the code reads it from one file or environment variable.
2. **A separate executor.** A new venue component signs and sends only actions that passed the existing OMS checks
   (`verify_order_action`) and Risk; the orchestrator keeps deciding and never touches the key.
3. **Reconcile, then act.** Every cycle compares the bot's balances, open orders and fills with the exchange's; any
   difference halts new orders and cancels open ones.
4. **Limits in code, not in memory.** Per-order notional cap, per-pair and total exposure caps, a daily loss stop
   and the operator's -10% in 14 days stop, data freshness, and a dead-man cancel (Hyperliquid's scheduled cancel
   where the account allows it, else a local watchdog). A tripped limit flattens or halts and needs the operator.
5. **Testnet before mainnet, tiny before real.** Each phase has an exit test; nothing skips a phase.

## Phases

| Phase | What | Exit test | Estimate |
|---|---|---|---|
| P0 Host | The operator's Windows PC (operator decision 2026-10-29: no VPS; the existing `stark_runtime` stays the runtime): Windows Update paused, sleep off, clock sync checked; resume of a stopped run from its journal (today runs cannot resume), so a restart costs minutes, not the run | A Paper run survives a forced restart and resumes | 2-4 days |
| P1 Read-only account | Public info endpoints with the operator's address only, no key: spot balances, open orders, fills, user fills stream; a reconciliation module against the bot's accounting | 24 h of reconciliation on the operator's real (idle or manually traded) account with zero unexplained difference | 2-3 days |
| P2 Signing on testnet | The executor: L1 action signing for `order` and `cancel` (the official Hyperliquid Python SDK, pinned, used only for signing, or an audited equivalent), nonces, rate limits, response handling; taker `Ioc` orders with a price cap for start, stop and switch; kill switch | On testnet: 48 h of a G2 Paper twin sending real testnet orders, every fill reconciled, every forced error (reject, timeout, stale data, restart) ending in a safe state | 4-6 days |
| P3 Mainnet pilot | Mainnet with the minimum the venue accepts (10 USDC orders), one pair, the live G2; Paper runs in parallel on the same data | 72 h with zero reconciliation differences; real fills vs Paper fills measured (the lab-to-Paper-to-live gap) | 3 days |
| P4 Confirmed strategy | Only after a verdict confirms a candidate: its rules in the runner (M3 needs the daily rotation, the -2% stop and the switch; M2 the capital fraction), the operator's capital and limits, a live Paper twin | Operator decision; then the same reconciliation and limits | after 2026-11-16 |

P0-P3 fit before 2026-11-16 if nothing else is in the way. P4 starts only on a confirmed verdict; with none, the
built path stays ready for any later strategy and nothing is traded beyond the P3 pilot.

## What the operator does

- Keep the PC on during runs: Windows Update paused, sleep disabled (P0).
- Create the API wallet in the Hyperliquid app and place its key on the host (P2 testnet, P3 mainnet), following a
  runbook written in P2.
- Decide the capital and the limits for P3 and P4. Claude is not a financial adviser: how much to trade and which
  risk to take are the operator's decisions; the code makes sure the declared limits hold.

## Not in this plan

Perps (only H1/V2 would need them, and only if V2 passes), MEXC, leverage on spot, and any strategy change.

## Status

- P1 code (2026-10-29): `venue/venue_files/hyperliquid_account.py` (read-only account reader: spot balances, open
  orders, fills paged and parsed by the accounting fill parser, non-funding ledger updates; only info queries are
  allowed), `account_reconciliation.py` (per-token balance identity; OK / UNEXPLAINED / AMBIGUOUS) and
  `account_watch.py` (the 24 h exit test). Unit-tested on scripted responses; the field names of the account
  responses are checked for the first time on the operator's address, the first step of the exit test.
