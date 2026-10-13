# ER03 — Limiti della preparazione

ER03 non è stata eseguita: non esiste nel perimetro ispezionato una seconda sessione qualificata per il timing Q0 congelato. Nessuna conclusione economica nuova e nessun confronto fra sessioni sono disponibili.

## Dati e provenienza

L'inventario copre trading_bot, stark_evidence e il workspace del Project, inclusi file ignorati e copie di lavoro. Stark_runtime è verificato come runtime/dipendenze; stark_consent_registry è preservato con hash, senza trasformare ricevute storiche in autorizzazione nuova. Non è un inventario dell'intero disco o di servizi remoti. I contenitori non riconosciuti come registrazioni raw, quattro contenitori vuoti e i log di WAL/lineage sono catalogati: non sono candidati qualificati per semplice presenza su disco.

La cattura del 6 ottobre ZRO/DOT/INJ è temporalmente distinta ma non copre ENA/BNB, manca di Q0 pre/closure associato e di un manifest originario individuato. Gli hash di oggi non ricostruiscono retroattivamente attestazioni mancanti. L2 ACTIVE e recorder healthy non risolvono il clock. I clock di altre sessioni non sono trasferibili.

ER02F/G e gli Audit 01–04 sono analisi della stessa ER02E, non repliche nel tempo. Snapshot L2 validate e lineage attestata non consentono una riverifica raw wire delle delta se i frame originari non sono presenti.

## Riproducibilità software

Python 3.14.7/ccxt 4.5.78 e le tre class source pin originarie sono disponibili e verificate offline. Il Git HEAD corrente differisce da Audit04: la compatibilità va dimostrata con hash per file e test, non dedotta dal nome del branch. I loader/script Audit04 hanno percorsi ER02E hard-coded e creano output storici; un nuovo runner parametrizzato è ancora da costruire e congelare dopo il data gate.

Il controllo delle statistiche primarie da tutte le righe congelate è distinto dal replay nativo campionato. Non rivendicare un replay completo di tutti gli ordini in questa fase. Il futuro freeze richiede parità completa. I test sintetici sono regression di software, mai dati di replica.

I log iniziali di inventario e diagnostica conservano due errori dei nuovi strumenti: encoding cp1252 nella sola stampa finale, dopo salvataggio degli inventari; campo cls mancante nel primo tentativo di ricostruzione primaria. Sono corretti nei soli nuovi strumenti; il secondo tentativo usa le cause native archiviate. Due path ER02D inizialmente risolti alla base errata sono documentati e verificati con la convenzione esplicita del loro manifest. Nulla dello storico è stato corretto per far passare un hash.

Il manifest pre-fix di ER02D punta alla revisione anteriore a una correzione di quantità documentata; la versione originale conservata soddisfa quel digest e la versione corrente soddisfa il manifest del fix e i pin ER02E successivi. Non presentare il vecchio hash come valido per lo script corrente e non chiamare il fix originariamente preregistrato.

## Fedeltà del modello

Ahead da L2 è una stima condizionata, non posizione FIFO osservata. Hidden liquidity, cancellazioni davanti/dietro, refresh, priorità reale e impatto dei nostri ordini non sono identificati. Snapshot invariata resetta consumo della fotografia precedente; non determina la coda reale dell'ordine attivo.

Il raw aggregato al millisecondo non determina ordine wire entro il tie. La variante prudente usa UNKNOWN; native priority è una sensitivity convenzionale, non un bound della vera esecuzione. Trade-through controfattuale usa prezzi/volumi di un mercato esogeno che avrebbe potuto cambiare con il nostro ordine.

MAKER_VALID dipende dal ticker all'arrivo e lascia UNKNOWN_TOP ammesso. Le opportunità censurate non sono fill mancanti quantificabili con una probabilità inventata. Dedup storico (side,ms,price) non è necessariamente un singolo trade exchange; le cause native e le collisioni devono essere tracciate separatamente.

## Statistica ed economia

Decisioni ogni 200 ms sovrappongono lifetime 4,6 s e benchmark 5 s. Il loro numero non misura il campione indipendente. Circa 30 blocchi, code pesanti e poche classi possono produrre IC molto ampi. Bootstrap a blocchi non elimina dipendenza di regime né giustifica generalizzazione.

Le sessioni sono indipendenti per raccolta/tempo, non necessariamente identicamente distribuite. I contrasti fra modelli nella medesima sessione sono appaiati; fra sessioni separate non lo sono. Intersezione degli IC marginali e mancata significatività non sono test di differenza/equivalenza.

La procedura originaria converte missing markout in zero per decisione; il gate preregistrato impone di dichiarare e bloccare la conferma in presenza di fill con benchmark mancante. Nessuna sostituzione con microprice o interpolazione. I confronti multipli hanno giudizi nominali e familywise distinti.

Markout e bps del nominale non includono inventory accounting, capitale disponibile, fee effettive, liquidazione, slippage o recovery operativa. Neppure il programma stride 5 s è un P&L contabilizzato: inventario e vincoli fra i lati restano assenti. La somma degli ordini indipendenti a 200 ms non è un programma realmente eseguibile.

Una relazione futura fra trade-through e markout non implica che sia prevedibile a D. Nessun filtro ex-post o cambio della policy A è autorizzato. Software corretto non dimostra modello fedele, edge né redditività live.
