# ER05-FWD-01 — Specifica dei dati e dell'evidenza

## Principi

- **Originali immutabili.** Ogni byte ricevuto si conserva prima di qualunque trasformazione. Le derivazioni sono riproducibili e
  hashate.
- **Fuori dal repository.** L'evidenza sta in `stark_evidence/er05_fwd01/<sessione>/`. Nel repository finiscono solo protocolli,
  codice di analisi, risultati derivati compatti e hash.
- **Nessuna rigenerazione silenziosa.** Una sessione si analizza dalla sua evidenza o non si analizza.

## Binario P — cattura prospettica

| File | Produttore | Contenuto |
|---|---|---|
| `frames.ndjson` | `capture.py` (E2A) | Ogni frame binario in base64, sha256 del payload, ricevuta (wall, monotonic before/after, sequenza, generazione di trasporto) |
| `market.raw.jsonl`, `health.ndjson` | idem | Registrazioni validate e salute per canale |
| `market_metadata.json`, `config.json`, `intent.json`, `public_rest.ndjson`, `reference_*` | idem | Metadata, pin di CCXT e del codice, descrittore protobuf, REST di bootstrap |
| `manifest.json`, `manifest.sha256`, `SUMMARY.json` | idem | Manifest hash di tutti i file; stato COMPLETE, eventi persi o rifiutati |
| `rest_trades.ndjson` (G9) | Campionatore separato | Ogni risposta REST `trades` completa, con clock locali before/after, indice della richiesta, esito |

Verifiche obbligatorie:
- `capture.py --verify`;
- `NativeSource.verify_inputs` (pin, descrittore, manifest);
- costruzione del catalogo E3B con hash registrato.

## Binario L — Paper live

| File | Contenuto |
|---|---|
| `plan.json`, `runtime_attestation.json` | Piano esatto (il suo hash è legato al consenso) e attestazione del runtime |
| `clock_samples.ndjson` | Campioni Q0 (`server time`) con clock locali |
| `market_metadata.json`, `public_rest.ndjson` | Metadata e ogni richiesta REST pubblica |
| `frames.ndjson` | Righe `CausalFrame`: byte originali, ricevuta, envelope decodificato, `decoded_at`, `applied_at`, `available_at`, nonce del book, digest del prefisso |
| `recovery/session-*/journal.sqlite3` (WAL) | Journal durevole: GENESIS, START, PREPARED, FEEDBACK, CHECKPOINT per ciclo |
| `trial_evidence.ndjson` | Catena di righe diagnostiche (header, preflight, barriera, cicli, diagnostica d'esecuzione) con digest finale |
| `summary.json` | Esito, metriche percentili, verifica dell'evidenza, chiusura |

Dopo la sessione si aggiunge `MANIFEST.json`, con sha256 di ogni file calcolato a sessione chiusa, e un `FREEZE_REF` all'hash del
protocollo congelato.

## Sorgente secondaria dei trade (domanda `X0`)

Risultato già disponibile, offline su evidenza D1.4B-4 ([X0_REST_CHECK.json](results/X0_REST_CHECK.json)):

| Proprietà | Esito |
|---|---|
| Indipendenza dell'informazione | **Parziale.** Stesso exchange, ma senza aggregazione, con campi in più (`isBuyerMaker`, `isBestMatch`, `isRpi`). Il lato coincide con quello dello stream in 139 casi su 139: non è un lato indipendente |
| Abbinamento delle identità | Solo su (ms d'esecuzione, prezzo, quantità): `id` è sempre `null` |
| Timestamp confrontabili | Sì: stesso ms d'esecuzione |
| Aggregazione | REST non aggregato; abbinamento 1:1 in tutti i casi osservati |
| Ritenzione | `limit=1000` ha restituito 201 righe pari a 133 s di ETH: finestra breve, quindi serve un campionamento ogni ≤ 60 s per sovrapporsi |
| Completezza | NOT_EVALUABLE: una riga assente è solo "potenzialmente mancante" (`public_rest.compare_trades`) |
| Uso continuo | Possibile con un processo separato a budget dichiarato (G9). Il runner live non fa HTTP durante ACTIVE |

Da registrare per ogni print:
- `trade_id` nativo e classe `X0` consecutiva;
- prezzo, quantità, lato;
- ms d'esecuzione, pubblicazione (sendTime), ricezione (W e L);
- esito dell'abbinamento REST: `MATCH`, `AMBIGUOUS` o `NO_MATCH_IN_WINDOW`, con `isBuyerMaker`, `isBestMatch`, `isRpi`;
- coerenza con la depth (classi SIM-01/SIM-02: posizione rispetto al top, consumo del livello entro 300 ms).

Interpretazioni diagnostiche, sempre entrambe: `ALL_PRINTS` e `EXCLUDE_CONSECUTIVE_X0`. La seconda non è una correzione accettata e
non diventa mai il default. Gli identificativi mancanti non vengono mai inventati. Se l'abbinamento non è possibile, la domanda è
NOT_EVALUABLE.

`aggTrades` è nella allowlist ma non ancora osservato: una prova futura dovrà dire se espone identificativi o aggregazione diversi,
senza presupporlo.

## Conservazione

- Evidenza grezza: conservata integralmente almeno fino alla chiusura della decisione FWD-01 e poi archiviata, mai modificata.
- Cataloghi E3B: rigenerabili dall'evidenza grezza; si conserva l'hash di `CATALOG.json`.
- Spazio: ~3 GB per sessione P (cattura più catalogo), ~0,2 GB per sessione L di 30 min.
