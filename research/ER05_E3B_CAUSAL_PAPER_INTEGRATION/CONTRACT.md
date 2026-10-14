# ER05-E3B-3 — Contratto causale offline

Il contratto normativo temporale è quello corretto di
`ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION/TEMPORAL_CONTRACT.md`.
La proiezione m/P della revisione iniziale resta falsificata e non viene chiamata.
L'integrazione usa ipotesi esplicite; non identifica clock o latenze fisiche MEXC.

## Responsabilità e interfacce

| Responsabilità | Owner/API riusata |
|---|---|
| Universo, byte, ricevute, lineage | `MarketUniverse`, `NativeSource`, `NativeDecoder` |
| Seed e L2 | `load_seeds`, `OwnedL2`, `ValidatedMexc`, `BookSupervisor` |
| Disponibilità agente | `AvailablePrefix`, `observation`, `visibility` |
| Clock, arrivo, feedback | `ClockScenario`, `LatencyScenario`, `order_window`, `feedback_window` |
| Quotazione, capitale, projected guard, Risk, OMS | `run_paper_decision_cycle`, entrata pubblica guardata del closed loop |
| Coda, priorità, arrivi maker, matching, cancel race | `PaperExchange`, `EventQueue`, `PaperLatencyConfig` |
| Feedback OMS | `LocalTimeGuard`, `apply_execution_response_with_audit`, `AuditTrail` |
| Saldi, inventario, costo medio, fee, P&L | `apply_execution_result`, `AccountingState`, `FeeSchedule` |

Il wrapper sincrono `run_paper_closed_loop_step` avanza Paper e applica subito
tutto il batch. Non rappresenta feedback individuali differiti mentre la venue
avanza su un asse indipendente. Si compongono quindi le sue API pubbliche già
esistenti: decisione guardata, matching e applicazione feedback. Non si aggiunge
un owner economico né si usa l'entrata storica priva della guardia.

Un account riguarda un simbolo selezionato nel namespace verificato. La valuta
quote è quella dei metadata; il supporto della sorgente non implica eleggibilità
operativa, disponibilità API o idoneità economica. Nessun simbolo del cohort E2A
è un default del driver. Altri mercati reali restano non validati empiricamente.

## Due assi informativi

La venue legge un indice SQLite ordinato per tempo exchange. L'agente legge i
byte originali in receipt order attraverso un reader separato. Il full manifest
è un preflight di autenticità, non un input economico. Il full scan verifica gli
ID anche fuori dalla finestra e conserva i trade tardivamente pubblicati con
esecuzione interna alla finestra. Non attesta completezza o un watermark a EOF.

Alla decisione D, l'agente ammette soltanto frame con
`receive_after + processing_ns <= D`. La visibilità viene anche verificata sotto
il clock dichiarato. Il book resta dell'owner L2; seed ricevuto e ACTIVE sono
necessari. Book, lineage, disponibilità e cutoff incompatibili fermano la run.
Top, quantità e timestamp derivano dal prefisso disponibile. Una conferma ticker
non rinnova il timestamp depth usato dal Risk.

La depth non ha tempo di esecuzione individuale: sul percorso venue si dichiara
il proxy `sendTime`. Al primo ACTIVE il book finito owned inizializza i livelli
Paper al timestamp di pubblicazione della barriera corrente. Non è la ricostruzione
del tempo originale di ogni livello del seed. Successivamente si emettono soltanto
i livelli dei delta nativi, inclusi gli zeri, e il top owned. Non si creano delta
da differenze di snapshot. Una regressione del tempo di pubblicazione depth che
impedisce questo proxy restituisce NOT_EVALUABLE, senza riordino riparatore.
Ticker originali sono conservati separatamente; ogni evento porta sequence,
item index, payload SHA, prefix SHA, ricezione, publication e lineage.

Il seed ha range finito. Un livello mai osservato non viene dichiarato vuoto;
Paper mantiene le sue regole LEVEL/EMPTY/UNKNOWN. At-price con queue UNKNOWN
non produce fill. Il trade-through resta la convenzione frozen del matcher,
anche quando la queue precedente era ignota: non costituisce prova della FIFO.
Trade mancanti non vengono inventati e il volume di un print è condiviso tra
tutti i livelli interessati attraverso il matcher esistente.

## Ordini e arrotondamenti

Il fronte venue alla decisione è `floor(lower(D)/1ms)`. L'ordine viene accodato
dall'OMS alla decisione locale originale e diventa eleggibile alla venue solo a:

```
arrival = ceil((upper(D) + outbound_upper)/1ms) * 1ms
```

Per ogni clock/latenza ammessi, arrival è successivo o uguale a E(D) e al relativo
arrivo modellato. La differenza fra estremi e arrotondamento è tracciata come
attesa conservativa; non è una latenza fisica stimata. Il `submitted_at_ms` Paper
è il fronte interno di accodamento, non una misura di invio alla venue. Il cutoff
locale, l'intervallo originale e l'arrivo programmato restano nella traccia.
Nessun ordine pending arrival può interagire con trade precedenti.

Si dichiara ACK venue all'arrivo, poi feedback separato. Il cancel viene richiesto
alla propria decisione D e arriva usando lo stesso bound outbound; diventa
effettivo dopo `cancel_effective_delay_ns`, arrotondato verso l'alto. La richiesta
resta distinta da arrivo, efficacia e conferma disponibile. Il suo window binding
è separato dal PLACE. Un cancel in-flight mantiene le riserve OMS fino al feedback.
Un REPLACE segue la cancellazione e una decisione successiva; non riusa subito i fondi.

Il policy maker è esplicitamente `MAKER_ONLY_REJECT_CROSSED`. Il matcher valuta
all'arrivo il book che la venue conosce. CROSSED viene rifiutato senza fill;
UNVERIFIABLE viene conservato come limite, senza cambiarne il trattamento frozen.

## Feedback e contabilità

Per ogni risposta si conserva il singolo evento causale restituito dall'owner.
Per un fill il trade ID è quello originale, senza deduzione da prezzo/timestamp.
Per ACK/cancel i timestamp exchange opzionali dell'ExecutionResponse rimangono
None quando l'owner non li fornisce; il timestamp di generazione viene dal callback.

Il bound totale rho include elaborazione/pubblicazione venue e downlink.
Si rifiuta uno scenario in cui `execution + rho < associated publication`:
non si aumenta rho per far passare il dataset. Nei fill nativi la publication
associata è quella del trade pubblico; per ACK/cancel è la generazione modellata.
Questo è un vincolo conservativo del protocollo, non una latenza privata osservata.

```
receive_barrier = prima L con lower(L) >= execution + rho
available = receive_barrier + feedback_processing_local_ns
```

Il binding del clock/latency deve coincidere con quello della richiesta. Fill
prima dell'arrivo, clock scaduto e horizon insufficiente non sono applicabili.
I report sono accodati per `(available_ns, generation_sequence)` e applicati
prima della decisione che raggiunge il cutoff. La barriera non viene arrotondata
alla cadenza decisionale o a una frontiera ritardata del feed pubblico. Il driver
ricostruisce ogni applicazione al suo istante logico esatto anche quando avanza
un batch offline; la traccia separa generazione venue e applicazione locale.
`added_feedback_lag_ns` deve essere zero. Il clock OMS in millisecondi è il floor
dell'istante logico; il gate in ns impedisce applicazioni anticipatamente visibili.

OMS possiede lifecycle, fill ID e idempotenza; Accounting è aggiornato soltanto
dall'ExecutionApplyResult effettivo. Capitale totale, capacity e saldo disponibile
restano distinti, attraverso lo snapshot comune esistente. L'oracle osservativo
ricalcola base/cash/fee in Fraction dai fill applicati; nessuna sua uscita entra
nella policy. Costo/P&L razionali sono conservati separatamente dalla divisione
Decimal del contratto contabile: la rappresentazione non terminante segue quel
confine documentato, mentre cash/base/fee devono coincidere esattamente.

## Timestamp uguali e terminalità

Si preserva EVENT_PRIORITY: trade, livelli/top, PLACE arrival, ACK, CANCEL arrival,
CANCEL effective. A parità di priorità, receipt sequence e item index originali.
Un trade al ms dell'arrivo precede il nuovo ordine e non lo riempie; al ms del
cancel effective precede il cancel e può riempire un ordine già attivo. Sono
convenzioni deterministiche pessimistiche, non un ordinamento fisico intra-batch.

Eccezioni nel routing, matching, binding o feedback invalidano l'intera run e
mantengono la prova parziale. Non si esegue rollback, retry o Recovery alternativo.
I cap dichiarati riguardano eventi, queue pending, risposte, decisioni e indice;
SourceLimits mantiene i cap del namespace, decoder e L2. Superamento: arresto
esplicito NOT_EVALUABLE, senza eviction che finga completezza.

## Unica estensione produttiva

`PaperExchange.advance_to(target_ms, *, on_event=None)` aggiunge un callback
osservativo dopo ogni evento e la mutazione owned, ricevendo `(event, responses)`.
È necessario perché AdvanceResult restituisce due tuple piatte: più print allo
stesso timestamp possono generare più fill e il loro ID causale non è ricavabile
senza duplicare il matching. Il callback non modifica il risultato né i DTO;
None conserva la precedente esecuzione. Non può essere usato per mutare o
rientrare nel Paper. Errore del callback: lo stesso confine fail-stop dell'owner.
Nessun altro owner, formula, default o reason code cambia.
