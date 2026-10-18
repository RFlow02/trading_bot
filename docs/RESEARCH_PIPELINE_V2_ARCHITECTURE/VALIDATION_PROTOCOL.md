# Protocollo di validazione V2

L'obiettivo è dimostrare che V2 **misura meglio**, non che fa passare più mercati. Ogni criterio va fissato in un
commit prima dei dati che lo valutano.

## 1. Non regressione (obbligatoria per ogni fase)

- **Identità V1:** a flag spenti valgono tutti questi controlli.
  - Test: FULL confrontata per identità ed esito (non per conteggio) con la baseline del commit di partenza.
  - Report: differenziale Legacy/Balanced di 13 scenari identico byte per byte.
  - Readout: i readout delle fixture temporali sono identici.
- **Refactor strutturale (`evaluate_attempt`):** buffer, diagnostica, telemetria e report devono restare identici sulle
  fixture deterministiche prima e dopo.
- **Shadow:** V1 resta la fonte degli esiti. V2 produce solo evidenza e decisioni registrate, confrontate a posteriori
  sugli stessi input verificati.

## 2. Correttezza della ricostruzione e del replay

| Verifica | Criterio |
|---|---|
| Fedeltà del replay | Lo schedule `LIVE` riproduce la sequenza di esiti della telemetria (ACCEPTED, REJECTED e cause) e i buffer nativi. Discrepanze non spiegate = 0 |
| Determinismo | Due esecuzioni sugli stessi byte danno lo stesso digest dell'`EvidenceBundle` |
| Anti-look-ahead | Test di proprietà: alterare o rimuovere gli eventi con ricezione > t non cambia nessuna misura `LIVE_VALID` o 2b all'istante t |
| Contaminazione fra finestre | Nessuna finestra attraversa un cambio di lineage, di generation o un intervallo INVALID; finestre adiacenti marcate come non indipendenti; un test lo verifica con lineage sintetiche |
| Certificazione a posteriori | `RETRO_CERTIFIED_UNCHANGED` solo con delta di chiusura contiguo per nonce, stessa lineage e generation; casi avversari: GAP, OVERLAP, tail, cambio di generation |
| Fail-closed | Perdita del recorder o della telemetria, digest errato, nonce non monotono → `DATA_INVALID`, nessuna metrica emessa |
| Fault injection | Chiusura del trasporto, FAIL_STOP durante la finestra, snapshot dietro la cache, overflow della coda: esito classificato, evidenza parziale conservata e mai promossa |

## 3. Miglioramento misurabile (pre-registrato, sugli stessi byte)

Ogni confronto è **appaiato**: vista V1 e vista V2 calcolate sulla stessa registrazione, quindi senza confondenti di
mercato.

| Metrica | Ipotesi da verificare | Lettura |
|---|---|---|
| Proxy di fill con post-fill valido a 1 s e 5 s | V2 (tempo di evento) ≥ V1 a 500 ms e a 200 ms | Rapporto e intervallo bootstrap per registrazione |
| Tempo validato per etichetta | Quota `RETRO_CERTIFIED_UNCHANGED` contro i rifiuti `DEPTH_STALE` V1 | Atteso circa il 24% dei tentativi su ZK; va misurato |
| Attribuzione del bootstrap | Quota di warm-up con causa attribuita (ritardo del seed, attesa del trade, errore REST) | Obiettivo 100% attribuito o `UNATTRIBUTED` esplicito |
| Esclusioni correlate | Fra i mercati esclusi da V1, quanti passano a `INSUFFICIENT_EVIDENCE` invece che a violazione | Solo descrittivo: non è un obiettivo di PASS |
| Costo | CPU, RSS e byte per minuto di registrazione; tempo del builder per minuto | Budget dichiarati prima |

**Decisione:** V2 è qualificata se tutte le verifiche delle sezioni 1–2 passano e se il miglioramento dei proxy validi
è positivo in ogni registrazione analizzata, oppure se le eccezioni sono spiegate.
- Il numero di mercati "promossi" non è un criterio.
- Un `RESEARCH_CANDIDATE` resta solo un candidato per la validazione economica E3B-4, che non viene modificata.

## 4. Research Controller

- Le decisioni di proseguire devono essere invarianti al valore delle metriche di qualità a parità di conteggi di
  sufficienza (test di proprietà).
- Budget di durata, campioni, CPU, RAM e disco rispettati in ogni caso (test avversariali con stime ottimistiche errate).
- Shadow su tutte le campagne disponibili: le decisioni ricalcolate offline sono identiche.
- Una revisione umana dei casi `OBSERVED_UNSUITABLE` contro `INSUFFICIENT_EVIDENCE` prima di ogni attivazione.

## 5. Evidenze richieste per ogni fase

- Commit e digest degli input.
- Log FULL e confronto per identità.
- Risultati delle mutazioni con verdetti verificati dall'esecuzione (harness V2: test bersaglio realmente eseguiti).
- Manifest SHA-256 degli artefatti esterni.
- Ogni acquisizione live usata: autorizzazione, budget, piano congelato.
