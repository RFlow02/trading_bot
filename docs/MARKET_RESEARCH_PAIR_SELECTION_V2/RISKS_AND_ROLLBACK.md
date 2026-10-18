# Rischi, limiti e rollback

| Rischio | Evidenza/mitigazione | Qualifica residua |
|---|---|---|
| Seed precoce su replica REST arretrata | Controesempio deterministico: FIRST_DELTA fallisce, baseline ACTIVE; FAIL_STOP e nessun retry | Non promuovere; acquisizione live separata per misurare frequenza/latenza |
| ACTIVE scambiato per fresco | Scadenze originali preservate; staticità non certificata | Heartbeat/last-applied completi non ricostruibili da watch returns |
| Perdita recorder o checkpoint | Limiti espliciti, digest, hook/lifecycle contenuti, manifest incompleto | Throughput e RAM live non dimostrati |
| Digest interpretato come autenticità | Manifest e pin verificati, provenienza dichiarata | Nessuna autorità di firma o tempo fidato |
| Book in banda interpretato come book intero | Contratto e margini controllati; nessuna stima di unwind totale | Queue e liquidità fuori banda non identificabili |
| Finta equivalenza replay V1 sulle nuove griglie | Equivalenza solo su checkpoint completi; altro UNAVAILABLE | Scheduling reale/heartbeat alternativi non ricostruiti |
| Molti proxy correlati scambiati per grande N | Blocchi, concentrazione e intervalli condizionali; N indipendente UNKNOWN | Modello di dipendenza reale da qualificare |
| Missing non casuali o finestre favorevoli | Piano fisso, finestre complete, no imputazione o acquisizioni adattive | Ipotesi di missingness non verificabile dai soli osservati |
| Categoria errata del venue | Stock escluso, sconosciuti insufficienti, niente euristiche sul ticker | Serve verifica esterna se i metadata stessi sono falsi |
| Ranking instabile | Perturbazioni metriche opposte per strumento, spostamenti riportati | Non è stabilità predittiva né economica |
| Proxy trattato come fill/P&L | Economic status sempre NOT_DEMONSTRATED; execution/unwind/fee sconosciuti | Modello maker e qualificazione economica separati |

Rollback immediato: omettere tutti i flag Research nuovi. V1/default a 500 ms,
250 ms markout lag, sette gate e percorsi Legacy/Balanced restano nativi.
La V2 shadow è un entrypoint offline separato; smettere di invocarlo non tocca
alcun processo operativo. Non cancellare dataset o evidenze per effettuare rollback.

Rollback codice: revert dei commit di implementazione in ordine inverso alle
dipendenze (M4, M3, M2, readiness M1, bootstrap M1a), tramite normali nuovi commit
su un branch di revisione; nessun reset o riscrittura di master/storia/evidenze.
Il protocollo M0 e le evidenze storiche restano conservati. Ogni promozione richiede
revisione indipendente e autorizzazione esplicita, non il solo superamento della FULL.
