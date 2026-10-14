# Limiti residui e incompatibilità

## Dimostrabile e non dimostrabile

Il manifest e i digest dimostrano identità e immutabilità del bundle locale.
I contatori certificano quanto ricevuto/persistito dichiarato, non tutti gli eventi
avvenuti sulla venue. Versioni L2 contigue con il reducer owned qualificano la catena
osservata rispetto al seed. Non qualificano la consegna globale di ticker/trade.
Un assenza di trade osservati non prova perdita né assenza di scambi reali.

`feed_completeness`, `trade_completeness`, `clock_projection` restano NOT_QUALIFIED;
FIFO resta NOT_VALIDATED. E3A rappresenta questi controlli come NOT_EVALUABLE,
senza promozione sulla base degli hash, del numero di frame o dei risultati descrittivi.

## Identità dei trade

Il recorder schema 2 usa gli oggetti normalizzati restituiti da CCXT e il campo
`public_trade_id` è assente nel dataset. D1 può verificare gli ID originali ETH nei
raw; non esiste un owner frozen multisymbol equivalente, né il journal di ammissione
causale per E2A. Fingerprint uguali possono essere trade distinti: molteplicità
conservata, nessuna eliminazione economica e nessun ID sintetico.

## Clock e disponibilità

Exchange timestamp, receive wire, ritorno watch, enqueue e writer dequeue sono
confini diversi. E2A non archivia CausalFrame con decoded_at/applied_at/available_at,
prefix digest o accepted_trade_indices. Non si possono inventare a posteriori.
Il recorder dispone di zero CLOCK_SAMPLE; i journal REST non costituiscono da soli
ClockQualification approvata per skew, drift, expiry e dominio degli eventi.
Gli scarti receive wall − exchange possono essere negativi e non sono latenza di rete.

Writer dequeue è un bound conservativo di disponibilità della copia normalizzata,
utile per audit locale. Non risolve proiezione exchange o frontiera Paper. Le metriche
ponderate per tempo sono proxy sul tempo locale di tenuta delle osservazioni,
non misure continue certificate del mercato. Nessuna decisione retroattiva usa eventi
successivi al suo cutoff. Gli intervalli locali includono la parte osservata di
startup/cleanup; non si inferisce un gate esatto dalla durata riassunta di 7200 s.

## Book e profondità

Il seed è un REST limit 2000; la registrazione conserva la banda entro 100 bps dal
touch di ciascun lato, cap 5000 e nessuna truncation dichiarata. Profondità e OBI
misurano soltanto la liquidità visibile registrata, non tutta la venue, gli ordini
individuali o il comportamento delle cancellazioni. La distanza massima reference
dipende dallo spread osservato: il terzo livello può uscire dalla banda.
Un livello assente fuori banda è sconosciuto; non diventa volume zero o coda vuota.
Anche dentro banda la qualifica è quella della rappresentazione acquisita: nessuna
prova di completezza oltre il seed/reducer osservato o di liquidità nascosta.

Il binding normalizzato controlla nonce, top, simbolo e prefisso raw ricevuto.
Non confronta ogni livello/quantità del ladder con un hash del book raw a ogni versione.
Questa limitazione è dichiarata, non sostituita da un claim di uguaglianza L2 completa.
La riapplicazione offline usa la fine della risposta REST come bound del seed e la
cache selection owned; verifica la catena di versioni. Non ricostruisce gli istanti
reali di parsing, applicazione o disponibilità che il collector non ha archiviato.

## Replay ER05-C / maker-only ER05-D3

`captured_events` è ETH-only e richiede formato causale completo. Il limite attuale
è 256 MiB / 200000 frame; il sidecar E2A è circa 384 MiB / 533055 frame. Non si
aggira quel limite né si cambia l'owner frozen. ER05-C inoltre usa input/path e
clock D1.4B-6 congelati; i dati E2A non possono essere sostituiti implicitamente.

Quote Engine, OMS, Risk, Accounting e PaperExchange restano gli owner. La guardia
projected inventory è obbligatoria nell'entry point pubblico. Il futuro adattamento
deve scegliere maker-only e tenere gli scenari fee 0/.001 separati. Le latenze
10/20/30/60 ms sono ipotesi del protocollo storico, non misure raccolte su E2A.
Con capitale 1000 USDT/base zero e inventory pooled, nessuna ASK iniziale non
finanziata; la geometria ASK riportata non autorizza un ordine.

Paper gestisce UNKNOWN queue e trade-through tramite il proprio modello. Nessun
audit L2 pubblico valida FIFO reale, probabilità di fill, slippage economico o edge.

## Prossimo passo minimo ER05-E3B

Preparare e testare **un adapter streaming source-backed ETH-only** per gli owner
esistenti, con protocollo esplicito di disponibilità, identità trade e validità per
lineage. Conservare gli eventi esclusi e i bound; niente nuovi reducer, clock engine
o simulatore. Partire da ETH evita una promozione implicita del decoder multisymbol.

Prima di qualsiasi replay sul dataset reale occorre risolvere la qualification di
Clock/P/B e la mancanza delle evidenze causali. Se non identificabili da E2A,
preparare un'acquisizione successiva con driver causale/clock già owned e avvio
pubblico manuale separatamente autorizzato. Non fabbricare timestamp mancanti.
Gli altri mercati richiedono anche un owner multisymbol esplicito e gestione delle
finestre dove i tre livelli escono dalla banda. Nessuna modifica frozen o nuova
acquisizione è parte di E3A.
