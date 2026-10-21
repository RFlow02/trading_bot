# Esclusioni complete nel funnel

Le otto righe pubbliche sono conservate nei JSON completi; ogni gate contiene misura, soglia, margine, stato, ragione, provenienza e possibilità di nuova osservazione. Nessun dato viene aggiunto alle finestre congelate.

| Capture | Coin | Finestra | Durata | Coverage | Spread | Persistenza spread | Depth | Vol/spread | Proxy N |
|---|---|---|---|---|---|---|---|---|---|
| fast | @107 | observability_1 | FAIL | PASS | FAIL | FAIL | PASS | PASS | FAIL |
| fast | @142 | observability_1 | FAIL | PASS | FAIL | FAIL | PASS | PASS | FAIL |
| slow | @107 | observability_1 | FAIL | PASS | FAIL | FAIL | PASS | PASS | UNAVAILABLE |
| slow | @107 | observability_2 | FAIL | PASS | FAIL | FAIL | PASS | PASS | FAIL |
| slow | @107 | observability_3 | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| slow | @142 | observability_1 | FAIL | PASS | FAIL | FAIL | PASS | PASS | FAIL |
| slow | @142 | observability_2 | FAIL | PASS | FAIL | FAIL | PASS | PASS | FAIL |
| slow | @142 | observability_3 | FAIL | PASS | FAIL | FAIL | PASS | PASS | FAIL |

Tutti gli strumenti dei due capture restano `CAMPAIGN_INVALID`; ranking vuoto. FAST contiene una finestra di 20 s; SLOW tre finestre di 60 s nello stesso regime. Non sono esperimenti statistici positivi né un confronto simultaneo FAST/SLOW.

| Capture | Coin | Lato | Orizzonte | Validi | Missing | Censurati | Missingness | Blocchi |
|---|---|---|---|---:|---:|---:|---:|---:|
| fast | @107 | ASK | 1.0s | 1 | 3 | 2 | 75.0% | 1 |
| fast | @107 | ASK | 5.0s | 2 | 1 | 3 | 33.3% | 2 |
| fast | @107 | BID | 1.0s | 6 | 2 | 0 | 25.0% | 2 |
| fast | @107 | BID | 5.0s | 7 | 1 | 0 | 12.5% | 2 |
| fast | @142 | ASK | 1.0s | 0 | 3 | 0 | 100.0% | 0 |
| fast | @142 | ASK | 5.0s | 1 | 2 | 0 | 66.7% | 1 |
| fast | @142 | BID | 1.0s | 1 | 0 | 0 | 0.0% | 1 |
| fast | @142 | BID | 5.0s | 1 | 0 | 0 | 0.0% | 1 |
| slow | @107 | ASK | 1.0s | 25 | 26 | 0 | 51.0% | 12 |
| slow | @107 | ASK | 5.0s | 24 | 23 | 4 | 48.9% | 13 |
| slow | @107 | BID | 1.0s | 1 | 12 | 0 | 92.3% | 1 |
| slow | @107 | BID | 5.0s | 6 | 6 | 1 | 50.0% | 2 |
| slow | @142 | ASK | 1.0s | 11 | 16 | 0 | 59.3% | 7 |
| slow | @142 | ASK | 5.0s | 10 | 16 | 1 | 61.5% | 5 |
| slow | @142 | BID | 1.0s | 4 | 8 | 1 | 66.7% | 4 |
| slow | @142 | BID | 5.0s | 4 | 7 | 2 | 63.6% | 4 |

Disegno, classificazione, assunzioni, acquisizione, statistica ed economia sono riportati separatamente nei JSON `*_funnel.json`. Registry/Portfolio/Risk non eseguiti sono `NOT_EVALUATED`, mai PASS impliciti. I markout sono proxy da trade pubblici, non fill propri.

Replay storico FAST: `f21ed2551828cc11e08798651a8f2dd0b96a5c1c4987c22f40c48ad613bb516c`. SLOW: `da357dbe2482ceef4f727a7c7a084df984e723211c9eb69c08135931bd37f871`.

Le diagnostiche di timing conservano source age al trasporto, ritardo al bus, ritardo di processing e cadenza. L'età della fonte e il matching nel tempo di disponibilità hanno denominatori diversi; non vengono azzerati o confusi.

## Proprietari delle decisioni, dall'ingresso al Paper

| Fase | Funzioni e proprietario della configurazione | Condizioni e codici preservati |
|---|---|---|
| 1. Metadata | `hyperliquid_discovery.discover`, `hyperliquid_spot.instruments_from_spot_meta`; `UniversePolicy`, `plan.discovery` | Join per coin/index e token ID; `IDENTITY_UNSUPPORTED`, `QUOTE_TOKEN_NOT_SUPPORTED`, contesti ambigui invalidano l'identità globale |
| 2. Universo e prescreen | `discover`, `frozen_observation_coins`, `hyperliquid_v2_plan.validate_plan`; `min_day_notional`, `max_candidates`, identità del piano | `VOLUME_PREFILTER_FAILED`, `VENUE_REPORTED_INACTIVE`, `OBSERVATION_BUDGET_CUTOFF`, `FROZEN_OBSERVATION_UNIVERSE_NOT_CURRENTLY_ADMITTED`; nessun ranking strategico dai volumi |
| 3. Ingestione | `ResearchChannels.frame/_event`, `snapshot_core`; `ResearchLimits`, `data_profile`, `l2_fast` | Wire, orologi, trade ID, limiti frame/eventi; `HL_RESEARCH_SOURCE_CLOCK_INVALID`, `HL_RESEARCH_FRAME_BUDGET`, envelope FAST esatto |
| 4. Coverage/freshness | `ResearchChannels.checkpoint`, `CapabilityObservation`, `research_evidence.replay_symbol`, `_replay_window`; freshness e `sample_ms` del piano | Expiry da età della fonte e ricezione; checkpoint/seal esatti; `HL_CHECKPOINT_SCHEDULE_INCOMPLETE`, `HL_LIVE_OFFLINE_CHECKPOINT_DIFFERS` |
| 5. Spread e profondità | `profile_from_channels`, `gate_evidence`, `depth_persistence_proof`; `SelectorConfig`, banda Research 10 bps | Profondità minima tramite intervalli, quantili esatti sconosciuti restano null; full-band legacy distinta dal nuovo profilo |
| 6. Proxy/markout | `replay_symbol`, `build_markout_samples`, `build_post_fill_move_samples`, `observed_quote_events`; contratto nativo 250 ms/1 s/5 s | Quote disponibili causalmente, duplicati non rinnovano freshness, assenza/censura conservate; nessuna proxy convertita in fill proprio |
| 7. Sette gate | `pair_selector.evaluate_hard_gates`, `gate_evidence`; `paper_config.selector` | Min durata, coverage, spread, persistenza, depth, N per lato; max volatilità/spread. Tutti PASS richiesti; FAIL e UNAVAILABLE distinti |
| 8. Research V2 | `research_selector_v2.evaluate_campaign/summarize_side`; finestre/regimi, assunzioni e costanti del protocollo | Almeno 3 finestre/2 regimi, coverage >=80%, almeno 20 blocchi per cella, missingness <=20%, nessuna indipendenza contraddetta; stati DATA_INVALID/CAMPAIGN_INVALID/NOT_ASSESSABLE/INSUFFICIENT_EVIDENCE/OBSERVED_UNSUITABLE/RESEARCH_CANDIDATE |
| 9. Economia | `hyperliquid_v2_selection._economics`, `HyperliquidV2Campaign._allocated_budget_veto`; `economic_policy`, fee e budget del piano | U1 chiusa, 10 bande, lot/min-notional; `U1_LOT_MIN_NOTIONAL_NOT_FUNDED`, `U1_CONDITIONAL_COST_MARGIN`, `REGIME_DOWNSIDE`, `BLOCK_OCCUPANCY_CONCENTRATION` |
| 10. Receipt | `HyperliquidV2Campaign.select`, `resolve_paper_trial`, `verify_public_receipt`; tre config V2 e bundle di release | `CODE_QUALIFICATION_RECEIPT_MISSING_OR_STALE`, `V2_RESEARCH_OR_COST_PROFILE_NOT_QUALIFIED`, `PUBLIC_QUALIFICATION_PROFILE_NOT_IN_RELEASE`, futuro/expiry/integrità; nessuna promozione economica dalla FULL |
| 11. Registry | `InstrumentRegistry.resolve`, costruzione in `resolve_paper_trial`; CAPABILITIES e trial one-shot | Deny by default; `CODE_COMPATIBILITY_DIFFERS`, `INSTRUMENT_NOT_IN_REGISTRY`, `QUALIFICATION_TRIAL_CONSUMED`; soltanto trial locale circoscritto |
| 12. Portfolio | `partition_virtual_capital`, `HyperliquidCampaign._start_selection`; `virtual_quote`, `per_pair_quote`, `max_pairs` | Capitale disgiunto; `TEN_BANDS_MIN_NOTIONAL_NOT_FUNDED` e veto post-allocazione; nessun credito di base inesistente |
| 13. U1/Risk/OMS/Paper | `HyperliquidCampaign._step`, `HyperliquidPaperSession.step`, `run_policy_paper_decision_cycle`; `paper_risk_config`, termini venue e configurazione U1 | Gate Risk e freshness prima del routing, maker-only e OMS nativi, simulazione locale, accounting e journal. Veto registrati in `risk_counts`/`risk_reasons`; nessun gateway di ordini reali |

I percorsi completi e le posizioni delle definizioni sono in `evidence/SOURCE_LOCATIONS.json`; il manifest comprende anche tutti i moduli transitivi runtime. Le soglie non sono inferite dalle risposte del diagnostico: appartengono al piano/profilo congelato e al protocollo nativo.
