# ER03 — Review avversaria finale

Controlli su dati/replay/primarie completati; eventuali limiti non vengono trasformati in pass artificiali.

| Rischio | Evidenza e trattamento |
|---|---|
| Selection bias | Orario09:20 fissato prima delle richieste; unica run; tutti i3 simboli qualificati; nessuna lettura outcome prima del freeze |
| Copie/same-session | Raw/session_id nuovi, range exchange e receive-wall disgiunti; ER02F/G/Audit sono reference della stessa ER02E |
| Code/data drift | 260 source pin produttivi e7 freeze Audit04 verificati; replay completo storico esatto; manifest input/codice/versioni |
| Lookahead | Quote da book ricevuto entro D completo; seed/proof convenzione originale; future mid soltanto benchmark; future-mutation regression |
| Snapshot/quantità | Ahead verificata su tutti gli arrivi ricostruibili; full/projection; quantità/fill/sourcevol verificati per ordine; zero violazioni |
| Doppio volume | Ogni matching singolo rispetta qty causativa per source-line; stesso trade fra esperimenti indipendenti non è volume eseguibile cumulato |
| Classifier falso | Passive native trace esatta sul riferimento; test print non causativo stesso ms; collisioni dell’unità storica esplicite |
| Censoring/denominatori | CROSSED=0 con denominatore totale; maker-valid/UNKNOWN/opportunità/missing separati; nessun missing trasformato in conferma |
| Pseudoreplicazione | Eventi eblocchi dichiarati; bootstrap temporale; programme stride separato; nessuna somma200ms come P&L |
| Statistica opportunistica | Algoritmi/script principali frozen primaoutcome; familywiseH1 preregistrata; all-pair e precisione partial-fill postfreeze marcati diagnostici |
| Equivalenza/P&L | Non significatività non prova equivalenza; due sessioni non liveedge; inventory/fee/accounting assenti |
| Preservazione/commit | File storici e modifiche locali preservati; commit solamente nuovi documenti; hook push evitato per la singola operazione |

H1 per simbolo: `{"ENA": "REPLICATED_WITHIN_TESTED_MODELS", "BNB": "REPLICATED_WITHIN_TESTED_MODELS", "INJ": "NOT_IDENTIFIABLE"}`; missing primaria: `{"ENA": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}, "BNB": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}, "INJ": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}}`; le classificazioni sono condizionate al protocollo e ai modelli. Dettagli algoritmici/dati nei manifest e nei JSON. Nessun tentativo di forzare una conclusione redditizia.
