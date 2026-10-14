# E3B Native Source — Generalizzazione market-agnostic

Base `353abcc3e66b361365bbf5241586e10f847514b0`, master. Questa correzione riguarda
il package research: nessun decoder frozen, owner produttivo, strategia o dataset
è modificato. Nessuna acquisizione, sottoscrizione live o fase economica E3B-3.

## Supporto generale e validazione empirica

**Il supporto è ora derivato dai metadata, senza una whitelist di mercati.**
Gli ID nativi sono quelli dichiarati nella riga CCXT e nella risposta originale
`info.symbol`; non si ricavano rimuovendo lo slash, concatenando ticker unificati
o facendo una nuova richiesta. L'alias unificato può differire dall'ID nativo.
Le quote diverse da USDT sono ammesse nel contratto della sorgente.

L'evidenza empirica corrente resta **esclusivamente APR/USDT, PAID/USDT,
SMART/USDT ed ETH/USDT della cattura E2A**. Le fixture SYNTHX/BTC, RENAMED/DAI,
gli ID alias/opaque e gli altri simboli generati sono sintetici: non dimostrano
che esistano su MEXC, siano disponibili via API, oppure siano economicamente
adatti. Gli altri mercati reali MEXC restano **NOT_TESTED**. Uno strumento è
supportato se compatibile con protocollo, metadata verificati e budget dichiarato;
questo non è un criterio del Pair Selector né un'autorizzazione a negoziarlo.

## Un solo namespace verificato

Il manifest di acquisizione sigilla `config.json` e `market_metadata.json`.
`NativeSource` riusa il verificatore E2A per hash, file set e path; verifica source
pin, versione CCXT e descriptor, quindi costruisce `MarketUniverse` da quei file.
La configurazione seleziona la lista ordinata; le righe metadata devono coprire
esattamente quella lista. Nessun simbolo viene scelto osservando nuove quotazioni.

La validazione richiede venue MEXC, tipo Spot, precision mode 4 del client pinned,
symbol coerente con base/quote, flag Spot e assenza di flag derivativi positivi,
ID nativo univoco uguale a `info.symbol`, baseId/quoteId coerenti con gli asset
originali, e tick size prezzo/quantità finiti e positivi. Gli identificatori sono
bounded, stampabili e non possono iniettare separatori dei topic. Identità
incoerenti, doppioni, righe assenti/extra, venue diversa e topic privati vengono
rifiutati esplicitamente. Il namespace è immutabile e restituisce copie delle righe.

`active`, `api_enabled` e `isSpotTradingAllowed` non sono filtri della sorgente:
la lettura di dati pubblici archiviati è distinta dall'eleggibilità operativa.
Non si alterano i filtri MEXC Spot/USDT del Pair Selector. Nessun namespace viene
allargato automaticamente quando arriva un frame con ID sconosciuto.

Il piano logico contiene i tre topic pubblici aggregate deals/depth/bookTicker
a 100 ms, con gli ID verificati. Se l'acquisizione dichiara un piano esplicito,
deve coincidere esattamente. È **un piano offline**, non una connessione o una
garanzia sui limiti correnti di un WebSocket MEXC.

## Riuso e isolamento

| Modulo | Cambiamento |
|---|---|
| `markets.py` | Un contratto dati `MarketUniverse` e un valore `SourceLimits`; nessun engine |
| `native_decoder.py` | Universo obbligatorio, mapping degli ID dinamico; validazioni/DTO/descriptor frozen riusati |
| `source.py` | Universo derivato dai file sigillati; campo simbolo e contatore locale per mercato |
| `books.py` | Indici e mappe sul namespace; ingestione frame completa, controlli di lineage/sequence per simbolo |
| `qualify.py` | Cicli dinamici e conteggi dalla summary sigillata; nuovo sidecar `SOURCE_CONTEXT.json` |
| Fixture | Cohort letto da INPUT_FREEZE come dati del test; nuovi mercati e quote sintetiche |

Ogni mercato ha book, buffering, contatori, ultima ricezione, nonce/depth,
trade IDs e lineage propri. Gli indici SQLite continuano a usare `(symbol,id)`
e `(symbol,version)`: ID uguali su due simboli non si deduplicano. Ogni frame
espone `receipt.sequence` globale originale e `symbol_sequence` locale derivata;
quest'ultima **non è una sequence exchange e non prova la completezza dei trade**.
Il digest rimane quello del prefisso originale, senza modificare i payload.

`push_frame` controlla il tuple `(symbol, source_id, transport_generation)` e
la progressione osservata. Un cambio di lineage di un mercato chiude quel book
e impedisce il riuso degli ID nel suo indice; non modifica il peer. Per una nuova
lineage occorrono nuovi reader/owner/indice: nessun reset implicito. Le fixture
verificano sorgenti e generation indipendenti. Le generation dell'owner offline
sono interne all'istanza; le generation originali restano nel tuple e nel sidecar.

Resta preservata la semantica del trasporto condiviso: NativeReader verifica
un singolo source/transport per archivio E2A; una sostituzione nel file lo
invalida. Un vero fault condiviso chiude tutti i book di quell'owner attraverso
BookSupervisor. Una pipeline con sorgenti fisiche indipendenti usa reader e gate
di disponibilità separati, controllando poi i frame per mercato; non concatena
arbitrariamente receipt di clock diversi. Non si implementa un nuovo multiplexer
live o una Recovery parallela.

Seed REST, cache selection, reducer tail, struttura e transizioni rimangono di
ValidatedMexc/BookSupervisor. Il loader risolve l'ID nel namespace; un seed
sconosciuto, più seed ambigui per lo stesso owner o un seed oltre il budget vengono
rifiutati. Nessun delta viene creato da differenze fra snapshot.

## Budget e API

`source_limits.json` dichiara tutti i valori di default, anche mercato/subscription
count, byte delle metadata e degli ID, frame/item count, bootstrap frame/byte,
livelli del book, cache SQLite e diagnostica. I limiti sono interi positivi.
Superare mercato/subscription capacity impedisce l'ammissione; superare il buffer
o i livelli chiude il book con uno stato esplicito. Non si troncano i dati per
fare passare un gate. I cap diagnostici limitano gli esempi e le transizioni
conservate; il conteggio e lo stato finale dell'owner rimangono disponibili.

Le righe/frame sono lette in streaming. Cache di payload duplicati bounded a
1.024, corrispondente alla finestra dichiarata nel formato E2A; quel parametro
del formato non viene reinterpretato come deduplication. ID e top storici sono
su disco. Un budget più grande è una scelta esplicita, non un permesso live.

```python
source = NativeSource(input_directory, limits=SourceLimits(...))
universe = source.universe
decoder = NativeDecoder(universe)  # anche per byte originali da ingressi verificati
exchange.set_markets(list(universe.markets.values()))
seeds = load_seeds(input_directory, exchange, universe)
index = AuditIndex(new_index_path, universe)
books = OwnedL2(seeds, index, exchange=exchange)
# Il futuro consumer passa TUTTI i frame ammessi dal gate temporale:
books.push_frame(frame)
state = books.view(frame.symbol)
```

`OwnedL2.push` resta l'interfaccia bassa di prova/applicazione depth; non sostituisce
i controlli di frame/lineage del percorso `push_frame`. Unknown symbol è rifiutato
prima di allocare un book o una chiave audit. Gli override di decoder/owner non
possono superare i budget del namespace.

### Incompatibilità esplicite

- I constructor research `NativeDecoder` e `AuditIndex` richiedono l'universo.
  Le fixture sono adattate senza cancellare o indebolire le asserzioni precedenti.
  Constructor e contratti del decoder ETH frozen sono invariati.
- Il reader supporta il bundle sigillato E2A e il protocollo pubblico pinned,
  non qualunque formato o frequency MEXC. Un nuovo producer/protocollo richiede
  la propria revisione dei pin, non un bypass del verificatore.
- Il collector E2A originale resta limitato a 1..10 Spot/USDT: non viene modificato
  da questa fase. Il supporto offline non generalizza automaticamente il collector
  live o le policy economiche a quote diverse. Sono responsabilità distinte.
- I nomi temporali legacy del JSON QUALIFICATION rimangono per compatibilità;
  non trasformano availability, clock o FIFO ignoti in proprietà qualificate.
- I conteggi attesi sono dichiarati dalla summary sigillata, non dalla lista E2A
  nel codice. Se manca una dichiarazione sufficiente, il count gate è NOT_EVALUABLE.

## Evidenza e regressioni

Il confronto completo è in `results/generalization/VALIDATION.json` e nel relativo
log della suite. Il JSON canonico E2A prodotto in due processi, PYTHONHASHSEED 0
e 12345, è byte-identico fra loro e al risultato originario:

`accf8fa35b7180e730ee05ed12a72a4f50ab0b9581446e1bede6dc05845dc086`.

Rimangono 533.055 frame, 23.511 trade/ID, zero gap/rifiuti owned e 288.071 top
esattamente coincidenti. Restano 172 ticker iniziali non confrontabili e gli
stessi limiti su completezza, FIFO e clock. Nessuna soglia viene adattata.
Il directory `results/` precedente e INPUT_FREEZE sono conservati byte per byte;
gli esiti nuovi sono separati e non sostituiscono il dato storico.

La suite del package passa **142 test**, inclusi i 101 casi precedenti e 41 casi
aggiunti. Le regressioni selezionate passano **152 test e 99 subtest**.
La nuova suite comprende scope sintetici,
metadata inconsistenti, ID non deducibili dai nomi, collisioni cross-symbol,
lineage/generation e sequenze indipendenti, failure locale/trasporto condiviso,
budget e pipeline archivio → decoder → owner → qualificatore senza rete.
Le regressioni pertinenti includono decoder ETH, BookSupervisor, CycleClock,
clock discipline, E2A ed E3A. La suite generale conserva i 2 FAIL e 6 ERROR
storici; i nomi e traceback completi vengono confrontati, non ignorati.

## Riproduzione e pipeline successiva

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$env:PYTHONUTF8 = '1'; $env:PYTHONDONTWRITEBYTECODE = '1'; $env:PYTHONHASHSEED = '0'
$taskPython = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$taskInput = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2a/run_20261014_102759'
$taskOutput = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/e3b_general/manual_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
& $taskPython -X utf8 -B -s -m research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.qualify --input $taskInput --output $taskOutput --limits research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION/source_limits.json
& $taskPython -X utf8 -B -s -m pytest -p no:cacheprovider -q research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION
& $taskPython -X utf8 -B -s run_tests.py
```

Ripetere in processo separato con hash seed 12345 e nuovo output. `--limits`
accetta un oggetto JSON di override espliciti; i default completi sono nel file
fornito. Nessuna sottoscrizione viene iniziata. Un output già esistente è rifiutato.

La pipeline futura può fare discovery con i suoi filtri operativi, congelare
configurazione/metadata selezionati nel manifest, costruire questo namespace e
qualificare la sorgente. Paper trading richiede ancora il contratto temporale,
validazione dell'adattatore e regole economiche compatibili; una re-evaluation
produce una nuova acquisizione/namespace e nuova lineage, senza mutare il passato.
Questa fase si ferma prima di E3B-3.
