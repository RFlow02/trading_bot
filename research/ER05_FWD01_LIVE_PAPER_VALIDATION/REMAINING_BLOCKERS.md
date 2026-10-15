# Blocchi residui verificabili

1. **G2 / capacità live.** Il lavoro di ricostruzione ripetuto è rimosso, ma digest/serializzazione/reconciliation dello stato completo crescono.
   CP v2 lega un SHA dell'intero stato: ottenere un costo totale piatto richiede una decisione separata sul formato incrementale
   di witness e/o indici verificabili degli owner, con nuove prove. Non si possono saltare le verifiche per raggiungere250ms.
   La prova sintetica lunga non è il profilo E3B-4; non autorizza una sessione30min.
2. **G3/G4/G8 / Health frozen.** stream_failure, reconciliation_mismatch e exchange_clock_anomaly hanno unavailable_policy RECORD_ONLY.
   require_timed_health_config esige policy fail-closed abilitate. Il mandato ammette soltanto i due timeout come deviazioni:
   serve una decisione esplicita su questa incompatibilità prima di un piano temporizzato valido. Nessun bypass.
3. **Timing fisico.**3120/4120ms sono derivati da uno shape Q0 archiviato e dall'orizzonte completo. Servono un nuovo Q0,
   preflight pubblico execution-disabled e qualifica software sul profilo target; tali operazioni non erano autorizzate qui.
4. **G7/L3/L4.** Completare e confrontare il replay indipendente dei frame e la forchetta X0 stateful. Integrare fee/timing/matching
   sensitivity e attribuzioni EXE nel report da journal. Oggi nessun forward è dichiarato economicamente valido.
5. **Track P indipendente.** La seconda cattura E2A disponibile è FAILED, durata3391,944s/7200 e recorder incomplete.
   Non può diventare un dataset di qualifica alternativo. Il converter trial5 è verificato, ma non è una nuova cattura prospettica completa.
6. **Freeze e calendario.** Preparati soltanto draft, slot UTC null. Approvare hash/configurazione e4 date distinte,
   poi autorizzare separatamente la cattura. Verificare spazio, host quieto e pipeline sul nuovo bundle prima delle metriche.
7. **Prestazioni storiche.** Target3× complessivo non raggiunto. Ulteriori interventi devono partire dal residuo di validazione book,
   mantenendo source pin, ordinamento, Accounting esatto e output auditabili.
8. **Ambiente storico.** Otto test restano incompatibili con il pin OS26200 sull'host26300. Servirebbe un aggiornamento qualificato
   del pin o l'ambiente originale, senza cambiare il risultato atteso per nascondere il problema.

Nessuno di questi blocchi si risolve scegliendo una strategia più favorevole o reinterpretando gli X0 come falsi.
