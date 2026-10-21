# Hardcoded parameter inventory

The exhaustive AST index `EVIDENCE/HARDCODED_LITERAL_INDEX.json` gives file, one-based line, enclosing consumer, exact literal, source context, ownership class and disposition for every numeric literal (including numeric strings) in the requested runtime perimeter. Test folders are excluded. Structural numbers, unit conversions and mathematical coefficients are included so omissions are inspectable. The index labels are rule-based ownership triage, not a claim that every number is a tunable parameter or that automated classification proves correctness.

Classes: A protocol/mathematical/safety invariant; B venue constraint; C versioned Research parameter; D Strategy parameter; E runtime/resource configuration; F causally estimated value. Risk protections remain explicit operational configuration under their existing owner; Research cannot tune them.

## Manually reviewed behavioural consumers and destinations

| Consumer | Current value / role | Class | Decision / configuration destination |
|---|---|---|---|
| research_evidence.replay_symbol | horizons 1/5 s; entry 250 ms; future lag 250 ms; deque1000 | C/E | Frozen legacy contract preserved. New engine uses TemporalConfig horizons/entry/future plus explicit event/output budgets. No change to old MEXC float matching. |
| research_evidence.validate_checkpoint_channels | entry 250 ms; history1000 | C/E | Legacy recorder/checkpoint identity preserved; no retroactive reinterpretation of saved checkpoints. |
| research_evidence.rebuild | 500/200 ms schedules, 20000 deadlines | C/E | Frozen replay comparison grids and resource cap, retained. Arbitrary new horizons belong to the new engine, not checkpoint frequency. |
| hyperliquid_observation_profile.profile_contract / observed_quote_events | legacy entry/future250ms; freshness caller<=60s | C | Actual-source projection reused; ResearchLimits fixes the upstream freshness. New temporal profile adds separately hashed measurement rules. |
| hyperliquid_observation_profile.depth_persistence_proof | 2s interval integration cap | C | Historical depth gate semantics, retained; unrelated to markout lag or operational freshness. New depth protocol requires its own future qualification. |
| hyperliquid_v2_evidence.profile_from_channels | returns1s/.25s; vol5; depth/strategy feature constants .1,[10,100],1,5,2; markout1/5 | C/D | Native profile/gates unchanged and comparable. Temporal adapter consumes its own result family; it does not replace these features. |
| hyperliquid_v2_evidence.build_window | wall/mono divergence250ms | C/A | Acquisition clock invariant preserved. New engine clock_tolerance_ns concerns source freshness and is a different parameter. No conflation. |
| hyperliquid_v2_evidence.build_window | schedules OBSERVED/500ms/200ms | C | Frozen native replay/checkpoint comparison retained; new observations are real events, never grid interpolations. |
| ResearchLimits | ticker/depth/trade8s; sample500ms; band10bps | C | Already typed and preregistered. Coarse admission/acquisition predicate remains distinct from temporal entry/matching. No hidden Risk propagation. |
| ResearchLimits | queue256; frames30000; events60000; campaign200000; raw/evidence128MiB; RSS768MiB | E | Existing typed resource budgets preserved. New engine has independent per-window bounds plus campaign evidence preflight. |
| validate_plan | 1..12 windows;1..6 coins;1200s/window;4096 checkpoints;8MiB checkpoint estimate;200..2000ms sample | C/E | Frozen design/resource constraints preserved. Multi-minute horizons can be censored when acquisition is shorter. |
| validate_plan | >=3 windows,>=2 regimes; UTC8h labels | C | Independent scientific design, retained. Neither extra markouts nor relaxed matching substitutes for it. |
| validate_plan / economic policy | maker .0004 / roundtrip>=8bps; margin/unwind/latency scenario | D/C | Explicit Campaign/economic inputs and conservative fee floor preserved; no assumed rebates. These are scenario costs, not empirically verified account fees. |
| research_selector_v2.summarize_side / evaluate_campaign | 10s blocks;20 blocks;missing<=.2;coverage>=.8;1/5s | C | Native V2 frozen. New StatisticsConfig provides explicit parameters for the separate temporal shadow. |
| research_selector_v2 | 4 cells; Z2.2414027276049464; alpha.05 | C/A | Native fixed-family protocol preserved. New adapter computes family=2H and corresponding bound. No copying fixed4 to arbitrary horizon counts. |
| research_selector_v2.median_interval | 40*binomial-tail<=2**n;max4096 | A/E | Exact >=95% interval and bounded combinatorics reused; not an arbitrary missingness knob. |
| research_selector_v2 | sensitivity prefixes6/10/20/50;extreme trim1/20 | C | Historical diagnostic protocol unchanged. New shadow reports core uncertainty/regime/lag diagnostics; not all legacy auxiliary views are cloned. |
| pair_metrics_updated | default max lag.25 in returns/markout; percentile.25/.50/.75/.90; risk/volatility formula coefficients | C/A | Legacy pure functions retained and indexed individually. New matching no longer depends on these defaults; volatility feature migration is outside this scoped temporal contract. |
| market_observer.observe / public APIs | sample interval, volatility horizon/window, gap limit, horizons and lag | C/E | Already explicit function inputs; preserve default callers. Normalized adapter is reusable for MEXC without replacing its qualified recorder path. |
| hyperliquid_policy.CampaignConfig / risk_config | freshness5000ms; decision80ms; reorder1000ms; fees.0004; virtual3000/per-pair1000;drawdown.10;inventory cap.95 | D/E/A | Existing operational inputs/rules retained byte-for-byte. No Research override or adaptive permission. |
| quote_engine.quote_files | volatility/inventory/depth thresholds, grid levels, spacing, target sizes, formula factors | D/A | Existing typed Strategy configs and U1-Faithful contracts remain owners. All residual numeric contexts indexed; no strategy redesign. |
| risk.risk_files | explicit RuleConfig thresholds; validation bounds0/1; precedence and reason maps | A/E | Existing typed RiskConfig is authoritative; no implicit enabled limits, relaxation or temporal linkage added. |
| hyperliquid_spot / snapshot_feed | precision/szDecimals/touch/snapshot shape/full5 or20 feed limits | B/A | Venue constraints and input validation, never user-adapted Research values. Snapshot semantics unchanged. |
| hyperliquid_public.public_frames | connect20s;heartbeat15s;receive<=20s;backoff<=8s;queue256;reconnect budget | E | Transport runtime policy retained. New engine consumes explicit health; does not infer continuity or repair feed gaps. |
| market_data telemetry / workers | queue waits.05s;worker close3s and related waits | E | Technical lifetime/resource policy retained and indexed. No economic adaptation. |
| orchestration lifecycle/monitoring/recovery | existing deadlines, caps, thresholds, IDs and state transitions | E/A/D | Owned by frozen plan/control plane/operational risk. New selector can only add a veto. |
| common.temporal_config | complete explicit matching, estimator, statistics and resource defaults | C/E | Migrated central V1 immutable contract; full effective payload included in every report. |
| common.temporal_cadence | quantile/MAD proposal, clamped entry/lag; warm-up/regime reset | F | Derived only from previously available real quotes within C-configured limits. No price interpolation or outcome fitting. |
| all modules | ns/ms/s conversions; bps10000; percentages100; MiB1024; side signs; algebra/index0/1/2 | A | Structural or mathematical roles; do not expose arbitrary knobs. Exact source context resolves values also used as caps. |

## Residual hardcodes and scope

The architectural migration is intentionally additive. Frozen native market features, gates, acquisition clock checks, historical recorder settings and runtime retries remain in their existing owners. Their values and exact consumers are identified above and in the exhaustive index; none is claimed to be globally configurable through the temporal engine. A system-wide unification of all Strategy, Risk, transport and Research settings would change multiple qualified contracts and is not needed to remove hardcoded temporal matching from the new reusable path.

The machine index contains provisional cases labelled `REVIEW_CONTEXT` or `PRESERVED_RUNTIME_LITERAL`: use the exact statement and this ownership map, not its category alone, when editing that subsystem. It is an inventory of source occurrences, not a certified semantic data-flow proof. New temporal horizons, entry/future budgets and adaptive settings are fully migrated. Legacy semantic defaults stay versioned by their existing protocol/source pin, with explicit rollback rather than silent numerical substitution.
