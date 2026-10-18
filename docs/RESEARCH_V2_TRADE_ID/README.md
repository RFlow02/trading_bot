# Research V2 — trade ID pubblici MEXC mancanti

Data: 2026-10-18. Base: `master` `3fe4f41489e1`. Branch: `fix/research-v2-missing-trade-ids`.
Tutto offline: nessuna chiamata MEXC, nessuna acquisizione, nessun ordine e nessun Paper. Versione CCXT e source pin
sono invariati.

## Sintomo

Prima acquisizione pubblica Research V2 (IOTX/USDT, ZK/USDT, 600 s nominali). Il recorder ha chiuso `COMPLETE`, ma
l'Evidence Builder ha restituito `UNAVAILABLE` con `trade ID missing; deduplication not identifiable`. Tutti i 25 trade
registrati, cioè 24 IOTX e 1 ZK, avevano `public_trade_id = null`.

## Causa radice

### Prove (riproducibili offline)

1. **MEXC invia l'ID.** Nello schema ufficiale MEXC già pinned nel repository (`mexcdevelop/websocket-proto@0c9c4f3`,
   `market_data/market_files/mexc_schema`, lo stesso del decoder D1), `PublicAggreDealsV3ApiItem` ha i campi
   `price=1, quantity=2, tradeType=3, time=4, tradeId=5`.
2. **CCXT lo perde.** Lo schema incluso in CCXT 4.5.78 (`ccxt/protobuf/mexc/PublicAggreDealsV3Api_pb2.py`) si ferma
   a `time=4`. `Exchange.decode_proto_msg` decodifica con quello schema e poi chiama `MessageToDict`, che scarta i
   campi sconosciuti. `parse_ws_trade` legge l'id da `t` o `tradeId`, che ormai mancano, quindi `id=None`.
3. **Su byte reali.** `evidence/trade_id_wire_proof.py` usa payload WebSocket originali catturati in precedenza dal
   client CCXT condiviso (sessioni D1.4B, ETH/USDT, fuori Git). Esito in `evidence/wire_proof.json`:

   | Misura | Valore |
   |--------|--------|
   | Payload e deal aggregati analizzati | 552 payload, 1617 deal |
   | `tradeId` presente sul wire (schema ufficiale) | **1617/1617** |
   | Campo 5 presente come campo sconosciuto nel messaggio CCXT | 1617/1617 |
   | ID esposti da CCXT dopo `decode_proto_msg` + `parse_ws_trade` | **0/1617** |
   | Payload con prezzo, quantità e tempo identici tra le due decodifiche | 552/552 |

   Esempio di ID MEXC: `737945448391626752X0_737945448391626753X0`.
4. **Il nostro codice non perde nulla.** `trade_loop` passa a `record_trade` il dict CCXT, e `record_trade` salva
   `trade.get("id")`. L'id era già `None` all'uscita di CCXT.
5. **Il difetto è sistematico.** Tutte le catture reali schema 2 precedenti hanno `public_trade_id = null`: 12 195
   trade su 5 sessioni, già annotato in `docs/REAL_MARKET_DATA_QUALITY_V1.md` ("Public trade ID missing 100%").
   L'Evidence Builder V2 era stato provato solo sulla fixture sintetica, che assegna ID propri.

### Ipotesi non verificate

- Che IOTX/USDT e ZK/USDT ricevano lo stesso campo 5. È lo stesso canale e lo stesso schema, ma i frame grezzi
  della sessione IOTX/ZK non sono stati registrati, perché Research registra eventi normalizzati e non frame.
  Va verificato con la prossima acquisizione autorizzata (vedi sotto).
- Unicità globale degli ID. D1 e D-LR-9 non hanno osservato duplicati né conflitti su 33 739 ID, ma MEXC non
  garantisce né unicità né completezza. Per questo il builder deduplica e rifiuta i conflitti.

## Correzione

- **`research/research_files/research_trade_ids.py`** (nuovo):
  - `PublicTradeIdRecovery` rilegge gli *stessi byte ricevuti* con lo schema ufficiale pinned (verifica di commit e
    digest condivisa con D1) e copia `tradeId` nei dict dei deal CCXT.
  - Il recupero è tutto-o-niente per frame: copia gli ID solo se numero di deal, prezzo, quantità, lato e tempo
    coincidono esattamente tra le due decodifiche, e solo se ogni `tradeId` è non vuoto, senza spazi e al massimo di
    256 byte.
  - Se una condizione non regge, il frame resta senza ID e la perdita viene contata per motivo
    (`OFFICIAL_SCHEMA_DECODE_FAILED`, `DEAL_COUNT_DIFFERS`, `DEAL_CONTENT_DIFFERS`,
    `TRADE_ID_ABSENT_OR_INVALID_ON_WIRE`).
  - Non deriva mai identificatori da prezzo, quantità o tempo.
- **`research/research_files/research_bootstrap.py`**:
  - `ResearchMexc.decode_proto_msg` chiama la decodifica CCXT invariata e poi il recupero.
  - `bootstrap_report()` aggiunge `public_trade_ids`, quindi nel manifest della registrazione compaiono
    `recovered_trades`, `unrecoverable_trades`, i motivi e `status`.
  - `ResearchMexc` è l'adapter che il runner usa per ogni acquisizione con `--record-market-events` o
    `--research-bootstrap`.

Cosa resta invariato:

- l'Evidence Builder, con il controllo `trade ID missing` intatto e ancora fail-closed;
- `ValidatedMexc` e il percorso nativo;
- Selector V1, che usa solo timestamp, lato, quantità e prezzo;
- CCXT, nessuna patch né cambio di versione;
- D1, Paper, Quote Engine, OMS, Risk e Accounting.

## Test

`research/research_tests/test_research_v2_trade_ids.py` (nuovo). I frame vengono costruiti con lo schema ufficiale e
passano dal vero `handle_message` di CCXT.

- La causa radice è fissata: con CCXT stock, `ValidatedMexc` restituisce `id=None` e nessun `tradeId`.
- `ResearchMexc` restituisce gli ID del wire, con timestamp, lato, prezzo e quantità identici al percorso stock.
- Un deal senza ID, o con ID vuoto, non riceve mai un ID: tutto il frame resta senza ID, nessun trade viene scartato
  e la perdita è contata (`INCOMPLETE`).
- Decodifiche discordanti (contenuto, conteggio, byte non decodificabili) non ricevono ID.
- Gli altri canali non vengono toccati.
- Il pin dello schema è applicato.
- Catena completa: frame → `ResearchMexc` → cache trade di CCXT → `record_trade` → `TradeData.public_trade_id`.

`research/research_tests/test_research_v2_evidence.py` (2 test nuovi):

- ID mancanti su tutti i trade o su uno solo: il builder rifiuta con `trade ID missing`, la CLI esce con 2 e
  `UNAVAILABLE`. Non scarta in silenzio e non inventa ID.
- ID nel formato MEXC reale con ri-consegne identiche: le ri-consegne vengono contate e non aggiungono proxy.

Controprova: con il recupero disattivato, 4 dei 7 test nuovi in `test_research_v2_trade_ids.py` falliscono. Gli altri 3
non dipendono dal recupero: fissano la causa radice su CCXT stock, verificano che gli altri canali restino intatti e
che il pin dello schema venga applicato.

FULL: 4389 test (4386 ok, 3 skip), PASS. Confronto per identità con la FULL di `master` `3fe4f41`: nessun test
cambia stato; ci sono solo 9 test nuovi. Evidenza esterna: `stark_evidence/research_v2_trade_id/`.

## Limiti

- **La sessione IOTX/ZK già registrata non è recuperabile.** Gli ID sono stati persi prima del recorder e i frame
  grezzi non esistono. La sua evidenza resta correttamente `UNAVAILABLE`.
- **La presenza del campo 5 è provata su ETH/USDT** (sessioni D1.4B, ottobre 2026). Per altri simboli e per il
  comportamento attuale di MEXC serve la verifica live qui sotto. Se MEXC smettesse di inviare il campo, il recupero
  conterebbe la perdita e il builder resterebbe `UNAVAILABLE`.
- **Se CCXT venisse aggiornato con uno schema che include `tradeId`,** il test di caratterizzazione fallirebbe di
  proposito. Va allora rivalutato se il recupero serve ancora.

## Verifica con la prossima acquisizione autorizzata

Usare lo stesso comando Research con `--record-market-events DIR`. Poi, offline:

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
& $py -E -s -B -c "import json,sys; m=json.load(open(sys.argv[1])); print(json.dumps(m['bootstrap']['public_trade_ids'], indent=1))" DIR\manifest.json
& $py -E -s -B -m research.build_research_evidence --recording DIR --acquisition-report REPORT.json --output OUT.json
```

Il fix è verificato live se valgono tutte e quattro le condizioni:

- `public_trade_ids.status == "COMPLETE"`;
- `unrecoverable_trades == 0`;
- `recovered_trades` è uguale al numero di record `MARKET_TRADE`;
- il builder non fallisce più con `trade ID missing`.

Il builder può ancora restituire `UNAVAILABLE` per altri motivi, ad esempio un simbolo `WARMUP_FAILED` o una perdita
del recorder. Quei casi sono separati e non vanno attribuiti agli ID.
