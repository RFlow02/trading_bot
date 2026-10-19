# Baseline Paper Hyperliquid Spot: qualificazione e tracciabilità

Data: 2026-10-19. Branch `feat/hyperliquid-spot-foundation` (base `master` `9dcc77d`).

È una baseline **Paper** offline e riproducibile. Nessuna firma, chiave privata, wallet o ordine reale; il gateway
live resta un incarico separato. Il percorso MEXC è invariato.

**Regola di classificazione:**
- **DONE**: la correzione è nel percorso integrato (Quote Engine condiviso o pipeline Paper Hyperliquid) ed è coperta
  da test.
- **PARTIAL**: risolto a livello di contratto o solo in parte del percorso.
- **OPEN**: non affrontato, o richiede il gateway live e decisioni umane.

## Esito per priorità

| Priorità | Stato | Sintesi |
|---|---|---|
| 1. OMS O02/O03 | **DONE** (pipeline Paper HL) | `oms/oms_files/execution_event_ledger.py`: identità degli eventi e dei tentativi di cancel, a due fasi. 2 test RED sul core legacy (invariato di proposito) e 10 GREEN: duplicati ×10, payload discordanti, tutte le permutazioni di cancel, stale, tentativo sconosciuto, fill prima dell'ACK, restart. Integrato nel feedback della pipeline HL. Il percorso MEXC Paper non lo usa, perché lì Paper non produce mai duplicati e i contratti legacy restano congelati. |
| 2. Verifica avversariale H1 | **DONE** | Finanziamento retroattivo trovato nel codice ma **mai avvenuto** su circa 430.000 barre (difetto latente); corretto, risultati invariati. Capitale impegnato misurato (≈100% per P1/U1/H1: il vantaggio di H1 è sul rischio di prezzo, non sul capitale). Sensibilità ai fill parziali (5/20 bp). Dettagli in [STRATEGY_PINE_VS_STARK/REPORT.md](../STRATEGY_PINE_VS_STARK/REPORT.md). |
| 3. Integrazione offline | **DONE** (Paper) | `integration/integration_files/hyperliquid_paper.py`: book L2 → MarketState → `run_paper_decision_cycle` (capitale, Quote Engine, Risk, OMS) → verifica dei termini canonici e del wire ALO → Paper maker-only → ledger eventi → Accounting più ledger per token → journal con catena di hash. 10 test di integrazione e un benchmark end-to-end. |
| 4. Qualificazione | **DONE** | FULL sul commit finale con confronto per identità rispetto a master (sezione Verifica), matrici qui sotto, manifest del dataset, benchmark. |

## Matrice di tracciabilità dei tre audit

QE = [Quote Engine](https://github.com/RFlow02/trading_bot/tree/audit/quote-engine-deep-v1/docs/QUOTE_ENGINE_DEEP_AUDIT_V1),
O = [OMS](https://github.com/RFlow02/trading_bot/tree/audit/oms-deep-v1/docs/OMS_DEEP_AUDIT_V1),
F = [Infrastruttura Hyperliquid](https://github.com/RFlow02/trading_bot/tree/docs/hyperliquid-infrastructure-audit-20261019/docs/HYPERLIQUID_INFRASTRUCTURE_AUDIT_20261019).

| ID | Gravità | Stato | Dove / perché |
|---|---|---|---|
| Q01 | MEDIUM | **DONE** | Quote Engine: no-quote motivato o rifiuto della configurazione agli estremi; 3.000 decisioni ordinarie bit-identiche (`test_quote_engine_domain`) |
| Q02 | LOW | **DONE** | Quote Engine: `is_finite_number`, niente bool o testo come numeri |
| Q03 | LOW | PARTIAL | La normalizzazione HL è strettamente direzionale. Nella pipeline il prezzo lo fissa la quantizzazione del Quote Engine (snap legacy ≤ 1e-6 tick), poi verificata come identità sulla griglia HL; lo snap resta ammesso |
| Q04 | HIGH | **DONE** | Pipeline: ogni PLACE deve essere già canonico HL prima del routing; il wire non corregge mai; fuori griglia → fail-stop prima di Paper (`test_off_grid_terms_fail_stop_before_paper`) |
| Q05 | HIGH | **DONE** (Paper) | Wire solo `Alo`, payload diversi rifiutati; Paper `MAKER_ONLY_REJECT_CROSSED` (`test_alo_order_crossing_at_arrival…`). Il serializer verso la venue live è del gateway |
| Q06 | HIGH | PARTIAL | Ledger per token con fee e segno del payload, riconciliato a ogni fill Paper (`test_fee_reconciliation_divergence_fail_stops`). Fill e fee reali del conto richiedono il gateway |
| Q07 | HIGH | PARTIAL | Identità da `spotMeta` e book a snapshot integrati nella pipeline. Il registro di qualificazione deny-by-default (`config/instrument_qualifications_v1.json`) non ha ancora voci HL |
| Q08 | MEDIUM | OPEN | Debolezza del modello di volatilità e veto sugli shock: non affrontati (la pipeline HL usa lo stesso stimatore MEXC) |
| Q09 | MEDIUM | PARTIAL | Evidenza economica prodotta (report strategia); nessun gate economico di no-quote implementato |
| Q10 | MEDIUM | PARTIAL | La policy a griglia ancorata ha take profit fissi per lotto (churn basso per costruzione); solo ricerca, non misurato dal vivo |
| Q11 | LOW | OPEN | Ottimizzazione non necessaria (profilo pipeline: mediana 4,4 ms per ciclo) |
| O01 | HIGH | OPEN | Esiti remoti incerti e restart: richiedono gateway, account e policy sugli ordini esterni |
| O02 | MEDIUM | **DONE** (pipeline HL) | Ledger eventi: re-delivery → DUPLICATE, nessuna eccezione; payload discordante → `EventConflict` e fail-stop |
| O03 | MEDIUM | **DONE** (pipeline HL) | Id tentativo di cancel registrato alla preparazione; reject obsoleto → STALE, il tentativo corrente resta pendente |
| O04 | HIGH | **DONE** | Come Q04 |
| O05 | HIGH | PARTIAL | Come Q06 |
| O06 | HIGH | PARTIAL | cloid a 128 bit deterministico con scope rete/account/signer/strumento/sessione. Il gestore del nonce e la lease del signer restano OPEN |
| O07 | HIGH | **DONE** (Paper) | Come Q05 |
| O08 | MEDIUM | OPEN | Costo del diff e scheduler con priorità ai cancel: non affrontati |
| O09 | LOW | **DONE** (pipeline HL) | Ogni errore dopo la preparazione o nel feedback invalida Paper (fail-stop); verificato nei test di termini, conflitti e fee |
| O10 | LOW | **DONE** (pipeline HL) | Stesso fill id con payload diverso → `EventConflict` (`test_fill_before_ack_and_duplicate_fill_reordered`) |
| O11 | HIGH | OPEN | Autorità del client e allowlist delle azioni: nessun client live esiste. Il wire STARK non contiene mai builder o referral |
| F01 | HIGH | PARTIAL | Come Q07; discovery ed eligibility (V1/V2) sono ancora MEXC |
| F02 | HIGH | **DONE** (offline) | Snapshot L2 → MarketState e book Paper senza livelli fantasma (`test_vanished_levels_are_zeroed_in_paper`). Il client WebSocket non esiste (F13) |
| F03 | HIGH | **DONE** | Come Q04; 100.000 casi di proprietà |
| F04 | HIGH | **DONE** (Paper) | Come Q05 |
| F05 | HIGH | PARTIAL | Parser del `WsFill` grezzo (`feeToken`, `crossed`) usato in pipeline per i fill Paper; ingestione dei fill reali OPEN |
| F06 | HIGH | PARTIAL | `builderFee` contata una volta sola; ingestione REST reale OPEN |
| F07 | HIGH | PARTIAL | Ledger per token affiancato all'Accounting Paper, riconciliato a ogni fill; l'Accounting resta a fee in quote |
| F08 | HIGH | OPEN | Come O01 |
| F09 | HIGH | PARTIAL | Come O06 |
| F10 | HIGH | OPEN | Nessuna facade ristretta su CCXT; il client CCXT HL non è usato |
| F11 | HIGH | OPEN | Nessuna fonte qualificata di backfill dei trade pubblici |
| F12 | MEDIUM | PARTIAL | Dedup dei fill propri (ledger) e identità dei trade pubblici `(time, coin, tid)` in Paper; nessuno store persistente dei trade di mercato |
| F13 | MEDIUM | OPEN | Clock e cadenza non misurati. Nuovo punto: `l2Book` ≥ 0,5 s contro i limiti di freschezza Risk di 100 ms |
| F14 | HIGH | OPEN | Binding di sicurezza persistente rete/account/signer: solo la rete è nell'identità dello strumento e nello scope del cloid |
| F15 | MEDIUM | **DONE** | Decompressione limitata dal budget (`test_decompression_is_bounded…`, `test_multi_member…`) |
| F16 | MEDIUM | PARTIAL | +73 test contrattuali, avversari e di integrazione HL; nessuna suite di qualifica dal vivo |
| F17 | LOW | OPEN | Nessun indice di stato globale del repository (esistono solo i report HL) |
| F18 | LOW | OPEN | Accoppiamento degli helper non affrontato |

**Totali, finding unici:**

| Audit | DONE | PARTIAL | OPEN |
|---|---|---|---|
| Quote Engine (11) | 4 | 5 | 2 |
| OMS (11) | 6 | 2 | 3 |
| Hyperliquid (18) | 4 | 7 | 7 |
| **Totale (40)** | **14** | **14** | **12** |

I temi HIGH ancora OPEN sono tutti del gateway live: recovery, signer, autorità del client, backfill e binding di
sicurezza. Richiedono decisioni tue.

## Failure matrix

| Guasto iniettato | Comportamento | Test |
|---|---|---|
| Snapshot incrociato, bloccato, non ordinato, size zero o di un'altra coin | Rifiutato; book INVALID; nessuna decisione; il feedback pendente viene comunque processato | `test_invalid_snapshot_stops_new_decisions_but_not_feedback`, `L2Tests` |
| Snapshot con tempo all'indietro, o conflitto allo stesso tempo | Rifiutato | `test_time_order_duplicates_and_conflicts` |
| Livello L2 scomparso | Zero esplicito al book di Paper | `test_vanished_levels_are_zeroed_in_paper` |
| Dati vecchi o volatilità non osservata | Veto del Risk (STALE_*) | `pipeline_benchmark.json`, test Risk |
| Termini cambiati dopo il Risk | `VenueTermsError` prima di Paper, fail-stop | `test_off_grid_terms_fail_stop_before_paper` |
| TIF Gtc/Ioc, `postOnly` sovrascritto, builder, chiavi in più, ordine dei campi | Payload rifiutato, mai corretto | `test_any_difference_is_refused_never_repaired` |
| Ordine ALO incrociato all'arrivo | `ORDER_REJECTED` post-only, nessun fill | `test_alo_order_crossing_at_arrival_is_rejected_without_a_fill` |
| Risposta ri-consegnata N volte | Applicata una volta, le altre DUPLICATE | `test_duplicated_feedback_is_admitted_once…`, `test_duplicate_reject_ten_times_applies_once` |
| Stessa identità con contenuto diverso | `EventConflict`, Paper invalidato | idem, `test_discordant_payload…` |
| Reject di cancel obsoleto, in qualunque ordine | STALE; il tentativo corrente resta pendente | `test_every_ordering_of_two_cancel_rejections…` |
| Esito per un tentativo di cancel mai emesso | `UnknownCancelAttempt` | `test_unknown_attempt_and_missing_attempt_are_refused` |
| Fill prima dell'ACK; fill duplicato o con tempo exchange diverso | Accettato tramite il fill; duplicato no-op; discordante `EventConflict` | `test_fill_before_ack_and_duplicate_fill_reordered` |
| Restart | Ledger ricostruito dal journal; record manomessi rifiutati | `test_restart_rebuilds_the_ledger_from_its_records`, `test_cancel_attempt_identity_and_restart_rebuild` |
| Journal manomesso | Catena di hash rotta, rilevata | `test_journal_tampering_is_detected` |
| Fee dell'Accounting divergente dalla venue | Fail-stop | `test_fee_reconciliation_divergence_fail_stops` |
| Kill switch | Cancel, nessun PLACE | `test_risk_kill_switch_cancels_and_places_nothing` |
| Drawdown di sessione | Latch HARD_STOP con cancellazione | `pipeline_benchmark.json` (`SESSION_DRAWDOWN_LIMIT`) |
| Estremi numerici nel Quote Engine | No-quote motivato o rifiuto della configurazione | `test_quote_engine_domain` |
| gzip oltre il budget, multi-member, CRC errato | Rifiuto con memoria limitata | `test_research_v2_evidence` |
| `spotMeta` malformato o ambiguo | Rifiutato | `test_malformed_or_ambiguous_metadata_is_refused` |

## Benchmark end-to-end

`evidence/pipeline_benchmark.py` esegue 2.000 cicli con seed 7: feed sintetico in formato ufficiale, 1 snapshot ogni
200 ms, 0–3 trade per ciclo, uno snapshot incrociato ogni 97. Risultato in `evidence/pipeline_benchmark.json`.

- **Tempo per ciclo:** mediana 4,4 ms, p95 12,5 ms, massimo 31,6 ms (questa macchina, senza rete).
- **Attività:** 103 fill, 1.079 eventi applicati, 0 duplicati, 153 azioni ALO verificate. 20 decisioni saltate per
  book invalido, come previsto.
- **Risk:** ALLOW 255, DEGRADE 3, VETO 10. Poi HARD_STOP 1.712 dopo `SESSION_DRAWDOWN_LIMIT` della configurazione di
  riferimento, quando il random walk porta l'inventario in perdita.
- **Integrità:** catena del journal verificata (10.796 record); Paper mai invalidato.
- **Fee:** riconciliate su tutti i 103 fill. Le fee in HYPE (0,01294) sono esattamente la differenza tra la base in
  Accounting e il saldo HYPE del ledger per token.

## Decisioni aperte

1. **Freschezza dei dati.** Hyperliquid pubblica `l2Book` al massimo ogni 0,5 s, mentre i limiti del Risk di
   riferimento sono di 100 ms. Va scelto il profilo Hyperliquid misurando la cadenza reale (canale `bbo` per blocco),
   senza allentare i limiti in silenzio.
2. **Registro di qualificazione.** Quali strumenti HL possono girare, e in che modalità.
3. **Geometria del Quote Engine per HL.** La configurazione ER05 (k=2) perde per costruzione con fee di 4 bp (report
   strategia). La pipeline accetta qualsiasi `QuoteConfig` e la policy a griglia ancorata è pronta ma opt-in.
4. **Gateway live:** account o subaccount, custodia del signer, revoca, ordini esterni (O01/O06/O11/F08–F14).

## Osservazione e selezione delle coppie su Hyperliquid (OPEN)

Discovery, Pair Selector V1/V2, Research V2 e il recorder leggono ancora da MEXC (`ValidatedMexc`, protobuf MEXC,
`conceptPlates`). Portarli su Hyperliquid è un sottosistema a sé e resta fuori dal perimetro di questa iterazione.
Piano:

1. Universo da `spotMetaAndAssetCtxs`, con join per coin e identità per token id (il collector esistente lo fa già).
2. Feed `l2Book` / `bbo` / `trades` con lo snapshot book di questo branch.
3. Profili e metriche del selector ricalcolati sulla cadenza HL.
4. Soglie dello screener ricalibrate su dati HL nuovi, non su quelli di questo report.

## Riproduzione

```bash
python -B -s -m tools.run_suite FULL
```

```bash
python -B -s docs/HYPERLIQUID_PAPER_BASELINE/evidence/pipeline_benchmark.py OUT.json
```

```bash
python -B -s -m research.research_files.grid_strategy_analysis DATASET OUT.json --intervals 5m 15m 1m --through-bps 0
```

- Il dataset pubblico (70 MB, manifest SHA-256 in `docs/STRATEGY_PINE_VS_STARK/evidence/dataset_manifest.json`) è
  in `stark_evidence/hyperliquid_public_20261019`.
- La raccolta si rifà con `python -E -s -B -m research.research_files.hyperliquid_public_data --output DIR`: solo
  dati pubblici, con autorizzazione dell'utente.

## Verifica

- **FULL finale:** `python -B -s -m tools.run_suite FULL`: 4.462 test, 4.459 ok, 3 skip, **PASS**.
- **Confronto per identità** con la FULL di `master` `9dcc77d` (`evidence/full_compare_master.json`): nessun test
  rimosso, nessun test con stato cambiato, 73 test nuovi.
- **Trovato e corretto durante la qualifica:** i 10 test di integrazione usavano le fixture `tmp_path` e
  `monkeypatch` di pytest. Il runner del progetto (`run_tests.py` / `tools.run_suite`) esegue i test a funzione
  senza fixture: una FULL intermedia ha dato 10 ERROR. Ora i test creano la propria directory temporanea e usano
  `unittest.mock.patch`, e passano con entrambi i runner.
- **Percorso MEXC:** invariato. Il Quote Engine ha decisioni ordinarie bit-identiche; OMS core, `OrderState`,
  `ExecutionResponse` e payload del journal legacy non sono cambiati.
