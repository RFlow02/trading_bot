# ER05-C — Protocollo del primo replay tecnico stateful (ETH/USDT D1.4B-6)

**Smoke test tecnico condizionale, non validazione di redditività.** Protocollo scritto e sottoposto a hash
(`results/PROTOCOL_FREEZE.json`) prima di eseguire il replay e di osservarne qualsiasi outcome. Parametri presi dal
protocollo ER05-B3 e dai metadati originali della cattura; nessun tuning sui risultati.

## Scopo

Osservare Stark mentre riceve eventi storici reali MEXC:

- decide;
- prepara ordini;
- li instrada nel PaperExchange con latenza;
- riceve ACK, fill e cancel;
- aggiorna inventario e capitale.

Il tutto con un solo stato continuo: capitale, ordini, inventario, fill ID e latch Risk portati da un ciclo al
successivo. Distinguere ciò che il replay prova (meccanica, causalità, contabilità) da ciò che resta non
identificabile (FIFO reale, fill reali, edge).

## Input (verificati prima dell'uso)

| Elemento | Origine | Verifica |
|---|---|---|
| Cattura nativa ETHUSDT | `stark_evidence/d1_4b6/public_shadow/frames.ndjson` | SHA256 = voce del manifest D1.4B-6; manifest = `manifest.sha256`; ri-decodifica di ogni frame wire con `captured_events()` (envelope, identità trade, catena prefix digest) |
| Seed REST | `public_rest.ndjson`, richiesta `depth` limit 2000 | `lastUpdateId` = nonce dello snapshot nel summary; i frame depth con `to_version` ≤ seed sono `SUPERSEDED_BY_SNAPSHOT`; il primo APPLIED contiene il seed+1; contiguità `from = to_prev + 1` di tutti gli APPLIED |
| Clock Q0 | `summary.json` → `supervised_diagnostics.clock_selection.qualification` | Ricostruita con `ClockQualification`; la sua expiry deve coprire ogni decisione più il budget di feedback |
| Metadati venue alla data | `market_metadata.json` | tick 0.01, amount step 1e-5, minimum amount 1e-4, minimum notional 1.0 |

Il seed REST **non viene iniettato** nel Paper. Il runtime Stark corrente alimenta Paper soltanto con eventi
convertiti dal driver dopo ACTIVE. I livelli mai aggiornati restano quindi non noti, come nel sistema reale.
Nessun secondo reducer del book.

## Composizione (soli owner esistenti)

- **Eventi:** `captured_events()` → `TimedMarketEvent` (trade al tempo trade, depth/top al tempo di pubblicazione).
- **Ammissione:** `CycleClock.require_paper_event`, che restituisce ADMIT/DEFER e solleva su LATE. Si applica la
  stessa regola di completezza di `FreshSession`: un evento offerto ma non disponibile, dentro la frontiera che
  si chiude, provoca lo stop.
- **Frontiera:**
  - `target = min(lower(D) − P, frontiera_precedente + max_step)`;
  - se `target <= precedente`, il ciclo è saltato (`NO_ADVANCE`).
- **Latenza:** `CycleClock.effective_latency` = latenza base + compensazione al limite superiore exchange di
  D + routing budget.
- **Ciclo:** `run_paper_closed_loop_step`, cioè `generate_quotes` → Risk gate → OMS → PaperExchange → feedback →
  Accounting. Il chiamante porta avanti `AccountingState`, `processed_fill_ids`, `RiskSessionState`, `OrderStore`,
  `AuditTrail`, `ClientOrderIdGenerator`, `LocalTimeGuard` e un solo PaperExchange (`max_book_age_ms` 1000).
- **MarketState a D:**
  - top autorevole dell'ultimo frame `APPLIED/ACTIVE` con top e disponibilità ≤ D;
  - `ticker_timestamp_ms`/`depth_timestamp_ms` = tempo di pubblicazione, `*_received_ms` = locale della ricezione;
  - trade = ultimo trade accettato disponibile ≤ D;
  - depth/volumi/volatilità = `None`: non ricostruiti, e non usati dalla policy con volatility/sizing config
    `None`.

## Policy, capitale e parametri (protocollo ER05-B3)

| Parametro | Valore |
|---|---|
| Capitale | 1000 USDT, base 0, costo medio None, inventario pooled |
| QuoteConfig | 3 livelli; k 2/2; step 2/2; target 300/300 USDT; decay 1/1; min_spread_bps 0 |
| InventoryConfig | target .5; skew 0; min 0; max .9 |
| Volatility/Sizing | None (policy mid/spread base, nessun adattamento opzionale) |
| Fee | maker .001, taker .002, sintetiche (il metadato venue dichiarava maker 0: non usato, nessun claim sulle fee del conto) |
| Latenza base | PLACE arrival/ACK 10/20 ms; CANCEL arrival/effective 30/60 ms, non calibrate |
| Clock | P 1000 ms (completezza condizionale originale); routing 65 ms; feedback 120 ms; max_step 1000 ms; expiry margin 10 ms |
| Cadenza | 1 decisione ogni 1000 ms, calendario assoluto da D0 = disponibilità del primo top APPLIED/ACTIVE |
| Risk | max base notional 900, hard max ratio .95, min 0; singolo ordine 200; attivi 12; capitale per lato 500; reject 1000 ms/3; pending new/cancel 3000 ms; perdita realizzata 50; drawdown 100; stale ticker/depth veto 1000/pull 2000; stale trades RECORD_ONLY; stale volatility e abnormal spread/vol disabilitati; manual kill e clock regression attivi; hard stop unresolved 5000 ms |
| Health | NOT_WIRED; stream/reconciliation/exchange-clock RECORD_ONLY nel solo modello offline; mai un OK inventato |

## Fine sessione e stop

- **Ingressi e drain.** Nuovi ingressi fino a 10 s prima dell'ultima disponibilità della cattura. Poi
  `manual_kill_switch` per drain/cancel con gli owner esistenti. Nessun prolungamento del feed, nessun fill
  aggiunto.
- **Residui.** Stock e ordini residui sono riportati esplicitamente. Il mark è descrittivo, sull'ultimo mid
  causale: non è liquidazione.
- **Stop.** Qualsiasi eccezione o violazione del contratto di causalità, completezza o contabilità ferma il
  replay, senza retry. La traccia parziale e la causa sono conservate.
- **Arrivi incrociati.** Un PLACE che arriva incrociando il top già processato da Paper **non** ferma il replay.
  Viene marcato `CROSSED_ARRIVAL` e i suoi eventuali fill sono separati come non certificabili maker.
- **Opportunità `unknown_queue`.** Restano opportunità, mai fill.

## Esiti

| Esito | Significato |
|---|---|
| PASS | Invariante verificato nella traccia eseguita |
| FAIL | Invariante violato |
| NOT_EVALUABLE | Dato o modello non identificano la quantità |

Il profitto positivo non è criterio di PASS. P&L e metriche economiche sono descrittivi di una sola sessione di
circa 6 minuti, senza inferenza statistica.

Determinismo: due processi indipendenti (PYTHONHASHSEED 0 e 12345) devono produrre traccia JSON e Markdown
byte-identiche.
