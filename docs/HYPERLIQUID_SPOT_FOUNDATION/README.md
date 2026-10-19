# Hyperliquid Spot: fondamenta offline

Data: 2026-10-19. Base: `master` `9dcc77d`. Branch: `feat/hyperliquid-spot-foundation`.

MEXC non è più utilizzabile dall'Italia. Questo branch prepara il passaggio a Hyperliquid Spot, partendo dai finding
che i tre audit del 19 ottobre condividono:

- [Quote Engine](https://github.com/RFlow02/trading_bot/tree/audit/quote-engine-deep-v1/docs/QUOTE_ENGINE_DEEP_AUDIT_V1);
- [OMS](https://github.com/RFlow02/trading_bot/tree/audit/oms-deep-v1/docs/OMS_DEEP_AUDIT_V1);
- [Infrastruttura Hyperliquid](https://github.com/RFlow02/trading_bot/tree/docs/hyperliquid-infrastructure-audit-20261019/docs/HYPERLIQUID_INFRASTRUCTURE_AUDIT_20261019).

Tutto il codice è puro e offline. Non c'è nessun gateway, wallet, chiave, firma o ordine. L'unico accesso di rete è
il collector di dati **pubblici**, eseguito con autorizzazione esplicita dell'utente.

## Perché partire dall'audit Hyperliquid

I finding HIGH del Quote Engine (Q04, Q05, Q07) e dell'OMS (O04, O07) sono gli stessi buchi visti da due lati. Sono
gli stessi dell'audit infrastrutturale (F01–F07):

- termini d'ordine che CCXT altera dopo il Risk;
- `postOnly` che diventa GTC;
- fee in token e segno sbagliati;
- book L2 a snapshot trattato come delta;
- identità MEXC/USDT.

Un unico contratto di venue li chiude tutti a livello di contratto.

## Contratti

| Modulo | Cosa garantisce | Finding |
|---|---|---|
| `oms/oms_files/hyperliquid_order_terms.py` | Normalizzazione esatta e direzionale alla griglia ufficiale Spot: 5 cifre significative, `8 − szDecimals` decimali, interi sempre validi; quantità floor a `szDecimals`; minimo 10 quote. Il BID scende soltanto, l'ASK sale soltanto, la quantità scende soltanto. Il wire maker-only ammette solo `Alo`. `verify_order_action` **rifiuta** e non corregge qualunque payload diverso dai termini approvati. Il cloid è stabile a 128 bit, con scope rete/account/signer/strumento/sessione. | Q04 Q05 O04 O07 F03 F04 |
| `market_data/market_files/hyperliquid_spot.py` | L'identità viene solo da `spotMeta`: rete, indice di coppia (asset `10000 + index`), nome wire e token id; mai dallo spelling del ticker. Il book L2 è a snapshot completo: ogni snapshot sostituisce tutto. BBO, size e profondità in quote vengono dalla stessa fotografia, nelle unità di `MarketState`. Dopo un'invalidazione lo stato è esplicitamente INVALID, e la profondità fuori dai livelli pubblicati è marcata come non coperta, non come zero. | Q07 F01 F02 |
| `accounting/accounting_files/hyperliquid_fills.py` | Ledger esatto per token dal fill grezzo: fee con token e segno del payload (negativa = rebate), `builderFee` contata una volta sola, `crossed` → taker. La ri-consegna dello stesso fill è un no-op; contenuto discordante sulla stessa identità è un errore, non vince l'ultimo. | Q06 O05 F05 F06 F07 F12 |
| `research/research_files/hyperliquid_public_data.py` | Collector di sola lettura: un solo host, tre tipi di query (`spotMetaAndAssetCtxs`, `candleSnapshot`, `l2Book`), pacing al 50% del budget ufficiale, manifest SHA-256, candele unite senza duplicati, conflitti riportati e non risolti. | P2 (raccolta pubblica) |

## Altri fix in questo branch

- **F15:** la decompressione gzip delle registrazioni Research ora resta entro il budget. La causa era nel codice
  della review precedente: per verificare il CRC si decomprimeva tutto senza limite.
- **Q01 / Q02:**
  - gli estremi numerici danno un no-quote motivato (`invalid_quote_geometry`) o un rifiuto della configurazione,
    mai un'eccezione;
  - bool e testo non vengono più accettati come numeri;
  - 3.000 decisioni ordinarie sono bit-identiche al motore precedente.

## Problemi trovati e risolti alla radice durante il lavoro

- **Collector, join posizionale.** Il primo smoke test reale abbinava i contesti di prezzo alle coppie per posizione.
  L'universe spot è sparso (334 coppie con indici non contigui) mentre i contesti sono 1.119, indicizzati per coppia.
  Il join per posizione dava a NEKO il prezzo di UBTC. Ora il join avviene per nome `coin`, con controllo di
  unicità.
- **Pagine di candele.** Una pagina restituisce fino a 5.000 candele, non 500: il peso reale della richiesta è
  `20 + 5000/60`. Il pacing ora registra il peso effettivo.
- **Book L2 invalidato.** Il mio adapter L2, nella prima versione, segnava un book invalidato con
  `_book_status=None`, che `raw_book_consumable` interpreta come consumabile. Ora lo stato è esplicitamente INVALID.

## Cosa resta aperto (richiede decisioni o una fase successiva)

| Tema | Finding | Perché non è chiuso qui |
|---|---|---|
| Gateway live, esiti incerti, riconciliazione e restart | O01 F08 | Servono account, signer e policy sugli ordini esterni: decisioni dell'utente, poi test avversari su un fake venue |
| Signer, nonce owner, revoca dell'agente, allowlist delle azioni | O06 O11 F09 F10 F14 | Nessuna chiave deve esistere prima di una decisione esplicita su custodia e revoca |
| Deduplica degli eventi asincroni (reject duplicato, cancel obsoleto) | O02 O03 | Lo stato dell'ordine non conserva il motivo del reject né un id di tentativo; va risolto con un envelope degli eventi nel gateway, non nel core |
| Backfill dei trade pubblici | F11 | Serve una fonte pubblica qualificata e la sua retention |
| Integrazione dei contratti nel runner | — | Nessun runner Hyperliquid esiste ancora; i contratti sono pronti per esserne la base |

Nessuna fase live è autorizzata da questo branch.
