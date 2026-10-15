# Inventario del debito e decisioni

| Problema / evidenza | Intervento | Rischio e controllo | Beneficio / limite |
|---|---|---|---|
| _history riparsa tutto a START/reconcile/CP; profilo baseline e conteggio 40.100 righe/100 cicli | Cursore di prefisso verificato, parsing del suffisso | Invalidation e hash durevoli, equivalenza 28 traiettorie | 400 righe; verifica completa indipendente conservata |
| _restore_state riproietta 5.050 cicli/100 CP | Proiezione dei soli eventi e audit nuovi | Witness cache/CP e stato canonico; fault injection | 100 cicli; digest completo ancora crescente |
| EventQueue.sort per ogni inserimento, 6,573 s nel profilo ETH | bisect.insort_right | Stessa chiave e ordine stabile, regressioni Paper | Microbenchmark ~49,2×; replay complessivo inferiore |
| Scansione degli ordini terminali ad ogni evento | Indice attivo derivato e rank originale | Mappa autorevole e retention invariata | Evita lavoro dipendente dai terminali; copia dello stato ancora completa |
| Forecast limitato a100 e ricerca quadratica della visibilità | Finestre complete con bisect | CycleClock nativo, end/drain,101/1800 e invalid clocks | Orizzonte lungo validato, non una qualifica di latenza |
| Percorsi di analisi dipendenti da E2A | Argomenti dataset e protocollo derivato SHA-bound | Audit obbligatorio prima dei risultati | Smoke E2A PASS; secondo dataset valido indipendente assente |
| Config/hash del piano ricopiabili a mano | Derivazione dalla fonte frozen | Equivalenza programmatica e sole due deviazioni timeout | Nessuna nuova policy economica |
| Diverse convenzioni economiche possibili | Riutilizzo Accounting codec/economics/EXE/RCA | Fraction/Decimal e verifica ledger | G7 ancora parziale, mancanti indicati |
| Logging completo costoso | Conservato: necessario all'audit | Nessuna soppressione trace | Costi dichiarati |
| Vecchi report/fixture/compatibility layer | Conservati: hanno riferimenti e contratti attivi | Nessuna cancellazione speculativa | Nessuna evidenza di codice morto sufficiente per rimozione |
| Parsing/costruzione book ancora dominante | Nessuna riscrittura del validator pinned | Preservati source pin e semantica | Collo di bottiglia residuo misurato |

Nessuna nuova infrastruttura distribuita o dipendenza. I nuovi moduli research separano I/O/evidenza dalla logica degli owner.
Il solo cambiamento al vecchio benchmark di qualifica interrompe il loop dopo HALTED: conserva il motivo Risk invece di tentare un ciclo su journal già chiuso.
Docstring e commenti dei percorsi modificati descrivono default e opt-in; nessun refactor puramente estetico degli altri moduli.
