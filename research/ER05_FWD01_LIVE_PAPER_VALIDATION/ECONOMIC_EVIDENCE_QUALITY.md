# Affidabilità dell'evidenza economica

**Nessuna nuova conclusione di profittabilità.** Velocità, correttezza software e qualità economica sono risultati separati.

G6: sul trial5 sono conservati i1.386 frame raw, ricevute, ID trade nativi, disponibilità e lineage.
La catena originale viene qualificata prima della conversione; il bundle passa i verifier E2A/NativeSource.
Non viene inventato alcun timestamp, ID, durata di acquisizione o capture_started_utc.
Il template parser E2A e l'origine del convertitore sono dichiarati; non viene presentato come una nuova acquisizione E2A.
Il manifest originale esterno viene verificato prima e dopo. Il riferimento di prezzi deriva da623 pubblicazioni owned verificate:
non è una misura della coda reale né della latenza di ordini reali.

G7: L1 QUALIFIED_EVIDENCE, L2 EXACT a tutti i32 checkpoint; Accounting confrontato con la prova ciclo e i digest nativi.
Trial5 non soddisfa la durata target; L3 e L4 restano NOT_EXECUTED; valid_for_economics=false e nessun P&L viene pubblicato per qualificarlo.
La lista di mismatch fornita manualmente è CLASSIFICATIONS_ONLY: non può certificare un replay indipendente.
L3 con clock/book builder diverso richiede TIMING_SCENARIO, BOOK_BUILDER, FEATURE_AVAILABILITY, MATCHING o UNEXPLAINED con witness.
Un UNEXPLAINED impedisce l'interpretazione. Nessuna classificazione è stata inventata.
Uno smoke separato del ramo numerico usa una lista vuota esplicitamente etichettata TEST_ONLY_NOT_L3:
restituisce CLASSIFICATIONS_ONLY e valid_for_economics=false. È una verifica della barriera, non una riproduzione L3.

Il report riusa Accounting codec e Fraction/economics per ledger, componenti realizzate/non realizzate, turnover, FIFO, esposizione,
imbalance, inventario, durata e drawdown (inclusa equity finale).
I mark al tempo D usano lo stato PRECEDENTE al feedback del ciclo, evitando lookahead.
Spread e markout1/5/30 richiedono una reference venue verificata e legata ai frame; sono esplicitati copertura e bootstrap a blocchi.
Restano NOT_EVALUABLE senza replay separati: fee stress, timing sensitivity alternativa, matching e X0.
Compensazione registrata e order aging non vengono scambiate per tali sensibilità.

Matching: gli owner esistenti conservano known/unknown FIFO e opportunità at-price; il report le espone come SIMULATED.
Trade-through, incroci passivi e cancel/replace gap richiedono ancora l'integrazione degli intervalli EXE nel nuovo adapter.
Impatto reale, posizione in coda, latenza MEXC e fee d'account sono NOT_EVALUABLE.
Il percorso prospettico riusa invece gli analizzatori storici E3B/EXE/RCA, evitando definizioni alternative.

G9: fixture offline costruita da una risposta REST già PARSATA, non nuova evidenza HTTP raw.
138 X0 e1 trade standard corrispondono per ms/prezzo/quantità/lato;14 X0 sono fuori finestra.
Snapshot sovrapposti non vengono deduplicati inventando identità; chiavi duplicate sono AMBIGUOUS.
REST id=null non viene sostituito. La corrispondenza non dimostra eseguibilità maker o completezza del feed.
ALL_PRINTS resta il default; EXCLUDE_CONSECUTIVE_X0 è una diagnostica distinta.

Il sampler futuro conserva invece i byte HTTP originali, prima/dopo monotonic/wall, hash e outcome in un processo separato.
Solo ETH public trades, interval≥60s, durata≤7200s, richieste≤120, risposta≤1MiB, totale≤128MiB; niente retry o redirect.
Non è stato eseguito in modalità live.
