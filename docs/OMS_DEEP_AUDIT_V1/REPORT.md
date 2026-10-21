# STARK — OMS Deep Forensic Audit V1

Audit diagnostico del 19 ottobre 2026. Branch `audit/oms-deep-v1`, derivato direttamente da `master` **9dcc77d3777784d240b1c481b1817c9f5c64120f**. Nessuna modifica produttiva, ai test esistenti o al percorso MEXC; nessun endpoint di trading, account, chiave o firma utilizzato.

## Giudizio

L'OMS è riutilizzabile come reconciler seriale e deterministico di intenti e conoscenza locale. Il Paper integrato ha protezioni sostanziali contro overfill, doppia contabilizzazione dei fill compatibili, rilascio delle riserve durante cancel pending e prosecuzione dopo mutazioni parziali. **Queste evidenze non qualificano un OMS live Hyperliquid.** Non esiste un percorso autorizzato che riconcili e riprenda ordini remoti incerti dopo restart.

Il risultato della suite comune ai due audit è **4.386 PASS, 3 SKIP, 0 errori**, 255 moduli / 4.389 identità, 292,41 s del runner. I tre skip sono esplicitati in [FAILURE_MATRIX](FAILURE_MATRIX.md). Le nuove sonde riproducono anche duplicazione di reject e interferenza fra tentativi di cancel: sono limiti del boundary degli eventi asincroni, oggi non una prova di perdita di capitale o di incidente live. Nessun finding CRITICAL dimostrato; **6 HIGH, 3 MEDIUM, 2 LOW**, con ambito esplicito in [FORENSIC_FINDINGS](FORENSIC_FINDINGS.md).

## Baseline ed evidenze

Il checkout operativo originario era su `master` con una modifica locale di sole tre righe vuote finali in `pair_selection/selector_files/market_universe_updated.py` e cinque file non tracciati (patch recovery e quattro output ER05_E1). Sono stati lasciati sul posto. L'audit usa un clone isolato dei byte committati, non quelle modifiche. Anche l'altro audit parte dallo stesso SHA, senza dipendenza fra i due branch.

[Stato Git e verifica del checkout operativo](evidence/GIT_STATE.json); [hash dei documenti e delle evidenze pubblicate](evidence/ARTIFACT_SHA256.json).

[Manifest di 1.898 file](evidence/BASELINE_MANIFEST.json), [verifica dopo la suite](evidence/SOURCE_PRESERVATION.json), [inventario AST](evidence/ARCHITECTURE_INVENTORY.json) e [runtime](evidence/RUNTIME.json): 727 Python, 159.037 righe fisiche nella baseline pulita. L'inventario è automatico; non equivale a una review manuale di ogni riga dei 727 file. La review approfondita riguarda OMS e gli owner del suo ciclo: Quote, Risk, Capital, Paper, Accounting, Journal, Recovery e orchestration. Documentazione e test sono stati usati come evidenza distinta dal codice eseguibile.

Il precedente [audit infrastrutturale Hyperliquid](https://github.com/RFlow02/trading_bot/blob/f7528df933d746fa185e461db55142689a332f9e/docs/HYPERLIQUID_INFRASTRUCTURE_AUDIT_20261019/REPORT.md) è un riferimento storico. Precisione, TIF, fee, L2 e confini del recovery sono stati nuovamente verificati su sorgenti e fixture; non sono stati assunti veri perché presenti nel report precedente.

## Flusso reale e ownership

```mermaid
flowchart TD
  MD[MarketState già supervisionato] --> QE[Quote Engine puro]
  CAP[Snapshot coerente capitale e ordini] --> QE
  QE --> N[Normalizer quantità e minimi]
  N --> R[Risk: veto e cancel policy]
  CAP --> R
  R --> OMS[Diff e planner OMS]
  CAP --> OMS
  OMS --> PREP[Preparazione: OrderStore e client ID]
  PREP --> J[Commit prepared batch su DurableJournal]
  J --> A[Adapter Paper seriale]
  A --> P[Paper: arrivo, coda, fill, ACK, cancel]
  P --> F[Feedback journal e response handler]
  F --> STORE[OrderStore e fill dedup]
  F --> ACC[Accounting]
  ACC --> CAP
  STORE --> CAP
  CO[RecoveryCoordinator e session lease] --> J
  CO --> A
  OR[Orchestrator: aggiunge veto] --> CO
  LIVE[Adapter live Hyperliquid: assente] -. nuovo contratto .-> PREP
```

Gli archi esprimono il percorso integrato, non l'ordine di import o un'autorizzazione al live. La dependency map AST include anche import nei corpi funzione e test; è disponibile nell'inventario per controllare il dettaglio.

1. Quote Engine usa **inventario totale** per skew/ratio, **capacità eseguibile** per budget fisico. Il normalizer converte notional in quantità, riducendola sul lotto e scartando minimi non soddisfatti: [oms/oms_files/order_normalizer.py:77–169](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_normalizer.py#L77-L169).
2. Il bridge di capitale cattura una vista coerente. Il budget OMS rappresenta **disponibile**, già al netto degli active. Non va usato al posto del totale nel desired book. Risk valuta una volta e passa gate/budget all'OMS: [integration/integration_files/risk_gate.py:114–205](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/integration/integration_files/risk_gate.py#L114-L205).
3. Diff mantiene gli exact match, poi i partial già coperti, poi fa replace sullo stesso lato; gli avanzi vengono cancellati. Planner traduce REPLACE in **solo CANCEL**. Il nuovo PLACE può avvenire in un ciclo successivo su desired aggiornato: [oms/oms_files/diff_engine.py:93–211](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/diff_engine.py#L93-L211), [oms/oms_files/action_planner.py:99–185](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/action_planner.py#L99-L185).
4. Il finanziamento dà precedenza al prezzo più vicino al touch fra nuovi PLACE. Il PlaceGate precede il cooldown e il budget. I KEEP non consumano una seconda volta il disponibile: [oms/oms_files/oms_engine.py:106–213](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/oms_engine.py#L106-L213).
5. La preparazione alloca l'identità e aggiunge PENDING_NEW o marca cancel_pending prima del routing. Il commit del batch prova **intento durevole**, non invio o accettazione: [oms/oms_files/command_preparer.py:45–149](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/command_preparer.py#L45-L149), [recovery/recovery_files/prepared_batch_journal.py:51–109](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_files/prepared_batch_journal.py#L51-L109).
6. Paper simula exchange clock, arrivi e feedback. Il response handler aggiorna l'ordine; Accounting applica solo `applied_fill`, quindi il duplicate compatibile è no-op economico. Riserve derivano dal residuo attivo: [oms/oms_files/execution_response_handler.py:102–146](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/execution_response_handler.py#L102-L146), [accounting/accounting_files/balance_engine.py:36–103](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/accounting/accounting_files/balance_engine.py#L36-L103), [accounting/accounting_files/accounting_engine.py:26–96](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/accounting/accounting_files/accounting_engine.py#L26-L96).
7. Un errore dopo mutazione invalida il runtime Paper; non c'è rollback. Il RecoveryCoordinator possiede una sessione fresca, root persistente e lease, e HALTED è terminale. Il suo inspection/reconciliation Paper non certifica assenza di ordini remoti: [recovery/recovery_files/recovery_coordinator.py:30–48](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_files/recovery_coordinator.py#L30-L48).

## Matrice di riuso

| Componente | Valutazione | Motivazione e vincolo |
| --- | --- | --- |
| DesiredOrder / OrderState / diff / planner | REUSE | Conservare termini, reason strings, sorting e replace cancel-first; adapter asincrono separato |
| OrderStore | REUSE | Owner seriale; nessuna garanzia CAS per mutazioni concorrenti o accessi diretti |
| Response handler | ADAPT | Envelope persistente evento/tentativo; reject duplicati e cancel obsoleti |
| Client ID / fill identity | ADAPT | Binding sessione/rete/account/strumento; cloid persistente e payload consistency |
| PreTradeCapitalBudget | REUSE / ADAPT | Aritmetica esatta riusabile; nuovi fee token, holds e stato incerto |
| Accounting | ADAPT | Fee effettiva, valuta e rebate; ledger esterno riconciliato |
| Paper adapter e simulatore | REUSE | Solo esperimenti offline; non sostituiscono stato autorevole remoto |
| DurableJournal / checkpoint | REUSE / ADAPT | WAL FULL, hash e commit riusabili; schema di outbox/esiti live da aggiungere |
| RecoveryCoordinator | ADAPT | Preservare fresh-session e HALT legacy; nuovo protocollo live senza riaprire implicitamente il Paper |
| Orchestration / Risk / Health / Clock | REUSE / ADAPT | Veto esistenti preservati; nuovi ingressi di ambiente e incertezza |
| Remote reconciliation / unknown exposure | ADD | Ordini, fill, saldi e attività esterne con completezza e watermark |
| Signer / nonce owner / agent lifecycle | ADD | Nessun servizio STARK qualificato per firma e revoca |
| Transport batching / limiter | ADD | Budget cancellazioni e priorità, esiti per item, backpressure |
| Latenza, fill probability, edge reale | UNKNOWN | Nessuna misura live e nessuna evidenza economica sufficiente |
| Riscrittura core | REPLACE non giustificato | I gap si prestano ad aggiunte modulari e versionate |

## Limiti delle conclusioni

Nessuna percentuale di line/branch coverage: `coverage` non è installato. Nessun testnet/mainnet, firma o outage remoto misurato. Il fake venue è un modello in memoria con identità e traccia rigorose; non emula consenso, finalità, limiti o rete Hyperliquid. Le regressioni storiche sono evidenza di difetti documentati e oggi coperti, non prova di incidenti finanziari. Il protocollo, i test mancanti e il rollback sono in [REMEDIATION_PLAN](REMEDIATION_PLAN.md); **l'implementazione richiede una successiva approvazione**.
