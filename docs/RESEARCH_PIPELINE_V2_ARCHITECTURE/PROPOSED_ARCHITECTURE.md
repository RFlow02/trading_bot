# Architettura proposta — Research Pipeline V2 (incrementale, opzione B)

Principio: **acquisire una volta, registrare tutto ciò che è verificato, derivare offline.** L'acquisizione live
resta V1, invariata e predefinita. Il nuovo valore nasce a valle, da byte registrati e verificabili.

```
[L1] Acquisizione live (V1 invariata)  ──registrazione opt-in──►  [R] Registrazione verificata (schema 2 + evidenza bootstrap + telemetria)
                                                                        │ digest
                                                                        ▼
                                              [L2] Evidence Builder (offline, puro, deterministico)
                                                   ├─ 2a ricostruzione delle timeline per canale e degli intervalli di validità
                                                   ├─ 2b replay V1-equivalente su schedule dichiarato   (identità con V1)
                                                   └─ 2c evidenza a tempo di evento, etichettata         (contratto nuovo)
                                                                        ▼
                                              [L3] Research Controller (offline → shadow → attivo)
                                                                        ▼
                                              [L4] Pair Selector V1 invariato + classificazione dell'evidenza nel report
                                                                        ▼
                                              [L5] Validazione economica (E3B-4 congelata) / autorizzazione (orchestratore)
```

## L1 — Acquisizione (riuso integrale)

`ValidatedMexc`, i task di `mexc_client` e `observe_pair_profiles` restano invariati. Due aggiunte opt-in, solo di
evidenza, che non alterano le decisioni:

1. **`--record-market-events DIR`** (solo Targeted e Research): collega il recorder schema 2 esistente, con
   `ValidatedMarketRecorder` e `book_supervisor` come listener. La salute del recorder ≠ COMPLETE rende la
   registrazione non qualificata, senza toccare l'esito nativo.
2. **Evidenza di bootstrap nel report:**
   - `snapshot_request_count`, `snapshot_errors`, `bootstrap_evidence`;
   - transizioni del supervisore, `native_counts`;
   - i tempi monotonic dei delta messi in cache prima del seed: un piccolo hook in `ValidatedMexc.handle_order_book`
     mentre il simbolo è BOOTSTRAPPING; conta e tempi, nessun dato di mercato aggiuntivo.

Telemetria, recorder ed evidenza di bootstrap usano lo **stesso `time.monotonic_ns()` di processo**, quindi sono
unibili senza interpolazioni.

## L2 — Evidence Builder

Funzione pura: `build(recording, acquisition_report, telemetry, params) -> EvidenceBundle`. Ogni input è verificato
con il suo digest; l'output contiene `builder_version`, digest degli input, parametri e finestra.

**2a — Ricostruzione.** Per simbolo:
- **timeline:** ticker (exchange ts, wall e monotonic di ricezione, bid/ask/qty), trade (dedup per ID), stati del
  book (nonce, `book_lineage_id`, `transport_generation`);
- **intervalli di validità:** da DATA_VALID / DATA_INVALID_GAP / STREAM_FAILURE;
- **ordinamento:** per monotonic di ricezione, poi per ordine di enqueue del recorder;
- **verifiche:** un nonce non monotono, una lineage contraddittoria o una perdita del recorder rendono l'input
  `DATA_INVALID`.

**2b — Replay V1-equivalente.** Ricostruisce `raw_state` all'istante di ogni campione dagli eventi con ricezione ≤
t. Flow (100 ms) e volatilità (1 s) vengono ricalcolati con le stesse funzioni di `mexc_client`, come heartbeat
dichiarati. Poi applica *le stesse funzioni* V1: `is_state_ready`, `is_state_fresh`, `build_market_state`,
`record_market_state`, `consume_trade_events`, `build_pair_profile`, `build_markout_samples`, `select_pairs`.

Schedule supportati:
- **`LIVE`:** gli istanti di risveglio registrati dalla telemetria. È la prova di fedeltà: deve riprodurre la
  sequenza accettati/rifiutati e il report live.
- **Griglie dichiarate:** 500 o 200 ms, sleep relativo con il jitter misurato, oppure scadenze assolute.

**2c — Evidenza a tempo di evento (contratto nuovo, mai mescolato con 2b):**

| Etichetta | Significato | Uso |
|---|---|---|
| `LIVE_VALID` | Book ACTIVE e canali entro i limiti di freshness all'istante t, usando solo eventi ≤ t | Equivalente alla semantica live |
| `RETRO_CERTIFIED_UNCHANGED` | Book ACTIVE, nessun delta nell'intervallo, intervallo chiuso da un delta contiguo per nonce nella stessa lineage e generation | Solo evidenza di ricerca; usa eventi successivi (dichiarato), mai per decisioni live |
| `UNCERTIFIED_TAIL` | Silenzio finale senza delta di chiusura | Escluso |
| `INVALID` | Fuori dagli intervalli DATA_VALID, gap, lineage cambiata | Escluso |

Metriche 2c:
- **mid dagli eventi del ticker:** primo evento a ≥ target, entro la stessa tolleranza di 250 ms; nessuna
  interpolazione e nessun mid precedente;
- **post-fill e markout per lato**, dai proxy di trade deduplicati;
- **tempo validato per etichetta;**
- **conteggi di sufficienza:** proxy per lato, secondi validati, cambi del book.

**Più finestre da una sola acquisizione:** finestre non sovrapposte, mai a cavallo di un cambio di lineage o
generation o di un intervallo INVALID. Finestre adiacenti sono marcate `CONTIGUOUS_NOT_INDEPENDENT`, e nessuna statistica
le tratta come indipendenti.

## L3 — Research Controller

Stati per simbolo e acquisizione, mutuamente esclusivi:

| Stato | Semantica precisa |
|---|---|
| `DATA_INVALID` | Integrità non verificata (digest, perdita del recorder o della telemetria, lineage o nonce incoerenti). Nessuna metrica viene usata |
| `ACQUISITION_FAILURE` | Fallimento tecnico attribuito con evidenza: bootstrap non completato (con evidenza di bootstrap), stream, trasporto, ammissione tecnica. Non è un giudizio sul mercato |
| `INSUFFICIENT_EVIDENCE` | Dati validi, obiettivi di sufficienza pre-registrati non raggiunti (per esempio proxy per lato < k, secondi validati < T), nessuna violazione osservata con evidenza sufficiente |
| `OBSERVED_UNSUITABLE` | Un gate di **proprietà del mercato** è violato, avendo raggiunto la sufficienza per quel gate |
| `RESEARCH_CANDIDATE` | Sufficienza raggiunta, tutti i gate PASS, ranking disponibile. Candidato a validazione economica, **non** al trading |
| `BUDGET_EXHAUSTED` | Budget di durata, campioni o risorse esaurito mentre lo stato era INSUFFICIENT_EVIDENCE. Terminale e riportato con l'evidenza raggiunta |

**Regole anti-bias:**
- la decisione di proseguire dipende **solo dai conteggi di sufficienza** e dal costo atteso per raggiungerli (per
  esempio il tempo stimato con un modello di Poisson dalle frequenze osservate rispetto al budget residuo), **mai dal
  valore o dalla direzione delle metriche di qualità**: niente optional stopping sugli esiti;
- tutte le finestre vengono conservate;
- nessun retry dopo un esito sfavorevole; un `ACQUISITION_FAILURE` può dare una nuova acquisizione solo entro un
  limite pre-registrato, con tutte le prove conservate;
- budget pre-registrati di durata, campioni, CPU, RAM e disco; nessuna promozione verso orchestratore o trading.

## L4 — Pair Selector (invariato) e classificazione dell'evidenza

Il Selector, i suoi 7 gate e le soglie restano invariati. Un adattatore di reporting aggiunge per ogni gate una
`evidence_class`, senza cambiare `status`:

- **gate di sufficienza** (`window_duration`, `post_fill_move_sample_count`, e `coverage_ratio` quando la perdita è
  attribuita a silenzio certificato e non a invalidità): FAIL diventa `INSUFFICIENT_EVIDENCE`;
- **gate di proprietà** (`spread_mean_bps`, `spread_persistence_ratio`, `two_sided_depth_persistence`,
  `volatility_to_spread_ratio`): FAIL con sufficienza raggiunta diventa `OBSERVED_VIOLATION`;
- `UNAVAILABLE` diventa `MISSING_EVIDENCE` e **non diventa mai PASS**;
- livello del risultato: `ranking_available` (= rankable) ed `economic_status: NOT_DEMONSTRATED` finché E3B-4 non dice
  altro.

## Replay appaiato sullo stesso stream (Fase C) — fattibilità

**Disponibile oggi** (schema 2):
- ogni ritorno del ticker, ogni trade con ID e ogni stato del book validato (±100 bps, oltre la banda di 50 bps usata
  dalla depth), con nonce, lineage, transport generation e intervalli di validità;
- clock: wall e monotonic di ricezione, enqueue, timestamp dell'exchange.

**Da aggiungere:**
1. il cablaggio del recorder nel runner di ricerca (L1);
2. l'evidenza di bootstrap (L1);
3. l'aggancio degli istanti di risveglio della telemetria sullo stesso clock monotonic, per lo schedule `LIVE`;
4. la dichiarazione degli heartbeat locali (flow, volatilità) come funzioni deterministiche del tempo simulato.

I frame binari grezzi non servono a questo livello: esistono nel percorso D1 (`mexc_frame_tap`) se servisse una
fedeltà al livello wire.

**Garanzie e limiti:**
- **Look-ahead:** 2b e `LIVE_VALID` usano solo eventi con ricezione ≤ t. Un test di proprietà lo verifica alterando
  tutti gli eventi successivi a t: l'esito al tempo t non deve cambiare.
- **Determinismo:** stessi byte e stessi parametri devono dare un output identico byte per byte.
- **Fedeltà:** lo schedule `LIVE` deve riprodurre esattamente i rifiuti e gli accettati registrati dalla telemetria.
  L'unica ambiguità nota è l'intervallo fra il timestamp di ricezione e l'aggiornamento di `raw_state` (pochi µs, stesso
  task): ogni discrepanza va contata e spiegata, mai assorbita.
- **Cosa non sostituisce:** carico di CPU, contesa dell'event loop e callback dell'adattatore restano misure live. Il
  replay isola gli effetti di *campionamento e derivazione*, non quelli di *scheduling reale*.

## Ciclo di vita del feed (Persistent Engine)

Rinviato. L'evidenza mostra che il costo dominante del bootstrap è `snapshotDelay` = 25 delta (F4) e la readiness che
richiede un trade (F5), non il ri-avvio del processo.

Primo passo proporzionato, ed eventuale: una **sessione di acquisizione** con un solo adattatore e più finestre
contigue nello stesso processo, durata totale limitata e FAIL_STOP per simbolo. Si progetta solo se dopo L2 la
continuità resta il collo di bottiglia misurato.
