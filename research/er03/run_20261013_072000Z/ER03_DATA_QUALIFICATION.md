# ER03 — Qualificazione della sessione indipendente

**GATE 1 PASS per ENA/USDT, BNB/USDT e INJ/USDT.**

Sessione `e0692d72adc943b98bd72d297fc2c2fe`, SHA256 raw `3dc35b1c5519e7bebfd97647b9381832ce4f03bd8c358e7a94c874b742bfcbc7`, 149,797,880 byte.
Range exchange UTC: 2026-10-13T07:20:07.214+00:00 — 2026-10-13T07:50:16.280+00:00.
Avvio fissato prima delle richieste: 13 ottobre 2026 09:20 CEST. Invocazione effettiva 07:20:00.000520 UTC. Una sola cattura autorizzata, nessun retry o sostituzione. La durata parte dal gate ACTIVE; la fase di bootstrap precede la finestra di ricezione.
Receive window 1800.009243500 s; elapsed 1813.891704 s; COMPLETE/DURATION_REACHED, recorder healthy, drop/reject/recovery/blocked/troncamento zero.

| Mercato | Book ACTIVE | Ticker | Trades | Gap ticker massimo ms | Snapshot/nonce/lineage/fault invalidi |
|---|---:|---:|---:|---:|---|
| ENA/USDT | 10367 | 18083 | 2778 | 300 | 0/0/0/0 |
| BNB/USDT | 13599 | 18064 | 4649 | 300 | 0/0/0/0 |
| INJ/USDT | 10183 | 18074 | 3599 | 300 | 0/0/0/0 |

Q0: VALID, 99396 market record controllati, 0 falsificazioni; closure CONSISTENT_OBSERVATION. La selezione/anchor/expiry sono della nuova cattura; qualification_ref conserva la stringa storica dello script immutato.
Ampiezza Q0: 382→744 ms. Validità condizionata alle assunzioni originarie; operational_bound_proven resta false, la closure non è una validazione retroattiva della vera latenza.
Session_id/raw diversi da ER02E e range exchange/receive-wall non sovrapposti. Verificate capacità spot/API/LIMIT_MAKER e storico >=30 giorni; tutti i prezzi/trade qty soddisfano tick/step originali. Nessun fallback L_p1. Banda100bps, max5000/lato, bootstrap2000, tre richieste seed, FAIL_STOP.
Integrità: capture_files.sha256 verificato; EXPERIMENT_FREEZE.json contiene SHA256 di input, codice, protocollo/configurazione e sorgenti produttive; raw/summary counts normalizzati solo per i tipi a conteggio zero. Le altre catture restano escluse come nel preflight, indipendentemente dagli outcome.
Provenienza: CPython3.14.7/ccxt4.5.78 e class/source pin originali verificati. Il raw normalizzato attesta lineage; non contiene L3/FIFO e non ricostruisce l’ordine wire entro lo stesso ms. Dettagli completi in data_qualification.json e capture/.
Test qualificatore:5/5 pass; riferimento storico PASS. Tentativi iniziali falliti riguardavano la chiave zero CLOCK_SAMPLE e la cartella temporanea sandbox; corretti nei soli nuovi strumenti prima degli outcome, log conservati. Nessuna evidenza storica modificata.
