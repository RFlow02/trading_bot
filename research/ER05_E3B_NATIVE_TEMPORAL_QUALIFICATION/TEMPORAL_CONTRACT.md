# ER05-E3B-2 — Contratto temporale offline

Questo contratto corregge D.2 della revisione ER05-E3B. Non cambia CycleClock,
ClockQualification, Paper live o un owner economico. Il modulo `temporal.py`
controlla osservazioni e ipotesi; non applica ordini o fill.

## I due assi e i sette tempi

L indica il monotonic locale originale, E il dominio exchange del messaggio.
Le API usano nanosecondi interi; i timestamp exchange originali in millisecondi
vengono moltiplicati esattamente per 1.000.000, senza inventare precisione.

| Grandezza | Provenienza | Disponibilità in E2A |
|---|---|---|
| Esecuzione exchange del trade | `deals[i].time` | Originale, distinta da pubblicazione |
| Esecuzione individuale della depth | Nessun campo sufficiente | NOT_EVALUABLE |
| Pubblicazione exchange | wrapper `sendTime` | Originale; non ordinamento degli eventi dentro il batch |
| Ricezione locale | `ReceiveClock`: before/after monotonic e wall | Originale al callback applicativo, non ricezione kernel |
| Disponibilità locale per agente | `receive_after + processing_ns` | Solo scenario dichiarato, oppure UNKNOWN |
| Decisione locale | cutoff esplicito del futuro driver | Parametro di simulazione; il driver non è implementato |
| Arrivo ordine exchange | ClockScenario + LatencyScenario | Solo intervallo condizionale; dai soli E2A UNKNOWN |
| Ricezione/disponibilità feedback | Barriera condizionale dopo esecuzione + latenza totale + processing | Non osservata in E2A |

`createTime` e `lastOrderCreateTime` rimangono nell'envelope: nessuno dei due è
promosso a esecuzione di tutte le variazioni depth. I tempi di profiling host degli
owner L2 non vengono spacciati per tempi storici di applicazione.

## Correzione matematica della revisione

Supponiamo, solo per questa dimostrazione, clock di frequenza identica e offset
costante O, con relazione locale `R = S + O + d`, dove S è pubblicazione exchange
e d è ritardo non negativo nella stessa unità temporale.

Per ogni campione `O <= R-S`; dunque `O <= m = min(R-S)` e
`E(D) = D-O >= D-m = P(D)`. P è un **limite inferiore**, senza limite superiore
finito identificabile: per qualunque offset O più piccolo si possono aumentare
i ritardi, ottenendo gli stessi campioni. Non è lecito assorbire quel ritardo
ignoto in una latenza finita scelta arbitrariamente.

Controesempio riproducibile: clock identici, pubblicazione 900, ricezione 1000,
decisione 1500. P=1400; un ordine a P+10=1410 precede la decisione fisica a 1500.
Tutte le osservazioni dell'agente possono essere causali mentre l'ordine viaggia
indietro nel tempo. Il test deve dimostrare il fallimento della proposta originaria.

Con deriva ignota cade anche `P(D) <= E(D)`: se `E(L)=L/2`, ricezione 100 di
pubblicazione 50 con ritardo zero, a D=200 la formula dà P=150 ma E(D)=100.
Il clamp monotono non corregge una stima superiore errata. Una finestra mobile
può inoltre eliminare il minimo precedente: con `E(L)=L+900`, una pubblicazione
1000 ricevuta a 100 e una pubblicazione 900 ricevuta a 200 sono entrambe causali;
la finestra che conserva solo la seconda produce P(200)=900, inferiore al tempo
di un evento già conosciuto. Il clamp dipende anche dalla cadenza con cui fu
valutata la proiezione; non sostituisce la prova.

`proposed_projection` è esclusivamente l'oracle di falsificazione dei test.
Non è chiamato dalla sorgente, dal gate di disponibilità o dallo scheduler.

## Cosa identificano davvero i frame

Il prefisso ricevuto identifica campi, identità, sequenza locale e valori di
`R-S`. Senza ulteriori ipotesi non separa offset, deriva e ritardo di rete.
L'aumento dell'inviluppo di circa 111–115 ms nella cattura è compatibile con
deriva, ritardi variabili e loro combinazioni: non identifica separatamente
15–16 ppm. Anche la dispersione non è una misura isolata del downlink.

Se il dominio exchange è comune e monotono, e `sendTime` rappresenta una
pubblicazione che precede ricezione, il massimo sendTime già ricevuto è un
limite inferiore di venue-now alla decisione successiva. `AvailablePrefix`
mantiene solo questo limite; non lo estrapola nei silenzi, e restituisce
NOT_EVALUABLE per lo scheduling. La monotonicità e la semantica di pubblicazione
restano ipotesi del dominio, non una misura del clock fisico ricavata dai file.

E2A non ha campioni `/api/v3/time` qualificati. I timestamp REST di metadata/depth
non sono ancore autorevoli del clock corrente. L'RTT di altri endpoint e periodi
non fornisce il ritardo di un ordine Spot o del WS. Nessun percentile, massimo
empirico o RTT/2 viene usato per costruire un bound deterministico.

## Contratto condizionale sostitutivo

`ClockScenario` richiede una dichiarazione esplicita, conosciuta prima della
decisione, con ancora locale A, `E(A) in [a,b]`, deriva relativa massima d<1,
orizzonte di validità e riferimento di provenienza. Per tutto l'orizzonte si
assume clock exchange monotono e rapporto di frequenza in `[1-d,1+d]`.
La frequenza può variare: non si richiede offset costante.

Per `L >= A`:

```
lower(L) = floor(a + (1-d)*(L-A))
upper(L) = ceil (b + (1+d)*(L-A))
```

Le divisioni intere arrotondano all'esterno; un punto è `a=b,d=0`.
La validità non viene prorogata automaticamente. Una dichiarazione futura,
un'ancora futura o un cutoff scaduto restituiscono NOT_EVALUABLE.
`validate_truth` restituisce FAIL quando una verità sintetica viola l'inviluppo.
L'API non misura clock: il riferimento deve rimandare a un protocollo di scenario
preregistrato o, in futuro, a un'ancora bilateralmente qualificata.

Con ritardo outbound dichiarato `[lambda_lo,lambda_hi]`, non negativo, l'arrivo
possibile è nell'intervallo:

```
[lower(D)+lambda_lo, upper(D)+lambda_hi]
```

Gli estremi sono un involucro: non si può scegliere l'estremo inferiore
indipendentemente dal clock e affermare causalità per tutti i clock ammessi.
L'unico timestamp scalare fornito per un adattatore conservativo è
`conservative_arrival_exchange_ns = upper(D)+lambda_hi`. Per ogni clock e
ritardo ammesso è >= E(D) e >= il suo arrivo reale modellato. Introduce eventuale
attesa aggiuntiva, da rendicontare; non rappresenta la latenza effettiva esatta.
Per un replay di scenario esatto occorre invece scegliere esplicitamente un
clock puntuale e la sua latenza. Senza entrambe le ipotesi l'intervallo e il
timestamp scalare rimangono None, con NOT_EVALUABLE.

`OrderWindow.require_execution(t)` ammette solo t >= arrivo conservativo.
Non applica fill; preserva il vincolo prima dell'integrazione economica.
Questa fase non modella cancel-effective, ACK o ordine di priorità all'istante
uguale. Il futuro adattatore dovrà qualificare separatamente tali semantiche.

Per feedback relativo a un'esecuzione t già ammissibile, il protocollo deve
dichiarare rho: bound totale in unità exchange di elaborazione/pubblicazione
venue e downlink. La barriera locale di presentazione è il primo L tale che
`lower(L) >= t+rho`, più un processing locale dichiarato. L'inversa usa divisione
intera verso l'alto. La API conserva distinti barriera di ricezione e disponibilità.
Feedback antecedente alla barriera è DEFER/NOT_EVALUABLE; esecuzione antecedente
all'arrivo è FAIL; orizzonte insufficiente è NOT_EVALUABLE. Il feedback deve essere
legato allo stesso ordine e alle stesse ipotesi. Questi tempi sono modellati,
non ricevute originali o garanzie MEXC.

## Isolamento informativo e responsabilità del futuro chiamante

`AvailablePrefix` applica un processing fisso dichiarato e restituisce solo frame
con `receive_after + processing <= D`. Tiene un solo lookahead; NativeReader
legge la receive clock del prossimo record prima di decodificarne il payload.
Un payload futuro invalido non cambia digest/stato del prefisso passato. Timestamp
di ricezione insufficienti non consentono invece di stabilire quel confine.

Le pubblicazioni fuori ordine non vengono riordinate sul percorso agente. I
trade conservano tempo di esecuzione e pubblicazione distinti. Un nuovo source/
transport chiude il prefisso: servono nuovo reader e nuovo owner. Un seed futuro
non attiva il book prima della sua ricezione. Un seed assente nel resto del file
non è una conoscenza anticipata dell'agente: il prefisso resta BOOTSTRAPPING,
entro il cap esplicito di buffering.

La verifica completa del manifest autentica l'archivio; non è un input economico
dell'agente e non stima clock, latenza o parametri. Il risultato completo di
`qualify` appartiene al diagnostico della venue. Il driver futuro deve consumare
solo il prefisso, controllare ACTIVE/censura, verificare la compatibilità dei
frame con lo scenario (`visibility`), arrestarsi su FAIL e non trasformare
NOT_EVALUABLE in PASS. Deve legare l'istante OMS locale al cutoff originale e
qualificare il routing Paper separatamente. Non basta cambiare un timestamp.

I risultati dimostrano proprietà del contratto sotto ipotesi dichiarate.
Non dimostrano che una particolare ipotesi descriva fisicamente MEXC/E2A.
