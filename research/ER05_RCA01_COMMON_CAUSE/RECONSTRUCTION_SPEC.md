# ER05-RCA-01 — Specifica della ricostruzione temporale-causale (Stage A)

Per ogni decisione e ogni ordine di una run E3B-4 completata, [rca.py](rca.py) ricostruisce la sequenza qui sotto, solo dove i
dati la supportano. Ogni passo indica la fonte e lo statuto del tempo. Gli statuti seguono il contratto E3B-2
([TEMPORAL_CONTRACT.md](../ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION/TEMPORAL_CONTRACT.md)):

- **L**: clock monotonic locale della cattura;
- **E**: dominio exchange;
- **scenario**: grandezza che esiste solo attraverso il ClockScenario o il LatencyScenario dichiarato (ancoraggio 500, 1000 o
  2000 ms, uscita 150 ms, cancel +50 ms, feedback 500 ms, deriva 0).

| # | Passo | Fonte | Tempo e statuto |
|---|---|---|---|
| 1 | Evento o stato pubblico visibile all'agente | `DECISION.view.market`: ultimo frame depth e ticker usabile nel prefisso disponibile | `depth_timestamp_ms` in E (pubblicazione `sendTime`, non esecuzione della depth); `depth_received_ms` in L |
| 2 | Tempo venue e visibilità locale | come sopra; disponibilità = ricezione + 5 ms di processing dichiarato | L identificato; la disponibilità dipende dallo scenario (processing) |
| 3 | Decisione | `DECISION.cutoff_local_ns`, griglia da 1000 ms | L identificato; il suo tempo E (`decision_ms`) dipende dallo scenario |
| 4 | Stato di mercato usato | mid, best bid e best ask dell'owned L2 dell'agente | identificato (stesso owned L2 del venue, prefisso causale) |
| 5 | Prezzi e quantità proposti | `decision.quote_decision`, `desired_orders` | — |
| 6 | Azioni OMS e motivi | `oms_result.planned_actions` (motivo del piano che ha generato il PLACE), comandi preparati | — |
| 7 | Invio | `ORDERS.submitted_at_ms` = `decision_ms` | scenario |
| 8 | Arrivo simulato al venue | `ORDERS.arrival_at_ms` = invio + 150 ms dichiarati | scenario |
| 9 | Accettazione o rifiuto maker | `ORDERS.maker_arrivals`: stato, motivo, top usato da Paper | scenario (dipende da dove cade l'arrivo rispetto al book storico) |
| 10 | Riposo, cancellazione, sostituzione | `ORDERS`: cancel inviato, arrivato ed effettivo; stato finale | scenario (cadenza e ritardi dichiarati) |
| 11 | Interazione con i trade nativi | eventi EXE-01 (`EVENTS.csv`): classe per trade, cause di assenza | tempo del trade: esecuzione nativa in E (originale) |
| 12 | Fill simulato | fill EXE-01 (A/B/C/D, classe, markout) | E del trade; la sua relazione con la decisione dipende dallo scenario |
| 13 | Feedback disponibile all'agente | `FEEDBACK.available_local_ns` | scenario (barriera = esecuzione + 500 ms) |
| 14 | Inventario e capitale alla decisione successiva | `DECISION.accounting` della decisione con cutoff ≥ disponibilità del feedback | — |

## Grandezze temporali, mai riunite in un'unica "latenza"

| Grandezza | Definizione | Statuto |
|---|---|---|
| `information_age_ms` | cutoff locale − ricezione locale del frame depth della vista | **identificata** (solo L) |
| `ticker_age_ms` | cutoff locale − ricezione locale del ticker | identificata |
| `rs_variation_ms` | (ricezione − ancora locale) − (pubblicazione − prima pubblicazione), centrata sulla mediana | identificata **solo come variazione**: non separabile in ritardo di rete, offset e deriva (E3B-2). Non è una latenza |
| `venue_information_age_at_arrival_ms` | arrivo (E) − pubblicazione del frame della vista (E) | **scenario**: vale ancoraggio + 150 + età locale + termine R−S, con errore massimo di 1 ms per arrotondamento (invariante verificata su ogni ordine) |
| `decision_to_arrival_ms` | arrivo − decisione, in E | dichiarata: 150 ms in ogni ordine (invariante) |
| `resting_age_ms` | fine − arrivo | scenario: cadenza e ritardi dichiarati; per i fill entra anche il tempo nativo del trade |
| `feedback_delay_ms` | disponibilità locale − esecuzione del fill riportata in L | dichiarata: 500 ms |
| Inattività del ciclo di vita | cause EXE-01: ordine in volo, reject maker, cooldown dopo reject, veto REJECT_BURST (più il buco di replace, riportato a parte) | meccanismo software. La sua frequenza dipende dallo scenario |

Il contratto E3B-2 vieta di ricavare un offset reale del clock da RTT REST o da percentili di timestamp; qui non lo si fa mai.
Gli scenari T500, T1000 e T2000 sono storie diverse del ciclo chiuso, quindi le loro differenze sono sensibilità e non stime
causali di una latenza fisica.

## Segni

Notazione: s = +1 per un BID, −1 per un ASK; p = prezzo dell'ordine. Tutti i bps sono divisi per p.

| Metrica | Formula | Significato del segno |
|---|---|---|
| Edge (decisione o arrivo) | s·(mid − p) | convenienza per Stark |
| Spostamento | s·(m_arr − m_dec) | > 0: il mercato si è allontanato dalla quota |
| Deterioramento | edge_dec − edge_arr = −spostamento | > 0: la quota è diventata **meno conveniente per Stark** |
| Distanza dal touch | s·(p − touch dello stesso lato) | ≥ 0: al touch o dentro lo spread |
| Variazione di competitività | distanza dal touch all'arrivo − alla decisione | > 0: la quota è diventata **più competitiva per i taker** |
| Margine di incrocio | s·(p − touch opposto all'arrivo), con il top registrato da Paper | ≥ 0: zona di rifiuto maker |
| Deterioramento in book | s·(m_arr − m_fine) | per un ordine riempito è esattamente −B per unità di EXE-01 (invariante), quindi non va mai sommato a B |

Esempio: un mercato che scende verso un BID rende la quota meno conveniente per Stark e, insieme, più competitiva per i taker. Le
due cose vanno lette separatamente.

## Popolazioni ed esclusioni

- **Ordini.** Tutti i PLACE della traccia, uniti a ORDERS.json per `client_order_id`. Esclusi solo quelli senza mid all'arrivo: 0
  in tutte le 12 run. Sono analizzati tutti gli esiti, non solo i fill: rifiutati, cancellati senza fill, cancellati dopo un fill
  parziale, riempiti, ancora attivi a fine run.
- **Fill.** Una riga per fill EXE-01. Le analisi per ordine usano il primo fill dell'ordine.
- **Trade nativi.** Eventi EXE-01. I trade nei buchi di ciclo di vita sono confrontati con quelli coperti, cioè quando un nostro
  ordine riposava sul lato colpito.
- **Blocchi.** Blocchi consecutivi di 300 s in tempo E: deriva, variazione realizzata, spread mediano, quota venditrice dei taker.
