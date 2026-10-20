# Hyperliquid autonomous Paper V1 — consegna feature

Baseline master `07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb`, verificata locale/remoto.
Branch `feature/hyperliquid-autonomous-paper-v1`. Ambiente: Python 3.14.7,
SQLite 3.54.0, CCXT 4.5.78. Il checkout originale aveva una modifica tracked
e cinque file untracked; preservato usando clone separato. Nessun merge master.

La pipeline automatica è collegata e verificata offline su due strumenti sintetici
dichiarati: discovery → osservazione → V1 nativo → registry → budget disgiunti →
U1 → Risk → OMS → Paper maker-only → Accounting → journal → replay esatto.
Il percorso pubblico ha concluso uno smoke senza ammettere coppie. Non equivale
a qualificazione di rendimento, resilienza multi-day o esecuzione remota.

## Architettura e dipendenze

```mermaid
flowchart LR
  REST[Metadata e candele pubbliche] --> D[Discovery HL]
  WS[L2 snapshot / BBO / trades pubblici] --> R[Recorder DurableJournal]
  R --> O[Observer receive-causal]
  D --> O
  O --> V[Metriche e Selector V1 nativi]
  V --> G[Registry e receipt / capitale partizionato]
  REST --> U[U1 KAMA chiusa 15m]
  G --> U
  U --> C[Policy ingress / ciclo Paper condiviso]
  C --> RK[Risk e projected capital guard]
  RK --> OMS[OMS nativo / termini ALO verificati]
  OMS --> P[Paper FIFO maker-only]
  P --> A[Ledger eventi / Accounting / Journal]
  R --> RE[Replay stesso orchestratore]
  V -. nessuna promozione .-> V2[V2 NOT_ASSESSABLE]
```

Nessun secondo OMS, Risk, normalizzatore o exchange simulato. Nuovi adapter solo
per identità HL, feed snapshot, policy e coordinamento. `InstrumentRegistry`
riceve il parser esplicito; il default MEXC resta invariato. Il ciclo pubblico
legacy mantiene la firma congelata. L'ingresso `run_policy_paper_decision_cycle`
richiede Risk e forza la stessa guardia; nessun bypass pubblico.

## Milestone e prove

| Milestone | Stato e perimetro verificato | Limite |
| --- | --- | --- |
| M1 | DONE: universo ufficiale 336 coppie, mapping token/pair index, esclusioni e provenance | Annunci/listing non qualificati, metadata non autorizzano |
| M2 | PARTIAL: formule/profili/gate/ranking V1 nativi, causalità, positivo sintetico e negativo pubblico | V2 restituisce NOT_ASSESSABLE; categorie HL e protocollo multi-window ancora da qualificare |
| M3 | DONE nello smoke e fixture: feed condiviso, code e storage limitati, clocks separati, dedup, gap espliciti, capture | Durata verificata 130s, backfill loss-free assente |
| M4 | DONE su fixture integrata: KAMA20/75, min, solo close 15m; U1 10+10, spacing 1%, saldi disponibili | Revisione avversariale successiva richiesta sui tick collassati |
| M5 | DONE su fixture: due sessioni automatiche, capitale 1000+1000 su 2000, Risk/OMS reali, nessun account | Nessuna sessione pubblica ammessa nello smoke |
| M6 | PARTIAL: latenza di conoscibilità, FIFO conservativo, partial/cancel, fail-stop su gap | Allineamento saldo netto per token e rebate oggetto di revisione; restart operativo OPEN |
| M7 | PARTIAL: replay verifica ogni frame/selection/report, PnL/equity/fee/markout/benchmark per coppia e aggregato | Report economico da correggere nella revisione; nessun edge provato |
| M8 | DONE per controllo CLI e smoke pubblico negativo, inspect/replay offline | Budget limitati possono fermare prima della durata richiesta; multi-day non completato |
| M9 | DONE per FULL e confronto identità | Qualificazione pubblica resta chiusa fino alla revisione |

## FULL e regressioni

Baseline: 4462 identità, 4459 ok, 3 skip. Finale feature: 4486
identità, {'ok': 4483, 'skip': 3}. Identità baseline mancanti: 0; cambiamenti di
esito: 0; nuove identità: 24. File di test legacy non modificati.
Runner ufficiale `python -B -s -m tools.run_suite FULL --jobs 8 --output <nuova-dir>`.

La prima FULL feature ha rilevato due FAIL sulle firme pubbliche congelate.
L'aggiunta del parametro policy al contratto legacy è stata rimossa; l'ingresso
dedicato delega allo stesso core. La seconda FULL passa senza cambiare i test.
Le due esecuzioni e le identità complete sono conservate in EVIDENCE.
La receipt resta NOT_QUALIFIED: il PASS non risolve automaticamente i difetti
logici trovati dalle sonde di revisione. La feature da sola non va promossa.

## Smoke pubblico, clocks e limiti

130s, 6 candidate automatiche, 2248 frame, capture COMPLETE con 2250 record.
L2 osservato: p50 circa 5392–5396ms, p95 5486ms; BBO variabile per strumento.
Non si assume cadenza MEXC 100ms. Il profilo HL esplorativo di freshness 5000ms
è conservativo e inferiore a parte della cadenza osservata: coverage/depth
insufficienti chiudono i gate. Non è stato allargato per ottenere ammissioni.
Campione breve e un ambiente di rete: non è una SLA della venue.

Capture locale: `hl_migration_20261020/public_smoke_feature/capture` nel workspace
del task; manifest/hash/cadence/gate completi in EVIDENCE/PUBLIC_SMOKE.json.
Non si pubblica il dataset grezzo su Git; le sonde sintetiche riproducibili sono
in `orchestration/orchestration_tests/hyperliquid_fixture.py` e nei test di replay.
Replay esatto richiede gli stessi sorgenti/receipt/input, non una stima dei gap.

## Sicurezza, rollback e lavoro aperto

Solo REST /info per metadata/candele/book e WS l2Book/bbo/trades; nessun endpoint
account, exchange, signer, chiave, wallet, trasferimento o invio ordine. Gli ALO
sono payload unsigned verificati localmente. Il futuro gateway richiede progetto
separato: nonce durevole e lease del signer, EIP-712, agent/revoca, account reale,
esiti incerti, riconciliazione autorevole, azioni allowlist, separazione reti.
Nessuno di questi prerequisiti è dichiarato disponibile.

Rollback: branch opt-in, configurazioni separate, nessuna migrazione dei database
MEXC. Fermare la campagna, conservare capture/journal e inventario virtuale,
ispezionare in sola lettura. Non cancellare domini per azzerare saldi; nessuna
rotazione con capitale residuo e nessuna auto-liquidazione. Master è invariato.

Prima del merge: correggere i finding della revisione e ripetere FULL; decisioni
umane su soglie HL/freshness economicamente accettabile, fee/rebate da scenari,
budget/durata/disco e protocollo prolungato. Fee 4bp nello smoke è assunzione di
scenario, non interrogazione del tier di un account. La dimensione della coda e
la probabilità reale di fill non sono identificabili da L2 pubblico.

Fonti ufficiali ricontrollate il 20 ottobre 2026:
[WS subscriptions](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions),
[tick e lot size](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size),
[fee](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees).
Il primo documenta snapshot e identità trade; il secondo la precisione dinamica;
le fee dipendono dal tier. Il comportamento locale misurato resta nelle evidenze.
