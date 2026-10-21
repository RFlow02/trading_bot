# Confronto completo prima/dopo

Ogni riga è una cella BID/ASK × 1s/5s. Tutte le statistiche prima/dopo sono identiche; delta validi, missingness e blocchi = 0 in tutte le celle. Il numero raw include i censurati; il denominatore della missingness li esclude. Con raw=0 il valore nativo 1 è una sentinella fail-closed, non una missingness empirica stimata.

| Dataset | Strumento | Lato | s | Raw | Validi prima→dopo | Stale entry | Future assente | Future >250ms | Censura | Missing % | Blocchi | Mediana bps | Negativi % |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| explore01 | @151 | BID | 1 | 5 | 5→5 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 |
| explore01 | @151 | BID | 5 | 5 | 4→4 | 0 | 0 | 1 | 0 | 20 | 2 | 0.796813 | 0 |
| explore01 | @151 | ASK | 1 | 48 | 21→21 | 20 | 0 | 7 | 0 | 56.25 | 6 | 0 | 28.5714 |
| explore01 | @151 | ASK | 5 | 48 | 15→15 | 17 | 0 | 16 | 0 | 68.75 | 5 | -0.398184 | 66.6667 |
| explore01 | @256 | BID | 1 | 18 | 1→1 | 7 | 0 | 10 | 0 | 94.4444 | 1 | -0.581564 | 100 |
| explore01 | @256 | BID | 5 | 18 | 1→1 | 10 | 0 | 7 | 0 | 94.4444 | 1 | -1.45391 | 100 |
| explore01 | @256 | ASK | 1 | 18 | 3→3 | 5 | 0 | 10 | 0 | 83.3333 | 3 | 0.581159 | 0 |
| explore01 | @256 | ASK | 5 | 18 | 4→4 | 4 | 0 | 9 | 1 | 76.4706 | 3 | 0.726449 | 25 |
| explore01 | @702 | BID | 1 | 5 | 2→2 | 2 | 0 | 1 | 0 | 60 | 1 | -0.225759 | 100 |
| explore01 | @702 | BID | 5 | 5 | 2→2 | 2 | 0 | 1 | 0 | 60 | 1 | -0.225759 | 100 |
| explore01 | @702 | ASK | 1 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore01 | @702 | ASK | 5 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore02 | @107 | BID | 1 | 12 | 7→7 | 4 | 0 | 1 | 0 | 41.6667 | 5 | 0 | 28.5714 |
| explore02 | @107 | BID | 5 | 12 | 6→6 | 5 | 0 | 1 | 0 | 50 | 5 | -0.276186 | 50 |
| explore02 | @107 | ASK | 1 | 47 | 19→19 | 21 | 0 | 7 | 0 | 59.5745 | 9 | -0.9805 | 68.4211 |
| explore02 | @107 | ASK | 5 | 47 | 18→18 | 22 | 0 | 6 | 1 | 60.8696 | 8 | -2.63962 | 88.8889 |
| explore02 | @210 | BID | 1 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore02 | @210 | BID | 5 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore02 | @210 | ASK | 1 | 6 | 1→1 | 0 | 0 | 4 | 1 | 80 | 1 | 1.02694 | 0 |
| explore02 | @210 | ASK | 5 | 6 | 1→1 | 4 | 0 | 0 | 1 | 80 | 1 | 1.02694 | 0 |
| explore02 | @706 | BID | 1 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore02 | @706 | BID | 5 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore02 | @706 | ASK | 1 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |
| explore02 | @706 | ASK | 5 | 0 | 0→0 | 0 | 0 | 0 | 0 | N/D | 0 | N/D | N/D |

Le altre cause versionate (assenza di predecessore, ambiguità source, arrivo tardivo rispetto al trade) sono tutte zero in queste capture, e rimangono colonne distinte nel CSV e nel ledger. Non si assume che 10 secondi di blocco provino indipendenza. Nessuna osservazione recuperata o nuovamente rifiutata: l’elenco delle differenze per trade/orizzonte è vuoto per entrambi i dataset.

Dati completi: evidence/BEFORE_AFTER.json e evidence/BEFORE_AFTER.csv; record e motivi per ogni singolo esito: explore01_AFTER.json / explore02_AFTER.json.
