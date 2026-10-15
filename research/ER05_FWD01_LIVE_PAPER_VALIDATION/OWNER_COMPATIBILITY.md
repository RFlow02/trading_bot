# Compatibilità degli owner

Quote Engine, Risk, OMS, Accounting e market-data transitions non sono stati modificati.
Nessun segnale, parametro economico, default, fee o policy di matching congelata è stato ottimizzato per il P&L.

Il percorso incrementale è disattivato per default. read_records, open, restore e inspection indipendenti mantengono la scansione completa.
CP v1/v2, schema SQLite, WAL/FULL, conferma COMMIT e reason string storiche restano invariati.
GENESIS include maker policy solo se diversa dal default; il default implicito/esplicito produce lo stesso payload.
Il replay nativo legge la policy dichiarata. Un mismatch di policy non viene trasformato in MATCH.

L'acceleratore controlla data_version, total_changes e identità/stat di database e WAL.
Ogni nuova riga è riletta dopo COMMIT; capacity è controllata prima dell'append.
Un cambiamento esterno, SQL bypass, witness o owner alterato chiude il percorso: niente refresh silenzioso.
Il modello di ownership seriale resta quello del contratto esistente: non protegge da un avversario capace di riscrivere file e metadati o la memoria del processo.
Il 64 MiB bound riguarda il payload del prefisso, non la memoria di tutti gli owner.

Lo stato derivato viene vincolato alla riga di checkpoint e ricontrollato con il digest completo.
La riconciliazione confronta nuovamente il Paper sopravvissuto: non viene riutilizzato un verdetto MATCH.
Gli owner della proiezione sono separati dagli owner operativi. Al restart il prefisso non viene caricato come autorità.

28 traiettorie native baseline/candidato: zero differenze di stato canonico, righe logiche/payload journal, Accounting, Risk, ordini, fill e riconciliazione.
Questo NON afferma che i file SQLite binari siano identici.
I tre output economici storici sono invece comparati byte per byte.

Per PaperExchange l'indice attivo è derivato dalla mappa autorevole; l'ordine d'inserimento originale è conservato.
La coda mantiene esattamente timestamp, priorità e sequence, oltre alla rappresentazione lista usata dai fault test.
Nessun ordine terminale o evento diagnostico è rimosso.
