# Stark Trading Bot

A crypto trading system built end to end in Python (market data, quoting, order management, simulated execution,
risk, accounting, crash recovery) together with a pre-registered research programme that tested market making,
grids, funding carry, trend following and two cross-sectional perp rules on MEXC and Hyperliquid, and the grid on
US index ETFs.

**It has never traded real money.** There is no signing code, private endpoint, key or account anywhere in the
repository. Everything runs on public market data, in Paper (simulated execution) or in an offline lab.

**The honest summary of the research: no tested strategy met the goal** of a steady net return well above a passive
one. Most were measured to earn what their risk pays and no more. The results, including the negative ones, are the
main output of this project; see [Results](#results).

## What is here

| Layer | Package | Role |
|---|---|---|
| Pair selection | `pair_selection/` | Screens and ranks markets from public data; a rank is relative, never an expected profit |
| Market data | `market_data/` | MEXC and Hyperliquid public feeds, order-book integrity checks, stream supervision |
| Quote engine | `quote_engine/` | Pure, exchange-agnostic quoting policies (volatility, inventory and depth adaptation; grid policies) |
| OMS | `oms/` | Desired-vs-live order reconciliation, order state machine, venue order terms |
| Paper execution | `paper_execution/` | Simulated exchange: fills, partial fills, queue assumptions, latency |
| Accounting | `accounting/` | Balances and P&L rebuilt from fills |
| Risk | `risk/` | Pure rule evaluation with a forward-only hard-stop latch; fails closed on any error |
| Recovery | `recovery/` | Durable SQLite journal, checkpoints, sealed evidence, session succession |
| Replay | `replay/` | Raw market recording and deterministic replay |
| Integration | `integration/` | The decision cycle that wires the layers together, clocks, risk gate |
| Orchestration | `orchestration/` | Serial control plane: discovery, eligibility, planning, supervision, halt, verification |
| Venue | `venue/` | Read-only Hyperliquid account reader and reconciliation (info queries only) |
| Research | `research/` | Strategy labs, runners and analyses |

The layer boundaries and the rules for changing them are in [AGENTS.md](AGENTS.md).

Size: about 189,000 lines of Python in 996 files, of which about 89,500 are tests (5,182 deterministic tests in
330 modules).

## Method

Every economic claim in this repository follows the same protocol:

1. **Pre-registration.** The rule that decides (metric, threshold, data window, consequence) is written and
   committed before the data is looked at. The results document cites that commit.
2. **One run per verdict.** A decisive test runs once. Numbers computed on data already seen are labelled
   "descriptive, decides nothing".
3. **Stop criteria.** A failed screen ends that line; it is not re-tuned on the same data.
4. **Errors are published.** For example, the first run of the rotation test R2 reported a pass because of a wrong
   start date; it was voided, fixed with a test and rerun, and it failed
   ([docs/G2_ROTATION/RESULTS.md](docs/G2_ROTATION/RESULTS.md)).

## Results

| Strategy | Verdict | Key numbers | Document |
|---|---|---|---|
| Market making, ETH/USDT on MEXC | No edge | Capturable half spread 0.02 bps per fill; measured adverse selection 0.6 to 0.9 bps at 1 s | [research/ECONOMIC_RESEARCH_01_QUOTING_POLICIES.md](research/ECONOMIC_RESEARCH_01_QUOTING_POLICIES.md) |
| The same quote engine on Hyperliquid spot | Loses | Positive alpha on 0 of 29 pairs at 5m and 15m, also with zero fees | [docs/STRATEGY_PINE_VS_STARK/REPORT.md](docs/STRATEGY_PINE_VS_STARK/REPORT.md) |
| Adaptive grid G2 on Hyperliquid spot | Ended by its fresh verdicts | Fresh V1 (57 windows): alpha equal to a passive grid (difference -0.003). On the 4-day holdout median alpha +0.61%; on 52 training days realized cycles +11.9% against inventory -8.0% | [docs/GRID_V2_ECONOMICS/RESULTS.md](docs/GRID_V2_ECONOMICS/RESULTS.md) |
| G2 with a daily perp hedge (V2) | Failed the steadiness bar | 15 fresh days: +2.5% a year, 3 of 5 positive blocks, worst day -1.7%, drawdown 2.3%; unhedged -14% | [docs/GRID_V2_ECONOMICS/RESULTS.md](docs/GRID_V2_ECONOMICS/RESULTS.md) |
| High-return G2 searches M1, M2, M3 | M1, M2 failed; M3 confirmed on about zero | 15 fresh days: M1 -16.9%, M2 -10.2%; M3 (2% stop and coin switch) +0.023% a day mean, -0.14% total, drawdown 7.8% | [docs/GRID_V2_ECONOMICS/RESULTS.md](docs/GRID_V2_ECONOMICS/RESULTS.md) |
| G2 with coin rotation | Failed | Chosen on TRAIN, alpha -6.86% on the holdout; the revised rule R2 failed too | [docs/G2_ROTATION/RESULTS.md](docs/G2_ROTATION/RESULTS.md) |
| Spot-perp funding carry C1 | Failed its bar | About 4 to 7% a year on most pairs against a 10% bar | [docs/CARRY/RESULTS.md](docs/CARRY/RESULTS.md) |
| Slow trend following T1, BTC and ETH perps | Passed, weak evidence | 1,195 days: Sharpe 0.64, +46.0%, max drawdown 28.5%, 815 days below a previous peak; holding the coins had Sharpe 0.66 | [docs/TREND_T1/RESULTS.md](docs/TREND_T1/RESULTS.md) |
| Grid plus trend GT1 | Failed | Adding T1 lowered return and raised drawdown; daily correlation with the grid +0.43 | [docs/TREND_T1/RESULTS.md](docs/TREND_T1/RESULTS.md) |
| Breakout trend G3, 20 Hyperliquid perps | Eliminated on TRAIN | The 24 h channel turns negative when costs double; the 30-day channel does no better than random entries (p = 0.16) | [docs/G3_TREND/RESULTS.md](docs/G3_TREND/RESULTS.md) |
| Short new perp listings G4-L1 | Eliminated on TRAIN | Median event +4.9% but mean -13.2%: 31 of 139 shorts liquidated | [docs/G4_LISTINGS/RESULTS.md](docs/G4_LISTINGS/RESULTS.md) |
| Premium crowding G5, long-short perps | Eliminated on TRAIN | Sharpe -0.18; funding +13.1% taken back by price -14.1%; weekly rank correlation -0.003 | [docs/G5_CROWDING/RESULTS.md](docs/G5_CROWDING/RESULTS.md) |
| Grid G2 on US index ETFs E1 | Harvests swings, loses to holding | 2.9 years: +0.24% alpha per 10-day window, but each continuous run earns less than holding half the capital (SPY +11.5% against +31.7%) | [docs/GRID_EQUITY_E1/RESULTS.md](docs/GRID_EQUITY_E1/RESULTS.md) |

Reading these numbers:

- The grid's cycle profit is real, but it is payment for holding inventory through trends, and trends take most of it
  back.
- The G2 holdout was four days of 29 pairs that move together, and later amendments were all decided on the same
  training data. The documents say so themselves.
- T1's pass rests on two correlated coins over about three years: too few independent trends to separate a Sharpe
  of 0.64 from zero with confidence.
- All lab results use a bar model that fills on a touch, with no queue position.

**Closed.** The fresh verdicts pre-registered in
[docs/GRID_V2_ECONOMICS/PREREGISTRATION.md](docs/GRID_V2_ECONOMICS/PREREGISTRATION.md) ran once on 2026-11-19; with them the
research ends. M3 passed its rule on 15 days of one falling market: weak evidence, not an adopted strategy.

## Running it

### Requirements

- Windows. The research runtime has only been used and tested on Windows.
- Python 3.14.
- **SQLite 3.51.3 or later** (or 3.50.7+ on the 3.50 branch, 3.44.6+ on the 3.44 branch). The durable journal uses
  WAL mode and refuses SQLite builds without the WAL-reset fix. A stock Python 3.14.7 with SQLite 3.50.4 was
  tried on 2026-11-12: the journal raises `JournalCompatibilityError` and 957 tests fail or error. The project is developed against a dedicated interpreter,
  Python 3.14.7 with SQLite 3.54.0, kept outside the repository.
- Third-party packages imported by the code: `ccxt`, `aiohttp`, `websockets`, `protobuf`, `pytest`.
  [requirements.txt](requirements.txt) pins them, and what they bring in, to the versions of the development
  runtime: `python -m pip install -r requirements.txt`.

### Tests

```powershell
# every deterministic test, in parallel, each module verified by test identity
python -B -s -m tools.run_suite FULL
# sequential reference over the same collection
python -B run_tests.py
```

Last full run (2026-11-12, development runtime, 16 workers): 5,179 passed, 3 skipped, 0 failed, about 5 minutes.
Tests that need the network are opt-in and are not collected. `INTEGRATION` and `FAST` profiles are described in
[docs/ENGINEERING_OPTIMIZATION_V1/README.md](docs/ENGINEERING_OPTIMIZATION_V1/README.md).

### Offline demo (no network)

```powershell
python -E -s -B -m orchestration.offline_demo --output DIR
```

`DIR` must not exist and must be outside the repository. It runs the real pair selector and orchestrator against
fixtures: a refused instrument, a Paper session, a clean halt, independent verification, and a second campaign
blocked by residual inventory.

### Continuous Paper run on Hyperliquid (public data only)

```powershell
python -E -s -B -m research.run_hl_continuous_paper run --config config/hyperliquid_continuous_paper_g2_v1.json --output DIR --hours 72
```

Details and the end-of-run audit are in [docs/HL_CONTINUOUS_PAPER_V1.md](docs/HL_CONTINUOUS_PAPER_V1.md).

## Where things are

- `config/`: versioned configuration. Instruments are deny-by-default: only
  `config/instrument_qualifications_v1.json` grants a mode.
- `docs/`: specifications, audits, pre-registrations and results. Strategy folders hold `PREREGISTRATION.md`,
  `RESULTS.md` and an `evidence/` folder with the machine output. Some documents are in Italian.
- `research/`: runners (`run_*.py`), labs (`research_files/`) and the earlier economic research reports.
- Raw market captures and large datasets are kept outside the repository; the documents cite them by name and
  SHA-256 manifest.

## Safety and limits

- No order has ever been sent. The OMS produces the exact Hyperliquid order actions and journals them unsigned;
  nothing signs or sends them. The plan for a possible live path, not built, is in
  [docs/LIVE_EXECUTION/PLAN.md](docs/LIVE_EXECUTION/PLAN.md).
- Nothing here is investment advice, and none of the results is a recommendation to trade.
- Paper and lab fills are models. The gap between lab, Paper and a real order book has not been measured with real
  orders.
