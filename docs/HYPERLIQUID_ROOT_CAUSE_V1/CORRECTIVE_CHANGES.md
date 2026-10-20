# Correzioni e invarianti

## Commit dedicati

| Commit | Causa/azione | Prova |
|---|---|---|
|5706f2d|Q04:12primitive pure estratte; loader MEXC locale|RED/GREEN import e AST esatti|
|e7f6eb1|Q04: dipendenze Paper/replay caricate soltanto al loro ingresso|Probe comprende ora CLI e diagnostica|
|e41a2c5|Q06: clock intero opt-in HL; trace causali e alternativa L2|Boundary RED/GREEN e avversariali|
|c32741d|Q05: lower bound del prefisso full precision, profilo distinto|Oracle, confini, quantità e limiti|
|5074dcf|Q07: ispezione schema osservato in quarantena|Input malformati, versioni e unknown fields|
|a4c69a6|Audit finale dei sorgenti: provenance, causal conflict, clock mode esplicito|59test prima del pubblico, poi FULL congelata|

Le aggiunte Q05/Q07 sono capacità diagnostiche, non la correzione di una depth
aggregata qualificata. Nessuna dichiarazione FIXED per i dati non osservati.

## File e ragioni

- `common/research_encoding.py`: encoded/digest originali con newline.
- `common/canonical_digest.py`: canonical_sha256 originale senza newline.
- `common/market_primitives.py`: calculate_depth, find_pre_trade_mid,
  is_state_ready/fresh e la tupla dei campi; stessa aritmetica e default.
- `common/observation_samples.py`: cinque primitive buffer/campioni, inclusa
  directional sample esistente. Nessun nuovo segnale o modello.
- `mexc_client.py`, `market_observer.py`, `research_recording.py`,
  `supervised_trial.py`: riesportano i nomi estratti. Introspezione `__module__`
  e source file cambiano per definizione; corpi/signature/default AST identici.
- `orchestration/contracts.py`: importa il digest comune senza motore Recovery.
- Moduli HL e `research_selector_v2.py`: import del solo codec comune.
- `research_evidence.py`: import comuni; CCXT/pin/limiti recorder caricati nel
  solo load_recording MEXC. Nuovo keyword markout_clock_ns=False; True usa target,
  bisect,lag,window e known_at interi. Formula markout_bps/entry_edge invariata.
- `hyperliquid_v2_evidence.py`: abilita esplicitamente il matcher esatto HL.
- `research_readiness.py`: stessi predicati da modulo comune.
- `run_hyperliquid_v2.py`: import Paper/replay solo nei relativi ingressi.
- `hyperliquid_forensics.py`: tracce entro200000eventi/20000outcome, storia1000
  come nativa, cause distinte, L2 reale opzionale e conflitti same-source.
- `hyperliquid_experimental_depth.py`: Fraction su soli livelli full precision,
  banda10bps immutabile, provenance richiesta, bound distinto da UNKNOWN.
- `hyperliquid_aggregate_quarantine.py`: schema osservato core/core+spread,
  controlli stretti, nessun livello normalizzato consegnato a Market State.
- Quattro nuovi moduli test; nessun test preesistente modificato.

## Confini preservati

I sorgenti delle formule V2 sono identici salvo l'import del digest. Sette gate,
soglie, CI, autocorrelazione, frozen windows, policy missing/censored, ranking ed
economia non cambiano. L'eventuale differenza ai confini250ms corregge
l'implementazione del medesimo contratto temporale, non la sua tolleranza.
MEXC rimane sul default float per rispettare il vincolo di comportamento legacy:
il limite di confine noto è riportato e richiede una qualifica separata.

Quote Engine, Risk, OMS, Accounting, Portfolio e algoritmi U1 non sono modificati.
Il solo cambiamento in Recovery è l'estrazione del digest puro con riesportazione.
Inventory strategico, capacità eseguibile e saldo disponibile restano distinti.
Nessun fallback V1, aumento di capitale, nuova normalizzazione di ordini,
rilascio automatico di residui o sostituzione di finestre.

Ogni cambiamento produttivo invalida il vecchio source pin. La receipt nativa
aggiornata dopo FULL conserva lo scope locale/offline originale; non qualifica
i quattro profili diagnostici né le osservazioni esplorative. PROFILE_SOURCE_MANIFEST
li dichiara non operativi e non selezionabili. I capture vecchi si riproducono
con capsule originali, non aggiornando header o piani storici.

## Rischi introdotti e controlli

Lo spostamento dei global delle funzioni cambia la loro sede: confrontati12AST,
riesportazioni e tutte le identità legacy. Le dipendenze native Paper restano
caricate all'avvio effettivo del Paper: il successo dell'import Research non è
una prova di installazione sufficiente per l'intero motore esecutivo.

Il replay conserva liste dei tempi interi; budget eventi/builder e RSS monitorata
restano attivi. La diagnostica ha limiti espliciti e fallisce senza troncamenti
silenziosi. Non è un limite OS di memoria/CPU. Il lower bound richiede che il
recorder abbia realmente richiesto full precision; il solo payload non riporta
i parametri subscription. Manifest e codice locale non autenticano il server.
